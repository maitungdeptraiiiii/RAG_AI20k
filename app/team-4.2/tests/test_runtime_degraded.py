"""Holder báo degraded khi chưa theo kịp RELEASE và tự thử lại (backoff, tối đa 1 việc chờ); không hạ xuống BM25."""
import threading
import time
from types import SimpleNamespace

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))

from rag.index.bm25_index import BM25Index
from tests.test_legal_runtime import (Env, add_law_b, LegalRuntime, RuntimeHolder, WriteWorker, add_law, seed_legacy,
                                      HashEmbedder, VersionedIndex)

RETRY = 300.0


class FakeReleases:
    """Con trỏ RELEASE giả: `point(sid)` như tiến trình khác chuyển release sang snapshot sid."""

    def __init__(self, sid):
        self.sid = sid
        self.n = 0

    def point(self, sid):
        self.sid = sid
        self.n += 1

    def current(self):
        return SimpleNamespace(legal_snapshot_id=self.sid, release_id=f"r{self.n}")


def until(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


class Rig:
    def __init__(self, tmp_path, fail_times=0, sleep=None):
        legal = tmp_path / "legal"
        legal.mkdir()
        seed_legacy(legal)
        self.env = Env(legal)
        self.snaps = self.env.snapshots
        self.fail_left = 0
        self.calls = []
        self.releases = FakeReleases(self.snaps.current().snapshot_id)
        self.holder = RuntimeHolder(self.snaps, self.make_runtime, releases=self.releases)
        self.delays = []
        self.gate = threading.Event()
        self.gate.set()

        def fake_sleep(s):
            self.delays.append(s)
            self.gate.wait(10)
        self.worker = WriteWorker(self.snaps, self.holder, ctx=self.env.ctx, make_runtime=self.make_runtime,
                                  retry_s=RETRY, sleep=sleep or fake_sleep)
        self.new_sid = self.env.raw.write("upload:x", "An", add_law).snapshot.snapshot_id
        self.releases.point(self.new_sid)
        self.fail_left = fail_times             # chỉ lỗi từ sau lần dựng đầu

    def make_runtime(self, sid):
        self.calls.append(sid)
        if self.fail_left > 0:
            self.fail_left -= 1
            raise RuntimeError("embed boom")
        svc = self.snaps.service(sid)
        idx = VersionedIndex(svc.store, HashEmbedder(dim=16), snapshot_id=sid)
        idx.build()
        return LegalRuntime(sid, svc, idx, qa=object())


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path, fail_times=0)


def test_status_ok_when_matching(tmp_path):
    r = Rig(tmp_path)
    r.releases.point(r.holder.get().snapshot_id)
    st = r.holder.status()
    assert st["state"] == "ok" and st["error"] is None and st["attempts"] == 0
    assert st["serving_snapshot"] == st["wanted_snapshot"]


def test_status_unavailable_without_runtime(tmp_path):
    seed_legacy(tmp_path)
    from tests.test_legal_runtime import SnapshotManager
    snaps = SnapshotManager(tmp_path)

    def broken(sid):
        raise RuntimeError("no index")
    h = RuntimeHolder(snaps, broken)
    st = h.status()
    assert st["state"] == "unavailable" and st["serving_snapshot"] is None and st["error"]


def test_embed_failure_keeps_old_runtime_and_marks_degraded(tmp_path):
    r = Rig(tmp_path, fail_times=99)
    old = r.holder.get().snapshot_id
    r.gate.clear()                                   # giữ việc thử lại không chạy tiếp
    job = r.worker.reindex(force=True)
    assert until(lambda: r.worker.job(job.job_id).state == "index_failed")
    assert r.holder.get().snapshot_id == old
    st = r.holder.status()
    assert st["state"] == "degraded" and "embed boom" in st["error"]
    assert st["serving_snapshot"] == old and st["wanted_snapshot"] == r.new_sid
    assert st["attempts"] == 1 and st["since"] and st["next_retry_at"]
    r.gate.set()


def test_auto_retry_recovers(tmp_path):
    r = Rig(tmp_path, fail_times=1)
    job = r.worker.reindex(force=True)
    assert until(lambda: r.holder.get().snapshot_id == r.new_sid)
    assert until(lambda: r.holder.status()["state"] == "ok")
    assert r.holder.status()["attempts"] == 0 and r.holder.status()["error"] is None
    assert r.delays == [RETRY * 2]
    assert r.worker.job(job.job_id).state == "index_failed"


