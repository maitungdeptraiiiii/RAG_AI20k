"""Đợt 1 Task 6: W05 theo danh tính phiên (qua `server.app`): User chỉ thấy phụ lục / cảnh báo của hợp đồng mình,
Admin xem hết nhưng không sửa phụ lục; `actor` trong audit luôn là người đăng nhập (bỏ giá trị client gửi).

Kho W05 + hợp đồng dựng bằng `build_chain` trong thư mục tạm; hàm nghiệp vụ tốn LLM được thay bằng hàm giả."""
import sys
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "ui"
if str(UI) not in sys.path:
    sys.path.insert(0, str(UI))
import access  # noqa: E402
import contracts_api  # noqa: E402
import server  # noqa: E402
import w05_api  # noqa: E402
from rag.rules.loader import use_packs_root  # noqa: E402
from tests.auth_helpers import TEST_PASSWORD, USERNAMES, login_named, prepare_auth  # noqa: E402
from tests.w05_chain import build_chain  # noqa: E402

ALICE, BOB, ADMIN = "alice", "bob", USERNAMES["admin"]
STEPS = ("outline", "draft", "check")


@pytest.fixture
def world(tmp_path, monkeypatch):
    """`server.app` với W05 bật trên kho tạm: hợp đồng demo-low của alice, demo-high của bob, demo-expired chưa có chủ."""
    chain = build_chain(tmp_path)
    (chain.w05_dir / "replay.json").write_text(chain.replay.read_text(encoding="utf-8"), encoding="utf-8")
    auth_dir = prepare_auth(tmp_path, monkeypatch)
    users = access.UserStore(auth_dir / "users.sqlite")
    users.create(ALICE, TEST_PASSWORD, "user")
    users.create(BOB, TEST_PASSWORD, "user")
    monkeypatch.setattr(w05_api.CONFIG, "context", lambda: chain)
    monkeypatch.setattr(contracts_api, "_store", chain.contracts())
    chain.contracts().get("demo-low").owner_id = ALICE
    chain.contracts().get("demo-high").owner_id = BOB
    ws = chain.ws
    made = {
        "alice_app": ws.create("amendment", "brief", "Phụ lục của alice", {}, actor="system", contract_id="demo-low"),
        "bob_app": ws.create("amendment", "brief", "Phụ lục của bob", {}, actor="system", contract_id="demo-high"),
        "orphan_app": ws.create("amendment", "brief", "Phụ lục chưa có chủ", {}, actor="system",
                                contract_id="demo-expired"),
        "law": ws.create("law_change", "detected", "Văn bản mới", {}, actor="system"),
    }
    ws.add_alert("r-0001", "demo-low", "wage.minimum_regional/r1", "warn", "Lương thấp hơn mức mới", None)
    ws.add_alert("r-0001", "demo-high", "wage.minimum_regional/r1", "warn", "Lương thấp hơn mức mới", None)
    clients = {"alice": login_named(server.app, ALICE), "bob": login_named(server.app, BOB),
               "admin": login_named(server.app, ADMIN)}
    yield type("World", (), {"chain": chain, "items": made, "c": clients})
    use_packs_root(None)


def _ids(rows):
    return [r["item_id"] for r in rows]


def test_actor_in_audit_is_session_user_not_body(world, monkeypatch):
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")                       # mục bị giữ: Admin áp dụng tay
    admin = world.c["admin"]
    detected = admin.post("/api/w05/detect", json={"actor": "giả", "replay": True})
    assert detected.status_code == 200
    (law_id,) = detected.json()["new_items"]
    seen = admin.get(f"/api/w05/items/{law_id}").json()["item"]
    r = admin.post(f"/api/w05/items/{law_id}/approve", json={"actor": "giả", "note": "ok", "digest": seen["payload"]["digest"],
                                                              "content_version": seen["content_version"]})
    assert r.status_code == 200 and r.json()["state"] == "applied", r.text
    actors = {a["actor"] for a in admin.get(f"/api/w05/items/{law_id}").json()["audit"]}
    assert ADMIN in actors and "giả" not in actors


def test_user_actor_in_audit_is_session_user_not_body(world, monkeypatch):
    seen = []

    def fake_outline(ctx, item_id, *, actor):
        seen.append(actor)
        return ctx.ws.get(item_id)
    monkeypatch.setattr("rag.watch.appendix.propose_outline", fake_outline)
    iid = world.items["alice_app"].item_id
    assert world.c["alice"].post(f"/api/w05/items/{iid}/outline", json={"actor": "giả"}).status_code == 200
    assert seen == [ALICE]


