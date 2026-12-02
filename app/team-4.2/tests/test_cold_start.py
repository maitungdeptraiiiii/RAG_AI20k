"""Khởi động lạnh (chưa có vector): runtime đầu không dựng đồng bộ trong request, không giữ khóa."""
import sys
import threading
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "ui"
if str(UI) not in sys.path:
    sys.path.insert(0, str(UI))
import legal_api  # noqa: E402
import server  # noqa: E402
from tests.test_entrypoints_gateway import _env  # noqa: E402,F401
from tests.test_legal_upload_api import _client  # noqa: E402


def test_first_runtime_is_built_off_request_and_does_not_hold_lock(tmp_path, monkeypatch):
    gate, started = threading.Event(), threading.Event()
    real = {}

    def slow(snapshots):
        make = real["make"](snapshots)

        def make_runtime(sid):
            started.set()
            assert gate.wait(30)
            return make(sid)
        return make_runtime

    client = _client(tmp_path, monkeypatch)
    try:
        legal_api.reset()
        real["make"] = legal_api.CONFIG.make_runtime_for
        monkeypatch.setattr(legal_api.CONFIG, "make_runtime_for", slow)
        backend = legal_api.get_backend()
        holder, worker = backend.runtime()            # trả ngay dù việc dựng còn treo
        assert holder.get() is None and holder.status()["state"] == "unavailable"
        assert started.wait(30)
        assert backend._rt_lock.acquire(timeout=1)    # không bị giữ trong lúc dựng
        backend._rt_lock.release()
        assert backend.status()["index_status"]["state"] == "unavailable"
        gate.set()
        assert worker.wait_idle(120) and holder.get() is not None
    finally:
        gate.set()
        legal_api.reset()


def test_chat_before_index_ready_returns_not_ready(tmp_path, monkeypatch):
    gate = threading.Event()
    real = {}

    def slow(snapshots):
        make = real["make"](snapshots)
        return lambda sid: (gate.wait(30), make(sid))[1]

    client = _client(tmp_path, monkeypatch)
    try:
        legal_api.reset()
        real["make"] = legal_api.CONFIG.make_runtime_for
        monkeypatch.setattr(legal_api.CONFIG, "make_runtime_for", slow)
        with server.lease_temporal_qa() as qa:
            assert qa is None                         # holder rỗng, không dựng đồng bộ trong request chat
        with pytest.raises(server.LegalStoreNotReady) as e:
            server._sync_chat("Điều kiện làm chủ đầu tư?", None, None)
        assert "chưa sẵn sàng" in str(e.value) and "Error" not in str(e.value)
        assert legal_api.get_backend().status()["index_status"]["state"] == "unavailable"
    finally:
        gate.set()
        legal_api.reset()