def test_never_falls_back_to_bm25(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("BM25 được gọi")
    monkeypatch.setattr(BM25Index, "build", boom)
    monkeypatch.setattr(BM25Index, "search", boom)
    r = Rig(tmp_path, fail_times=2)
    old = r.holder.get().snapshot_id
    r.worker.reindex(force=True)
    assert until(lambda: len(r.delays) >= 1)
    assert r.holder.get().snapshot_id in (old, r.new_sid)
    assert r.holder.get().index.snapshot_id == r.holder.get().snapshot_id


def test_backoff_grows_and_single_pending_retry(tmp_path):
    r = Rig(tmp_path, fail_times=99)
    r.gate.clear()                                   # luồng chờ kẹt trong sleep
    r.worker.reindex(force=True)
    assert until(lambda: r.delays == [RETRY * 2])
    r.worker.reindex(force=True)                     # lỗi lần 2 khi đã có một việc chờ
    r.worker.wait_idle(10)
    assert r.holder.status()["attempts"] == 2
    time.sleep(0.2)
    assert r.delays == [RETRY * 2]                   # không xếp thêm việc chờ
    r.gate.set()
    assert until(lambda: len(r.delays) >= 2)
    assert r.delays[1] == RETRY * 8                # lần lỗi thứ 3 (retry tự động) sau 2 lần
    r.fail_left = 0
    assert until(lambda: r.holder.status()["state"] == "ok")


def test_backoff_capped():
    from legal_runtime import backoff_delay
    assert backoff_delay(RETRY, 1) == RETRY * 2
    assert backoff_delay(RETRY, 9) == RETRY * 32 == backoff_delay(RETRY, 50)


def test_holder_follows_release_written_by_other_process(tmp_path):
    r = Rig(tmp_path)
    assert r.holder.status()["state"] == "degraded"
    job = r.worker.reindex(force=True)
    r.worker.wait_idle(10)
    assert r.worker.job(job.job_id).state == "done"
    assert r.holder.get().snapshot_id == r.new_sid and r.holder.status()["state"] == "ok"


def test_backend_status_reports_index_status(tmp_path):
    from legal_api import LegalBackend
    r = Rig(tmp_path)
    fake = SimpleNamespace(holder=r.holder, snapshots=r.snaps)
    fake.snapshots = SimpleNamespace(current=r.snaps.current, legacy_catalog_warning=lambda: None)
    st = LegalBackend.status(fake)
    assert st["index_status"]["state"] == "degraded"
    assert st["index_status"] == r.holder.status()
    fake.holder = None
    assert LegalBackend.status(fake)["index_status"]["state"] == "unavailable"


def test_next_retry_at_kept_while_retry_pending(tmp_path):
    r = Rig(tmp_path, fail_times=99)
    r.gate.clear()
    r.worker.reindex(force=True)
    assert until(lambda: r.holder.status()["next_retry_at"] is not None)
    first = r.holder.status()["next_retry_at"]
    r.worker.reindex(force=True)
    r.worker.wait_idle(10)
    st = r.holder.status()
    assert st["attempts"] == 2 and st["next_retry_at"] == first
    r.gate.set()


def test_rejected_offer_does_not_clear_failure(tmp_path):
    r = Rig(tmp_path, fail_times=99)
    r.gate.clear()
    r.worker.reindex(force=True)
    assert until(lambda: r.holder.status()["attempts"] == 1)
    r.fail_left = 0
    real_offer = r.holder.offer
    r.holder.offer = lambda rt: False                # runtime bị từ chối (RELEASE đổi trong lúc dựng)
    job = r.worker.reindex(force=True)
    r.worker.wait_idle(10)
    assert r.worker.job(job.job_id).state == "done"
    st = r.holder.status()
    assert st["state"] == "degraded" and st["attempts"] == 1 and st["error"]
    r.holder.offer = real_offer
    r.gate.set()


def test_retry_builds_newest_release_snapshot(tmp_path):
    r = Rig(tmp_path, fail_times=1)
    r.gate.clear()
    r.worker.reindex(force=True)
    assert until(lambda: len(r.delays) == 1)
    new2 = r.env.raw.write("upload:y", "An", lambda svc: add_law_b(svc)).snapshot.snapshot_id
    r.releases.point(new2)
    r.gate.set()
    assert until(lambda: r.holder.get().snapshot_id == new2)
    assert r.calls[-1] == new2 and r.holder.status()["state"] == "ok"


def test_release_read_error_is_not_ok(tmp_path):
    r = Rig(tmp_path)
    r.releases.point(r.holder.get().snapshot_id)
    r.releases.current = lambda: (_ for _ in ()).throw(OSError("khóa"))
    st = r.holder.status()
    assert st["state"] == "degraded" and "RELEASE" in st["error"]


def test_failure_cleared_when_state_returns_ok(tmp_path):
    r = Rig(tmp_path)
    r.holder.mark_failure(r.new_sid, "x")
    r.releases.point(r.holder.get().snapshot_id)
    assert r.holder.status()["state"] == "ok"
    r.releases.point(r.new_sid)
    assert r.holder.status()["attempts"] == 0
