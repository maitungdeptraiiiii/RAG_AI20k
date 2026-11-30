"""Mask PII trước embedding / BM25 / contextual LLM / log / chunks.jsonl — W02-02f.

Loại hỗ trợ (placeholder có loại, đánh số ổn định trong một tài liệu):

    email    a.b@example.test                      -> [EMAIL_1]
    phone    0912 345 678, 0912.345.678, 0912 345678, +84 912 345 678, 024 3974 1234 -> [PHONE_1]
    cccd     12 số, mã tỉnh 001–096 (có hoặc không có từ khoá "CCCD")  -> [CCCD_1]
    cmnd     9 số, CHỈ khi có từ khoá "CMND"/"chứng minh nhân dân"     -> [CMND_1]
    mst      10 hoặc 10-3 / 13 số, CHỈ khi có từ khoá "MST"/"mã số thuế" -> [MST_1]
    bank     6–19 số, CHỈ khi có từ khoá "STK"/"số tài khoản"          -> [BANK_1]
    name     sau "Họ và tên:" / "Họ tên:" (các từ viết hoa liên tiếp, ≥2 từ), hoặc cột bảng tên người -> [NAME_1]

Nguyên tắc chống báo nhầm (văn bản luật đầy số):
- Dãy số chỉ bị coi là CMND/MST/STK khi có từ khoá ngay trước. Số tiền ("84.000.000.000 đồng"),
  số hiệu văn bản ("45/2019/QH14"), ngày ("01.07.2026"), số Điều/khoản không bị mask.
- Số điện thoại phải đúng đầu số (di động 03/05/07/08/09, cố định 02x) và đúng kiểu nhóm số;
  dấu chấm chỉ chấp nhận ở dạng 0xxx.xxx.xxx, không chấp nhận sau tiền tố 84.

Kết quả không chứa PII gốc hay bảng tra ngược. Bảng giá trị -> placeholder chỉ sống trong RAM
trong lúc mask một tài liệu (để cùng giá trị lặp lại ra cùng placeholder), không ghi ra đĩa.
"""

from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from rag.quality.pii_detection import PIIConfig, PIISpan, PIIUnavailable, merge_spans, model_spans, validate_spans

EntityType = str  # "email" | "phone" | "cccd" | "cmnd" | "mst" | "bank" | "name"

_B = r"(?<![\w./,+-])"        # không dính vào chữ/số/dấu phân cách phía trước
_E = r"(?![\w]|[./,-]\d)"     # không dính tiếp chữ/số phía sau

# Lookahead cho phép dấu chấm KẾT THÚC CÂU ngay sau email ("... a@b.vn."), chỉ cấm ".chữ" (email dài hơn)
EMAIL_RE = re.compile(r"(?<![\w.@+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w@+-]|\.\w)")

PHONE_RE = re.compile(
    _B
    + r"(?:"
    + r"0[35789]\d{8}"                              # 0912345678
    + r"|0[35789]\d{2}[ .-]\d{3}[ .-]\d{3}"         # 0912 345 678 / 0912.345.678
    + r"|0[35789]\d[ .-]\d{3}[ .-]\d{4}"            # 091 234 5678
    + r"|0[35789]\d{2}[ .-]\d{6}"                   # 0912 345678
    + r"|(?:\+84|84)[35789]\d{8}"                   # +84912345678 / 84912345678
    + r"|\+84[ -]?[35789]\d{1,2}[ -]\d{3}[ -]\d{3,4}"  # +84 912 345 678
    + r"|02\d{9}|02\d[ .-]\d{4}[ .-]\d{4}"          # cố định 024 3974 1234
    + r")"
    + _E
)

# CCCD 12 số: 3 số mã tỉnh (001–096) + 1 số giới tính/thế kỷ + 2 số năm sinh + 6 số ngẫu nhiên.
CCCD_RE = re.compile(_B + r"0(?:0[1-9]|[1-8]\d|9[0-6])\d{9}" + _E)

_KEYWORD_SEP = r"(?:\s*(?:số|:|：|\.|#|-|là)\s*)*\s*"
KEYWORD_RE = re.compile(
    r"(?P<kw>\bCCCD\b|căn cước(?: công dân)?|\bCMND\b|\bCMTND\b|chứng minh(?: nhân dân| thư)?"
    r"|\bMST\b|mã số thuế|\bSTK\b|số tài khoản|tài khoản(?: ngân hàng)?)"
    + _KEYWORD_SEP
    + r"(?P<num>\d[\d .-]{4,24}\d)" + _E,
    re.IGNORECASE,
)

