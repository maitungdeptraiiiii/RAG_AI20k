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
    # snapshot_id -> VersionedIndex đã dựng (chỉ dense) cho cổng truy xuất; None: cổng truy xuất không chạy được
    prepare_index: Callable[[str], Any] | None = None


def open_context(data_dir: Path, *, llm_factory: Callable[[], Any], contracts: Callable[[], Any],
                 snapshots: SnapshotManager | None = None, w05_dir: Path | None = None,
                 builders: dict[str, Callable[[dict], Callable[[LegalService], Any]]] | None = None,
                 on_published: Callable[[W05Context], Callable[[Release, Release], None]] | None = None,
                 prepare_index: Callable[[str], Any] | None = None) -> W05Context:
    """Bối cảnh mặc định: kho luật `data_dir/legal`, dữ liệu W05 `data_dir/w05`, cấu hình cổng trong gói.
    Mở bối cảnh = gắn cổng vào kho luật (mọi lần ghi sau đó phải qua `apply_change`), nên mọi tiến trình có thể ghi kho
    (server, CLI) phải mở nó TRƯỚC khi nhận việc ghi. `builders`: trình dựng bổ sung (upload, review của server).
    `on_published(ctx)` trả hàm chạy sau mỗi bản phát hành; có trước khi dọn mục dở dang để việc nối chuỗi của chúng
    chạy nốt. Mục `law_change` còn `analyzing` (tiến trình trước chết) được xử lý một lần ở đây."""
    from rag.watch.changeset import default_builders
    from rag.watch.gateway import recover_interrupted
    from rag.watch.gates import load_gates, load_probes
    data_dir = Path(data_dir)
    w05 = Path(w05_dir) if w05_dir is not None else data_dir / "w05"
    snaps = snapshots or SnapshotManager(data_dir / "legal")
    ws = WorkflowStore(w05 / "workflow.sqlite")
    ctx = W05Context(ws, snaps, ReleaseManager(w05, snaps, ws), w05, load_gates(), load_probes(), llm_factory, contracts)
    ctx.prepare_index = prepare_index
    ctx.builders.update(default_builders(ctx))
    ctx.builders.update(builders or {})
    if on_published is not None:
        ctx.on_published = on_published(ctx)
    ctx.releases.activate()
    recover_interrupted(ctx)
    return ctx


def after_release(ctx: W05Context, old: Release, new: Release) -> dict:
    """Nối chuỗi sau mỗi bản phát hành (spec §5.3–5.5). Không bao giờ ném lỗi ra ngoài (bản phát hành đã ghi):
    kết quả / lỗi ghi vào `notes["after_release"]`, chạy lại bằng `reprocess_release` (review I5).
    - rollback: mục ảnh hưởng -> stale, phụ lục dở -> từ chối, cảnh báo -> đóng, mục luật đã áp dụng sau bản đích
      -> `rolled_back`;
    - mục ảnh hưởng còn mở của bản cũ chuyển sang bản mới và được soát lại;
    - luật đổi: tính ảnh hưởng mới, tạo đề xuất sửa gói cho các khớp qua nguồn giá trị, soát lại mục mới, rồi (bật
      `LAW_AUTO_APPLY`) tự áp dụng các đề xuất đạt cổng rule.
    Luôn chạy trong khóa phát hành (`on_published` do chính bước phát hành gọi), nên tự áp dụng dùng bản `_locked`."""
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
    from rag.watch.pack_change import auto_apply_pack_changes, create_pack_changes
    from rag.watch.recheck import mark_stale, recheck_all
    if new.rolled_back_to is not None:
        undone = _mark_rolled_back(ctx, new)
        closed = 0
        for a in ctx.ws.list(kind="amendment", states=("brief", "outline", "draft", "checked", "approved")):
            ctx.ws.transition(a.item_id, "rejected", actor="system", action="reject",
                              reason=f"Đã rollback về {new.rolled_back_to}: thay đổi luật gốc không còn hiệu lực")
            closed += 1
        alerts = ctx.ws.alerts()
        for a in alerts:                        # luật gây cảnh báo đã bị gỡ: cảnh báo không còn đúng
            ctx.ws.close_alert(a["alert_id"], "system")
        return {"stale": mark_stale(ctx.ws, new.release_id), "amendments_closed": closed,
                "alerts_closed": len(alerts), "rolled_back": undone}
    out: dict = {"moved": recheck_all(ctx, old.release_id, move_to=new.release_id)}
    if old.legal_snapshot_id != new.legal_snapshot_id:
        impact = impact_mod.compute_impact(ctx, old, new)
        vs = [t for t in impact["touch_objs"] if t.via == "value_source" and t.law_value]
        # Tự áp dụng để SAU CÙNG: nó tạo bản phát hành mới (và chạy lại `on_published`), nên mọi việc của bản `new` phải
        # xong trước, không thì mục ảnh hưởng của bản này bị ghi theo bản đã bị thay.
        proposals = create_pack_changes(ctx, vs, new, auto=False) if vs else []
        out["pack_changes"] = [i.item_id for i in proposals]
        out["new"] = recheck_all(ctx, new.release_id)
        out["unchecked"], out["expired"] = impact["unchecked"], impact["expired"]
        ctx.releases.annotate(new.release_id, impact={"unchecked": impact["unchecked"], "expired": impact["expired"],
                                                      "changes": impact["changes"]})
        out["pack_applied"] = [i.item_id for i in auto_apply_pack_changes(ctx, proposals) if i.state == "published"]
    return out


def _mark_rolled_back(ctx: W05Context, new: Release) -> list[str]:
    """Mục luật đã áp dụng ở bản phát hành MỚI HƠN bản đích -> `rolled_back` (luật đó đã bị gỡ khỏi kho)."""
    order = [r.release_id for r in ctx.releases.list()]
    if new.rolled_back_to not in order:
        return []
    target = order.index(new.rolled_back_to)
    done = []
    for it in ctx.ws.list(kind="law_change", states=("applied", "published")):
        if it.release_id in order and order.index(it.release_id) > target:
            ctx.ws.transition(it.item_id, "rolled_back", actor="system", action="rollback",
                              reason=f"Đã rollback về {new.rolled_back_to}: luật này không còn trong kho")
            done.append(it.item_id)
    return done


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


_GATEWAY = ("GatewayResult", "apply_change", "apply_held", "reject_held")


def __getattr__(name: str):
    """Cổng thay đổi luật (`rag.watch.gateway`) nạp lười: nó kéo theo bộ rule / hợp đồng và dùng `W05Context`."""
    if name in _GATEWAY:
        from rag.watch import gateway
        return getattr(gateway, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["GatewayResult", "W05Context", "after_release", "apply_change", "apply_held", "open_context", "reject_held",
           "reprocess_release"]
