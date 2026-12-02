"""Monitor W05 (spec §8): một bảng số liệu — độ tươi nguồn, lỗi nguồn, hàng chờ duyệt, cổng gần nhất, trích dẫn thiếu,
LLM (lời gọi, lỗi theo loại, độ trễ, ký tự), cảnh báo, hợp đồng bị ảnh hưởng. Kèm rollback có kiểm truy xuất."""
from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import timedelta

from rag.watch import W05Context
from rag.watch.gates import NO_INDEX_REASON, cached_base_probes, run_probes

# Trạng thái đang chờ NGƯỜI làm gì đó, theo loại mục.
WAITING = {
    "law_change": ("detected", "held", "blocked"),     # `blocked`: hàng cũ
    "source_error": ("open",),
    "pack_change": ("proposed", "blocked"),
    "impact": ("action_needed", "missing_facts"),
    "amendment": ("brief", "outline", "draft", "checked", "approved"),
}


def _last_gate(ctx: W05Context) -> dict | None:
    root = ctx.w05_dir / "regression"
    reports = sorted(root.glob("*/report.json"), key=lambda p: p.stat().st_mtime) if root.is_dir() else []
    if not reports:
        return None
    data = json.loads(reports[-1].read_text(encoding="utf-8"))
    return {"tag": reports[-1].parent.name, "passed": bool(data.get("passed")), "gate_version": data.get("gate_version")}


def monitor_summary(ctx: W05Context, *, cycle_minutes: int) -> dict:
    now = ctx.ws.now()
    runs = ctx.ws.runs(1)
    last = runs[0] if runs else None
    late = True
    if last is not None:
        from datetime import datetime
        late = now - datetime.fromisoformat(last["started_at"]) > timedelta(minutes=2 * cycle_minutes)
    queue = {}
    for kind, states in WAITING.items():
        items = ctx.ws.list(kind=kind, states=states)
        oldest = min((i.updated_at for i in items), default=None)
        queue[kind] = {"count": len(items),
                       "oldest_hours": round((now - oldest).total_seconds() / 3600, 1) if oldest else None}
    calls = ctx.ws.metrics("llm.calls")
    errors = Counter(m["labels"].get("kind", "?") for m in ctx.ws.metrics("llm.errors"))
    latency = [m["value"] for m in ctx.ws.metrics("llm.latency_s")]
    impacts = [i for i in ctx.ws.list(kind="impact") if i.state != "stale"]
    last_impact = next((r for r in reversed(ctx.releases.list()) if "impact" in r.notes), None)
    from rag.watch.law_flow import _undecided
    conflicts = []                       # văn bản luật đang chờ người quyết định thao tác xung đột
    for i in ctx.ws.list(kind="law_change", states=WAITING["law_change"]):
        undecided = set(_undecided(i))
        if any(op.get("conflicted") and op["operation_id"] in undecided for op in i.payload.get("op_preview") or []):
            conflicts.append(i.item_id)
    held = ctx.ws.list(kind="law_change", states=("held",))
    since = now - timedelta(days=7)
    auto_applied = [i for i in ctx.ws.list(kind="law_change", states=("applied",)) if i.updated_at >= since
                    and not any(a.action == "admin_apply" for a in ctx.ws.audit(i.item_id))]
    return {
        "held": len(held), "drift": ctx.releases.drift(), "auto_applied": len(auto_applied),
        "last_run": last, "late": late, "cycle_minutes": cycle_minutes,
        "source_errors": len(ctx.ws.list(kind="source_error", states=("open",))),
        "queue": queue, "last_gate": _last_gate(ctx),
        "uncited": int(sum(m["value"] for m in ctx.ws.metrics("appendix.uncited"))),
        "llm": {"calls": len(calls), "errors_by_kind": dict(errors),
                "latency_p50": round(statistics.median(latency), 2) if latency else None,
                "chars_in": int(sum(m["value"] for m in ctx.ws.metrics("llm.chars_in"))),
                "chars_out": int(sum(m["value"] for m in ctx.ws.metrics("llm.chars_out")))},
        "alerts_open": len(ctx.ws.alerts()),
        "impacted_contracts": len({i.contract_id for i in impacts}),
        "conflicts_open": len(conflicts),
        "duplicates": int(sum(m["value"] for m in ctx.ws.metrics("watch.duplicates"))),
        "impact": {"release": last_impact.release_id, **last_impact.notes["impact"]} if last_impact else None,
        "release": ctx.releases.current().to_json(),
    }


def rollback_and_verify(ctx: W05Context, to_release_id: str, *, actor: str, reason: str) -> dict:
    """Rollback dưới khóa phát hành (review I3)."""
    with ctx.releases.lock():
        return _rollback_and_verify_locked(ctx, to_release_id, actor=actor, reason=reason)


def _rollback_and_verify_locked(ctx: W05Context, to_release_id: str, *, actor: str, reason: str) -> dict:
    """Rollback về `to_release_id` (bản phát hành mới mang nội dung bản đích), nối chuỗi (mục ảnh hưởng -> stale),
    rồi chạy bộ truy xuất cố định trên snapshot mới và so với kết quả của snapshot đích: khớp hết mới là đạt.
    Kho bị ghi ngoài cổng không chặn rollback (đây là cách xử lý lệch); thay đổi bị gỡ được ghi vào audit."""
    target = ctx.releases.get(to_release_id)
    drift = ctx.releases.drift()
    expected, why = None, NO_INDEX_REASON
    if ctx.prepare_index is not None:
        try:
            expected = cached_base_probes(ctx, target.legal_snapshot_id)
        except Exception as exc:        # noqa: BLE001 — hạ tầng vector lỗi không được chặn rollback (lúc cần gỡ bản xấu)
            why = f"Không dựng được truy xuất của bản đích: {type(exc).__name__}: {exc}"
    old = ctx.releases.current()
    new = ctx.releases.rollback(to_release_id, actor=actor, reason=reason)
    ctx.on_published(old, new)
    probes = None
    if expected is not None:
        try:
            got = run_probes(ctx.prepare_index(new.legal_snapshot_id), ctx.probes, ctx.gates.probe_k)
            diff = [{"probe": pid, "expected": bool(e.get("hit")), "got": bool(got.get(pid, {}).get("hit"))}
                    for pid, e in expected.items() if bool(e.get("hit")) != bool(got.get(pid, {}).get("hit"))]
            probes = {"passed": not diff, "diff": diff, "checked": len(expected)}
        except Exception as exc:        # noqa: BLE001 — con trỏ đã đổi: vẫn phải ghi verification + audit, không ném 500
            why = f"Không kiểm được truy xuất sau rollback: {type(exc).__name__}: {exc}"
    if probes is None:                  # không kiểm được: không tự đạt
        probes = {"passed": False, "diff": [], "checked": 0, "error": why}
    new = ctx.releases.annotate(new.release_id, verification={**probes, "target": to_release_id})
    ctx.ws.log_event(f"release:{new.release_id}", actor=actor, action="rollback", from_state=old.release_id,
                     to_state=new.release_id, reason=reason,
                     diff={"target": to_release_id, "probes": probes, **({"drift": drift} if drift else {})})
    return {"release": new.to_json(), "probes": probes}


__all__ = ["WAITING", "monitor_summary", "rollback_and_verify"]