def test_user_lists_only_own_amendments(world):
    rows = world.c["alice"].get("/api/w05/items").json()
    assert _ids(rows) == [world.items["alice_app"].item_id]
    assert _ids(world.c["bob"].get("/api/w05/items").json()) == [world.items["bob_app"].item_id]
    # bộ lọc loại không mở thêm: alice xin law_change thì không thấy gì
    assert world.c["alice"].get("/api/w05/items", params={"kind": "law_change"}).json() == []


def test_admin_lists_everything(world):
    rows = world.c["admin"].get("/api/w05/items").json()
    assert set(_ids(rows)) == {i.item_id for i in world.items.values()}


def test_user_cannot_read_or_touch_law_change_item(world):
    iid = world.items["law"].item_id
    alice = world.c["alice"]
    assert alice.get(f"/api/w05/items/{iid}").status_code == 404
    for path in ("edit", "approve", "reject", "answer", "outline", "draft", "check", "publish"):
        assert alice.post(f"/api/w05/items/{iid}/{path}", json={}).status_code == 404, path
    assert alice.get(f"/api/w05/items/{iid}/download").status_code == 404


def test_user_runs_outline_draft_check_publish_on_own_amendment(world, monkeypatch):
    calls = []

    def fake(name):
        def run(ctx_or_ws, item_id, **kw):
            calls.append((name, item_id, kw.get("actor")))
            ws = getattr(ctx_or_ws, "ws", ctx_or_ws)
            return ws.get(item_id)
        return run
    for name, target in (("outline", "propose_outline"), ("draft", "write_draft"), ("check", "check_draft"),
                         ("publish", "publish_amendment")):
        monkeypatch.setattr(f"rag.watch.appendix.{target}", fake(name))
    iid = world.items["alice_app"].item_id
    for step in (*STEPS, "publish"):
        r = world.c["alice"].post(f"/api/w05/items/{iid}/{step}", json={})
        assert r.status_code == 200, (step, r.text)
        assert r.json()["item_id"] == iid
    assert calls == [(s, iid, ALICE) for s in (*STEPS, "publish")]
    assert world.c["alice"].get(f"/api/w05/items/{iid}").status_code == 200


def test_user_cannot_touch_other_users_amendment(world, monkeypatch):
    monkeypatch.setattr("rag.watch.appendix.propose_outline",
                        lambda *a, **k: pytest.fail("không được chạy cho người không phải chủ"))
    bob_item = world.items["bob_app"].item_id
    alice = world.c["alice"]
    assert alice.get(f"/api/w05/items/{bob_item}").status_code == 404
    assert alice.get(f"/api/w05/items/{bob_item}/download").status_code == 404
    for path in ("edit", "approve", "reject", "answer", *STEPS, "publish"):
        assert alice.post(f"/api/w05/items/{bob_item}/{path}", json={}).status_code == 404, path
    # phụ lục của hợp đồng chưa có chủ cũng không hiện cho User nào
    orphan = world.items["orphan_app"].item_id
    assert alice.get(f"/api/w05/items/{orphan}").status_code == 404
    # lỗi 404 giống hệt mục không tồn tại
    assert alice.get(f"/api/w05/items/{bob_item}").json() == alice.get("/api/w05/items/amendment-9999").json()


def test_admin_cannot_mutate_amendment_but_can_read(world):
    iid = world.items["alice_app"].item_id
    admin = world.c["admin"]
    assert admin.get(f"/api/w05/items/{iid}").status_code == 200
    for path in ("outline", "draft", "check", "publish", "edit", "approve", "reject", "answer"):
        assert admin.post(f"/api/w05/items/{iid}/{path}", json={"note": "x", "reason": "x"}).status_code == 403, path
    assert world.chain.ws.get(iid).state == "brief"                      # không có gì thay đổi


def test_user_cannot_detect_rollback_reprocess_monitor_releases(world):
    alice = world.c["alice"]
    assert alice.post("/api/w05/detect", json={"replay": True}).status_code == 403
    assert alice.post("/api/w05/releases/r-0001/rollback", json={"reason": "x"}).status_code == 403
    assert alice.post("/api/w05/releases/r-0001/reprocess", json={}).status_code == 403
    assert alice.get("/api/w05/monitor").status_code == 403
    assert alice.get("/api/w05/releases").status_code == 403


