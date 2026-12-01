"""Bước 4 W05 (spec §5.4): văn bản mới là nguồn của giá trị luật -> LLM đề xuất KỲ MỚI cho YAML gói, mỗi số kèm câu
trích nguyên văn -> máy tự kiểm -> người sửa / duyệt / từ chối -> bộ gói mới + cổng rule -> bản phát hành mới.

Tự kiểm: lỗi (chặn duyệt) = thiếu/thừa khóa, số không có trong câu trích, câu trích không có trong văn bản, kỳ không
sau kỳ gần nhất, YAML ghép không nạp được. Cảnh báo (không chặn) = ngày áp dụng khác ngày hiệu lực của văn bản (người
duyệt có quyền sửa khi vbpl ghi sai; nếu sửa sai thì cổng rule chặn vì kết quả ngày đã qua bị đổi)."""
from __future__ import annotations

import difflib
import io
import logging
import shutil
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap

from rag.contracts.llm_json import ContractAIError, ask_json, quote_ok
from rag.contracts.models import new_mask_state
from rag.contracts.quantity import grounded, to_number
from rag.legal.structure import parse_structure
from rag.rules.loader import load_packs
from rag.rules.model import CatalogError
from rag.watch import W05Context
from rag.watch.auto_gates import auto_apply_enabled
from rag.watch.gates import rule_gate, write_report
from rag.watch.impact import Touch
from rag.watch.llm import metered
from rag.watch.releases import DriftError, Release
from rag.watch.store import BusyError, Item, WorkflowStore

log = logging.getLogger(__name__)
PROMPT_VERSION = "w05-pack-period-1"
AUTO_LABEL = "tự động, chưa người xem"
AUTO_NOTE = "Tự động áp dụng: tự kiểm không lỗi và qua cổng rule"
_MAX_TEXT = 30_000

_SYSTEM = """Bạn đọc một văn bản pháp luật tiếng Việt mới ban hành để cập nhật MỘT giá trị luật có thay đổi theo thời kỳ.
Đầu vào: "value" (tên giá trị), "unit" (đơn vị), "keys" (các khóa phải điền, vd. vùng I..IV), "current" (kỳ đang dùng
để tham khảo dạng số), "effective_from" (ngày hiệu lực của văn bản theo metadata, có thể null), "text" (nội dung).
Trả về {"valid_from": "YYYY-MM-DD", "values": {<khóa>: <số>}, "quotes": {<khóa>: "<câu trích NGUYÊN VĂN>"}}.
- Mỗi khóa trong "keys" phải có đúng một số, theo đúng đơn vị "unit" (vd. đồng/tháng), viết dạng số nguyên không dấu chấm.
- "quotes"[khóa] chép nguyên văn đoạn trong "text" chứa con số đó (có thể gồm nhãn dòng và con số trên dòng kế tiếp).
- "valid_from": ngày văn bản quy định giá trị bắt đầu áp dụng; không thấy thì dùng "effective_from".
- Không suy đoán. Không thấy giá trị cho một khóa thì bỏ khóa đó."""


def _yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def _concepts_path(pack_dir: Path, pack_id: str) -> Path:
    return Path(pack_dir) / pack_id / "concepts.yaml"


def _periods_node(data, concept_id: str, rule_id: str, law_value: str):
    concept = next(c for c in data["concepts"] if c["id"] == concept_id)
    rule = next(r for r in concept["rules"] if r["id"] == rule_id)
    return rule["law"][law_value]["periods"]


def _bump(version: str) -> str:
    parts = str(version).split(".")
    if len(parts) >= 2 and parts[-1].isdigit():
        parts[-1] = str(int(parts[-1]) + 1)
        return ".".join(parts)
    return f"{version}.1"


def _rewrite(path: Path, edit) -> None:
    y = _yaml()
    data = y.load(path.read_text(encoding="utf-8"))
    edit(data)
    buf = io.StringIO()
    y.dump(data, buf)
    path.write_text(buf.getvalue(), encoding="utf-8")


