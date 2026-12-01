"""Đợt 2 Task 1: máy trạng thái mới của `law_change`, change set serialize được và registry trình dựng."""
from datetime import date

import pytest

from rag.contracts.store import ContractStore
from rag.legal.supplement import import_supplement
from rag.rules.loader import use_packs_root
from rag.watch import open_context
from rag.watch.changeset import ChangeSet, build_fn
from rag.watch.detect import ReplaySource, run_detection
from rag.watch.store import InvalidTransition, WorkflowStore
from tests.test_legal_supplement import report
from tests.test_watch_detect import NEW_KEY, _replay
from tests.w05_helpers import KEY, KEY2, doc_keys, make_manager


@pytest.fixture
def store(tmp_path):
    return WorkflowStore(tmp_path / "workflow.sqlite")


@pytest.fixture
def ctx(tmp_path):
    mgr = make_manager(tmp_path / "legal")
    contracts = ContractStore(tmp_path / "contracts")           # cổng tính ảnh hưởng trên kho hợp đồng thật
    yield open_context(tmp_path, llm_factory=lambda: None, contracts=lambda: contracts, snapshots=mgr)
    use_packs_root(None)


def _move(store, item_id, *states):
    for state in states:
        store.transition(item_id, state, actor="tung", action="move", reason="r")


# --- máy trạng thái ----------------------------------------------------------------------

def test_law_change_state_machine(store):
    it = store.create("law_change", "analyzing", "NĐ X", {}, actor="system")
    assert it.state == "analyzing"
    _move(store, it.item_id, "held")
    with pytest.raises(InvalidTransition):
        _move(store, it.item_id, "applied")                     # held phải phân tích lại trước khi áp dụng
    _move(store, it.item_id, "held", "analyzing", "applied", "rolled_back")
    for state in ("detected", "analyzing", "applied"):
        with pytest.raises(InvalidTransition):
            _move(store, it.item_id, state)

    other = store.create("law_change", "detected", "NĐ Y", {}, actor="system")
    for state in ("approved", "published", "applied", "held"):
        with pytest.raises(InvalidTransition):
            _move(store, other.item_id, state)
    _move(store, other.item_id, "detected", "analyzing", "held", "rejected")
    with pytest.raises(InvalidTransition):
        _move(store, other.item_id, "analyzing")


@pytest.mark.parametrize("start, path", [("approved", ("published", "rolled_back")),
                                         ("approved", ("blocked", "detected", "analyzing")),
                                         ("blocked", ("rejected",))])
def test_law_change_legacy_rows_keep_their_transitions(store, start, path):
    it = store.create("law_change", start, "mục cũ", {}, actor="system")
    _move(store, it.item_id, *path)
    assert store.get(it.item_id).state == path[-1]


# --- change set --------------------------------------------------------------------------

def test_changeset_roundtrip():
    cs = ChangeSet("supplement", {"report_path": "a/fetch-report.json"})
    data = cs.to_json()
    assert data == {"type": "supplement", "args": {"report_path": "a/fetch-report.json"}}
    assert ChangeSet.from_json(data) == cs
    data["args"]["report_path"] = "khác"                        # bản serialize không dùng chung dict với change set
    assert cs.args["report_path"] == "a/fetch-report.json"
    assert ChangeSet("upload", {}).describe() == "Tải lên văn bản"
    for kind in ("review", "law_item", "supplement", "crawl", "build", "system"):
        assert ChangeSet(kind, {}).describe() != kind


def test_open_context_registers_builtin_builders(ctx):
    assert set(ctx.builders) == {"law_item", "supplement", "crawl", "build", "system"}


def test_build_fn_unknown_type_raises_keyerror(ctx):
    with pytest.raises(KeyError, match="Không có trình dựng cho loại thay đổi upload"):
        build_fn(ctx, ChangeSet("upload", {"upload_id": "u1"}))


def test_build_fn_build_and_system_return_noop(ctx):
    before = doc_keys(ctx.snapshots)
    for kind in ("build", "system"):
        res = ctx.snapshots.stage(f"t:{kind}", "tung", build_fn(ctx, ChangeSet(kind, {})))
        assert res.value is None and doc_keys(ctx.snapshots, res.snapshot.snapshot_id) == before


