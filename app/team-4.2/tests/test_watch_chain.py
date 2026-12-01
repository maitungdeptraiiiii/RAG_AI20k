"""W05 Task 12: cả chuỗi phát lại NĐ 293/2025 — phát hiện -> duyệt luật -> ảnh hưởng -> đề xuất gói -> duyệt gói ->
soát lại -> phụ lục; rollback; monitor; CLI."""
from datetime import date

import pytest

from rag.legal.snapshots import SnapshotManager
from rag.rules.loader import use_packs_root
from rag.watch import after_release
from rag.watch.appendix import (approve_amendment, check_draft, propose_outline, publish_amendment,
                                render_amendment, write_draft)
from rag.watch.detect import ReplaySource, run_detection
from rag.watch.law_flow import apply_law_change
from rag.watch.monitor import monitor_summary, rollback_and_verify
from rag.watch.pack_change import approve_pack_change
from rag.watch.releases import DriftError
from tests.w05_chain import GOLD, K74, K293, RULE_KEY, build_chain
from tests.w05_helpers import KEY2, add_second_law, doc_keys


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.delenv("W_AUTO_MAX_OPS", raising=False)
    c = build_chain(tmp_path)
    yield c
    use_packs_root(None)


def _scan(ctx) -> str:
    """Phát lại NĐ 293 qua cổng; trả mã mục văn bản luật."""
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74}, ctx=ctx)
    return ctx.ws.list(kind="law_change")[0].item_id


def _apply_law(ctx):
    """Văn bản luật sạch: tự áp dụng ngay khi phát hiện."""
    law = ctx.ws.get(_scan(ctx))
    assert law.state == "applied", ctx.ws.audit(law.item_id)[-1].reason
    return law


def _held_law(ctx, monkeypatch):
    """Chế độ duyệt tay: mục bị giữ cho Admin."""
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    law = ctx.ws.get(_scan(ctx))
    assert law.state == "held"
    return law


def _run_to_pack_approved(ctx):
    """Luật sạch tự áp dụng; đề xuất gói qua cổng rule nên cũng tự áp dụng (r-0002 luật, r-0003 gói)."""
    law = _apply_law(ctx)
    assert law.payload["watched_targets"] == [K74]
    packs = ctx.ws.list(kind="pack_change")
    assert len(packs) == 1 and packs[0].payload["proposal"]["values"] == GOLD and not packs[0].payload["errors"]
    assert packs[0].state == "published", ctx.ws.audit(packs[0].item_id)[-1].reason


def _apply_law_keep_pack_proposal(ctx, monkeypatch):
    """Luật tự áp dụng nhưng đề xuất gói giữ `proposed` (chỉ phía gói tắt tự áp dụng) để test nút Admin."""
    monkeypatch.setattr("rag.watch.pack_change.auto_apply_enabled", lambda: False)
    _apply_law(ctx)
    (pack,) = ctx.ws.list(kind="pack_change")
    assert pack.state == "proposed"
    return pack.item_id


def test_full_chain_replay(ctx):
    _run_to_pack_approved(ctx)
    assert [r.release_id for r in ctx.releases.list()] == ["r-0001", "r-0002", "r-0003"]
    states = {i.contract_id: i.state for i in ctx.ws.list(kind="impact") if i.state != "stale"}
    assert states == {"demo-low": "action_needed", "demo-high": "info", "demo-noregion": "missing_facts"}
    assert {a["contract_id"] for a in ctx.ws.alerts()} == {"demo-low", "demo-noregion"}
    amend = ctx.ws.list(kind="amendment")
    assert [a.contract_id for a in amend] == ["demo-low"]
    iid = amend[0].item_id
    propose_outline(ctx, iid, actor="tung")
    write_draft(ctx, iid, actor="tung")
    assert check_draft(ctx, iid, actor="tung").state == "checked"
    approve_amendment(ctx.ws, iid, actor="tung", note="ok")
    publish_amendment(ctx.ws, iid, actor="tung")
    name, data = render_amendment(ctx.ws, iid)
    assert "5.400.000" in data.decode("utf-8")


