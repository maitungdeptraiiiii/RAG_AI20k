"""Cổng tự động của thay đổi luật (spec §3, cổng 1, 3, 4) + chế độ duyệt tay. Không đạt = giữ lại cho Admin.

- `check_ops`: thao tác mới / đổi so với kho đang phục vụ không được chờ duyệt, không sinh phiên bản xung đột, thao tác
  được nhận phải có luật đích trong kho; không thao tác đã nhận nào mới bị bỏ lại lúc dựng (lỗi áp dụng, chỉ dẫn nguồn
  đã bị sửa).
- `check_source`: text nguồn của văn bản vừa nạp / đổi phải đọc được và không mất quá nửa số Điều.
- `check_size`: số thao tác mới / đổi không vượt `W_AUTO_MAX_OPS`.
- `check_mode`: `LAW_AUTO_APPLY=0` giữ mọi thay đổi.

Kiểm tra text nguồn ở đây dùng chung với bước phát hiện (`detect`)."""
from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from rag.legal.models import AmendmentOperation, LegalDocument
from rag.legal.store import LegalStore
from rag.legal.structure import parse_structure

DEFAULT_MAX_OPS = 40
_MAX_IDS = 20               # số id tối đa ghi vào `detail`
_MAX_NAMED = 3              # số văn bản nêu trong `reason` của cổng nguồn
_ACCEPTED = ("auto_accepted", "approved")


@dataclass(frozen=True)
class GateFinding:
    gate: str               # "ops" | "source" | "size" | "probes" | "rules" | "mode"
    ok: bool
    reason: str
    detail: dict


def auto_apply_enabled() -> bool:
    return os.environ.get("LAW_AUTO_APPLY", "1").strip() != "0"


def max_ops() -> int:
    try:
        value = int(os.environ.get("W_AUTO_MAX_OPS", ""))
    except ValueError:
        return DEFAULT_MAX_OPS
    return value if value >= 0 else DEFAULT_MAX_OPS


# --- text nguồn ---------------------------------------------------------------------------

def article_count(text: str, key: str) -> int:
    return sum(1 for p in parse_structure(text, key) if p.kind == "article")


def text_problem(doc: LegalDocument) -> tuple[str | None, str | None]:
    """(lý do lỗi nguồn hoặc None, text)."""
    path = Path(doc.raw_text_path)
    if not path.is_file():
        return f"Không thấy file text {path}", None
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != doc.raw_checksum:
        return "Checksum file text không khớp metadata", None
    text = raw.decode("utf-8")
    if not text.strip():
        return "Text tải về rỗng", text
    if not article_count(text, doc.document_key):
        return "Không đọc được Điều nào trong text (có thể trang lỗi hoặc định dạng lạ)", text
    return None, text


def shrink_problem(old_text: str, new_text: str, key: str) -> str | None:
    """Mất quá nửa số Điều so với bản trước: trang lỗi / cắt cụt, không phải luật đổi."""
    n_old, n_new = article_count(old_text, key), article_count(new_text, key)
    if n_new * 2 >= n_old:
        return None
    return f"Bản tải lại chỉ có {n_new} Điều, bản trong kho có {n_old} Điều (có thể trang lỗi hoặc bị cắt)"


# --- cổng ---------------------------------------------------------------------------------

def _changed_ops(old: LegalStore, new: LegalStore) -> list[AmendmentOperation]:
    """Thao tác của `new` chưa có trong `old` hoặc đã đổi `review_status` (kể cả đổi sang `rejected`)."""
    before = {o.operation_id: o.review_status for o in old.operations(include_rejected=True)}
    return [o for o in new.operations(include_rejected=True) if before.get(o.operation_id) != o.review_status]


def _conflicted(store: LegalStore, key: str) -> set[tuple]:
    return {(v.provision_id, v.valid_from, v.valid_to, v.text) for v in store.versions(key)
            if v.verification_status == "conflicted"}


def _unapplied(store: LegalStore) -> set[tuple]:
    """Dấu của thao tác mà kho vẫn ghi là đã nhận nhưng lúc dựng KHÔNG được áp dụng; phần tử đầu là id thao tác.
    `review_status` lưu không đổi nên chỉ thấy ở: lý do `operation.apply_failed` / `operation.pending` trên phiên bản
    điều khoản (`pending` trên thao tác đã nhận = bị hạ cấp lúc dựng), và mục duyệt đang mở `operation.source_amended`
    (thao tác bị hạ cấp có thể không để lại phiên bản nào, vd. bổ sung một Điều mới)."""
    accepted = {o.operation_id for o in store.operations() if o.review_status in _ACCEPTED}
    marks: set[tuple] = set()
    for d in store.documents():
        if d.is_consolidated:
            continue
        for v in store.versions(d.document_key):
            for reason in v.status_reasons:
                code, _, op_id = reason.partition(":")
                if code in ("operation.apply_failed", "operation.pending") and op_id in accepted:
                    marks.add((op_id, v.provision_id, v.valid_from, v.valid_to, v.text))
    for item in store.review_items("open"):
        if item.operation_id in accepted and any(r.startswith("operation.source_amended") for r in item.reasons):
            marks.add((item.operation_id, "source_amended"))
    return marks


