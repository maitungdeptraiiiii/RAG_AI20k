"""User thấy hợp đồng của mình bị luật mới ảnh hưởng: điều luật đổi -> khái niệm neo vào -> điều khoản trong hợp đồng."""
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

OWNERS = {"demo-low": "alice", "demo-high": "bob"}


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    c = build_chain(tmp_path)
    monkeypatch.setattr("rag.watch.pack_change.auto_apply_enabled", lambda: False)
    (c.w05_dir / "replay.json").write_text(c.replay.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(w05_api.CONFIG, "context", lambda: c)
    monkeypatch.setattr(w05_api.CONFIG, "watched", lambda: {K74})
    monkeypatch.setattr(w05_api.CONFIG, "owner_of_contract", OWNERS.get)
    yield c
    use_packs_root(None)


def _as(username, role="user"):
    return TestClient(AsPrincipal(Starlette(routes=w05_api.routes), username, role))


def _apply_law(admin):
    assert admin.post("/api/w05/detect", json={"replay": True}).status_code == 200
    pack = admin.get("/api/w05/items", params={"kind": "pack_change"}).json()[0]
    assert admin.post(f"/api/w05/items/{pack['item_id']}/approve", json={"note": "ok"}).json()["state"] == "published"


def test_before_any_change_user_has_no_impacts(ctx):
    assert _as("alice").get("/api/w05/my-impacts").json() == []


def _cite_salary_clause(ctx):
    """Kết quả soát đã lưu của demo-low trích điều khoản lương (soát thật có bằng chứng từ bước gắn nhãn)."""
    for r in ctx.contracts().get("demo-low").concept_check["result"]["report"]["results"]:
        if r["concept_id"] == "wage.minimum_regional":
            r["evidence"] = [{"uid": "p0.d2", "quote": "Mức lương chính: 5.000.000 đồng/tháng."}]


def test_user_sees_only_own_contract_with_law_concept_clause_chain(ctx):
    _cite_salary_clause(ctx)
    _apply_law(_as("tung", "admin"))
    rows = _as("alice").get("/api/w05/my-impacts").json()
    assert [r["contract_id"] for r in rows] == ["demo-low"]
    row = rows[0]
    assert row["status_label"] and row["filename"]
    concept = row["concepts"][0]
    assert concept["concept_id"] and concept["label"] and concept["label"] != concept["concept_id"]
    law = concept["law_changes"][0]
    assert law["document_key"] and law["document_title"] and law["change_label"]
    assert concept["contract_clauses"] == [{"uid": "p0.d2", "label": "Điều 2",
                                            "quote": "Mức lương chính: 5.000.000 đồng/tháng."}]
    rule = concept["rules"][0]
    assert (rule["before"], rule["after"]) == ("PASS", "FAIL")
    assert rule["law_before"]["min_wage"]["value"] < rule["law_after"]["min_wage"]["value"]
    assert row["status_label"] == "Cần sửa hợp đồng"


def test_without_cited_clause_clause_comes_from_where_the_fact_was_extracted(ctx):
    """Soát chỉ theo rule không có trích dẫn: điều khoản lấy từ nguồn của dữ kiện (thao tác dữ kiện ghi đơn vị gốc)."""
    _apply_law(_as("tung", "admin"))
    concept = _as("alice").get("/api/w05/my-impacts").json()[0]["concepts"][0]
    salary = [c for c in concept["contract_clauses"] if c.get("fact") == "base_salary_vnd"]
    assert salary == [{"uid": "p0.d2", "label": "Điều 2", "fact": "base_salary_vnd",
                       "quote": "Điều 2. Mức lương chính: 5.000.000 đồng/tháng."}]
    assert {f["name"] for f in concept["facts_used"]} >= {"base_salary_vnd"}


def test_admin_sees_every_impacted_contract(ctx):
    admin = _as("tung", "admin")
    _apply_law(admin)
    assert {r["contract_id"] for r in admin.get("/api/w05/my-impacts").json()} >= {"demo-low"}


def test_rollback_clears_user_impacts(ctx):
    admin = _as("tung", "admin")
    _apply_law(admin)
    assert admin.post("/api/w05/releases/r-0001/rollback", json={"reason": "diễn tập"}).status_code == 200
    assert _as("alice").get("/api/w05/my-impacts").json() == []