NAME_RE = re.compile(
    r"(?P<kw>(?:Họ[ \t]+và[ \t]+tên|Họ[ \t]+tên)[ \t]*(?:người[ \t]+\S+[ \t]*)?[:：][ \t]*)"
    r"(?P<name>[^\W\d_][\w]*(?:[ \t]+[^\W\d_][\w]*){1,5})"     # chỉ trong 1 dòng
)

# Header cột bảng gợi ý cả cột là PII (so khớp không dấu hoa thường)
_COLUMN_HINTS: tuple[tuple[str, EntityType], ...] = (
    ("email", "email"),
    ("thư điện tử", "email"),
    ("số điện thoại", "phone"),
    ("điện thoại", "phone"),
    ("sđt", "phone"),
    ("cccd", "cccd"),
    ("căn cước", "cccd"),
    ("cmnd", "cmnd"),
    ("chứng minh", "cmnd"),
    ("mã số thuế", "mst"),
    ("mst", "mst"),
    ("số tài khoản", "bank"),
    ("stk", "bank"),
    ("họ và tên", "name"),
    ("họ tên", "name"),
    ("người nộp", "name"),
    ("người khai", "name"),
)


def _keyword_type(keyword: str) -> EntityType:
    k = keyword.casefold()
    if "cccd" in k or "căn cước" in k:
        return "cccd"
    if "cmnd" in k or "cmtnd" in k or "chứng minh" in k:
        return "cmnd"
    if "mst" in k or "thuế" in k:
        return "mst"
    return "bank"


def _valid_for(kind: EntityType, digits: str) -> bool:
    n = len(digits)
    if kind == "cccd":
        return n == 12
    if kind == "cmnd":
        return n in (9, 12)
    if kind == "mst":
        return n in (10, 13)
    return 6 <= n <= 19   # bank


@dataclass(frozen=True)
class SafePIIFinding:
    """Chứng cứ an toàn: loại, thứ tự placeholder, vị trí (không có giá trị gốc)."""

    code: str
    entity_type: EntityType
    occurrence: int
    location: str | None = None


@dataclass(frozen=True)
class MaskedText:
    masked_text: str
    safe_findings: tuple[SafePIIFinding, ...]
    spans: tuple[tuple[int, int, EntityType], ...] = ()  # offsets only, no original values
    replacements: tuple[tuple[int, int, str], ...] = ()  # source ranges -> safe tokens


QUERY_PREFIX = "USER_"
"""Placeholder của câu hỏi người dùng: [USER_PHONE_1]. Khác hẳn placeholder trong kho tài liệu
([PHONE_1] che lúc ingest), để bước mở che câu trả lời không bao giờ thay nhầm placeholder của kho."""


