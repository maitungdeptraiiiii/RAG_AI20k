"""UI catalog must describe the same published data that chat reads."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from src.api.deps import get_services
from src.api.main import create_app
from tests.unit.tool_fixtures import context


def test_catalog_uses_pinned_documents_and_separates_shared_sources():
    ctx = context()
    ctx.dataset.documents["fx-source"].update(model="VF9", format="markdown", doc_type="manual")
    ctx.dataset.documents["shared"] = ctx.dataset.documents["fx-source"] | {
        "model": None,
        "title": "Chính sách chung",
    }
    app = create_app()
    app.dependency_overrides[get_services] = lambda: SimpleNamespace(
        tools=SimpleNamespace(context=lambda: ctx)
    )
    body = TestClient(app).get("/api/v1/catalog/vehicles").json()
    assert body["snapshot_id"] == ctx.dataset.snapshot_id
    vf9 = next(v for v in body["vehicles"] if v["model"] == "VF 9")
    assert [d["doc_id"] for d in vf9["documents"]] == ["fx-source"]
    assert body["shared_documents"][0]["doc_id"] == "shared"
    # Metadata alone never claims that retrieval has an indexed chunk.
    assert not body["shared_documents"][0]["available"]


def test_catalog_warns_when_no_snapshot_has_been_published():
    ctx = context()
    ctx.dataset = ctx.dataset.model_copy(
        update={"snapshot_id": None, "documents": {}, "chunks": []}
    )
    app = create_app()
    app.dependency_overrides[get_services] = lambda: SimpleNamespace(
        tools=SimpleNamespace(context=lambda: ctx)
    )
    body = TestClient(app).get("/api/v1/catalog/vehicles").json()
    assert body["snapshot_id"] is None and body["warnings"]
    assert all(not v["documents"] for v in body["vehicles"])
