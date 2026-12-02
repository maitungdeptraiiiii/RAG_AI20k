"""Đợt 2 Task 9: một phiên bản phục vụ. Chat, /api/info, soát hợp đồng và đồ thị luật cùng đọc từ release hiện hành.

Hai bài kiểm "QALog có release_id/legal_snapshot_id" và "soát hợp đồng ghi legal_snapshot_id" nằm ở chỗ khẳng định cũ:
`test_temporal_qa.py::test_log_records_served_release_and_snapshot`,
`test_contracts_api.py::test_concept_check_records_legal_snapshot_id`."""
from types import SimpleNamespace as NS

import pytest

from rag.legal.graph import service as graph_service
from tests.test_entrypoints_gateway import _env, client  # noqa: F401  (fixture)
from tests.test_legal_upload_api import TXT_UPLOADED_V2, submit, upload_to_step3, wait_job
from tests.test_user_visible_docs import env as info_env  # noqa: F401  (fixture)

import legal_api  # noqa: E402  (tests đã thêm ui/ vào sys.path)


def test_info_endpoint_reports_release(info_env, monkeypatch):
    release = NS(release_id="r-0007", legal_snapshot_id="snap-0007")
    backend = NS(ctx=NS(releases=NS(current=lambda: release)))
    monkeypatch.setattr(legal_api, "get_backend", lambda: backend)
    admin = info_env.admin.get("/api/info").json()
    assert admin["release_id"] == "r-0007" and admin["legal_snapshot_id"] == "snap-0007"
    assert set(info_env.user.get("/api/info").json()) == {"status", "legal_docs", "legal_total", "legal_ready"}


def test_info_endpoint_survives_missing_release(info_env, monkeypatch):
    monkeypatch.setattr(legal_api, "get_backend", lambda: (_ for _ in ()).throw(RuntimeError("chưa có kho")))
    body = info_env.admin.get("/api/info").json()
    assert body["release_id"] is None and body["legal_snapshot_id"] is None


def test_runtime_release_matches_current_release_after_gateway_apply(client):
    backend = legal_api.get_backend()
    wait_job(client, submit(client, upload_to_step3(client, TXT_UPLOADED_V2)), "done")
    assert backend.worker.wait_idle(60)
    release = backend.ctx.releases.current()
    rt = backend.holder.get()
    assert rt.snapshot_id == release.legal_snapshot_id == backend.snapshots.current().snapshot_id
    assert rt.release_id == release.release_id
    assert (rt.qa.release_id, rt.qa.snapshot_id) == (release.release_id, release.legal_snapshot_id)


def test_holder_rejects_runtime_older_than_current_release(client):
    backend = legal_api.get_backend()
    backend.runtime()[1].wait_idle(120)             # runtime đầu dựng ở luồng worker
    old = backend.runtime()[0].get()
    wait_job(client, submit(client, upload_to_step3(client, TXT_UPLOADED_V2)), "done")
    assert backend.worker.wait_idle(60)
    assert backend.holder.get().snapshot_id != old.snapshot_id
    assert backend.holder.offer(old) is False                    # cũ hơn runtime đang phục vụ
    assert backend.holder.get().snapshot_id == backend.ctx.releases.current().legal_snapshot_id
    # holder chưa có runtime nào: chỉ kiểm theo release (nếu bỏ kiểm này, runtime cũ sẽ được nhận)
    backend.holder._current = backend.holder._current_snap = None
    assert backend.holder.offer(old) is False
    assert backend.holder.get() is None


def _move_current_without_release(backend):
    """Tiến trình chết giữa `snapshots.publish` và `releases.create`: CURRENT mới hơn snapshot của release."""
    rel = backend.ctx.releases.current()
    snaps = backend.snapshots
    moved = snaps.restore(rel.legal_snapshot_id, "lech", "test", snaps.issue_record("lech", "d")).snapshot_id
    assert snaps.current().snapshot_id == moved != rel.legal_snapshot_id
    return rel, moved


def test_holder_rejects_snapshot_newer_than_release(client):
    backend = legal_api.get_backend()
    backend.runtime()[1].wait_idle(120)
    rel, moved = _move_current_without_release(backend)
    rt = backend.runtime()[0].get()
    cand = type(rt)(moved, rt.service, rt.index, rt.qa)
    cand.index = type("I", (), {"snapshot_id": moved, "has_dense": False})()
    assert backend.holder.offer(cand) is False                   # chat không phục vụ snapshot chưa có release
    assert backend.holder.get().snapshot_id == rel.legal_snapshot_id


def test_reindex_and_startup_serve_release_snapshot_not_current(client):
    backend = legal_api.get_backend()
    backend.runtime()
    rel, moved = _move_current_without_release(backend)
    built = []
    from legal_runtime import RuntimeHolder
    RuntimeHolder(backend.snapshots, lambda sid: (built.append(sid), 1 / 0)[1], releases=backend.ctx.releases)
    assert built == [rel.legal_snapshot_id]
    job = backend.worker.reindex(force=True)
    assert backend.worker.wait_idle(60)
    assert backend.worker.job(job.job_id).snapshot_id == rel.legal_snapshot_id
    assert backend.holder.get().snapshot_id == rel.legal_snapshot_id


def test_chat_follows_release_changed_by_another_process(client):
    """Rollback bằng CLI (tiến trình khác, không reindex): request chat kế tiếp phải phục vụ bản mới."""
    backend = legal_api.get_backend()
    rel0 = backend.ctx.releases.current()
    wait_job(client, submit(client, upload_to_step3(client, TXT_UPLOADED_V2)), "done")
    assert backend.worker.wait_idle(60)
    assert backend.holder.get().snapshot_id != rel0.legal_snapshot_id
    with backend.ctx.releases.lock():                            # như CLI: không qua hook của server
        rolled = backend.ctx.releases.rollback(rel0.release_id, actor="cli", reason="diễn tập")
    assert backend.holder.get().snapshot_id != rolled.legal_snapshot_id        # server chưa biết
    legal_api.chat_holder()                                      # một request chat
    assert backend.worker.wait_idle(60)
    assert backend.holder.get().snapshot_id == rolled.legal_snapshot_id
    assert backend.holder.get().release_id == rolled.release_id
    jobs = len(backend.worker.jobs())
    legal_api.chat_holder()                                      # đã khớp: không xếp thêm việc
    assert len(backend.worker.jobs()) == jobs


def test_graph_sync_uses_release_snapshot(monkeypatch):
    """Đồ thị dựng theo snapshot của release; bất biến cổng bảo đảm nó trùng `snapshots.current()` nhưng nguồn là release."""
    built = []
    monkeypatch.setattr(graph_service, "build_current",
                        lambda manager, sid: (built.append(sid) or NS(build_id="b", report={}), []))
    store = NS(current=lambda: None, publish=lambda build: None)
    manager = NS(current=lambda: NS(snapshot_id="snap-khac"))
    out = graph_service.sync_legal_graph(manager, store, release=NS(legal_snapshot_id="snap-release"))
    assert built == ["snap-release"] and out["snapshot_id"] == "snap-release"
    graph_service.sync_legal_graph(manager, store)               # không có release (CLI cũ): vẫn theo CURRENT
    assert built[-1] == "snap-khac"
