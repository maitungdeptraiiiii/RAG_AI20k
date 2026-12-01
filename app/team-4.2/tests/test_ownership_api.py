"""Đợt 1 Task 5: hợp đồng, hồ sơ, phiên bản và chat kiểm chủ sở hữu (qua `server.app`, LLM / đồ thị giả).

Hai User `alice`, `bob` và một Admin; hợp đồng của alice không thể đọc / sửa / hỏi bởi bob hay Admin.
"""
import json
import logging
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

UI = Path(__file__).resolve().parents[1] / "ui"
if str(UI) not in sys.path:
    sys.path.insert(0, str(UI))
import access  # noqa: E402
import contract_dossier  # noqa: E402
import contract_studio as studio  # noqa: E402
import contract_versions as versions_api  # noqa: E402
import contracts_api  # noqa: E402
import server  # noqa: E402
from tests.auth_helpers import AsPrincipal, TEST_PASSWORD, login_named, prepare_auth  # noqa: E402
from tests.test_contract_versions_api import OTHER, VersionLLM, add, analyzed, prepare  # noqa: E402
from tests.test_contracts_api import DEMO, StageLLM, runtime  # noqa: E402,F401 — fixture

ALICE, BOB, ADMIN = "alice", "bob", "quan-tri"


def _sse(response):
    assert response.status_code == 200, response.text
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def _configure(monkeypatch, tmp_path, runtime, llm=StageLLM):
    @contextmanager
    def lease():
        yield runtime

    cfg = contracts_api.CONFIG
    for name, value in {"root": tmp_path / "contracts", "llm_factory": llm, "lease": lease,
                        "legacy_search": lambda q, k: [], "ocr_factory": lambda: None,
                        "today": lambda: date(2026, 11, 11), "document_source": None, "agent_baseline": None,
                        "agent_config": None, "graph": None, "tag_llm": lambda *a: None,
                        "legal_graph": lambda: None}.items():
        monkeypatch.setattr(cfg, name, value)
    monkeypatch.setattr(contracts_api, "_store", None)          # kho mới, tự trả lại kho cũ khi monkeypatch hoàn tác


@pytest.fixture(scope="module")
def world(tmp_path_factory, runtime):
    """Ba client đã đăng nhập vào `server.app` + hai hợp đồng đã lưu của alice (một đã lưu, một chỉ trong phiên)."""
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("ownership")
    auth_dir = prepare_auth(tmp, mp)
    users = access.UserStore(auth_dir / "users.sqlite")
    users.create(ALICE, TEST_PASSWORD, "user")
    users.create(BOB, TEST_PASSWORD, "user")
    _configure(mp, tmp, runtime)
    clients = SimpleNamespace(alice=login_named(server.app, ALICE), bob=login_named(server.app, BOB),
                              admin=login_named(server.app, ADMIN))
    saved = clients.alice.post("/api/contracts", files={"file": ("hd.txt", DEMO.read_bytes())}, data={"persist": "1"})
    session = clients.alice.post("/api/contracts", files={"file": ("tam.txt", DEMO.read_bytes())},
                                 data={"persist": "0"})
    assert saved.status_code == 200 and session.status_code == 200, (saved.text, session.text)
    yield SimpleNamespace(c=clients, cid=saved.json()["contract_id"], session_cid=session.json()["contract_id"])
    mp.undo()


# ───────────────────────── tạo và danh sách ─────────────────────────

def test_created_contract_belongs_to_creator(world):
    assert contracts_api.store().owner(world.cid) == ALICE
    assert contracts_api.store().owner(world.session_cid) == ALICE