def test_impact_items_move_to_pack_release(ctx):
    _run_to_pack_approved(ctx)
    live = [i for i in ctx.ws.list(kind="impact") if i.state != "stale"]
    assert {i.release_id for i in live} == {"r-0003"}


def test_rollback_restores_probes_and_packs(ctx):
    _run_to_pack_approved(ctx)
    out = rollback_and_verify(ctx, "r-0001", actor="tung", reason="diễn tập rollback")
    assert out["probes"]["passed"], out["probes"]
    rel = ctx.releases.current()
    assert rel.pack_set_id == "set-0000" and rel.rolled_back_to == "r-0001"
    assert ctx.snapshots.store().document(K293) is None
    states = {i.state for i in ctx.ws.list(kind="impact")}
    assert states == {"stale"}


def test_monitor_counts(ctx):
    _run_to_pack_approved(ctx)
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["last_run"]["mode"] == "replay" and m["source_errors"] == 0
    assert m["queue"]["amendment"]["count"] == 1 and m["alerts_open"] == 2
    assert m["impacted_contracts"] == 3 and m["llm"]["calls"] >= 1
    assert m["last_gate"]["passed"] is True and m["release"]["release_id"] == "r-0003"


def test_after_release_carries_open_impacts(ctx):
    _run_to_pack_approved(ctx)
    old = ctx.releases.current()
    new = ctx.releases.create(legal_snapshot_id=old.legal_snapshot_id, pack_set_id=old.pack_set_id, gate_report=None,
                              reason="t", actor="tung")
    after_release(ctx, old, new)          # cùng luật, cùng gói: mục chuyển sang bản mới, không mất
    assert {i.release_id for i in ctx.ws.list(kind="impact") if i.state != "stale"} == {new.release_id}


def test_rollback_closes_open_amendments(ctx):
    _run_to_pack_approved(ctx)
    assert [a.state for a in ctx.ws.list(kind="amendment")] == ["brief"]
    rollback_and_verify(ctx, "r-0001", actor="tung", reason="diễn tập")
    amend = ctx.ws.list(kind="amendment")[0]
    assert amend.state == "rejected" and "rollback" in ctx.ws.audit(amend.item_id)[-1].reason


def test_rollback_is_audited_and_verification_saved(ctx):
    """T1: rollback ghi audit (ai, lúc nào, từ bản nào sang bản nào, đích, lý do, kết quả kiểm) và lưu vào bản phát hành."""
    _run_to_pack_approved(ctx)
    rollback_and_verify(ctx, "r-0001", actor="huy", reason="diễn tập rollback")
    rows = ctx.ws.audit("release:r-0004")
    assert [(r.action, r.actor, r.from_state, r.to_state, r.reason) for r in rows] == [
        ("rollback", "huy", "r-0003", "r-0004", "diễn tập rollback")]
    assert rows[0].diff["target"] == "r-0001" and rows[0].diff["probes"]["passed"] is True
    rel = ctx.releases.get("r-0004")
    assert rel.notes["verification"]["passed"] is True and rel.notes["verification"]["checked"] == 2


def test_failed_rollback_verification_is_flagged(ctx, monkeypatch):
    _run_to_pack_approved(ctx)
    monkeypatch.setattr("rag.watch.monitor.run_probes",
                        lambda store, probes, k: {p.probe_id: {"hit": False} for p in probes})
    out = rollback_and_verify(ctx, "r-0001", actor="huy", reason="diễn tập")
    assert not out["probes"]["passed"]
    assert ctx.releases.get("r-0004").notes["verification"]["passed"] is False
    assert ctx.ws.audit("release:r-0004")[0].diff["probes"]["passed"] is False