def test_user_alerts_filtered_to_own_contracts(world):
    alice, bob, admin = world.c["alice"], world.c["bob"], world.c["admin"]
    assert {a["contract_id"] for a in alice.get("/api/w05/alerts").json()} == {"demo-low"}
    assert {a["contract_id"] for a in bob.get("/api/w05/alerts").json()} == {"demo-high"}
    # xin đích danh hợp đồng của người khác: rỗng, không 404
    r = alice.get("/api/w05/alerts", params={"contract_id": "demo-high"})
    assert r.status_code == 200 and r.json() == []
    r = alice.get("/api/w05/alerts", params={"contract_id": "khong-co"})
    assert r.status_code == 200 and r.json() == []
    assert [a["contract_id"] for a in alice.get("/api/w05/alerts", params={"contract_id": "demo-low"}).json()] == ["demo-low"]
    # Admin thấy tất cả, trường như cũ (không kèm dữ kiện hợp đồng)
    rows = admin.get("/api/w05/alerts").json()
    assert {a["contract_id"] for a in rows} == {"demo-low", "demo-high"}
    assert set(rows[0]) == {"alert_id", "release_id", "contract_id", "rule_key", "level", "message", "item_id",
                            "created_at", "closed_at", "closed_by"}


def test_admin_closes_alert_user_cannot(world):
    alert_id = world.c["admin"].get("/api/w05/alerts").json()[0]["alert_id"]
    assert world.c["alice"].post(f"/api/w05/alerts/{alert_id}/close", json={}).status_code == 403
    assert world.c["admin"].post(f"/api/w05/alerts/{alert_id}/close", json={"actor": "giả"}).status_code == 200
    closed = [a for a in world.chain.ws.alerts(open_only=False) if a["alert_id"] == alert_id][0]
    assert closed["closed_by"] == ADMIN


def test_unknown_item_is_404_for_both_roles(world):
    for who in ("alice", "admin"):
        assert world.c[who].get("/api/w05/items/amendment-9999").status_code == 404, who
        assert world.c[who].post("/api/w05/items/amendment-9999/approve", json={"note": "x"}).status_code == 404, who


def test_item_owner_resolver_contract(world):
    owned = w05_api.item_owner(world.items["alice_app"].item_id)
    assert owned == access.Owned(ALICE, "amendment")
    assert w05_api.item_owner(world.items["law"].item_id) == access.Owned(None, "law_change")
    assert w05_api.item_owner(world.items["orphan_app"].item_id) == access.Owned(None, "amendment")
    with pytest.raises(KeyError):
        w05_api.item_owner("amendment-9999")


def _impact(world, cid):
    return world.chain.ws.create("impact", "missing_facts", "Ảnh hưởng", {"touches": [], "check_day": "2026-01-01"},
                                 actor="system", contract_id=cid).item_id


def test_contract_owner_reads_own_impact_and_may_answer_but_not_other_actions(world):
    iid = _impact(world, "demo-low")
    alice = world.c["alice"]
    assert alice.get(f"/api/w05/items/{iid}").status_code == 200
    for path in ("approve", "reject", "edit", "outline", "publish"):
        assert alice.post(f"/api/w05/items/{iid}/{path}", json={}).status_code == 404, path
    # thiếu câu trả lời: tới handler (400), không bị cổng chặn
    assert alice.post(f"/api/w05/items/{iid}/answer", json={}).status_code == 400


def test_user_cannot_answer_other_users_impact(world):
    iid = _impact(world, "demo-high")
    assert world.c["alice"].get(f"/api/w05/items/{iid}").status_code == 404
    assert world.c["alice"].post(f"/api/w05/items/{iid}/answer", json={"answers": {"wage_region": "I"}}).status_code == 404


def test_admin_cannot_answer_facts_of_users_contract(world):
    iid = _impact(world, "demo-low")
    r = world.c["admin"].post(f"/api/w05/items/{iid}/answer", json={"answers": {"wage_region": "I"}})
    assert r.status_code == 403
    assert world.c["admin"].get(f"/api/w05/items/{iid}").status_code == 200
