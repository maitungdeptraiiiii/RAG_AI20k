"""W05: theo dõi thay đổi luật, tính hợp đồng bị ảnh hưởng, duyệt và soạn phụ lục (spec 2026-11-29)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rag.legal.service import LegalService
from rag.legal.snapshots import SnapshotManager
from rag.watch.gates import GateConfig, Probe
from rag.watch.releases import Release, ReleaseManager
from rag.watch.store import WorkflowStore


@dataclass
class W05Context:
    """Mọi thứ một bước W05 cần. `on_published(cũ, mới)` chạy sau mỗi bản phát hành mới (nối chuỗi, dựng lại chỉ mục)."""
    ws: WorkflowStore
    snapshots: SnapshotManager
    releases: ReleaseManager
    w05_dir: Path
    gates: GateConfig
    probes: list[Probe]
    llm_factory: Callable[[], Any]
    contracts: Callable[[], Any]
    on_published: Callable[[Release, Release], None] = field(default=lambda old, new: None)
    # loại change set -> trình dựng (args -> hàm ghi kho), xem `rag.watch.changeset`
    builders: dict[str, Callable[[dict], Callable[[LegalService], Any]]] = field(default_factory=dict)


def open_context(data_dir: Path, *, llm_factory: Callable[[], Any], contracts: Callable[[], Any],
                 snapshots: SnapshotManager | None = None, w05_dir: Path | None = None) -> W05Context:
    """Bối cảnh mặc định: kho luật `data_dir/legal`, dữ liệu W05 `data_dir/w05`, cấu hình cổng trong gói."""
    from rag.watch.changeset import default_builders
    from rag.watch.gates import load_gates, load_probes
    data_dir = Path(data_dir)
    w05 = Path(w05_dir) if w05_dir is not None else data_dir / "w05"
    snaps = snapshots or SnapshotManager(data_dir / "legal")
    ws = WorkflowStore(w05 / "workflow.sqlite")
    ctx = W05Context(ws, snaps, ReleaseManager(w05, snaps, ws), w05, load_gates(), load_probes(), llm_factory, contracts)
    ctx.builders.update(default_builders(ctx))
    ctx.releases.activate()
    return ctx


def adopt_external(ctx: W05Context) -> Release | None:
    """Kho luật bị ghi ngoài W05 (upload / duyệt ở luồng cũ) làm CURRENT lệch bản phát hành: nhận snapshot đó thành bản
    phát hành `external` (giữ bộ gói) và nối chuỗi như mọi bản khác, để lần duyệt / rollback sau không âm thầm gỡ nó
    (review I6). Gọi dưới khóa phát hành."""
    current = ctx.snapshots.current().snapshot_id
    rel = ctx.releases.current()
    if current == rel.legal_snapshot_id:
        return None
    new = ctx.releases.create(legal_snapshot_id=current, pack_set_id=rel.pack_set_id, gate_report=None,
                              reason=f"external:{current}", actor="system")
    ctx.on_published(rel, new)
    return new


def after_release(ctx: W05Context, old: Release, new: Release) -> dict:
    """Nối chuỗi sau mỗi bản phát hành (spec §5.3–5.5). Không bao giờ ném lỗi ra ngoài (bản phát hành đã ghi):
    kết quả / lỗi ghi vào `notes["after_release"]`, chạy lại bằng `reprocess_release` (review I5).
    - rollback: mục ảnh hưởng -> stale, phụ lục dở -> từ chối, cảnh báo -> đóng;
    - mục ảnh hưởng còn mở của bản cũ chuyển sang bản mới và được soát lại;
    - luật đổi: tính ảnh hưởng mới, tạo đề xuất sửa gói cho các khớp qua nguồn giá trị, soát lại mục mới."""
    try:
        out = _after_release(ctx, old, new)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
        ctx.releases.annotate(new.release_id, after_release={"ok": False, "error": err,
                                                              "at": ctx.ws.now().isoformat()})
        return {"error": err}
    ctx.releases.annotate(new.release_id, after_release={"ok": True, "error": None, "at": ctx.ws.now().isoformat()})
    return out


def _after_release(ctx: W05Context, old: Release, new: Release) -> dict:
    from rag.watch import impact as impact_mod
    from rag.watch.pack_change import create_pack_changes
    from rag.watch.recheck import mark_stale, recheck_all
    if new.rolled_back_to is not None:
        closed = 0
        for a in ctx.ws.list(kind="amendment", states=("brief", "outline", "draft", "checked", "approved")):
            ctx.ws.transition(a.item_id, "rejected", actor="system", action="reject",
                              reason=f"Đã rollback về {new.rolled_back_to}: thay đổi luật gốc không còn hiệu lực")
            closed += 1
        alerts = ctx.ws.alerts()
        for a in alerts:                        # luật gây cảnh báo đã bị gỡ: cảnh báo không còn đúng
            ctx.ws.close_alert(a["alert_id"], "system")
        return {"stale": mark_stale(ctx.ws, new.release_id), "amendments_closed": closed,
                "alerts_closed": len(alerts)}
    out: dict = {"moved": recheck_all(ctx, old.release_id, move_to=new.release_id)}
    if old.legal_snapshot_id != new.legal_snapshot_id:
        impact = impact_mod.compute_impact(ctx, old, new)
        vs = [t for t in impact["touch_objs"] if t.via == "value_source" and t.law_value]
        out["pack_changes"] = [i.item_id for i in create_pack_changes(ctx, vs, new)] if vs else []
        out["new"] = recheck_all(ctx, new.release_id)
        out["unchecked"], out["expired"] = impact["unchecked"], impact["expired"]
        ctx.releases.annotate(new.release_id, impact={"unchecked": impact["unchecked"], "expired": impact["expired"],
                                                      "changes": impact["changes"]})
    return out


def reprocess_release(ctx: W05Context, release_id: str, *, actor: str) -> dict:
    """Chạy lại bước nối chuỗi cho bản phát hành HIỆN HÀNH (sau khi sửa nguyên nhân lỗi). Mọi bước đều chống lặp nên
    chạy lại không tạo mục trùng."""
    with ctx.releases.lock():
        new = ctx.releases.get(release_id)
        if new.release_id != ctx.releases.current().release_id:
            raise ValueError("Chỉ chạy lại được cho bản phát hành hiện hành")
        if new.parent_release_id is None:
            raise ValueError("Bản phát hành gốc không có bước nối chuỗi")
        old = ctx.releases.get(new.parent_release_id)
        out = after_release(ctx, old, new)
        ctx.ws.log_event(f"release:{release_id}", actor=actor, action="reprocess", from_state=release_id,
                         to_state=release_id, reason=None, diff={"result": out})
        return out


__all__ = ["W05Context", "adopt_external", "after_release", "open_context", "reprocess_release"]