def test_unchecked_and_expired_saved_and_monitored(ctx):
    """T2: sau khi tính ảnh hưởng, danh sách hợp đồng chưa soát / đã hết hạn được lưu và hiện ở monitor."""
    from datetime import date as d
    from rag.watch.demo import labor_contract
    never = labor_contract("demo-never", "5.000.000 đồng/tháng", d(2025, 6, 1), 36)     # chưa Kiểm tra concept
    ctx.contracts().add(never, original=b"x", suffix=".txt")
    _run_to_pack_approved(ctx)
    notes = ctx.releases.get("r-0002").notes["impact"]
    assert notes["unchecked"] == ["demo-never"] and notes["expired"] == ["demo-expired"] and notes["changes"] >= 1
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["impact"] == {"release": "r-0002", "unchecked": ["demo-never"], "expired": ["demo-expired"],
                           "changes": notes["changes"]}


def test_brief_has_old_and_new_law_quotes(ctx):
    """T5: bằng chứng phụ lục có cả câu luật cũ (NĐ 74/2024, 4.960.000) và câu luật mới (NĐ 293/2025, 5.310.000)."""
    _run_to_pack_approved(ctx)
    point = ctx.ws.list(kind="amendment")[0].payload["brief"]["points"][0]
    assert point["law_quote"]["pid"] == f"{K293}#d3" and "5.310.000" in point["law_quote"]["text"]
    old = point["law_quote_old"]
    assert old["pid"] == f"{K74}#d3" and "4.960.000" in old["text"]
    assert point["law_values_old"]["min_wage"]["value"] == 4960000


def test_rollback_closes_open_alerts(ctx):
    """K4: rollback gỡ luật mới -> cảnh báo của nó không còn đúng -> đóng (người đóng: system, có lý do)."""
    _run_to_pack_approved(ctx)
    assert ctx.ws.alerts()
    rollback_and_verify(ctx, "r-0001", actor="tung", reason="diễn tập")
    assert ctx.ws.alerts() == []
    assert {a["closed_by"] for a in ctx.ws.alerts(open_only=False)} == {"system"}


def test_pack_approval_and_rollback_respect_release_lock(ctx, monkeypatch):
    """Review I3: duyệt gói và rollback cũng chờ khóa phát hành."""
    from rag.watch.store import BusyError
    pack = _apply_law_keep_pack_proposal(ctx, monkeypatch)
    with ctx.releases.lock():
        with pytest.raises(BusyError):
            approve_pack_change(ctx, pack, actor="tung", note="ok")
        with pytest.raises(BusyError):
            rollback_and_verify(ctx, "r-0001", actor="tung", reason="x")
    assert ctx.ws.get(pack).state == "proposed" and ctx.releases.current().release_id == "r-0002"


def _write_outside_gateway(ctx) -> str:
    """Tiến trình khác chưa gắn cổng ghi thẳng cùng thư mục kho (CLI `rag.legal`, luồng upload cũ)."""
    other = SnapshotManager(ctx.snapshots.legal_dir)
    return other.write("upload:luồng cũ", "khanh", add_second_law).snapshot.snapshot_id


def test_write_outside_gateway_blocks_next_release_until_rollback(ctx, monkeypatch):
    """Đợt 2: ghi ngoài cổng không được tự nhận. Duyệt kế tiếp bị từ chối kèm cách xử lý; rollback đưa kho về trạng
    thái nhất quán và ghi lại thay đổi bị gỡ; sau đó duyệt được như thường."""
    pack = _apply_law_keep_pack_proposal(ctx, monkeypatch)
    outside = _write_outside_gateway(ctx)
    with pytest.raises(DriftError, match="rollback"):
        approve_pack_change(ctx, pack, actor="tung", note="ok")
    assert ctx.ws.get(pack).state == "proposed"
    assert [r.release_id for r in ctx.releases.list()] == ["r-0001", "r-0002"]
    assert ctx.releases.drift()["current"] == ctx.snapshots.current().snapshot_id == outside
    out = rollback_and_verify(ctx, "r-0002", actor="tung", reason="gỡ luật ghi ngoài cổng")
    assert out["probes"]["passed"] and ctx.releases.drift() is None
    assert KEY2 not in doc_keys(ctx.snapshots) and K293 in doc_keys(ctx.snapshots)
    assert ctx.ws.audit("release:r-0003")[0].diff["drift"]["current"] == outside
    assert approve_pack_change(ctx, pack, actor="tung", note="ok").state == "published"