def test_list_returns_only_own_saved_contracts_and_ignores_ids_param(world):
    own = world.c.alice.get("/api/contracts").json()["contracts"]
    assert [c["contract_id"] for c in own] == [world.cid]
    assert set(own[0]) >= {"contract_id", "filename", "persist", "created_at", "lineage", "verification"}
    # `ids` bị bỏ qua: bob xin đích danh mã của alice vẫn không thấy; alice xin mã lạ vẫn thấy hợp đồng của mình
    stolen = world.c.bob.get(f"/api/contracts?ids={world.cid},{world.session_cid}")
    assert stolen.status_code == 200 and stolen.json() == {"contracts": []}
    assert [c["contract_id"] for c in world.c.alice.get("/api/contracts?ids=khong-co").json()["contracts"]] == [world.cid]


def test_session_only_contract_reachable_by_id_for_owner_but_not_listed(world):
    r = world.c.alice.get(f"/api/contracts/{world.session_cid}")
    assert r.status_code == 200 and r.json()["persist"] is False
    assert world.session_cid not in {c["contract_id"] for c in world.c.alice.get("/api/contracts").json()["contracts"]}
    assert world.c.bob.get(f"/api/contracts/{world.session_cid}").status_code == 404


def test_admin_cannot_list_or_create_contracts(world):
    assert world.c.admin.get("/api/contracts").status_code == 403
    assert world.c.admin.post("/api/contracts", files={"file": ("a.txt", b"x")}).status_code == 403


# ───────────────────────── mọi route {cid} ─────────────────────────

def _cid_routes():
    out = []
    for r in server.app.routes:
        if getattr(r, "path", None) and "{cid}" in r.path and access.POLICY[r.path].owner == "cid":
            for m in sorted(set(r.methods) - {"HEAD", "OPTIONS"}):
                out.append(pytest.param(r.path, m, id=f"{m} {r.path}"))
    return out


def _fill(path, cid):
    return path.replace("{cid}", cid).replace("{aid}", "x")


def test_every_cid_route_is_covered_by_the_parametrization():
    paths = {p.values[0] for p in _cid_routes()}
    assert paths == {k for k, rule in access.POLICY.items() if getattr(rule, "owner", None) == "cid"}
    assert len(paths) >= 15


@pytest.mark.parametrize("path, method", _cid_routes())
def test_other_user_gets_404_on_every_cid_route(world, path, method):
    r = world.c.bob.request(method, _fill(path, world.cid), json={})
    assert r.status_code == 404, (path, method, r.status_code)
    assert r.json() == {"error": contracts_api.GONE}
    # cùng chữ với hợp đồng không tồn tại: người ngoài không phân biệt được
    missing = world.c.bob.request(method, _fill(path, "khong-co-ma-nay"), json={})
    assert missing.status_code == 404 and missing.json() == r.json()


@pytest.mark.parametrize("path, method", _cid_routes())
def test_admin_gets_403_on_cid_routes(world, path, method):
    r = world.c.admin.request(method, _fill(path, world.cid), json={})
    assert r.status_code == 403, (path, method, r.status_code)


def test_owner_is_not_blocked_by_the_access_layer_on_any_cid_route(world):
    """Cùng bộ tra chủ thật của server, nhưng handler giả: alice qua được mọi mẫu {cid}, bob / Admin thì không."""
    async def ok(request):
        return JSONResponse({"ok": True})

    paths = sorted({p.values[0] for p in _cid_routes()})
    auth = access.auth_routes()
    routes = access.secure([Route(p, ok, methods=["GET", "POST", "DELETE"]) for p in paths] + auth,
                           owners=server._OWNERS, policy={p: access.POLICY[p] for p in [*paths, *(r.path for r in auth)]})
    app = Starlette(routes=routes, middleware=access.session_middleware())
    for name, expected in ((ALICE, 200), (BOB, 404), (ADMIN, 403)):
        c = login_named(app, name)
        for p in paths:
            r = c.get(_fill(p, world.cid))
            assert r.status_code == expected, (name, p, r.status_code)


def test_owner_can_use_her_own_contract_routes(world):
    assert world.c.alice.get(f"/api/contracts/{world.cid}").status_code == 200
    assert world.c.alice.get(f"/api/contracts/{world.cid}/versions").status_code == 200
    assert world.c.alice.get(f"/api/contracts/{world.cid}/studio").status_code == 200
    assert world.c.alice.get(f"/api/contracts/{world.cid}/concept-check/last").status_code == 400   # chưa soát, không phải 404


