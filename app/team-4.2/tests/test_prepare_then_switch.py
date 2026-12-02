"""Task 7 (Đợt 3): chuẩn bị chỉ mục vector rồi mới chuyển — một đường duy nhất cho upload, review, W05."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from rag.index.embedder import HashEmbedder
from rag.index.vector_index import VectorIndex
from rag.temporal.index import VersionedIndex
from rag.watch import apply_change
from rag.watch.changeset import ChangeSet
from tests.test_watch_gateway import (_actions, _apply_detected, _assert_untouched, _custom, _detected, _env,  # noqa: F401
                                      _orphans, _state, ctx)
from tests.w05_helpers import add_second_law

UI = Path(__file__).resolve().parents[1] / "ui"
if str(UI) not in sys.path:
    sys.path.insert(0, str(UI))
from legal_runtime import LegalRuntime, RuntimeHolder, WriteWorker  # noqa: E402


def _record(ctx):
    """Ghi thứ tự gọi `prepare_index` (theo snapshot) và `publish_release`."""
    events: list[tuple[str, str]] = []
    inner = ctx.prepare_index

    def prepare(sid):
        events.append(("prepare", sid))
        return inner(sid)

    publish = ctx.releases.publish_release

    def publish_release(sid, **kw):
        events.append(("publish", sid))
        return publish(sid, **kw)

    ctx.prepare_index = prepare
    ctx.releases.publish_release = publish_release
    return events


@pytest.mark.parametrize("source", ["upload", "review", "law_item"])
def test_prepare_called_before_publish_for_each_source(ctx, tmp_path, source):
    events = _record(ctx)
    if source == "law_item":
        res = _apply_detected(ctx, _detected(ctx, tmp_path))
    else:
        res = apply_change(ctx, _custom(ctx, source, add_second_law), source=source, actor="an")
    assert res.status == "applied", [f.reason for f in res.findings]
    sid = res.snapshot_id
    assert [e for e in events if e[1] == sid] == [("prepare", sid), ("publish", sid)]


def test_prepare_failure_holds_and_keeps_pointers(ctx):
    parent = ctx.snapshots.current().snapshot_id
    before = _state(ctx)

    def boom(sid):
        if sid != parent:
            raise RuntimeError("embedding sập")
        return inner(sid)

    inner = ctx.prepare_index
    ctx.prepare_index = boom
    res = apply_change(ctx, _custom(ctx, "upload", add_second_law), source="upload", actor="an")
    assert res.status == "held" and _state(ctx) == before and _orphans(ctx) == []
    assert "index_not_ready" in _actions(ctx, res.item.item_id)
    reason = [a.reason for a in ctx.ws.audit(res.item.item_id) if a.action == "index_not_ready"][0]
    assert reason.startswith("Chưa dựng được chỉ mục vector cho bản nháp") and "embedding sập" in reason


class _Partial:
    """Kho vector thiếu điểm so với manifest."""
    def __init__(self, inner):
        self.inner = inner

    def keys_present(self, keys):
        return set(list(self.inner.keys_present(keys))[:-1])


def test_manifest_mismatch_holds(ctx):
    parent = ctx.snapshots.current().snapshot_id
    before = _state(ctx)
    inner = ctx.prepare_index

    def partial(sid):
        index = inner(sid)
        if sid != parent:
            index._state = index._state._replace(dense=_Partial(index._state.dense))
        return index

    ctx.prepare_index = partial
    res = apply_change(ctx, _custom(ctx, "upload", add_second_law), source="upload", actor="an")
    assert res.status == "held" and _state(ctx) == before and _orphans(ctx) == []
    assert "manifest_mismatch" in _actions(ctx, res.item.item_id)


def test_manifest_written_after_publish(ctx):
    res = apply_change(ctx, _custom(ctx, "upload", add_second_law), source="upload", actor="an")
    assert res.status == "applied"
    assert (ctx.snapshots.legal_dir / "manifests" / f"{res.snapshot_id}.json").is_file()


def test_gate_probes_use_prepared_index(ctx):
    seen = []
    inner = ctx.prepare_index

    def prepare(sid):
        index = inner(sid)
        seen.append(index)
        return index

    ctx.prepare_index = prepare
    res = apply_change(ctx, _custom(ctx, "upload", add_second_law), source="upload", actor="an")
    cand = [i for i in seen if i.snapshot_id == res.snapshot_id]
    assert len(cand) == 1
    probes = next(f for f in res.findings if f.gate == "probes")
    assert probes.ok and probes.detail["changed_docs"]


def test_no_prepare_hook_holds_law_change(ctx):
    ctx.prepare_index = None
    before = _state(ctx)
    res = apply_change(ctx, _custom(ctx, "upload", add_second_law), source="upload", actor="an")
    assert res.status == "held" and _state(ctx) == before and _orphans(ctx) == []
    assert "index_not_ready" in _actions(ctx, res.item.item_id)
    assert any("Không có chỉ mục vector" in (a.reason or "") for a in ctx.ws.audit(res.item.item_id))


def test_admin_apply_cannot_override_missing_index(ctx, tmp_path, monkeypatch):
    from rag.watch import apply_held
    from tests.test_watch_gateway import _held
    item = _held(ctx, tmp_path, monkeypatch, _custom(ctx, "upload", add_second_law))
    ctx.prepare_index = None
    before = _state(ctx)
    res = apply_held(ctx, item.item_id, actor="admin", digest=ctx.ws.get(item.item_id).payload["digest"], note="ok")
    assert res.status == "held" and _state(ctx) == before and _orphans(ctx) == []


def test_crash_between_prepare_and_publish_leaves_orphans_harmless(ctx):
    dense = VectorIndex(HashEmbedder(dim=16))
    emb = dense.embedder

    def prepare(sid):
        index = VersionedIndex(ctx.snapshots.store(sid), dense=dense, snapshot_id=sid)
        index.build()
        return index

    ctx.prepare_index = prepare
    real = ctx.releases.publish_release

    def crash(*a, **kw):
        raise OSError("mất điện")

    ctx.releases.publish_release = crash
    cs = _custom(ctx, "upload", add_second_law)
    crashed = apply_change(ctx, cs, source="upload", actor="an")
    assert crashed.status == "error" and "mất điện" in crashed.error
    assert _orphans(ctx) == []
    ctx.releases.publish_release = real
    emb.calls.clear()
    res = apply_change(ctx, cs, source="upload", actor="an")
    assert res.status == "applied"
    queries = {p.query for p in ctx.probes}
    assert [c for c in emb.calls if not (len(c) == 1 and c[0] in queries)] == []   # chỉ còn embed câu hỏi; vector đã có từ lần chuẩn bị trước: không embed lại


# --- worker dùng lại runtime đã chuẩn bị -------------------------------------------------------

def test_worker_reuses_prepared_runtime(tmp_path):
    from tests.test_legal_runtime import Env, add_law

    class _Env(Env):
        def make_runtime(self, snapshot_id):
            rt = super().make_runtime(snapshot_id)
            rt.qa = SimpleNamespace(release_id=None)
            return rt

    legal_dir = tmp_path / "legal"
    legal_dir.mkdir()
    from tests.test_legal_runtime import seed_legacy
    seed_legacy(legal_dir)
    env = _Env(legal_dir)
    env.ctx.prepare_index = env.worker.prepare
    job = env.submit("upload", "u1", "An", add_law)
    assert env.worker.wait_idle(120)
    done = env.worker.job(job.job_id)
    assert done.state == "done", done.error
    sid = done.snapshot_id
    assert env.index_calls.count(sid) == 1
    rt = env.holder.get()
    release = env.ctx.releases.current()
    assert rt.snapshot_id == sid and rt.release_id == release.release_id == rt.qa.release_id