@dataclass
class MaskState:
    """Bộ đếm placeholder + bảng tra hai chiều cho một tài liệu hoặc một phiên hỏi đáp.

    Chỉ nằm trong RAM: không ghi đĩa, không log. Các trường chứa giá trị gốc có ``repr=False``
    để ``repr(state)`` (vd. trong log/traceback/AskTrace) không làm lộ PII.
    """

    prefix: str = ""
    _seen: dict[tuple[EntityType, str], int] = field(default_factory=dict, repr=False)
    _count: Counter = field(default_factory=Counter, repr=False)
    known: dict[str, str] = field(default_factory=dict, repr=False)      # giá trị gốc -> placeholder
    _raw: dict[str, str] = field(default_factory=dict, repr=False)       # placeholder -> giá trị gốc
    _lock: object = field(default_factory=threading.RLock, repr=False, compare=False)
    _config: PIIConfig | None = field(default=None, repr=False, compare=False)
    _policy: str | None = field(default=None, repr=False, compare=False)
    _issuer: object = field(default=None, repr=False, compare=False)

    def __getstate__(self) -> dict:
        """Khóa luồng không sao chép được; bản sao (copy.deepcopy hợp đồng) nhận khóa riêng."""
        with self._lock:
            return {k: v for k, v in self.__dict__.items() if k != "_lock"}

    def __setstate__(self, data: dict) -> None:
        self.__dict__.update(data, _lock=threading.RLock())

    @contextmanager
    def transaction(self):
        """Rollback RAM registry on failure; caller holds the reentrant lock."""
        snapshot = (dict(self._seen), self._count.copy(), dict(self.known), dict(self._raw),
                    self._config, self._policy, self._issuer)
        try:
            yield
        except BaseException:
            (self._seen, self._count, self.known, self._raw,
             self._config, self._policy, self._issuer) = snapshot
            raise

    def _pin(self, config):
        if self._config is not None and self._config != config:
            raise PIIUnavailable()
        if config.enhancement != 'none':
            from rag.quality.pii_runtime import effective_policy
            policy, artifact = effective_policy(config)
            if self._policy is not None and self._policy != policy:
                raise PIIUnavailable()
            self._policy = policy
        else:
            artifact = None
        self._config = config
        return artifact

    def placeholder(self, kind: EntityType, value: str, *, repeat_safe: bool = True) -> tuple[str, int]:
        with self._lock:
            return self._placeholder(kind, value, repeat_safe=repeat_safe)

    def _placeholder(self, kind: EntityType, value: str, *, repeat_safe: bool = True) -> tuple[str, int]:
        enhanced = self._config is not None and self._config.enhancement != 'none'
        exact = enhanced and kind in {'password', 'username'}
        key = (kind, value if exact else re.sub(r"\s+", "", value).casefold())
        if key not in self._seen:
            if enhanced:
                from rag.quality.pii_runtime import MAX_REGISTRY
                if len(self._seen) >= MAX_REGISTRY:
                    raise PIIUnavailable()
            self._count[kind] += 1
            self._seen[key] = self._count[kind]
        n = self._seen[key]
        token = f"[{self.prefix}{kind.upper()}_{n}]"
        raw = value if exact else value.strip()
        self._raw.setdefault(token, raw)
        if len(raw) >= 4 and repeat_safe:
            self.known[raw] = token
        return token, n

    def unmask(self, text: str) -> str:
        """Thay placeholder CỦA STATE NÀY về giá trị gốc (dùng cho câu trả lời hiển thị cho người hỏi).

        Chấp nhận LLM viết lệch nhẹ: thêm khoảng trắng trong ngoặc, đổi hoa thường. Placeholder
        không thuộc state (vd. [PHONE_1] của kho tài liệu) được giữ nguyên.
        """
        config = PIIConfig.from_env()
        if config.enhancement != 'none':
            with self._lock, self.transaction():
                self._pin(config)
                # Scan output into a separate registry. Newly detected output PII
                # never acquires permission to be restored by this query state.
                snapshot = dict(self._raw)
                prefix = 'SAFE_'
                while any(token.upper().startswith('['+prefix.upper()) for token in snapshot):
                    prefix = 'SCAN_'+prefix
                text = mask_text(text, state=MaskState(prefix=prefix)).masked_text
        elif self._config is not None and self._config != config:
            raise PIIUnavailable()
        else:
            snapshot = None
        if config.enhancement == 'none':
            with self._lock:
                snapshot = dict(self._raw)
        if not snapshot:
            return text
        by_key = {token[1:-1].upper(): raw for token, raw in snapshot.items()}
        pattern = re.compile(r"\[\s*(" + "|".join(re.escape(k) for k in by_key) + r")\s*\]", re.IGNORECASE)
        return pattern.sub(lambda m: by_key[m.group(1).upper()], text)

    @property
    def counts(self) -> dict[str, int]:
        """Số giá trị PII khác nhau theo loại (không có giá trị gốc)."""
        with self._lock:
            return dict(self._count)

    def mask_known(self, text: str) -> tuple[str, int]:
        """Thay mọi giá trị PII đã gặp ở chỗ khác trong tài liệu (vd. ô bảng có header 'Mã số thuế'
        nhưng cũng xuất hiện trong thân văn bản không có ngữ cảnh). Trả (text, số lần thay)."""
        replaced = 0
        with self._lock:
            if self._config is not None and self._config.enhancement != 'none':
                return _mask_known_enhanced(text, self)
            known = dict(self.known)
        for raw in sorted(known, key=len, reverse=True):
            pattern = re.compile(r"(?<![\w])" + re.escape(raw) + r"(?![\w])")
            text, n = pattern.subn(known[raw], text)
            replaced += n
        return text, replaced