def apply_period(pack_dir: Path, pack_id: str, concept_id: str, rule_id: str, law_value: str, period: dict) -> None:
    """Ghép kỳ `period` ({valid_from, source, values}) vào concepts.yaml (giữ chú thích, thứ tự valid_from) và tăng
    version của pack.yaml một bậc phụ. Trùng valid_from -> ValueError."""
    def add(data) -> None:
        periods = _periods_node(data, concept_id, rule_id, law_value)
        if any(str(p["valid_from"]) == str(period["valid_from"]) for p in periods):
            raise ValueError(f"Đã có kỳ bắt đầu {period['valid_from']}")
        values = CommentedMap((k, int(v) if float(v).is_integer() else float(v)) for k, v in period["values"].items())
        values.fa.set_flow_style()
        node = CommentedMap([("valid_from", str(period["valid_from"])), ("source", period["source"]),
                             ("values", values)])
        node.fa.set_flow_style()
        at = sum(1 for p in periods if str(p["valid_from"]) < str(period["valid_from"]))
        periods.insert(at, node)
    _rewrite(_concepts_path(pack_dir, pack_id), add)

    _bump_version_line(Path(pack_dir) / pack_id / "pack.yaml")


def _bump_version_line(path: Path) -> None:
    """Tăng `version` của pack.yaml bằng cách sửa ĐÚNG dòng đó (ruamel chỉ dùng để tìm dòng): ghi lại cả file sẽ định
    dạng lại mọi thứ khác (căn lề, `null`, danh sách nhiều dòng, chú thích)."""
    text = path.read_text(encoding="utf-8")
    data = _yaml().load(text)
    old = str(data["version"])
    line_no = data.lc.key("version")[0]
    lines = text.splitlines(keepends=True)
    if old not in lines[line_no]:
        raise ValueError(f"Không tìm thấy giá trị version {old!r} ở dòng {line_no + 1} của {path}")
    lines[line_no] = lines[line_no].replace(old, _bump(old), 1)
    path.write_text("".join(lines), encoding="utf-8")


def remove_period(pack_dir: Path, pack_id: str, concept_id: str, rule_id: str, law_value: str, valid_from: str) -> None:
    """Gỡ một kỳ (dựng bản phát hành nền cho demo phát lại)."""
    def drop(data) -> None:
        periods = _periods_node(data, concept_id, rule_id, law_value)
        keep = [p for p in periods if str(p["valid_from"]) != str(valid_from)]
        if len(keep) == len(periods):
            raise KeyError(valid_from)
        periods[:] = keep
    _rewrite(_concepts_path(pack_dir, pack_id), drop)


def _focus(text: str, keys: Sequence[str], doc_key: str) -> str:
    if len(text) <= _MAX_TEXT:
        return text
    arts = [p for p in parse_structure(text, doc_key) if p.kind == "article"]
    picked = [a.text for a in arts if any(f" {k}" in a.text or f"\n{k}" in a.text for k in keys)
              or "hiệu lực" in a.text[:80].casefold()]
    return "\n".join(picked)[:_MAX_TEXT] or text[:_MAX_TEXT]


def propose_period(llm, *, concept_id: str, rule_id: str, law_value: str, current: dict, unit: str | None,
                   new_doc_key: str, new_text: str, effective_from: date | None) -> dict:
    keys = list((current.get("values") or {}).keys())
    payload = {"value": f"{concept_id}/{rule_id}:{law_value}", "unit": unit, "keys": keys, "current": current,
               "effective_from": effective_from.isoformat() if effective_from else None,
               "text": _focus(new_text, [f"Vùng {k}" for k in keys] + keys, new_doc_key)}
    out = ask_json(llm, _SYSTEM, payload, new_mask_state())
    values = out.get("values") if isinstance(out.get("values"), dict) else {}
    quotes = out.get("quotes") if isinstance(out.get("quotes"), dict) else {}
    return {"valid_from": str(out.get("valid_from") or (effective_from.isoformat() if effective_from else "")),
            "source": new_doc_key, "values": values, "quotes": quotes}