def check_ops(old: LegalStore, new: LegalStore) -> GateFinding:
    changed = [o for o in _changed_ops(old, new) if o.review_status != "rejected"]      # đã loại: không còn áp dụng
    present = {d.document_key for d in new.documents()}
    pending = [o.operation_id for o in changed if o.review_status == "pending"]
    missing = [o.operation_id for o in changed
               if o.review_status in _ACCEPTED and o.target_document_key not in present]
    conflicted: set[str] = set()
    for key in sorted(d.document_key for d in new.documents() if not d.is_consolidated):
        after = _conflicted(new, key)
        if after:
            conflicted.update(item[0] for item in after - _conflicted(old, key))
    unapplied = sorted({mark[0] for mark in _unapplied(new) - _unapplied(old)})
    problems = [text for count, text in (
        (len(pending), f"{len(pending)} thao tác chờ duyệt"),
        (len(conflicted), f"{len(conflicted)} điều khoản có phiên bản xung đột mới"),
        (len(missing), f"{len(missing)} thao tác thiếu luật đích"),
        (len(unapplied), f"{len(unapplied)} thao tác đã nhận nhưng không áp dụng được vào luật (lỗi áp dụng hoặc "
                         f"chỉ dẫn nguồn đã bị sửa)")) if count]
    reason = "Có " + ", ".join(problems) if problems else \
        f"{len(changed)} thao tác mới / đổi: không chờ duyệt, không xung đột, không thiếu luật đích"
    return GateFinding("ops", not problems, reason,
                       {"pending": pending[:_MAX_IDS], "conflicted": sorted(conflicted)[:_MAX_IDS],
                        "missing_target": missing[:_MAX_IDS], "unapplied": unapplied[:_MAX_IDS]})


def _source_problem(before: LegalDocument | None, doc: LegalDocument) -> str | None:
    problem, text = text_problem(doc)
    if problem or before is None:
        return problem
    path = Path(before.raw_text_path)
    if not path.is_file():
        return f"Không thấy file text bản trước {path}, không so được số Điều"
    return shrink_problem(path.read_text(encoding="utf-8"), text, doc.document_key)


def check_source(old: LegalStore, new: LegalStore, document_keys: Iterable[str]) -> GateFinding:
    """Khóa không có trong `new` (vd. đích của quan hệ nằm ngoài kho) không có text để kiểm: bỏ qua."""
    checked, problems = 0, []
    for key in sorted(set(document_keys)):
        doc = new.document(key)
        if doc is None:
            continue
        checked += 1
        why = _source_problem(old.document(key), doc)
        if why:
            problems.append({"document_key": key, "reason": why})
    if problems:
        named = "; ".join(f"{p['document_key']}: {p['reason']}" for p in problems[:_MAX_NAMED])
        reason = f"Có {len(problems)} văn bản có nguồn không hợp lý: {named}"
    else:
        reason = f"Đã kiểm text nguồn của {checked} văn bản"
    return GateFinding("source", not problems, reason, {"problems": problems[:_MAX_IDS]})


def check_size(diff: list[dict], new: LegalStore, old: LegalStore) -> GateFinding:
    """Đếm THAO TÁC mới / đổi, không đếm dòng của `diff` (một thao tác có thể đổi nhiều điều khoản)."""
    n, limit = len(_changed_ops(old, new)), max_ops()
    ok = n <= limit
    reason = f"Có {n} thao tác mới / đổi (ngưỡng {limit})" if ok else \
        f"Có {n} thao tác mới / đổi, vượt ngưỡng {limit} (W_AUTO_MAX_OPS)"
    return GateFinding("size", ok, reason, {"ops": n, "limit": limit})


def check_mode() -> GateFinding:
    if auto_apply_enabled():
        return GateFinding("mode", True, "Tự động áp dụng đang bật", {})
    return GateFinding("mode", False, "Chế độ duyệt tay (LAW_AUTO_APPLY=0)", {})


__all__ = ["DEFAULT_MAX_OPS", "GateFinding", "article_count", "auto_apply_enabled", "check_mode", "check_ops",
           "check_size", "check_source", "max_ops", "shrink_problem", "text_problem"]
