"""Tài liệu thường chỉ vào Think của User khi Admin đánh dấu "dùng cho User"; /api/info của User không lộ kho."""

import importlib.util
import json
import logging
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from tests.auth_helpers import USERNAMES, login_client, login_named

from rag.ingest.user_docs import UserVisibleDocs
from rag.schema import Chunk

UI = Path(__file__).resolve().parents[1] / "ui" / "server.py"


def _chunk(doc_id: str, source: str) -> Chunk:
    return Chunk(f"{doc_id}:0", doc_id, source, None, None, None, f"Nội dung của {source}")


CHUNKS = {c.chunk_id: c for c in (_chunk("d1", "noi_quy.txt"), _chunk("d2", "quy_trinh.txt"),
                                  _chunk("law", "bo_luat_cu.txt"))}
LEGACY = {"bo_luat_cu.txt": object()}                 # bộ luật đã chuyển sang kho có phiên bản: không bao giờ là "tài liệu thường"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("team42_server_user_docs", UI)
    server = importlib.util.module_from_spec(spec)
    sys.modules["team42_server_user_docs"] = server
    spec.loader.exec_module(server)

    docs = [SimpleNamespace(doc_id=c.doc_id, source=c.source, n_chunks=1) for c in CHUNKS.values()]
    pipeline = SimpleNamespace(store=SimpleNamespace(docs=lambda: docs),
                               retriever=SimpleNamespace(chunks=CHUNKS, retrieve=lambda q, k: SimpleNamespace(hits=[])))
    settings = SimpleNamespace(
        data_dir=tmp_path / "data", llm_model="m", embed_model="e", embed_dim=8, rerank_backend="none", advanced=None,
        decomp_enabled=False, listwise_enabled=False, listwise_model="l", condense_model="c", context_min_p=0.1,
        top_k=5, ocr_engine="none", ocr_model="o")
    monkeypatch.setattr(server, "get_pipeline", lambda: (pipeline, settings))
    monkeypatch.setattr(server, "get_agent_pipeline", lambda: SimpleNamespace(baseline=None, config=None))
    monkeypatch.setattr(server, "_legacy_map", lambda: LEGACY)
    monkeypatch.setattr(server, "_legal_store", lambda: None)

    @contextmanager
    def lease():
        yield object()
    monkeypatch.setattr(server, "_lease_legal_runtime", lease)

    seen = []

    def spy(baseline, config, rt, chunks, hits, query, history, *, anchor, mask_state, stream=False):
        seen.append(set(chunks))
        return iter([{"type": "done", "answer": "ok"}]) if stream else {"answer": "ok"}

    import rag.contracts.agent_view as agent_view
    monkeypatch.setattr(agent_view, "run_store_agent", spy)

    admin = login_client(server.app, "admin", tmp_path, monkeypatch)
    user = login_named(server.app, USERNAMES["user"])
    return SimpleNamespace(server=server, admin=admin, user=user, seen=seen, tmp=tmp_path)


def _think(client, stream=False):
    r = client.post("/api/chat", json={"query": "Hỏi gì đó?", "think": True, "stream": stream})
    assert r.status_code == 200, r.text
    return r


# --- /api/info ---------------------------------------------------------------------------------

def test_user_info_hides_docs_and_settings(env):
    r = env.user.get("/api/info")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"status", "legal_docs", "legal_total", "legal_ready"}
    assert body["status"] == "ready"


def test_admin_info_has_docs_flags(env):
    assert env.admin.post("/api/admin/docs/d2/user-visible", json={"visible": True}).status_code == 200
    body = env.admin.get("/api/info").json()
    assert {"docs", "total_chunks", "settings", "legal_docs"} <= set(body)
    flags = {d["doc_id"]: d["user_visible"] for d in body["docs"]}
    assert flags == {"d1": False, "d2": True}                  # bộ luật cũ (legacy_map) không phải tài liệu thường


# --- Think ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("stream", [False, True])
def test_think_for_user_excludes_unmarked_docs(env, stream):
    _think(env.user, stream)
    assert env.seen == [set()]                                  # chưa đánh dấu gì: User không có tài liệu thường
    _think(env.admin, stream)
    assert env.seen[-1] == {"d1:0", "d2:0"}                     # Admin thấy mọi tài liệu thường (trừ bộ luật cũ)
    r = env.admin.post("/api/admin/docs/d2/user-visible", json={"visible": True})
    assert r.status_code == 200 and r.json() == {"doc_id": "d2", "visible": True}
    _think(env.user, stream)
    assert env.seen[-1] == {"d2:0"}                             # đúng tài liệu đã đánh dấu
    env.admin.post("/api/admin/docs/d2/user-visible", json={"visible": False})
    _think(env.user, stream)
    assert env.seen[-1] == set()


def test_mark_requires_admin(env):
    r = env.user.post("/api/admin/docs/d1/user-visible", json={"visible": True})
    assert r.status_code == 403
    assert env.admin.get("/api/info").json()["docs"][0]["user_visible"] is False


def test_mark_unknown_doc_404(env):
    r = env.admin.post("/api/admin/docs/khong-co/user-visible", json={"visible": True})
    assert r.status_code == 404 and "error" in r.json()
    r = env.admin.post("/api/admin/docs/law/user-visible", json={"visible": True})     # bộ luật cũ không thuộc kho thường
    assert r.status_code == 404


@pytest.mark.parametrize("body", [{}, {"visible": "true"}, {"visible": 1}, {"visible": None}, [], "x"])
def test_mark_rejects_non_boolean(env, body):
    r = env.admin.post("/api/admin/docs/d1/user-visible", json=body)
    assert r.status_code == 400 and "error" in r.json()


def test_mark_with_invalid_json_is_400(env):
    r = env.admin.post("/api/admin/docs/d1/user-visible", content=b"{khong phai json",
                       headers={"Content-Type": "application/json"})
    assert r.status_code == 400


# --- lưu trữ ---------------------------------------------------------------------------------------

def test_visible_docs_persist_roundtrip(tmp_path):
    path = tmp_path / "auth" / "user_visible_docs.json"
    docs = UserVisibleDocs(path)
    assert docs.visible_ids() == frozenset() and not docs.is_visible("a")
    docs.set_visible("a", True)
    docs.set_visible("b", True)
    docs.set_visible("b", False)
    docs.set_visible("b", False)                                # bỏ đánh dấu hai lần: không lỗi
    again = UserVisibleDocs(path)                               # đọc lại từ đĩa
    assert again.visible_ids() == frozenset({"a"}) and again.is_visible("a") and not again.is_visible("b")
    assert json.loads(path.read_text(encoding="utf-8")) == ["a"]
    assert [p.name for p in path.parent.iterdir()] == [path.name]       # không để file tạm


@pytest.mark.parametrize("content", ["{khong phai json", "{\"a\": 1}", "\"a\"", ""])
def test_corrupt_visible_docs_file_is_empty_and_logged(tmp_path, caplog, content):
    path = tmp_path / "user_visible_docs.json"
    path.write_text(content, encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert UserVisibleDocs(path).visible_ids() == frozenset()
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    docs = UserVisibleDocs(path)
    docs.set_visible("a", True)                                 # ghi lại được sau khi file hỏng
    assert UserVisibleDocs(path).visible_ids() == frozenset({"a"})