def test_law_apply_refused_while_store_drifted(ctx, monkeypatch):
    law = _held_law(ctx, monkeypatch)
    outside = _write_outside_gateway(ctx)
    count = len(ctx.snapshots.list())
    with pytest.raises(DriftError):
        apply_law_change(ctx, law.item_id, actor="tung", note="ok", digest=law.payload["digest"],
                         content_version=law.content_version)
    assert ctx.ws.get(law.item_id) == law and len(ctx.snapshots.list()) == count
    assert ctx.snapshots.current().snapshot_id == outside and len(ctx.releases.list()) == 1


def test_drift_is_reported_by_cli_and_api(ctx, monkeypatch, capsys):
    """Lệch kho là lỗi người dùng xử lý được: CLI in lỗi (exit 1), API trả 409 kèm cách xử lý."""
    import asyncio
    import sys
    from pathlib import Path
    from rag.watch import __main__ as cli
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))
    import w05_api
    law = _held_law(ctx, monkeypatch)
    digest = law.payload["digest"]
    _write_outside_gateway(ctx)
    monkeypatch.setattr(cli, "_context", lambda: ctx)
    monkeypatch.setenv("USERNAME", "tung")
    assert cli.main(["approve", law.item_id, "--note", "ok", "--digest", digest]) == 1
    assert "DriftError" in capsys.readouterr().out
    response = asyncio.run(w05_api._call(
        lambda: apply_law_change(ctx, law.item_id, actor="tung", note="ok", digest=digest,
                                        content_version=law.content_version)))
    assert response.status_code == 409 and "rollback" in response.body.decode("utf-8")


def test_law_apply_failing_between_publish_and_release_changes_nothing(ctx, monkeypatch):
    before = ctx.snapshots.current().snapshot_id
    monkeypatch.setattr(ctx.releases, "create", lambda **k: (_ for _ in ()).throw(RuntimeError("đứt")))
    it = ctx.ws.get(_scan(ctx))
    law = it.item_id
    assert it.state == "held" and "chưa công bố gì" in ctx.ws.audit(law)[-1].reason
    assert ctx.snapshots.current().snapshot_id == before and ctx.releases.drift() is None
    assert [r.release_id for r in ctx.releases.list()] == ["r-0001"]
    assert not [s for s in ctx.snapshots.list() if s.status == "validated"]


def test_deleted_contract_does_not_break_the_chain(ctx, monkeypatch):
    """Review I5: hợp đồng có mục ảnh hưởng đang mở bị xóa -> bản phát hành sau vẫn nối chuỗi; mục đó thành `stale`."""
    pack = _apply_law_keep_pack_proposal(ctx, monkeypatch)
    gone = next(i for i in ctx.ws.list(kind="impact") if i.contract_id == "demo-low")
    ctx.contracts().delete("demo-low")
    approve_pack_change(ctx, pack, actor="tung", note="ok")
    assert ctx.ws.get(gone.item_id).state == "stale"
    assert "không còn" in ctx.ws.audit(gone.item_id)[-1].reason
    states = {i.contract_id: i.state for i in ctx.ws.list(kind="impact") if i.state != "stale"}
    assert states == {"demo-high": "info", "demo-noregion": "missing_facts"}    # các mục khác vẫn được soát lại
    assert all(i.release_id == "r-0003" for i in ctx.ws.list(kind="impact") if i.state != "stale")
    assert ctx.releases.current().notes["after_release"]["ok"] is True


