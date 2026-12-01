"""W05 Task 12: CLI `python -m rag.watch`."""
import json

import pytest

from rag.rules.loader import use_packs_root
from rag.watch import __main__ as cli
from tests.w05_chain import build_chain


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.delenv("W_AUTO_MAX_OPS", raising=False)


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    c = build_chain(tmp_path)
    # Đề xuất gói giữ `proposed` (tự áp dụng gói do test_watch_chain / test_w05_api kiểm).
    monkeypatch.setattr("rag.watch.pack_change.auto_apply_enabled", lambda: False)
    monkeypatch.setattr(cli, "_context", lambda: c)
    monkeypatch.setenv("USERNAME", "tung")
    yield c
    use_packs_root(None)


def run(capsys, *argv) -> dict | list:
    assert cli.main(list(argv)) == 0
    return json.loads(capsys.readouterr().out)


def test_detect_replay_then_items(ctx, capsys):
    out = run(capsys, "detect", "--replay", str(ctx.replay))
    assert len(out["new_items"]) == 1
    assert out["applied"] == out["new_items"] and out["held"] == []
    items = run(capsys, "items", "--kind", "law_change")
    assert [i["state"] for i in items] == ["applied"]


def test_loop_runs_given_iterations(ctx, capsys):
    out = run(capsys, "loop", "--every", "0", "--iterations", "2", "--replay", str(ctx.replay))
    assert [len(r["new_items"]) for r in out] == [1, 0]           # lần 2 không tạo trùng
    assert len(ctx.ws.runs()) == 2


def test_approve_held_requires_digest(ctx, capsys, monkeypatch):
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    out = run(capsys, "detect", "--replay", str(ctx.replay))
    (law,) = out["held"]
    assert out["applied"] == []
    assert cli.main(["approve", law, "--note", "ok"]) == 1
    assert "Cần digest của bản đã xem" in capsys.readouterr().out
    digest = run(capsys, "show", law)["item"]["payload"]["digest"]
    it = run(capsys, "approve", law, "--note", "ok", "--digest", digest)
    assert it["state"] == "applied" and it["payload"]["applied_by"] == {"actor": "tung", "note": "ok"}
    assert [r["release_id"] for r in run(capsys, "releases")] == ["r-0001", "r-0002"]


def test_reject_held_law_item(ctx, capsys, monkeypatch):
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    (law,) = run(capsys, "loop", "--every", "0", "--iterations", "1", "--replay", str(ctx.replay))[0]["held"]
    assert run(capsys, "reject", law, "--reason", "ngoài phạm vi")["state"] == "rejected"
    assert [r["release_id"] for r in run(capsys, "releases")] == ["r-0001"]


def test_approve_reject_and_releases(ctx, capsys):
    run(capsys, "detect", "--replay", str(ctx.replay))
    pack = ctx.ws.list(kind="pack_change")[0].item_id
    assert run(capsys, "reject", pack, "--reason", "sẽ sửa tay")["state"] == "rejected"
    rels = run(capsys, "releases")
    assert [r["release_id"] for r in rels] == ["r-0001", "r-0002"]
    assert run(capsys, "monitor")["queue"]["pack_change"]["count"] == 0


def test_rollback_exit_code_reflects_probes(ctx, capsys):
    run(capsys, "detect", "--replay", str(ctx.replay))
    out = run(capsys, "rollback", "r-0001", "--reason", "diễn tập")
    assert out["probes"]["passed"] and out["release"]["rolled_back_to"] == "r-0001"


def test_unknown_item_is_error(ctx, capsys):
    assert cli.main(["approve", "law_change-9999", "--note", "x"]) == 1
    assert "law_change-9999" in capsys.readouterr().out


def test_help_on_cp1252_console(monkeypatch):
    import io
    import sys
    buf = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(buf, encoding="cp1252"))
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    sys.stdout.flush()
    assert "kiểm nguồn" in buf.getvalue().decode("utf-8")


def test_reprocess_current_release(ctx, capsys):
    """Review I5: chạy lại bước nối chuỗi cho bản phát hành hiện hành."""
    run(capsys, "detect", "--replay", str(ctx.replay))
    out = run(capsys, "reprocess", "r-0002")
    assert "moved" in out
    assert cli.main(["reprocess", "r-0001"]) == 1                 # không phải bản hiện hành