_WORD_RE = re.compile(r"[^\W\d_]\w*")


def _name_end(text: str, start: int, end: int) -> int | None:
    """Tên người Việt viết hoa chữ cái đầu mỗi từ: chỉ giữ các từ viết hoa liên tiếp từ đầu.

    'Nguyễn Minh An sinh năm' -> dừng trước 'sinh'. Cần ít nhất 2 từ viết hoa, nếu không thì
    không coi là tên (vd. 'Họ và tên: chưa khai báo').
    """
    last, words = None, 0
    for w in _WORD_RE.finditer(text, start, end):
        if not w.group()[0].isupper():
            break
        last, words = w.end(), words + 1
    return last if words >= 2 else None


def rule_spans(text: str) -> list[tuple[int, int, EntityType]]:
    spans: list[tuple[int, int, EntityType]] = []
    spans.extend((m.start(), m.end(), "email") for m in EMAIL_RE.finditer(text))
    for m in KEYWORD_RE.finditer(text):
        kind = _keyword_type(m.group("kw"))
        digits = re.sub(r"\D", "", m.group("num"))
        if _valid_for(kind, digits):
            spans.append((m.start("num"), m.end("num"), kind))
    for m in NAME_RE.finditer(text):
        end = _name_end(text, m.start("name"), m.end("name"))
        if end is not None:
            spans.append((m.start("name"), end, "name"))
    spans.extend((m.start(), m.end(), "cccd") for m in CCCD_RE.finditer(text))
    spans.extend((m.start(), m.end(), "phone") for m in PHONE_RE.finditer(text))
    # ưu tiên span bắt đầu sớm hơn; cùng điểm bắt đầu thì span dài hơn / có từ khoá (đứng trước)
    order = {"email": 0, "name": 1, "cccd": 2, "cmnd": 2, "mst": 2, "bank": 2, "phone": 3}
    spans.sort(key=lambda s: (s[0], -(s[1] - s[0]), order[s[2]]))
    return spans


_PLACEHOLDER_RE = re.compile(r"\[(?:(?:USER|HD)_)?[A-Z_]+_\d+\]", re.I)
_SUPPLEMENTAL_RULES = (
    ("dob", re.compile(r"(?:ngày sinh|sinh ngày|date of birth)\s*[:：]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})(?!\d)", re.I)),
    ("passport", re.compile(r"(?:hộ chiếu|passport)(?:\s+(?:số|number))?\s*[:：]?\s*([A-Z]\d{7,8})(?!\w)", re.I)),
    ("insurance", re.compile(r"(?:mã\s+BHXH|số\s+BHXH|số bảo hiểm xã hội)\s*[:：]?\s*(\d{10})(?!\d)", re.I)),
    ("address", re.compile(r"(?:địa chỉ(?: thường trú| tạm trú| liên hệ)?|address)\s*[:：]\s*([^\n;]+?)(?=[.;\n]|$)", re.I)),
)


def detect_spans(text: str, *, config: PIIConfig | None = None) -> list[tuple[int, int, EntityType]]:
    """Shared detector for every consumer; model errors propagate before egress.

    Existing placeholder characters are blanked at identical offsets for model
    inference so re-masking a document never treats token numbers as new PII.
    """
    config = config or PIIConfig.from_env()
    if config.enhancement != 'none':
        from rag.quality.pii_runtime import effective_policy, payload_scope, raw_candidates
        from rag.quality.pii_resolver import resolve_text
        with payload_scope(config):
            _, artifact = effective_policy(config)
            result = resolve_text(str(text), config, artifact.thresholds,
                                  candidate_provider=lambda value: raw_candidates(value, config))
            return [(s.start, s.end, s.kind) for s in result.mask_spans]
    protected = [(m.start(), m.end()) for m in _PLACEHOLDER_RE.finditer(text)]
    spans = [] if config.backend == "model" else [PIISpan(a, b, k) for a, b, k in rule_spans(text)]
    if config.backend == "hybrid":
        spans.extend(PIISpan(m.start(1), m.end(1), kind) for kind, pattern in _SUPPLEMENTAL_RULES
                     for m in pattern.finditer(text))
    if config.backend != "regex":
        safe_input = _PLACEHOLDER_RE.sub(lambda m: " " * len(m.group()), text)
        spans.extend(model_spans(safe_input, config))
    # Split, rather than drop, a detection crossing an existing placeholder:
    # its sensitive prefix/suffix must still be removed.
    clipped = []
    for span in validate_spans(text, spans):
        pieces = [(span.start, span.end)]
        for a, b in protected:
            remaining = []
            for start, end in pieces:
                if start < b and end > a:
                    remaining.extend((x, y) for x, y in ((start, min(end, a)), (max(start, b), end)) if x < y)
                else:
                    remaining.append((start, end))
            pieces = remaining
        clipped.extend(PIISpan(a, b, span.kind, span.score, span.source) for a, b in pieces if text[a:b].strip())
    return [(s.start, s.end, s.kind) for s in merge_spans(text, clipped)]


