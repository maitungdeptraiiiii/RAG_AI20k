"""W05 Task 12: CLI `python -m rag.watch`."""
import json

import pytest

from rag.rules.loader import use_packs_root
from rag.watch import __main__ as cli
from tests.w05_chain import build_chain


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    c = build_chain(tmp_path)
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
    items = run(capsys, "items", "--kind", "law_change")
    assert [i["state"] for i in items] == ["detected"]


def test_loop_runs_given_iterations(ctx, capsys):
    out = run(capsys, "loop", "--every", "0", "--iterations", "2", "--replay", str(ctx.replay))
    assert [len(r["new_items"]) for r in out] == [1, 0]           # lần 2 không tạo trùng
    assert len(ctx.ws.runs()) == 2


def test_approve_reject_and_releases(ctx, capsys):
    run(capsys, "detect", "--replay", str(ctx.replay))
    law = ctx.ws.list(kind="law_change")[0].item_id
    assert run(capsys, "approve", law, "--note", "ok")["state"] == "published"
    pack = ctx.ws.list(kind="pack_change")[0].item_id
    assert run(capsys, "reject", pack, "--reason", "sẽ sửa tay")["state"] == "rejected"
    rels = run(capsys, "releases")
    assert [r["release_id"] for r in rels] == ["r-0001", "r-0002"]
    assert run(capsys, "monitor")["queue"]["pack_change"]["count"] == 0


def test_rollback_exit_code_reflects_probes(ctx, capsys):
    run(capsys, "detect", "--replay", str(ctx.replay))
    run(capsys, "approve", ctx.ws.list(kind="law_change")[0].item_id, "--note", "ok")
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
    run(capsys, "approve", ctx.ws.list(kind="law_change")[0].item_id, "--note", "ok")
    out = run(capsys, "reprocess", "r-0002")
    assert "moved" in out
    assert cli.main(["reprocess", "r-0001"]) == 1                 # không phải bản hiện hành