# ───────────────────────── danh tính ghi nhật ký ─────────────────────────

def test_by_comes_from_session_not_body(world):
    cid = world.cid
    r = world.c.alice.post(f"/api/contracts/{cid}/party", json={"party": "Bên thuê", "by": "giả mạo"})
    assert r.status_code == 200, r.text
    r = world.c.alice.post(f"/api/contracts/{cid}/sign-date", json={"date": "2023-04-01", "by": "giả mạo"})
    assert r.status_code == 200, r.text
    c = contracts_api.get(cid)
    human = [o for o in c.oplog.all() if o.origin == "human"]
    assert {o.target for o in human} >= {"party", "sign_date"}
    assert {o.reviewer for o in human} == {ALICE}


# ───────────────────────── Studio, hồ sơ, phiên bản ─────────────────────────

def test_studio_upload_sets_owner(world):
    stream = _sse(world.c.alice.post("/api/contract-studio/upload/stream", data={"persist": "0"},
                                     files={"file": ("studio.txt", DEMO.read_bytes(), "text/plain")}))
    assert stream[-1]["type"] == "done", stream[-1]
    cid = stream[-1]["card"]["contract_id"]
    assert contracts_api.store().owner(cid) == ALICE
    assert world.c.bob.get(f"/api/contracts/{cid}/studio").status_code == 404
    assert world.c.admin.get(f"/api/contracts/{cid}/studio").status_code == 403


def test_dossier_draft_owner_enforced(world, monkeypatch):
    monkeypatch.setattr(contract_dossier, "classify_contract",
                        lambda llm, c, kinds: {"kind": "labor_contract", "confidence": 0.9,
                                               "evidence": [{"uid": "p1", "quote": "x"}]})
    stream = _sse(world.c.alice.post("/api/contract-studio/dossier/upload/stream",
                                     files=[("files", ("hd.txt", DEMO.read_bytes(), "text/plain"))]))
    assert stream[-1]["type"] == "done", stream[-1]
    did = stream[-1]["dossier_id"]
    assert contract_dossier.draft_owner(did) == ALICE
    with pytest.raises(KeyError):
        contract_dossier.draft_owner("khong-co-ma-nay")
    path = f"/api/contract-studio/dossier/{did}/analyze/stream"
    gone = {"error": "Hồ sơ này đã hết phiên — hãy tải lại các văn bản"}
    r = world.c.bob.post(path, json={})
    assert r.status_code == 404 and r.json() == gone
    assert world.c.bob.post("/api/contract-studio/dossier/khong-co/analyze/stream", json={}).json() == gone
    assert world.c.admin.post(path, json={}).status_code == 403
    assert world.c.alice.post(path, json={}).status_code == 200            # chủ vào được luồng (lỗi nội dung là chuyện khác)


def test_dossier_draft_created_without_owner_is_hidden_from_users(world):
    contract_dossier._drafts["legacy-did"] = {"docs": {}, "facts": {}}      # bản nháp không chủ (không đi qua upload)
    try:
        assert contract_dossier.draft_owner("legacy-did") is None
        assert world.c.alice.post("/api/contract-studio/dossier/legacy-did/analyze/stream", json={}).status_code == 404
    finally:
        contract_dossier._drafts.pop("legacy-did", None)