# Compatibility for older external imports; internal consumers use public API.
_spans = detect_spans


def _mask_known_enhanced(value, state):
    """Ingest's known-value pass shares exact-match guards and retains trust.

    No second model pass. Only established registry values may be substituted.
    """
    from rag.quality import pii_runtime as runtime
    from rag.quality.pii_resolver import exact_occurrences, can_repeat, MAX_REPEAT_WORK
    from rag.quality.pii_recognizers import recognize
    from rag.quality.pii_views import MappedView
    config = PIIConfig.from_env()
    state._pin(config)
    runtime.preflight(value, config)
    _, _, protected = runtime.trust_parts(value, state._policy)
    text = str(value)
    fields = recognize(MappedView.nfc(text)).fields
    registry_types = {}
    for token, raw in state._raw.items():
        kind = token[1:-1].removeprefix(state.prefix).rsplit('_', 1)[0].lower()
        registry_types.setdefault(raw, set()).add(kind)
    known = []
    for raw, token in state.known.items():
        kind = token[1:-1].removeprefix(state.prefix).rsplit('_', 1)[0].lower()
        if can_repeat(kind, raw) and len(registry_types.get(raw, ())) <= 1:
            known.append((raw, token, kind))
    if len(text)*len(known) > MAX_REPEAT_WORK:
        raise PIIUnavailable()
    replacements, occupied = [], []
    for raw, token, kind in sorted(known, key=lambda item: -len(item[0])):
        for start, end in exact_occurrences(text, raw, kind, fields=fields,
                                             protected=protected, occupied=occupied):
            replacements.append((start, end, token))
            occupied.append((start, end))
    if not replacements:
        return value, 0
    replacements.sort()
    pieces, intervals, cursor, position = [], [], 0, 0
    for start, end, token in replacements:
        prefix = text[cursor:start]
        pieces.extend((prefix, token))
        position += len(prefix)
        intervals.append((position, position+len(token)))
        position += len(token)
        cursor = end
    pieces.append(text[cursor:])
    for start, end in protected:
        shift = sum(len(token)-(b-a) for a, b, token in replacements if b <= start)
        intervals.append((start+shift, end+shift))
    runtime.check_deadline()
    return runtime.issue_text(''.join(pieces), sorted(intervals), state, state._policy), len(replacements)


def mask_text(text: str, *, state: MaskState | None = None, location: str | None = None,
              _field_label: str | None = None) -> MaskedText:
    """Mask mọi PII nhận ra trong ``text``. Truyền chung ``state`` để đánh số ổn định cả tài liệu."""
    state = state or MaskState()
    with state._lock:
        config = PIIConfig.from_env()
        if config.enhancement != 'none':
            from rag.quality.pii_runtime import payload_scope
            with state.transaction(), payload_scope(config):
                return _mask_enhanced(text, state, location, config, _field_label)
        return _mask_text(text, state, location)