def test_build_fn_supplement_calls_import(ctx, tmp_path):
    path = report(tmp_path / "legal")
    fn = build_fn(ctx, ChangeSet("supplement", {"report_path": str(path)}))
    res = ctx.snapshots.stage("t:supplement", "tung", fn)
    assert res.value == {"imported": [KEY2], "skipped": {}}
    assert KEY2 in doc_keys(ctx.snapshots, res.snapshot.snapshot_id) and KEY2 not in doc_keys(ctx.snapshots)
    ctx.snapshots.publish(res.snapshot.snapshot_id, ctx.snapshots.issue_record("t:supplement", "digest"))
    with pytest.raises(ValueError, match="already_present"):    # dựng lại trên CURRENT mới: không còn gì để nạp
        ctx.snapshots.stage("t:supplement", "tung", fn)


def test_import_supplement_shares_the_same_change(ctx, tmp_path):
    path = report(tmp_path / "legal")
    res = import_supplement(ctx, path, actor="tung")           # qua cổng: cùng hàm ghi với change set `supplement`
    assert res.status == "applied" and ctx.snapshots.current().snapshot_id == res.snapshot_id
    assert KEY2 in doc_keys(ctx.snapshots)
    count = len(ctx.snapshots.list())
    with pytest.raises(ValueError, match="already_present"):
        import_supplement(ctx, path, actor="tung")
    assert len(ctx.snapshots.list()) == count                  # không có gì để nạp: không tạo snapshot


def test_build_fn_crawl_passes_seeds_and_depth(ctx, tmp_path, monkeypatch):
    import rag.ingest.vbpl
    import rag.legal.discovery
    seeds = tmp_path / "seeds.yaml"
    seeds.write_text("laws:\n- {type: Luật, number: 99/2024/QH15}\n", encoding="utf-8")
    client, calls = object(), []
    monkeypatch.setattr(rag.ingest.vbpl, "VbplClient", lambda: client)
    monkeypatch.setattr(rag.legal.discovery, "discover",
                        lambda c, s, sd, raw, *, max_depth: calls.append((c, sd, raw, max_depth)) or "báo cáo")
    args = {"seeds": str(seeds), "max_depth": 3, "raw_dir": str(tmp_path / "raw")}
    res = ctx.snapshots.stage("t:crawl", "tung", build_fn(ctx, ChangeSet("crawl", args)))
    assert res.value == "báo cáo"
    assert calls == [(client, rag.legal.discovery.load_seeds(seeds), tmp_path / "raw", 3)]


def test_build_fn_law_item_rebuilds_from_current_item(ctx, tmp_path):
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path)), mode="replay", watched={KEY})
    item = ctx.ws.list(kind="law_change")[0]
    cs = ChangeSet("law_item", {"item_id": item.item_id})
    ctx.ws.transition(item.item_id, "detected", actor="khanh", action="edit",       # người sửa
                      payload={**item.payload, "edits": {"effective_from": "2027-02-01"},
                               "applied_by": {"actor": "huy", "note": "áp dụng"}})      # người áp dụng
    res = ctx.snapshots.stage("t:law", "system", build_fn(ctx, ChangeSet.from_json(cs.to_json())))
    store = ctx.snapshots.store(res.snapshot.snapshot_id)
    assert store.document(NEW_KEY).vbpl_effective_from == date(2027, 2, 1)
    ops = store.operations(source_key=NEW_KEY)
    live = [o for o in ops if o.effective_from == date(2027, 2, 1)]
    assert live and {(o.reviewer, o.review_note) for o in live} == {("huy", "áp dụng")}   # theo `applied_by`


def test_build_fn_law_item_without_applied_by_is_system(ctx, tmp_path):
    """Không đoán người quyết định từ audit `edit` cũ: chưa ai áp dụng thì là "system"."""
    run_detection(ctx.ws, ctx.snapshots, ReplaySource(_replay(tmp_path)), mode="replay", watched={KEY})
    item = ctx.ws.list(kind="law_change")[0]
    ctx.ws.transition(item.item_id, "detected", actor="khanh", action="edit",
                      payload={**item.payload, "edits": {"effective_from": "2027-02-01"}})
    res = ctx.snapshots.stage("t:law", "tung", build_fn(ctx, ChangeSet("law_item", {"item_id": item.item_id})))
    live = [o for o in ctx.snapshots.store(res.snapshot.snapshot_id).operations(source_key=NEW_KEY)
            if o.effective_from == date(2027, 2, 1)]
    assert live and {o.reviewer for o in live} == {"system"}
