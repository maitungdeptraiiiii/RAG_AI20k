"""Tests for request payloads sent by the Streamlit API client."""

import json

import httpx

from ui.client import ApiClient


def test_chat_sends_vehicle_filters():
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"behavior": "abstain"})

    client = ApiClient("http://test", transport=httpx.MockTransport(handle))
    client.chat("câu hỏi", "hybrid_rrf", 5, None, "VF 8", 2024)

    assert len(requests) == 1
    assert json.loads(requests[0].content) == {
        "question": "câu hỏi",
        "method": "hybrid_rrf",
        "top_k": 5,
        "filters": {"model": "VF 8", "model_year": 2024},
    }


def test_agent_session_history_and_contact_use_separate_requests():
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    client = ApiClient("http://test", transport=httpx.MockTransport(handle))
    client.chat(
        "Tra xe",
        "bm25",
        5,
        None,
        session_id="session",
        request_id="request",
        history=[{"role": "user", "content": "VF9"}],
    )
    client.set_contact("rv-test", "secret-token", {"name": "Fixture", "phone": "0912345678"})
    chat = json.loads(requests[0].content)
    assert chat["session_id"] == "session" and chat["request_id"] == "request"
    assert chat["history"][0]["content"] == "VF9"
    assert "0912345678" not in requests[0].content.decode()
    assert requests[1].headers["X-Contact-Token"] == "secret-token"
    assert requests[1].url.path == "/reviews/rv-test/contact"
