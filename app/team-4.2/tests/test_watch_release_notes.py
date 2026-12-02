"""Xem bản phát hành: so với bản trước nó thêm / sửa / bãi bỏ gì (luật, gói luật), nguồn ở đâu; chỉ số hợp đồng."""
import sys
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))
import w05_api  # noqa: E402
from rag.rules.loader import use_packs_root  # noqa: E402
from tests.auth_helpers import AsPrincipal  # noqa: E402
from tests.w05_chain import K74, build_chain  # noqa: E402


@pytest.fixture
def admin(tmp_path, monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    c = build_chain(tmp_path)
    monkeypatch.setattr("rag.watch.pack_change.auto_apply_enabled", lambda: False)
    (c.w05_dir / "replay.json").write_text(c.replay.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(w05_api.CONFIG, "context", lambda: c)
    monkeypatch.setattr(w05_api.CONFIG, "watched", lambda: {K74})
    client = TestClient(AsPrincipal(Starlette(routes=w05_api.routes), "tung", "admin"))
    assert client.post("/api/w05/detect", json={"replay": True}).status_code == 200
    pack = client.get("/api/w05/items", params={"kind": "pack_change"}).json()[0]
    assert client.post(f"/api/w05/items/{pack['item_id']}/approve", json={"note": "ok"}).status_code == 200
    yield client
    use_packs_root(None)


def _changes(client, rid):
    r = client.get(f"/api/w05/releases/{rid}/changes")
    assert r.status_code == 200, r.text
    return r.json()


def test_bootstrap_release_has_no_parent(admin):
    out = _changes(admin, "r-0001")
    assert out["kind"] == "bootstrap" and out["parent"] is None


def test_law_release_lists_new_document_relations_provisions_and_source(admin):
    out = _changes(admin, "r-0002")
    assert out["kind"] == "law" and out["parent"]["release_id"] == "r-0001"
    law = out["law"]
    assert "293/2025" in law["title"] and law["source"]["name"] == "vbpl.vn"
    rel = law["relations"][0]
    assert rel["relation"] == "THAY_THE" and rel["label"] and "74/2024" in rel["target_title"]
    assert law["provisions"]["added"] > 0 and law["provisions"]["items"][0]["label"].startswith("Điều")
    assert any(op["type"] == "REPEAL_DOCUMENT" and op["label"] for op in law["operations"])
    assert [g["gate"] for g in law["gates"]] and all("ok" in g for g in law["gates"])
    assert isinstance(out["contracts_affected"], int) and out["contracts_affected"] >= 1


def test_law_release_does_not_name_any_contract(admin):
    text = admin.get("/api/w05/releases/r-0002/changes").text
    assert "demo-low" not in text and "filename" not in text


def test_pack_release_shows_old_and_new_values(admin):
    out = _changes(admin, "r-0003")
    assert out["kind"] == "pack"
    pack = out["pack"]
    assert pack["pack_id"] == "labor" and pack["concept_label"] and pack["effective_from"] == "2026-01-01"
    assert pack["values_before"]["I"] == 4960000 and pack["values_after"]["I"] == 5310000
    assert any(p["pack_id"] == "labor" for p in out["packs_changed"])


def test_rollback_release_names_target(admin):
    assert admin.post("/api/w05/releases/r-0001/rollback", json={"reason": "diễn tập"}).status_code == 200
    out = _changes(admin, "r-0004")
    assert out["kind"] == "rollback" and out["rolled_back_to"] == "r-0001"


def test_unknown_release_is_404(admin):
    assert admin.get("/api/w05/releases/r-9999/changes").status_code == 404