def self_check(proposal: dict, *, current: dict, new_text: str, effective_from: date | None, pack_dir: Path,
               pack_id: str, concept_id: str, rule_id: str, law_value: str, engine: str = "network") -> dict:
    errors, warnings = [], []
    keys = list((current.get("values") or {}).keys())
    values, quotes = proposal.get("values") or {}, proposal.get("quotes") or {}
    for k in keys:
        if k not in values:
            errors.append(f"Thiếu giá trị cho khóa '{k}'")
            continue
        v, q = values[k], quotes.get(k) or ""
        if to_number(v) is None:
            errors.append(f"Giá trị '{k}' không phải số: {v!r}")
        elif not q.strip():
            errors.append(f"'{k}' ({v}) không có câu trích")
        elif not quote_ok(new_text, q):
            errors.append(f"Câu trích cho '{k}' không có nguyên văn trong văn bản: {q[:80]!r}")
        elif not grounded(v, q):
            errors.append(f"Số {v} của '{k}' không có trong câu trích {q[:80]!r}")
    for k in values:
        if k not in keys:
            errors.append(f"Khóa '{k}' không có trong kỳ hiện tại")
    try:
        start = date.fromisoformat(str(proposal.get("valid_from")))
    except ValueError:
        errors.append("Ngày áp dụng phải dạng YYYY-MM-DD")
        start = None
    if start is not None:
        if start <= date.fromisoformat(str(current["valid_from"])):
            errors.append(f"Kỳ mới ({start}) phải bắt đầu sau kỳ gần nhất ({current['valid_from']})")
        if effective_from is not None and start != effective_from:
            warnings.append(f"Ngày áp dụng {start} khác ngày hiệu lực của văn bản {effective_from.isoformat()}")
    yaml_diff, gate_preview = "", None
    if not errors:
        with tempfile.TemporaryDirectory() as tmp:
            trial = Path(tmp) / "packs"
            shutil.copytree(pack_dir, trial, ignore=shutil.ignore_patterns("__pycache__"))
            try:
                apply_period(trial, pack_id, concept_id, rule_id, law_value, proposal)
                load_packs([pack_id], root=trial)
                yaml_diff = _diff_files(Path(pack_dir), trial, [f"{pack_id}/concepts.yaml", f"{pack_id}/pack.yaml"])
            except (CatalogError, ValueError, KeyError, StopIteration) as e:
                errors.append(f"YAML sau khi ghép không nạp được: {e}")
            else:                               # chạy thử cổng rule (bộ mẫu + ca lịch sử) như lúc duyệt
                allowed = effective_from or start
                rules = rule_gate(Path(pack_dir), trial, {f"{concept_id}/{rule_id}": allowed}, engine)
                gate_preview = {"passed": rules["passed"], "changed": len(rules["changed"]),
                                "unexpected": rules["unexpected"][:20]}
                if not rules["passed"]:
                    cases = ", ".join(sorted({x["case"] for x in rules["unexpected"]})[:6])
                    warnings.append(f"Dự báo: cổng rule sẽ chặn khi duyệt — kết quả ngày đã qua / rule khác bị đổi "
                                    f"ở: {cases}")
    return {"errors": errors, "warnings": warnings, "yaml_diff": yaml_diff, "gate_preview": gate_preview}


def _diff_files(old_root: Path, new_root: Path, rels: Sequence[str]) -> str:
    """Diff hợp nhất (3 dòng ngữ cảnh) của các file gói giữa bộ gói hiện hành và bản ghép thử."""
    out: list[str] = []
    for rel in rels:
        a = (old_root / rel).read_text(encoding="utf-8").splitlines(keepends=True)
        b = (new_root / rel).read_text(encoding="utf-8").splitlines(keepends=True)
        out += difflib.unified_diff(a, b, fromfile=f"a/{rel}", tofile=f"b/{rel}", n=3)
    return "".join(out)


def _law_text(ctx: W05Context, key: str) -> str:
    doc = ctx.snapshots.store().document(key)
    if doc is None:
        raise KeyError(key)
    return Path(doc.raw_text_path).read_text(encoding="utf-8")