def test_after_release_error_is_recorded_and_reprocessable(ctx, monkeypatch):
    """Review I5: lỗi giữa chừng khi nối chuỗi -> ghi vào bản phát hành, không làm hỏng thao tác duyệt; chạy lại được."""
    from rag.watch import reprocess_release
    import rag.watch.impact as impact_mod
    monkeypatch.setattr(impact_mod, "compute_impact", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("đứt")))
    _apply_law(ctx)
    rel = ctx.releases.current()
    assert rel.notes["after_release"]["ok"] is False and "đứt" in rel.notes["after_release"]["error"]
    assert ctx.ws.list(kind="pack_change") == []
    monkeypatch.undo()
    out = reprocess_release(ctx, rel.release_id, actor="tung")
    assert ctx.releases.current().notes["after_release"]["ok"] is True and out["pack_changes"]
    assert len(ctx.ws.list(kind="pack_change")) == 1


# --- Đợt 2 Task 7: chuỗi tự áp dụng, rollback đánh dấu, monitor ------------------------------------

def test_pack_proposal_auto_applies_through_whole_chain(ctx):
    """`apply_change -> on_published -> after_release -> create_pack_changes -> tự áp dụng gói` trong CÙNG khóa phát
    hành, không BusyError; áp dụng gói tạo release mới và gọi lại `on_published` đúng một lần, không lặp vô hạn."""
    law = _apply_law(ctx)
    assert [r.release_id for r in ctx.releases.list()] == ["r-0001", "r-0002", "r-0003"]
    (pack,) = ctx.ws.list(kind="pack_change")
    assert pack.state == "published" and pack.release_id == "r-0003"
    assert pack.payload["auto"] is True and pack.payload["label"] == "tự động, chưa người xem"
    r2, r3 = ctx.releases.get("r-0002"), ctx.releases.get("r-0003")
    assert r2.legal_snapshot_id == r3.legal_snapshot_id and r2.pack_set_id != r3.pack_set_id
    assert r3.parent_release_id == "r-0002" and r3.actor == "system"
    assert r2.notes["after_release"]["ok"] and r3.notes["after_release"]["ok"]
    assert ctx.releases.drift() is None
    assert {i.release_id for i in ctx.ws.list(kind="impact") if i.state != "stale"} == {"r-0003"}
    assert ctx.ws.get(law.item_id).state == "applied" and ctx.ws.get(law.item_id).release_id == "r-0002"
    with ctx.releases.lock():                          # khóa đã nhả sau chuỗi
        pass


def test_rollback_marks_applied_law_changes_rolled_back(ctx):
    law = _apply_law(ctx)
    rollback_and_verify(ctx, "r-0001", actor="tung", reason="diễn tập")
    it = ctx.ws.get(law.item_id)
    assert it.state == "rolled_back"
    last = ctx.ws.audit(law.item_id)[-1]
    assert (last.action, last.to_state) == ("rollback", "rolled_back") and "r-0001" in last.reason
    assert last.actor == "system"


def test_rollback_keeps_law_changes_not_newer_than_target(ctx):
    law = _apply_law(ctx)
    rollback_and_verify(ctx, "r-0002", actor="tung", reason="chỉ gỡ gói")
    assert ctx.ws.get(law.item_id).state == "applied"


def test_monitor_summary_reports_held_and_drift(ctx, monkeypatch):
    law = _held_law(ctx, monkeypatch)
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["held"] == 1 and m["drift"] is None and m["auto_applied"] == 0
    outside = _write_outside_gateway(ctx)
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["drift"]["current"] == outside and m["held"] == 1
    assert ctx.ws.get(law.item_id).state == "held"


def test_monitor_summary_counts_auto_applied_last_7_days(ctx):
    _apply_law(ctx)
    m = monitor_summary(ctx, cycle_minutes=60)
    assert m["auto_applied"] == 1 and m["held"] == 0 and m["drift"] is None