def _mask_enhanced(value, state, location, config, field_label):
    from rag.quality import pii_runtime as runtime
    from rag.quality.pii_candidates import RAW_KINDS, Candidate
    from rag.quality.pii_resolver import prepare_text, resolve, exact_occurrences, can_repeat, MAX_REPEAT_WORK
    runtime.preflight(value, config)
    artifact = state._pin(config)
    issuer, claim, protected = runtime.trust_parts(value, state._policy)
    text = str(value)
    prepared = prepare_text(text, config, candidate_provider=lambda s: runtime.raw_candidates(s, config),
                            trust_issuer=issuer, trust_claim=claim,
                            policy_fingerprint=state._policy, deadline=runtime._deadline.get())
    candidates = list(prepared.candidates)
    if field_label is not None and text:
        if field_label not in RAW_KINDS or len(text) > 1024:
            raise PIIUnavailable()
        # Parser/schema scalar: the caller supplies the whole value's bounds.
        pieces = [(0, len(text))]
        for a, b in protected:
            pieces = [(x, y) for start, end in pieces
                      for x, y in ((start, min(end, a)), (max(start, b), end)) if x < y]
        candidates.extend(Candidate(a, b, field_label, RAW_KINDS[field_label], 'rules', 1.,
                                    ('context', 'bounded_value')) for a, b in pieces)
    resolution = resolve(text, candidates, config.entity_policy, fields=prepared.fields,
                         thresholds=artifact.thresholds, default_threshold=config.threshold,
                         trusted_intervals=prepared.trusted_intervals)
    spans = list(resolution.mask_spans)
    for span in spans:
        state.placeholder(span.kind, text[span.start:span.end],
                          repeat_safe=span.source != 'model' or span.score >= .9)
    known_values, registry_types = [], {}
    for token, raw in state._raw.items():
        kind = token[1:-1].removeprefix(state.prefix).rsplit('_', 1)[0].lower()
        registry_types.setdefault(raw, set()).add(kind)
    for raw, token in list(state.known.items()):
        kind = token[1:-1].removeprefix(state.prefix).rsplit('_', 1)[0].lower()
        if can_repeat(kind, raw) and len(registry_types.get(raw, ())) <= 1:
            known_values.append((raw, kind))
    if len(text)*len(known_values) > MAX_REPEAT_WORK:
        raise PIIUnavailable()
    occupied = [(s.start, s.end) for s in spans]
    for raw, kind in known_values:
        for start, end in exact_occurrences(text, raw, kind, fields=prepared.fields,
                                             protected=protected, occupied=occupied):
            spans.append(PIISpan(start, end, kind, source='known'))
            occupied.append((start, end))
    # Only overlap union here. The resolver already made contextual gap decisions.
    merged = []
    for span in sorted(spans, key=lambda s: (s.start, s.end)):
        if merged and span.start < merged[-1].end:
            old = merged.pop()
            merged.append(PIISpan(old.start, max(old.end, span.end), old.kind))
        else:
            merged.append(span)
    pieces, findings, replacements, intervals = [], [], [], []
    cursor = position = 0
    for span in merged:
        prefix = text[cursor:span.start]
        pieces.append(prefix); position += len(prefix)
        token, number = state.placeholder(span.kind, text[span.start:span.end],
                                          repeat_safe=span.source != 'model' or span.score >= .9)
        pieces.append(token)
        intervals.append((position, position+len(token)))
        position += len(token)
        findings.append(SafePIIFinding('pii.detected', span.kind, number, location))
        replacements.append((span.start, span.end, token))
        cursor = span.end
    pieces.append(text[cursor:])
    for start, end in protected:
        shift = sum(len(token)-(b-a) for a, b, token in replacements if b <= start)
        intervals.append((start+shift, end+shift))
    safe = ''.join(pieces)
    runtime.check_deadline()
    safe = runtime.issue_text(safe, sorted(intervals), state, state._policy)
    return MaskedText(safe, tuple(findings), tuple((s.start,s.end,s.kind) for s in merged), tuple(replacements))


def _mask_text(text: str, state: MaskState, location: str | None) -> MaskedText:
    config = PIIConfig.from_env()
    if state._config is not None and state._config != config:
        raise PIIUnavailable()
    state._config = config
    findings: list[SafePIIFinding] = []
    pieces: list[str] = []
    cursor = 0
    spans = detect_spans(text, config=config)
    for start, end, kind in spans:
        state.placeholder(kind, text[start:end])
    # Include remembered values in source coordinates before rendering. This
    # makes removal metrics and provenance maps include all actual replacements.
    known_spans = []
    protected = [(m.start(), m.end()) for m in _PLACEHOLDER_RE.finditer(text)]
    for raw, token in list(state.known.items()):
        kind = token[1:-1].removeprefix(state.prefix).rsplit("_", 1)[0].lower()
        for m in re.finditer(r"(?<!\w)" + re.escape(raw) + r"(?!\w)", text):
            if not any(m.start() < b and m.end() > a for a, b in protected):
                known_spans.append(PIISpan(m.start(), m.end(), kind, source="known"))
    spans = [(s.start, s.end, s.kind) for s in merge_spans(text, [PIISpan(a, b, k) for a, b, k in spans] + known_spans)]
    replacements = []
    for start, end, kind in spans:
        if start < cursor:          # đã bị span khác bao trùm
            continue
        token, n = state.placeholder(kind, text[start:end])
        replacements.append((start, end, token))
        pieces.extend((text[cursor:start], token))
        findings.append(SafePIIFinding("pii.detected", kind, n, location))
        cursor = end
    pieces.append(text[cursor:])
    return MaskedText("".join(pieces), tuple(findings), tuple(spans), tuple(replacements))