def _pack_of(release_dir: Path, concept_id: str) -> str:
    for p in sorted(release_dir.iterdir()):
        if (p / "concepts.yaml").is_file() and concept_id in load_packs([p.name], root=release_dir).concepts:
            data = (p / "concepts.yaml").read_text(encoding="utf-8")
            if f"id: {concept_id}" in data:
                return p.name
    raise KeyError(concept_id)


def _checked(ctx: W05Context, payload: dict, proposal: dict | None) -> dict:
    if proposal is None:
        return {**payload, "proposal": None}
    rel_dir = ctx.releases.pack_dir(ctx.releases.current().pack_set_id)
    eff = date.fromisoformat(payload["effective_from"]) if payload.get("effective_from") else None
    res = self_check(proposal, current=payload["current"], new_text=_law_text(ctx, payload["doc_key"]),
                     effective_from=eff, pack_dir=rel_dir, pack_id=payload["pack_id"],
                     concept_id=payload["concept_id"], rule_id=payload["rule_id"], law_value=payload["law_value"],
                     engine=ctx.gates.rule_engine)
    return {**payload, "proposal": proposal, **res}


def create_pack_changes(ctx: W05Context, touches: Sequence[Touch], release: Release, *,
                        auto: bool = True) -> list[Item]:
    """Tạo đề xuất gói (`proposed`) cho các khớp qua nguồn giá trị. `auto` + `LAW_AUTO_APPLY` bật: đề xuất hợp lệ được
    tự áp dụng qua cổng rule. Gọi trong khóa phát hành (`after_release` luôn chạy trong khóa); `after_release` truyền
    `auto=False` rồi tự áp dụng sau khi nối chuỗi của bản này xong (xem `auto_apply_pack_changes`)."""
    rel_dir = ctx.releases.pack_dir(release.pack_set_id)
    out: list[Item] = []
    seen: set[tuple] = set()
    for t in touches:
        if t.via != "value_source" or t.law_value is None:
            continue
        key = (t.concept_id, t.rule_id, t.law_value, t.change.source_key)
        if key in seen:
            continue
        seen.add(key)
        pack_id = _pack_of(rel_dir, t.concept_id)
        rule = next(r for r in load_packs([pack_id], root=rel_dir).concepts[t.concept_id].rules if r.id == t.rule_id)
        law = rule.law[t.law_value]
        current = dict(law["periods"][-1])
        current["valid_from"] = str(current["valid_from"])
        doc = ctx.snapshots.store().document(t.change.source_key)
        eff = t.change.effective_from or (doc.vbpl_effective_from if doc else None)
        payload = {"concept_id": t.concept_id, "rule_id": t.rule_id, "law_value": t.law_value, "pack_id": pack_id,
                   "doc_key": t.change.source_key, "effective_from": eff.isoformat() if eff else None,
                   "current": current, "unit": law.get("unit"), "prompt_version": PROMPT_VERSION,
                   "rule_key": t.rule_key, "errors": [], "warnings": []}
        try:
            proposal = propose_period(metered(ctx.llm_factory(), ctx.ws, "pack"), concept_id=t.concept_id,
                                      rule_id=t.rule_id, law_value=t.law_value, current=current,
                                      unit=law.get("unit"), new_doc_key=t.change.source_key,
                                      new_text=_law_text(ctx, t.change.source_key), effective_from=eff)
            payload = _checked(ctx, payload, proposal)
        except Exception as exc:  # noqa: BLE001 — mọi lỗi AI / văn bản: vẫn tạo mục để người nhập tay (review I5)
            msg = str(exc) if isinstance(exc, ContractAIError) else f"{type(exc).__name__}: {exc}"
            payload = {**payload, "proposal": None,
                       "errors": [f"AI không đề xuất được ({msg}) — hãy nhập giá trị theo văn bản"]}
        it = ctx.ws.create("pack_change", "proposed", f"Cập nhật {t.law_value} ({t.concept_id}) theo {t.change.source_key}",
                           payload, actor="system", dedupe_key=f"pack:{release.release_id}:{':'.join(key)}",
                           release_id=release.release_id)
        if it is not None:
            out.append(it)
    return auto_apply_pack_changes(ctx, out) if auto else out


