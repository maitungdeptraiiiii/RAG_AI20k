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
from rag.watch.law_flow import approve_law_change
from rag.watch.monitor import monitor_summary, rollback_and_verify
from rag.watch.pack_change import approve_pack_change
from rag.watch.releases import DriftError
from tests.w05_chain import GOLD, K74, K293, RULE_KEY, build_chain
from tests.w05_helpers import KEY2, add_second_law, doc_keys


@pytest.fixture
def ctx(tmp_path):
    c = build_chain(tmp_path)
    yield c
    use_packs_root(None)


def _run_to_pack_approved(ctx):
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    law = ctx.ws.list(kind="law_change")[0]
    assert law.payload["watched_targets"] == [K74]
    approve_law_change(ctx, law.item_id, actor="tung", note="NĐ lương vùng mới")
    packs = ctx.ws.list(kind="pack_change")
    assert len(packs) == 1 and packs[0].payload["proposal"]["values"] == GOLD and not packs[0].payload["errors"]
    approve_pack_change(ctx, packs[0].item_id, actor="tung", note="khớp bảng Vùng")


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


def test_pack_approval_and_rollback_respect_release_lock(ctx):
    """Review I3: duyệt gói và rollback cũng chờ khóa phát hành."""
    from rag.watch.store import BusyError
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    approve_law_change(ctx, ctx.ws.list(kind="law_change")[0].item_id, actor="tung", note="ok")
    pack = ctx.ws.list(kind="pack_change")[0].item_id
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


def test_write_outside_gateway_blocks_next_release_until_rollback(ctx):
    """Đợt 2: ghi ngoài cổng không được tự nhận. Duyệt kế tiếp bị từ chối kèm cách xử lý; rollback đưa kho về trạng
    thái nhất quán và ghi lại thay đổi bị gỡ; sau đó duyệt được như thường."""
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    approve_law_change(ctx, ctx.ws.list(kind="law_change")[0].item_id, actor="tung", note="ok")
    outside = _write_outside_gateway(ctx)
    pack = ctx.ws.list(kind="pack_change")[0].item_id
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


def test_law_approval_refused_while_store_drifted(ctx):
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    law = ctx.ws.list(kind="law_change")[0].item_id
    outside = _write_outside_gateway(ctx)
    count = len(ctx.snapshots.list())
    with pytest.raises(DriftError):
        approve_law_change(ctx, law, actor="tung", note="ok")
    assert ctx.ws.get(law).state == "detected" and len(ctx.snapshots.list()) == count
    assert ctx.snapshots.current().snapshot_id == outside and len(ctx.releases.list()) == 1


def test_drift_is_reported_by_cli_and_api(ctx, monkeypatch, capsys):
    """Lệch kho là lỗi người dùng xử lý được: CLI in lỗi (exit 1), API trả 409 kèm cách xử lý."""
    import asyncio
    import sys
    from pathlib import Path
    from rag.watch import __main__ as cli
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))
    import w05_api
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    law = ctx.ws.list(kind="law_change")[0].item_id
    _write_outside_gateway(ctx)
    monkeypatch.setattr(cli, "_context", lambda: ctx)
    monkeypatch.setenv("USERNAME", "tung")
    assert cli.main(["approve", law, "--note", "ok"]) == 1
    assert "DriftError" in capsys.readouterr().out
    response = asyncio.run(w05_api._call(lambda: approve_law_change(ctx, law, actor="tung", note="ok")))
    assert response.status_code == 409 and "rollback" in response.body.decode("utf-8")


def test_law_approval_failing_between_publish_and_release_changes_nothing(ctx, monkeypatch):
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    law = ctx.ws.list(kind="law_change")[0].item_id
    before = ctx.snapshots.current().snapshot_id
    monkeypatch.setattr(ctx.releases, "create", lambda **k: (_ for _ in ()).throw(RuntimeError("đứt")))
    it = approve_law_change(ctx, law, actor="tung", note="ok")
    assert it.state == "held" and "chưa công bố gì" in ctx.ws.audit(law)[-1].reason
    assert ctx.snapshots.current().snapshot_id == before and ctx.releases.drift() is None
    assert [r.release_id for r in ctx.releases.list()] == ["r-0001"]
    assert not [s for s in ctx.snapshots.list() if s.status == "validated"]


def test_deleted_contract_does_not_break_the_chain(ctx):
    """Review I5: hợp đồng có mục ảnh hưởng đang mở bị xóa -> bản phát hành sau vẫn nối chuỗi; mục đó thành `stale`."""
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    approve_law_change(ctx, ctx.ws.list(kind="law_change")[0].item_id, actor="tung", note="ok")
    gone = next(i for i in ctx.ws.list(kind="impact") if i.contract_id == "demo-low")
    ctx.contracts().delete("demo-low")
    approve_pack_change(ctx, ctx.ws.list(kind="pack_change")[0].item_id, actor="tung", note="ok")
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
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(ctx.replay), mode="replay", watched={K74})
    monkeypatch.setattr(impact_mod, "compute_impact", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("đứt")))
    it = approve_law_change(ctx, ctx.ws.list(kind="law_change")[0].item_id, actor="tung", note="ok")
    assert it.state == "applied"
    rel = ctx.releases.current()
    assert rel.notes["after_release"]["ok"] is False and "đứt" in rel.notes["after_release"]["error"]
    assert ctx.ws.list(kind="pack_change") == []
    monkeypatch.undo()
    out = reprocess_release(ctx, rel.release_id, actor="tung")
    assert ctx.releases.current().notes["after_release"]["ok"] is True and out["pack_changes"]
    assert len(ctx.ws.list(kind="pack_change")) == 1
