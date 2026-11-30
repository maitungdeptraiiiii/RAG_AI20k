"""ui/server.py — địa chỉ nghe đọc từ HOST / PORT (chạy trong Docker cần 0.0.0.0)."""
import importlib.util
import sys
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui" / "server.py"


def _server():
    spec = importlib.util.spec_from_file_location("team42_server", UI)
    server = importlib.util.module_from_spec(spec)
    sys.modules["team42_server"] = server
    spec.loader.exec_module(server)
    return server


def test_bind_address_defaults_to_localhost_8501():
    assert _server().bind_address({}) == ("127.0.0.1", 8501)


def test_bind_address_reads_host_and_port():
    assert _server().bind_address({"HOST": "0.0.0.0", "PORT": "9000"}) == ("0.0.0.0", 9000)