def auto_apply_pack_changes(ctx: W05Context, items: Sequence[Item]) -> list[Item]:
    """Tự áp dụng lần lượt các đề xuất (đã ở trong khóa phát hành); trả mục ở trạng thái mới nhất. Mỗi lần áp dụng tạo
    bản phát hành MỚI cùng snapshot luật nên `after_release` của nó không tạo thêm đề xuất: không lặp vô hạn."""
    return [auto_apply_pack_change_locked(ctx, it.item_id) for it in items]


def edit_pack_change(ctx: W05Context, item_id: str, *, actor: str, proposal: dict, expected_version: int) -> Item:
    item = ctx.ws.get(item_id)
    proposal = {**proposal, "source": item.payload["doc_key"]}
    payload = _checked(ctx, item.payload, proposal)
    return ctx.ws.transition(item_id, "proposed", actor=actor, action="edit", payload=payload,
                             expected_version=expected_version)


def reject_pack_change(ws: WorkflowStore, item_id: str, *, actor: str, reason: str) -> Item:
    return ws.transition(item_id, "rejected", actor=actor, action="reject", reason=reason)


def approve_pack_change(ctx: W05Context, item_id: str, *, actor: str, note: str) -> Item:
    """Duyệt đề xuất gói dưới khóa phát hành (review I3)."""
    with ctx.releases.lock():
        return _approve_pack_change_locked(ctx, item_id, actor=actor, note=note)


def _approve_pack_change_locked(ctx: W05Context, item_id: str, *, actor: str, note: str) -> Item:
    if not note.strip():
        raise ValueError("Ghi chú duyệt là bắt buộc")
    return _apply_proposal_locked(ctx, item_id, actor=actor, note=note, auto=False)


def auto_apply_pack_change(ctx: W05Context, item_id: str) -> Item:
    """Tự áp dụng một đề xuất NGOÀI khóa phát hành: lấy khóa rồi như bản `_locked`. Khóa bận -> giữ `proposed`."""
    try:
        with ctx.releases.lock():
            return auto_apply_pack_change_locked(ctx, item_id)
    except BusyError:
        return ctx.ws.get(item_id)


def auto_apply_pack_change_locked(ctx: W05Context, item_id: str) -> Item:
    """Tự áp dụng khi ĐÃ giữ khóa phát hành (nối chuỗi `after_release` chạy trong khóa, khóa không lồng được). Chỉ mục
    `proposed` đã tự kiểm không lỗi, khi `LAW_AUTO_APPLY` bật; cổng rule không đạt -> `blocked` như nút Admin; lệch
    kho / lỗi bất ngờ -> giữ nguyên cho Admin."""
    item = ctx.ws.get(item_id)
    p = item.payload
    if not auto_apply_enabled() or item.state != "proposed" or p.get("proposal") is None or p.get("errors"):
        return item
    try:
        return _apply_proposal_locked(ctx, item_id, actor="system", note=AUTO_NOTE, auto=True)
    except DriftError:
        return ctx.ws.get(item_id)
    except Exception:                       # noqa: BLE001 — đề xuất vẫn còn đó cho Admin, không làm hỏng nối chuỗi
        log.exception("Tự áp dụng đề xuất gói %s lỗi", item_id)
        return ctx.ws.get(item_id)