def test_version_draft_and_other_contract_inherit_owner(tmp_path, runtime, monkeypatch):
    """Bản nháp phiên bản và hợp đồng "khác" bổ sung kế thừa chủ của bản cha."""
    _configure(monkeypatch, tmp_path, runtime, llm=VersionLLM)
    vc = TestClient(AsPrincipal(Starlette(routes=[*studio.routes, *versions_api.routes, *contracts_api.routes]),
                                ALICE, "user"))
    cid = analyzed(vc, persist=True)
    assert contracts_api.store().owner(cid) == ALICE
    appendix = prepare(vc, cid, add(vc, cid).json()["addition_id"], "appendix")
    assert appendix["type"] == "done", appendix
    assert contracts_api.store().owner(appendix["draft"]["card"]["contract_id"]) == ALICE
    other = prepare(vc, cid, add(vc, cid, OTHER, "hd2.txt").json()["addition_id"], "contract")
    assert other["type"] == "done", other
    assert contracts_api.store().owner(other["draft"]["card"]["contract_id"]) == ALICE
    assert contracts_api.store().owner(other["other"]["card"]["contract_id"]) == ALICE


# ───────────────────────── chat ─────────────────────────

@pytest.fixture
def chat_spies(monkeypatch):
    calls = {"answer": [], "think": [], "plain": [], "agent": []}

    def answer(cid, q, h):
        calls["answer"].append(cid)
        return {"answer": "ok", "contract_id": cid}

    def think(cid, q, h, stream=False):
        calls["think"].append(cid)
        done = {"answer": "ok", "contract_id": cid, "status": "answer"}
        return iter([{"type": "done", **done}]) if stream else done

    def plain(query, as_of, mask_state, history):
        calls["plain"].append(mask_state)
        return {"answer": "ok"}

    monkeypatch.setattr(contracts_api, "chat_answer", answer)
    monkeypatch.setattr(contracts_api, "chat_think", think)
    monkeypatch.setattr(server, "_sync_chat", plain)
    monkeypatch.setattr(server, "get_agent_pipeline", lambda: calls["agent"].append(1) or None)
    return calls


MODES = [pytest.param(think, stream, id=f"think={think},stream={stream}") for think in (False, True)
         for stream in (False, True)]


@pytest.mark.parametrize("think, stream", MODES)
def test_chat_with_foreign_contract_id_is_404_before_any_work(world, chat_spies, think, stream):
    body = {"query": "Hỏi?", "contract_id": world.cid, "think": think, "stream": stream}
    r = world.c.bob.post("/api/chat", json=body)
    assert r.status_code == 404 and r.json() == {"error": contracts_api.GONE}
    missing = world.c.bob.post("/api/chat", json={**body, "contract_id": "khong-co-ma-nay"})
    assert missing.status_code == 404 and missing.json() == r.json()
    assert chat_spies == {"answer": [], "think": [], "plain": [], "agent": []}          # chưa chạy gì
    # chủ hợp đồng hỏi được, đúng đường hợp đồng
    ok = world.c.alice.post("/api/chat", json=body)
    assert ok.status_code == 200 and (chat_spies["think"] if think else chat_spies["answer"]) == [world.cid]


@pytest.mark.parametrize("think, stream", MODES)
def test_admin_chat_with_contract_id_is_404(world, chat_spies, think, stream):
    r = world.c.admin.post("/api/chat", json={"query": "Hỏi?", "contract_id": world.cid, "think": think,
                                              "stream": stream})
    assert r.status_code == 404 and r.json() == {"error": contracts_api.GONE}
    assert chat_spies == {"answer": [], "think": [], "plain": [], "agent": []}


def test_chat_without_contract_id_still_works_for_both_roles(world, chat_spies):
    for client_ in (world.c.alice, world.c.admin):
        assert client_.post("/api/chat", json={"query": "Hỏi?"}).status_code == 200
    assert len(chat_spies["plain"]) == 2


def test_pii_state_keyed_by_user_and_session(world, chat_spies):
    for who in (world.c.alice, world.c.bob, world.c.admin, world.c.alice):
        assert who.post("/api/chat", json={"query": "Hỏi?", "session_id": "s1"}).status_code == 200
    a1, b, adm, a2 = chat_spies["plain"]
    assert a1 is a2                                              # cùng người, cùng phiên: giữ bảng placeholder
    assert len({id(a1), id(b), id(adm)}) == 3                    # cùng session_id nhưng khác người: khác bảng
    assert {f"{ALICE}:s1", f"{BOB}:s1", f"{ADMIN}:s1"} <= set(server._pii_states)
    assert "s1" not in server._pii_states
    assert server.get_mask_state(f"{ALICE}:s1") is a1 and server.get_mask_state(f"{BOB}:s1") is b


