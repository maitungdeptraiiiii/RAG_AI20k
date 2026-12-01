"""W05 Task 13: API duyệt / giám sát."""
import sys
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))
import w05_api  # noqa: E402
from rag.rules.loader import use_packs_root  # noqa: E402
from tests.auth_helpers import AsPrincipal  # noqa: E402
from tests.w05_chain import GOLD, K74, build_chain  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.delenv("W_AUTO_MAX_OPS", raising=False)


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    c = build_chain(tmp_path)
    # Luật tự áp dụng; đề xuất gói giữ `proposed` để test nút Admin (tự áp dụng gói: `test_detect_auto_applies_pack`).
    monkeypatch.setattr("rag.watch.pack_change.auto_apply_enabled", lambda: False)
    (c.w05_dir / "replay.json").write_text(c.replay.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(w05_api.CONFIG, "context", lambda: c)
    monkeypatch.setattr(w05_api.CONFIG, "watched", lambda: {K74})
    yield c
    use_packs_root(None)


def _client_as(username: str) -> TestClient:
    """Ứng dụng W05 riêng lẻ (không qua cổng truy cập) với người đăng nhập `username` (Admin: thấy mọi mục)."""
    return TestClient(AsPrincipal(Starlette(routes=w05_api.routes), username, "admin"))


@pytest.fixture
def client(ctx):
    return _client_as("tung")


def _detect_and_apply_law(client):
    """Quét nguồn phát lại: văn bản luật sạch tự áp dụng qua cổng; trả đề xuất gói sinh ra sau bản phát hành."""
    out = client.post("/api/w05/detect", json={"actor": "tung", "replay": True})
    assert out.status_code == 200 and len(out.json()["applied"]) == 1, out.json()
    return client.get("/api/w05/items", params={"kind": "pack_change"}).json()[0]


def _detect_held(client, monkeypatch) -> dict:
    """Quét ở chế độ duyệt tay: mục văn bản luật bị giữ cho Admin."""
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    (iid,) = client.post("/api/w05/detect", json={"actor": "tung", "replay": True}).json()["held"]
    return client.get(f"/api/w05/items/{iid}").json()["item"]


def test_detect_auto_applies_pack_proposal(client, ctx, monkeypatch):
    """Quét -> luật tự áp dụng -> đề xuất gói đạt cổng rule cũng tự áp dụng (nhãn "tự động, chưa người xem")."""
    from rag.watch.auto_gates import auto_apply_enabled
    monkeypatch.setattr("rag.watch.pack_change.auto_apply_enabled", auto_apply_enabled)
    out = client.post("/api/w05/detect", json={"actor": "tung", "replay": True}).json()
    assert len(out["applied"]) == 1 and ctx.releases.current().release_id == "r-0003"
    (pack,) = client.get("/api/w05/items", params={"kind": "pack_change"}).json()
    assert pack["state"] == "published" and pack["payload"]["label"] == "tự động, chưa người xem"
    m = client.get("/api/w05/monitor").json()
    assert m["auto_applied"] == 1 and m["held"] == 0 and m["drift"] is None


def test_detect_list_detail(client):
    out = client.post("/api/w05/detect", json={"actor": "tung", "replay": True}).json()
    assert len(out["new_items"]) == 1
    items = client.get("/api/w05/items", params={"kind": "law_change", "state": "applied"}).json()
    detail = client.get(f"/api/w05/items/{items[0]['item_id']}").json()
    assert detail["item"]["payload"]["watched_targets"] == [K74] and detail["audit"][0]["action"] == "create"
    assert client.get("/api/w05/items/law_change-9999").status_code == 404


def test_detect_endpoint_reports_applied_and_held(client, ctx, monkeypatch):
    out = client.post("/api/w05/detect", json={"actor": "tung", "replay": True}).json()
    assert out["applied"] == out["new_items"] and out["held"] == [] and out["errors"] == 0
    assert ctx.releases.current().release_id == "r-0002" and ctx.releases.current().actor == "system"
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    (ctx.w05_dir / "replay-conflict.json").write_text(
        (ctx.w05_dir / "replay.json").read_text(encoding="utf-8").replace("293/2025", "294/2025"), encoding="utf-8")
    out = client.post("/api/w05/detect", json={"actor": "tung", "replay": "conflict"}).json()
    assert out["held"] == out["new_items"] and out["applied"] == [] and len(out["held"]) == 1
    assert ctx.releases.current().release_id == "r-0002"


def test_approve_requires_digest_and_applies_held(client, ctx, monkeypatch):
    item = _detect_held(client, monkeypatch)
    assert item["state"] == "held" and {"gates", "digest", "diff", "impact"} <= set(item["payload"])
    assert [g["gate"] for g in item["payload"]["gates"] if not g["ok"]] == ["mode"]
    url = f"/api/w05/items/{item['item_id']}/approve"
    for body in ({"note": "ok"}, {"note": "ok", "digest": "  "}):
        r = client.post(url, json=body)
        assert r.status_code == 400 and r.json()["error"] == "Cần digest của bản đã xem"
    assert client.post(url, json={"digest": item["payload"]["digest"]}).status_code == 400       # thiếu ghi chú
    assert client.post(url, json={"note": "ok", "digest": item["payload"]["digest"]}).status_code == 400   # thiếu phiên bản
    ver = item["content_version"]
    r = client.post(url, json={"note": "ok", "digest": "khac", "content_version": ver})
    assert r.status_code == 200 and r.json()["state"] == "held" and r.json()["payload"]["digest_changed"]
    assert ctx.releases.current().release_id == "r-0001"
    stale = client.post(url, json={"note": "ok", "digest": r.json()["payload"]["digest"], "content_version": ver})
    assert stale.status_code == 409 and ctx.ws.get(item["item_id"]).state == "held"       # mục đã đổi sau bản đã xem
    r = client.post(url, json={"actor": "giả", "note": "đã xem", "digest": r.json()["payload"]["digest"],
                               "content_version": r.json()["content_version"]})
    assert r.status_code == 200 and r.json()["state"] == "applied", r.json()
    assert r.json()["payload"]["override"] == ["mode"] and ctx.releases.current().actor == "tung"
    assert client.get("/api/w05/items", params={"kind": "pack_change"}).json()          # nối chuỗi đã chạy
    again = client.post(url, json={"note": "ok", "digest": r.json()["payload"]["digest"],
                                   "content_version": r.json()["content_version"]})
    assert again.status_code == 400 and ctx.releases.current().release_id == "r-0002"


def test_approve_busy_release_is_409(client, ctx, monkeypatch):
    item = _detect_held(client, monkeypatch)
    with ctx.releases.lock():
        r = client.post(f"/api/w05/items/{item['item_id']}/approve",
                        json={"note": "ok", "digest": item["payload"]["digest"],
                              "content_version": item["content_version"]})
    assert r.status_code == 409 and ctx.ws.get(item["item_id"]).state == "held"


def test_edit_held_law_item_keeps_it_held(client, monkeypatch):
    item = _detect_held(client, monkeypatch)
    r = client.post(f"/api/w05/items/{item['item_id']}/edit",
                    json={"expected_version": item["content_version"], "edits": {"title": "Tên đúng"}})
    assert r.status_code == 200 and r.json()["state"] == "held" and r.json()["payload"]["edits"]["title"] == "Tên đúng"


def test_reject_without_reason_is_400(client, monkeypatch):
    iid = _detect_held(client, monkeypatch)["item_id"]
    assert client.post(f"/api/w05/items/{iid}/reject", json={"actor": "tung", "reason": ""}).status_code == 400
    assert client.post(f"/api/w05/items/{iid}/reject", json={"actor": "tung", "reason": "ngoài phạm vi"}).json()[
        "state"] == "rejected"


def test_edit_with_stale_version_is_409(client):
    pack = _detect_and_apply_law(client)
    assert pack["payload"]["proposal"]["values"] == GOLD
    body = {"actor": "tung", "expected_version": pack["content_version"],
            "proposal": {**pack["payload"]["proposal"], "valid_from": "2026-01-02"}}       # đổi thật -> phiên bản tăng
    assert client.post(f"/api/w05/items/{pack['item_id']}/edit", json=body).status_code == 200
    assert client.post(f"/api/w05/items/{pack['item_id']}/edit", json=body).status_code == 409


def test_pack_approve_then_amendment_flow_and_download(client):
    pack = _detect_and_apply_law(client)
    assert client.post(f"/api/w05/items/{pack['item_id']}/approve", json={"actor": "tung", "note": "ok"}).json()[
        "state"] == "published"
    amend = client.get("/api/w05/items", params={"kind": "amendment"}).json()[0]
    iid = amend["item_id"]
    assert client.get(f"/api/w05/items/{iid}/download").status_code == 400         # chưa duyệt không xuất bản
    for step in ("outline", "draft", "check"):
        r = client.post(f"/api/w05/items/{iid}/{step}", json={"actor": "tung"})
        assert r.status_code == 200, r.json()
    assert r.json()["state"] == "checked"
    assert client.post(f"/api/w05/items/{iid}/approve", json={"actor": "tung", "note": "ok"}).json()["state"] == "approved"
    assert client.get(f"/api/w05/items/{iid}/download").status_code == 400         # duyệt rồi nhưng chưa xuất bản
    huy = _client_as("huy")                                                          # người xuất bản khác người duyệt
    assert huy.post(f"/api/w05/items/{iid}/publish", json={"actor": "tung"}).json()["state"] == "published"
    d = client.get(f"/api/w05/items/{iid}/download")
    assert d.status_code == 200 and "attachment" in d.headers["content-disposition"] and "5.400.000" in d.text
    audit = client.get(f"/api/w05/items/{iid}").json()["audit"]
    assert audit[-1]["action"] == "publish" and audit[-1]["actor"] == "huy"       # tải về không ghi gì thêm


def test_answer_missing_facts(client):
    pack = _detect_and_apply_law(client)
    client.post(f"/api/w05/items/{pack['item_id']}/approve", json={"actor": "tung", "note": "ok"})
    miss = client.get("/api/w05/items", params={"kind": "impact", "state": "missing_facts"}).json()[0]
    r = client.post(f"/api/w05/items/{miss['item_id']}/answer", json={"actor": "tung", "answers": {"wage_region": "I"}})
    assert r.json()["state"] == "action_needed"


def test_alerts_releases_rollback_monitor(client):
    pack = _detect_and_apply_law(client)
    client.post(f"/api/w05/items/{pack['item_id']}/approve", json={"actor": "tung", "note": "ok"})
    alerts = client.get("/api/w05/alerts").json()
    low = client.get("/api/w05/alerts", params={"contract_id": "demo-low"}).json()
    assert low and {a["contract_id"] for a in low} == {"demo-low"}
    assert alerts and client.post(f"/api/w05/alerts/{alerts[0]['alert_id']}/close", json={"actor": "tung"}).status_code == 200
    assert [r["release_id"] for r in client.get("/api/w05/releases").json()] == ["r-0001", "r-0002", "r-0003"]
    assert client.post("/api/w05/releases/r-0001/rollback", json={"actor": "tung", "reason": ""}).status_code == 400
    rb = client.post("/api/w05/releases/r-0001/rollback", json={"actor": "tung", "reason": "diễn tập"}).json()
    assert rb["probes"]["passed"] and rb["release"]["rolled_back_to"] == "r-0001"
    m = client.get("/api/w05/monitor").json()
    assert m["release"]["release_id"] == "r-0004" and "queue" in m
    rel = client.get("/api/w05/releases").json()[-1]
    assert rel["notes"]["verification"]["passed"] is True
    assert [(a["action"], a["actor"], a["reason"]) for a in rel["audit"]] == [("rollback", "tung", "diễn tập")]


def test_enable_wires_context_release_and_hooks(tmp_path, monkeypatch):
    """Server bật W05: bối cảnh dựng lười, release_id cho contracts_api, sau mỗi bản phát hành dựng lại chỉ mục chat."""
    chain = build_chain(tmp_path, after_release=False)
    reindexed = []
    monkeypatch.setattr(w05_api.CONFIG, "context", None)
    monkeypatch.setattr(w05_api, "_CTX", None)
    w05_api.enable(data_dir=lambda: tmp_path, snapshots=lambda: chain.snapshots, contracts=chain.contracts,
                   llm_factory=chain.llm_factory, reindex=lambda: reindexed.append(1), w05_dir=chain.w05_dir,
                   sync_graph=lambda snaps: None)
    try:
        ctx = w05_api.CONFIG.context()
        assert ctx is w05_api.CONFIG.context() and w05_api.current_release_id() == "r-0001"
        old = ctx.releases.current()
        new = ctx.releases.create(legal_snapshot_id=old.legal_snapshot_id, pack_set_id=old.pack_set_id,
                                  gate_report=None, reason="t", actor="tung")
        ctx.on_published(old, new)
        assert reindexed == [1] and w05_api.current_release_id() == "r-0002"
    finally:
        use_packs_root(None)


def _enable(chain, tmp_path, monkeypatch, reindexed):
    monkeypatch.setattr(w05_api.CONFIG, "context", None)
    monkeypatch.setattr(w05_api, "_CTX", None)
    monkeypatch.setattr(w05_api, "_SEEN", None)
    w05_api.enable(data_dir=lambda: tmp_path, snapshots=lambda: chain.snapshots, contracts=chain.contracts,
                   llm_factory=chain.llm_factory, reindex=lambda: reindexed.append(1), w05_dir=chain.w05_dir,
                   sync_graph=lambda snaps: None)


def test_ensure_ready_activates_packs_before_first_check(tmp_path, monkeypatch):
    """S3: server vừa khởi động, chưa ai mở trang W05 -> lần soát đầu vẫn phải dùng bộ gói của bản phát hành."""
    from rag.rules.loader import PACKS_ROOT, packs_root
    chain = build_chain(tmp_path, after_release=False)
    use_packs_root(None)
    assert packs_root() == PACKS_ROOT
    _enable(chain, tmp_path, monkeypatch, [])
    try:
        w05_api.ensure_ready()
        assert packs_root() == chain.releases.pack_dir(chain.releases.current().pack_set_id)
    finally:
        use_packs_root(None)


def test_context_follows_release_made_elsewhere(tmp_path, monkeypatch):
    """S4: CLI tạo bản phát hành mới (luật + gói) khi server đang chạy -> server đổi bộ gói và dựng lại chỉ mục chat."""
    from rag.rules.loader import packs_root
    from tests.w05_helpers import add_second_law
    chain = build_chain(tmp_path, after_release=False)
    reindexed = []
    _enable(chain, tmp_path, monkeypatch, reindexed)
    try:
        ctx = w05_api.CONFIG.context()
        first_dir = packs_root()
        # "CLI": tiến trình khác ghi snapshot + bộ gói + RELEASE
        from rag.legal.snapshots import SnapshotManager
        from rag.watch.releases import ReleaseManager
        from rag.watch.store import WorkflowStore
        other = ReleaseManager(chain.w05_dir, chain.snapshots, WorkflowStore(chain.w05_dir / "workflow.sqlite"))
        base = other.current()
        cli = SnapshotManager(chain.snapshots.legal_dir)             # bộ quản lý riêng, chưa gắn cổng
        sid = cli.write("cli", "khanh", lambda svc: None).snapshot.snapshot_id
        ps = other.new_pack_set(base.pack_set_id, lambda d: None)
        other.create(legal_snapshot_id=sid, pack_set_id=ps, gate_report=None, reason="cli", actor="khanh")
        use_packs_root(first_dir)                       # server chưa biết gì
        assert w05_api.CONFIG.context() is ctx
        assert packs_root() == chain.releases.pack_dir(ps) and reindexed == [1]
        w05_api.CONFIG.context()
        assert reindexed == [1]                         # không đổi thì không dựng lại
    finally:
        use_packs_root(None)


def test_ready_middleware_runs_before_contract_requests(monkeypatch):
    """S3: mọi request API hợp đồng / hồ sơ / studio đi qua ensure_ready; request khác thì không."""
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route as R
    calls = []
    monkeypatch.setattr(w05_api, "ensure_ready", lambda: calls.append(1))
    app = Starlette(routes=[R("/api/contracts/x", lambda r: PlainTextResponse("ok")),
                            R("/api/rules/dossiers", lambda r: PlainTextResponse("ok")),
                            R("/api/info", lambda r: PlainTextResponse("ok"))],
                    middleware=[w05_api.ready_middleware()])
    c = TestClient(AsPrincipal(app))                   # bộ đệm chỉ chạy cho người đã đăng nhập
    c.get("/api/contracts/x"); c.get("/api/rules/dossiers"); c.get("/api/info")
    assert len(calls) == 2


def test_release_records_graph_sync(tmp_path, monkeypatch):
    """T12: sau mỗi bản phát hành, kết quả đồng bộ đồ thị luật (build id, trạng thái) ghi vào bản phát hành."""
    chain = build_chain(tmp_path, after_release=False)
    monkeypatch.setattr(w05_api.CONFIG, "context", None)
    monkeypatch.setattr(w05_api, "_CTX", None)
    monkeypatch.setattr(w05_api, "_SEEN", None)
    w05_api.enable(data_dir=lambda: tmp_path, snapshots=lambda: chain.snapshots, contracts=chain.contracts,
                   llm_factory=chain.llm_factory, reindex=lambda: None, w05_dir=chain.w05_dir,
                   sync_graph=lambda snaps: {"status": "unavailable", "snapshot_id": snaps.current().snapshot_id,
                                             "error": "Neo4j tắt"})
    try:
        ctx = w05_api.CONFIG.context()
        old = ctx.releases.current()
        new = ctx.releases.create(legal_snapshot_id=old.legal_snapshot_id, pack_set_id=old.pack_set_id,
                                  gate_report=None, reason="t", actor="tung")
        ctx.on_published(old, new)
        g = ctx.releases.get(new.release_id).notes["graph"]
        from rag.legal.graph.build import graph_build_id
        assert g["status"] == "unavailable" and g["build_id"] == graph_build_id(new.legal_snapshot_id)
        assert g["error"] == "Neo4j tắt"
    finally:
        use_packs_root(None)


def test_reprocess_endpoint(client):
    _detect_and_apply_law(client)
    r = client.post("/api/w05/releases/r-0002/reprocess", json={"actor": "tung"})
    assert r.status_code == 200 and "moved" in r.json()
    assert client.post("/api/w05/releases/r-0001/reprocess", json={"actor": "tung"}).status_code == 400


def test_actor_comes_from_session_not_body(client, monkeypatch):
    """Không còn "thiếu người thực hiện": tên trong body (có / không) đều bị bỏ, audit ghi người đăng nhập."""
    iid = _detect_held(client, monkeypatch)["item_id"]
    assert client.post(f"/api/w05/items/{iid}/reject", json={"actor": "giả", "reason": "ngoài phạm vi"}).status_code == 200
    audit = client.get(f"/api/w05/items/{iid}").json()["audit"]
    assert audit[-1]["action"] == "reject" and audit[-1]["actor"] == "tung"


def test_detect_conflict_reads_conflict_file(client, ctx):
    (ctx.w05_dir / "replay-conflict.json").write_text((ctx.w05_dir / "replay.json").read_text(encoding="utf-8"),
                                                       encoding="utf-8")
    (ctx.w05_dir / "replay.json").write_text('{"documents": []}', encoding="utf-8")
    assert client.post("/api/w05/detect", json={"actor": "tung", "replay": True}).json()["new_items"] == []
    assert len(client.post("/api/w05/detect", json={"actor": "tung", "replay": "conflict"}).json()["new_items"]) == 1


def test_detect_unknown_replay_is_400(client):
    assert client.post("/api/w05/detect", json={"actor": "tung", "replay": "x"}).status_code == 400