def _apply_proposal_locked(ctx: W05Context, item_id: str, *, actor: str, note: str, auto: bool) -> Item:
    """Phần chung của nút Admin và tự áp dụng: kiểm đề xuất -> bộ gói mới -> cổng rule -> bản phát hành. Đã giữ khóa."""
    item = ctx.ws.get(item_id)
    if item.state != "proposed":
        raise ValueError(f"Mục đang ở trạng thái {item.state}, không duyệt được")
    p = item.payload
    if p.get("proposal") is None or p.get("errors"):
        raise ValueError("Đề xuất còn lỗi tự kiểm, hãy sửa trước khi duyệt: " + "; ".join(p.get("errors") or ["trống"]))
    drift = ctx.releases.drift()
    if drift:
        raise DriftError(drift)
    item = ctx.ws.transition(item_id, "approved", actor=actor, action="approve", reason=note,
                             payload={**p, "auto": True} if auto else None)
    old = ctx.releases.current()
    work: dict = {}
    try:
        result = _build_gate_release(ctx, item, old, actor, work, extra={"label": AUTO_LABEL} if auto else None)
    except Exception as exc:                 # noqa: BLE001 — không để mục kẹt ở `approved` (review I1)
        if work.get("new_set") and not work.get("released"):
            ctx.releases.discard_pack_set(work["new_set"])
        return ctx.ws.transition(item_id, "blocked", actor="system", action="error",
                                 reason=f"Lỗi khi duyệt: {type(exc).__name__}: {exc}")
    if isinstance(result, Item):
        return result
    new, item = result
    if not auto:
        ctx.on_published(old, new)
        return item
    try:                                     # bản phát hành đã ghi: việc nối tiếp lỗi chỉ ghi audit
        ctx.on_published(old, new)
    except Exception as exc:                 # noqa: BLE001
        log.exception("Việc sau bản phát hành %s lỗi", new.release_id)
        ctx.ws.log_event(item_id, actor="system", action="on_published_error", from_state="published",
                         to_state="published", reason=f"{type(exc).__name__}: {exc}")
    return ctx.ws.get(item_id)


def _build_gate_release(ctx: W05Context, item: Item, old, actor: str, work: dict, extra: dict | None = None):
    """Bộ gói mới -> cổng rule -> bản phát hành. Trả Item (`blocked`) nếu cổng chặn, không thì (bản mới, mục)."""
    item_id, p = item.item_id, item.payload
    base_dir = ctx.releases.pack_dir(old.pack_set_id)
    period = {k: p["proposal"][k] for k in ("valid_from", "source", "values")}
    new_set = ctx.releases.new_pack_set(old.pack_set_id, lambda d: apply_period(
        d, p["pack_id"], p["concept_id"], p["rule_id"], p["law_value"], period))
    work["new_set"] = new_set
    # Được đổi kết quả từ ngày văn bản có hiệu lực (metadata), KHÔNG từ ngày người duyệt nhập: nhập sai ngày -> kết
    # quả của những ngày đã qua bị đổi -> cổng chặn. Không biết ngày hiệu lực thì dùng ngày đã duyệt.
    allowed_from = date.fromisoformat(p["effective_from"] or str(period["valid_from"]))
    rules = rule_gate(base_dir, ctx.releases.pack_dir(new_set), {p["rule_key"]: allowed_from}, ctx.gates.rule_engine)
    report = {"passed": rules["passed"], "gate_version": ctx.gates.version, "rules": rules, "item_id": item_id}
    n = len([a for a in ctx.ws.audit(item_id) if a.action == "approve"])
    path = write_report(ctx.w05_dir / "regression", f"{item_id}-{n}", report)
    if not rules["passed"]:
        ctx.releases.discard_pack_set(new_set)
        work.pop("new_set")
        cases = ", ".join(sorted({f"{x['case']} ({x['rule']})" for x in rules["unexpected"]})[:6])
        return ctx.ws.transition(item_id, "blocked", actor="system", action="gate_block",
                                 reason=f"Cổng rule chặn: kết quả đổi ngoài dự kiến ở {cases}",
                                 payload={**p, "gate_report": str(path)})
    new = ctx.releases.create(legal_snapshot_id=old.legal_snapshot_id, pack_set_id=new_set,
                              gate_report={"passed": True, "rules": {"changed": len(rules["changed"])},
                                           "report": str(path)},
                              reason=f"pack:{item_id}", actor=actor)
    work["released"] = True
    item = ctx.ws.transition(item_id, "published", actor="system", action="publish",
                             payload={**p, "release_id": new.release_id, "pack_set_id": new_set,
                                      "gate_report": str(path), **(extra or {})}, release_id=new.release_id)
    return new, item


__all__ = ["AUTO_LABEL", "PROMPT_VERSION", "apply_period", "approve_pack_change", "auto_apply_pack_change",
           "auto_apply_pack_change_locked", "auto_apply_pack_changes", "create_pack_changes", "edit_pack_change",
           "propose_period", "reject_pack_change", "remove_period", "self_check"]