# ───────────────────────── hợp đồng cũ chưa có chủ ─────────────────────────

def _legacy(tmp_path, runtime, monkeypatch):
    _configure(monkeypatch, tmp_path, runtime)
    cid = contracts_api.create(DEMO.read_bytes(), "cu.txt", True)["contract_id"]       # không truyền chủ = hợp đồng cũ
    assert contracts_api.store().owner(cid) is None
    contracts_api.reset()                                                             # kho dựng lại như lúc khởi động
    return cid


def _users(tmp_path, monkeypatch):
    auth_dir = prepare_auth(tmp_path, monkeypatch)
    users = access.UserStore(auth_dir / "users.sqlite")
    users.create(ALICE, TEST_PASSWORD, "user")
    users.create(BOB, TEST_PASSWORD, "user")
    return TestClient(server.app, base_url="http://localhost")


def test_legacy_unowned_contract_hidden_then_adopted(tmp_path, runtime, monkeypatch, caplog):
    cid = _legacy(tmp_path, runtime, monkeypatch)
    _users(tmp_path, monkeypatch)
    alice, bob = login_named(server.app, ALICE), login_named(server.app, BOB)
    # chưa đặt DEMO_USER_USERNAME: không ai thấy, kể cả khi biết mã
    for c in (alice, bob):
        assert c.get("/api/contracts").json() == {"contracts": []}
        assert c.get(f"/api/contracts/{cid}").status_code == 404
    # khởi động lại với DEMO_USER_USERNAME=alice: gán cho alice ở lần dùng kho đầu tiên
    monkeypatch.setenv("DEMO_USER_USERNAME", ALICE)
    contracts_api.reset()
    with caplog.at_level(logging.INFO):
        listed = alice.get("/api/contracts").json()["contracts"]
    assert [c["contract_id"] for c in listed] == [cid]
    assert alice.get(f"/api/contracts/{cid}").status_code == 200
    assert bob.get("/api/contracts").json() == {"contracts": []} and bob.get(f"/api/contracts/{cid}").status_code == 404
    assert contracts_api.store().owner(cid) == ALICE
    assert cid not in caplog.text and "cu.txt" not in caplog.text            # log chỉ ghi số lượng, không ghi nội dung
    assert any("gán 1 hợp đồng" in r.getMessage() for r in caplog.records)
    # đã ghi xuống đĩa: dựng lại kho vẫn thấy chủ
    contracts_api.reset()
    assert contracts_api.store().owner(cid) == ALICE


@pytest.mark.parametrize("name", ["khong-ton-tai", ADMIN])
def test_legacy_not_adopted_by_missing_or_admin_account(tmp_path, runtime, monkeypatch, name):
    cid = _legacy(tmp_path, runtime, monkeypatch)
    _users(tmp_path, monkeypatch)
    monkeypatch.setenv("DEMO_USER_USERNAME", name)
    assert contracts_api.store().owner(cid) is None


def test_adoption_runs_once_per_store_not_at_import(tmp_path, runtime, monkeypatch):
    cid = _legacy(tmp_path, runtime, monkeypatch)
    _users(tmp_path, monkeypatch)
    monkeypatch.setenv("DEMO_USER_USERNAME", ALICE)
    calls = []
    real = contracts_api.ContractStore.adopt_unowned
    monkeypatch.setattr(contracts_api.ContractStore, "adopt_unowned",
                        lambda self, owner: calls.append(owner) or real(self, owner))
    contracts_api.store()
    contracts_api.store()
    assert calls == [ALICE] and contracts_api.store().owner(cid) == ALICE
