"""Test API v1 chạy trên service giả (USE_FAKES), không cần DB hay API key."""

import pytest
from fastapi.testclient import TestClient

from src.api import deps
from src.api.main import create_app
from src.core.config import get_settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("USE_FAKES", "1")
    get_settings.cache_clear()
    deps._services.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()
    deps._services.cache_clear()


def test_health(client):
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_documents(client):
    docs = client.get("/api/v1/documents").json()
    assert {d["doc_id"] for d in docs} >= {"fx-vf8-2024-manual-vi"}


def test_search_returns_each_method_separately(client):
    r = client.post("/api/v1/search", json={"query": "đèn áp suất lốp màu vàng"})
    assert r.status_code == 200
    body = r.json()
    assert set(body["results"]) == {"bm25", "dense", "hybrid_rrf"}
    for method, hits in body["results"].items():
        assert hits, method
        assert [h["rank"] for h in hits] == list(range(1, len(hits) + 1))
        assert all(h["method"] == method for h in hits)


def test_ingest_markdown_then_duplicate(client):
    files = {"file": ("note.md", "# Bảo dưỡng\nThay dầu mỗi 12000 km.".encode(), "text/markdown")}
    first = client.post("/api/v1/ingest", files=files, data={"doc_type": "faq"}).json()
    assert first["status"] == "indexed" and first["num_chunks"] == 1
    files = {"file": ("note.md", "# Bảo dưỡng\nThay dầu mỗi 12000 km.".encode(), "text/markdown")}
    second = client.post("/api/v1/ingest", files=files, data={"doc_type": "faq"}).json()
    assert second["status"] == "duplicate" and second["num_chunks"] == 0


def test_ingest_unsupported_format(client):
    files = {"file": ("a.txt", b"x", "text/plain")}
    r = client.post("/api/v1/ingest", files=files, data={"doc_type": "faq"})
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_format"


def test_search_applies_model_and_year_filters(client):
    body = client.post(
        "/api/v1/search",
        json={
            "query": "Cách bật chế độ giữ phanh tự động?",
            "filters": {"model": "VF 9", "model_year": 2024},
        },
    ).json()
    assert all(not hits for hits in body["results"].values())


def test_agent_chat(client):
    r = client.post(
        "/api/v1/agent/chat",
        json={
            "question": "Áp suất lốp bao nhiêu?",
            "history": [{"role": "user", "content": "Xe của tôi là VF 8"}],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["behavior"] in {"answer", "clarify", "abstain"}
    assert {"figures", "steps", "stop_reason", "session_id", "request_id"} <= set(body)


def test_agent_chat_rejects_empty_question(client):
    r = client.post("/api/v1/agent/chat", json={"question": ""})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_figure_image_not_found(client):
    r = client.get("/api/v1/figures/image", params={"doc_id": "x", "figure_id": "y"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_feedback_upserts_per_trace_masks_comment_and_404_without_trace(client):
    store = deps.get_services().tools.store
    store.record_trace("t-1", {"endpoint": "/agent/chat"})
    r = client.post("/api/v1/feedback", json={"trace_id": "t-1", "rating": 1})
    assert r.status_code == 200 and r.json()["saved"] is True
    r = client.post(
        "/api/v1/feedback",
        json={"trace_id": "t-1", "rating": -1, "comment": "Sai giá, gọi tôi 0901234567"},
    )
    assert r.status_code == 200
    assert store.feedback == {"t-1": {"rating": -1, "comment": "Sai giá, gọi tôi <PHONE>"}}
    for body, status in (
        ({"trace_id": "nope", "rating": 1}, 404),
        ({"trace_id": "t-1", "rating": 0}, 422),
        ({"trace_id": "t-1", "rating": -1, "comment": "x" * 1001}, 422),
    ):
        assert client.post("/api/v1/feedback", json=body).status_code == status


def _sse_events(text):
    import json

    out = []
    for block in text.strip().split("\n\n"):
        kind, data = block.split("\n", 1)
        out.append((kind.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def test_agent_chat_stream_sends_status_then_final_response(client):
    from src.api.schemas import AgentChatResponse

    with client.stream("POST", "/api/v1/agent/chat/stream", json={"question": "Áp suất lốp?"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        events = _sse_events(r.read().decode())
    assert [k for k, _ in events] == ["status", "status", "final"]
    assert events[0][1]["status"] == "started" and events[1][1]["tool"] == "search_docs"
    final = AgentChatResponse.model_validate(events[-1][1])
    assert final.trace_id and final.behavior in {"answer", "clarify", "abstain"}


def test_agent_chat_stream_error_event_hides_details(client, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret provider message")

    monkeypatch.setattr(deps.get_services().agent, "answer", boom)
    r = client.post("/api/v1/agent/chat/stream", json={"question": "q"})
    events = _sse_events(r.text)
    assert events[-1][0] == "error" and "secret" not in r.text