def mapped_span(result: MaskedText, start: int, end: int) -> tuple[int, int]:
    """Map a source citation to safe-text coordinates, expanding inside tokens."""
    def at(offset, right=False):
        delta = 0
        for a, b, token in result.replacements:
            if b <= offset:
                delta += len(token) - (b-a)
            elif a < offset < b:
                return a + delta + (len(token) if right else 0)
            elif a >= offset:
                break
        return offset + delta
    return at(start), at(end, True)


def column_pii_type(header: str) -> EntityType | None:
    """Loại PII mà header cột gợi ý, vd. 'Số điện thoại' -> 'phone'."""
    h = " ".join(header.casefold().split())
    if PIIConfig.from_env().backend != "regex":
        for hint, kind in (("địa chỉ", "address"), ("ngày sinh", "dob"),
                           ("hộ chiếu", "passport"), ("bhxh", "insurance")):
            if hint in h:
                return kind
    for hint, kind in _COLUMN_HINTS:
        if hint in h:
            return kind
    return None


def mask_cells(
    cells: tuple[tuple[str, ...], ...],
    *,
    column_types: dict[int, EntityType] | None = None,
    state: MaskState | None = None,
    location_prefix: str = "",
) -> tuple[tuple[tuple[str, ...], ...], tuple[SafePIIFinding, ...]]:
    """Mask toàn bộ cell. ``column_types`` (từ header) mask nguyên cell dù regex không bắt được."""
    state = state or MaskState()
    column_types = column_types or {}
    config = PIIConfig.from_env()
    if config.enhancement != 'none':
        from rag.quality.pii_runtime import preflight, payload_scope
        from rag.quality.pii_candidates import RAW_KINDS
        labels = {kind: label for label, kind in RAW_KINDS.items()}
        preflight(cells, config)
        with state._lock, state.transaction(), payload_scope(config):
            rows, findings = [], []
            for r, row in enumerate(cells):
                masked = []
                for c, cell in enumerate(row):
                    result = mask_text(cell, state=state, location=f'{location_prefix}row:{r}/col:{c}',
                                       _field_label=labels.get(column_types.get(c)))
                    masked.append(result.masked_text)
                    findings.extend(result.safe_findings)
                rows.append(tuple(masked))
            return tuple(rows), tuple(findings)
    findings: list[SafePIIFinding] = []
    masked_rows: list[tuple[str, ...]] = []
    for r, row in enumerate(cells):
        masked_row: list[str] = []
        for c, cell in enumerate(row):
            loc = f"{location_prefix}row:{r}/col:{c}"
            result = mask_text(cell, state=state, location=loc)
            kind = column_types.get(c)
            if kind and cell.strip() and not result.safe_findings:
                token, n = state.placeholder(kind, cell)
                masked_row.append(token)
                findings.append(SafePIIFinding("pii.detected", kind, n, loc))
                continue
            masked_row.append(result.masked_text)
            findings.extend(result.safe_findings)
        masked_rows.append(tuple(masked_row))
    return tuple(masked_rows), tuple(findings)


def count_by_type(findings: Iterable[SafePIIFinding]) -> dict[str, int]:
    """Số lần phát hiện theo loại — đưa vào IngestReport."""
    return dict(Counter(f.entity_type for f in findings))


__all__ = [
    "QUERY_PREFIX",
    "MaskState",
    "MaskedText",
    "SafePIIFinding",
    "column_pii_type",
    "count_by_type",
    "detect_spans",
    "rule_spans",
    "mask_cells",
    "mapped_span",
    "mask_text",
]
