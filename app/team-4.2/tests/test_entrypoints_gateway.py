"""Đợt 2 Task 8: upload, /review, CLI `rag.legal` và server đều đi qua cổng `apply_change`; server luôn có release."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from rag.legal.snapshots import SnapshotManager
from tests.auth_helpers import USERNAMES, AsPrincipal
from tests.test_legal_upload_api import (RID, TXT_43, TXT_UPLOADED_V2, _client, create, seed, submit, upload_to_step3,
                                         wait_job)

UI = Path(__file__).resolve().parents[1] / "ui"
if str(UI) not in sys.path:
    sys.path.insert(0, str(UI))
import legal_api  # noqa: E402
import rag.legal.__main__ as cli  # noqa: E402
import w05_api  # noqa: E402
from rag.legal.__main__ import main  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("LAW_AUTO_APPLY", raising=False)
    monkeypatch.delenv("W_AUTO_MAX_OPS", raising=False)
    monkeypatch.delenv("W05_ENABLED", raising=False)


@pytest.fixture(autouse=True)
def _cli_index(monkeypatch):
    """CLI không có embedder thật trong test: chỉ mục băm cho cổng truy xuất."""
    from rag.temporal import wiring
    from tests.w05_helpers import hash_prepare_index
    monkeypatch.setattr(wiring, "cli_prepare_index", lambda settings, snapshots: hash_prepare_index(snapshots))


@pytest.fixture
def client(tmp_path, monkeypatch):
    yield _client(tmp_path, monkeypatch)
    legal_api.reset()


@pytest.fixture
def client_with_open_review(tmp_path, monkeypatch):
    yield _client(tmp_path, monkeypatch, review=True)
    legal_api.reset()


# --- upload ---------------------------------------------------------------------------------------


def test_upload_submit_goes_through_gateway_and_creates_release(client):
    backend = legal_api.get_backend()
    before = backend.ctx.releases.current()
    uid = upload_to_step3(client, TXT_UPLOADED_V2)           # thay bản file của Luật thử nghiệm: không thao tác nào
    job = wait_job(client, submit(client, uid), "done")
    d = client.get(f"/api/legal/uploads/{uid}").json()
    release = backend.ctx.releases.current()
    assert d["state"] == "published" and d["snapshot_id"] == release.legal_snapshot_id == job["snapshot_id"]
    assert release.release_id != before.release_id and release.actor == "An"
    assert backend.snapshots.current().snapshot_id == release.legal_snapshot_id
    item = backend.ctx.ws.get(d["gateway_item"])
    assert item.state == "applied" and item.release_id == release.release_id and release.reason == f"law:{item.item_id}"
    assert item.payload["change_set"] == {"type": "upload", "args": {"upload_id": uid}} and item.payload["source"] == "upload"
    assert backend.snapshots.get(release.legal_snapshot_id).reason == f"gateway:upload:{item.item_id}"
    assert backend.worker.wait_idle(60) and backend.holder.get().snapshot_id == release.legal_snapshot_id


def test_upload_with_conflict_is_held_not_published(client):
    backend = legal_api.get_backend()
    current, release = backend.snapshots.current().snapshot_id, backend.ctx.releases.current().release_id
    uid = upload_to_step3(client, TXT_43)                    # văn bản sửa luật: có thao tác chờ duyệt
    job = wait_job(client, submit(client, uid), "held")
    d = client.get(f"/api/legal/uploads/{uid}").json()
    assert d["state"] == "held" and d["snapshot_id"] is None and d["job"]["state"] == "held"
    item_id = d["gateway_item"]
    assert d["error"].startswith(f"Đang chờ Admin xử lý (mục {item_id}): ") and "chờ duyệt" in d["error"]
    assert job["error"] == d["error"]
    assert backend.snapshots.current().snapshot_id == current                      # kho không đổi
    assert backend.ctx.releases.current().release_id == release
    assert backend.ctx.ws.get(item_id).state == "held"
    assert not [s for s in backend.snapshots.list() if s.reason.startswith("gateway:") and s.status in ("published", "validated")]
    r = client.post(f"/api/legal/uploads/{uid}/retry", json={"by": "An"})         # Admin xử lý, không thử lại
    assert r.status_code == 409 and "Admin" in r.json()["error"]
    assert client.post(f"/api/legal/uploads/{uid}/cancel").status_code == 409


def test_held_upload_applied_by_admin_publishes_the_draft(client):
    backend = legal_api.get_backend()
    uid = upload_to_step3(client, TXT_43)
    wait_job(client, submit(client, uid), "held")
    item = backend.ctx.ws.get(client.get(f"/api/legal/uploads/{uid}").json()["gateway_item"])
    r = client.post(f"/api/w05/items/{item.item_id}/approve",
                    json={"note": "đã xem", "digest": item.payload["digest"],
                          "content_version": item.content_version})
    assert r.status_code == 200 and r.json()["state"] == "applied", r.text
    d = client.get(f"/api/legal/uploads/{uid}").json()                               # bản nháp theo mục đã áp dụng
    assert d["state"] == "published" and d["snapshot_id"] == backend.snapshots.current().snapshot_id
    assert d["result"]["laws"] and d["error"] is None
    assert backend.worker.wait_idle(60) and backend.holder.get().snapshot_id == d["snapshot_id"]


def test_held_upload_rejected_by_admin_cancels_the_draft(client):
    backend = legal_api.get_backend()
    uid = upload_to_step3(client, TXT_43)
    wait_job(client, submit(client, uid), "held")
    item_id = client.get(f"/api/legal/uploads/{uid}").json()["gateway_item"]
    assert client.post(f"/api/w05/items/{item_id}/reject", json={"reason": "không đúng"}).status_code == 200
    d = client.get(f"/api/legal/uploads/{uid}").json()
    assert d["state"] == "cancelled" and "từ chối" in d["error"]
    assert backend.snapshots.current().snapshot_id == backend.ctx.releases.current().legal_snapshot_id


def test_failed_upload_is_failed_job_with_message_not_held(client, monkeypatch):
    from rag.legal.upload.flow import UploadService

    def boom(self, svc, upload_id):
        raise RuntimeError("lỗi giả")

    monkeypatch.setattr(UploadService, "apply_to", boom)
    uid = upload_to_step3(client, TXT_UPLOADED_V2)
    wait_job(client, submit(client, uid), "failed")
    d = client.get(f"/api/legal/uploads/{uid}").json()
    assert d["state"] == "failed" and "lỗi giả" in d["error"]


# --- /review ----------------------------------------------------------------------------------------


def test_review_decision_goes_through_gateway(client_with_open_review):
    c = client_with_open_review
    backend = legal_api.get_backend()
    r = c.post(f"/api/legal/reviews/{RID}/decision",
               json={"action": "reject", "reviewer": "Giả mạo", "note": "sai luật đích"})
    assert r.status_code == 202
    job = wait_job(c, r.json()["job_id"], "done")
    assert job["actor"] == USERNAMES["admin"]                       # người duyệt là người đăng nhập, không phải body
    release = backend.ctx.releases.current()
    item = backend.ctx.ws.get(backend.worker.job(job["job_id"]).result["item_id"])
    assert item.state == "applied" and item.release_id == release.release_id and release.actor == USERNAMES["admin"]
    assert item.payload["change_set"]["type"] == "review" and item.payload["source"] == "review"
    assert item.payload["change_set"]["args"]["reviewer"] == USERNAMES["admin"]
    assert backend.snapshots.current().snapshot_id == release.legal_snapshot_id
    assert backend.snapshots.store().review_item(RID).status == "resolved"


def test_review_reviewer_falls_back_to_body_without_session(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch, review=True)                      # chỉ để dựng môi trường (kho, cấu hình)
    try:
        route = Route("/api/legal/reviews/{review_id:path}/decision", legal_api.handle_review_decision, methods=["POST"])
        body = {"action": "reject", "reviewer": "Tùng", "note": "x"}
        anon = TestClient(Starlette(routes=[route]))
        job = anon.post(f"/api/legal/reviews/{RID}/decision", json=body).json()["job_id"]
        assert legal_api.get_backend().worker.job(job).actor == "Tùng"
        assert anon.post(f"/api/legal/reviews/{RID}/decision", json={**body, "reviewer": " "}).status_code in (400, 409)
        named = TestClient(AsPrincipal(Starlette(routes=[route]), "nguoi-duyet", "admin"))
        r = named.post(f"/api/legal/reviews/{RID}/decision", json={**body, "note": "y"})
        assert r.status_code in (202, 409)                           # mục đã đóng bởi lần đầu thì 409 (không cần phiên)
    finally:
        legal_api.reset()


# --- chỉ mục: hook không ép, tay thì ép -----------------------------------------------------------------


def test_manual_reindex_endpoint_forces(client, monkeypatch):
    from legal_runtime import WriteWorker

    legal_api.get_backend().runtime()[1].wait_idle(120)      # việc dựng đầu (khởi động) xong trước khi thay reindex
    calls = []
    monkeypatch.setattr(WriteWorker, "reindex", lambda self, force=False: calls.append(force) or NS(job_id="j"))
    assert client.post("/api/legal/reindex").status_code == 202 and calls == [True]


def test_publish_hook_reindexes_without_force(client, monkeypatch):
    """Hook sau bản phát hành (kể cả do Admin áp dụng ở trang Thay đổi luật) dựng lại chỉ mục KHÔNG ép."""
    from legal_runtime import WriteWorker

    backend = legal_api.get_backend()
    backend.runtime()
    calls = []
    monkeypatch.setattr(WriteWorker, "reindex", lambda self, force=False: calls.append(force) or NS(job_id="j"))
    ctx = backend.ctx
    old = ctx.releases.current()
    new = ctx.releases.create(legal_snapshot_id=old.legal_snapshot_id, pack_set_id=old.pack_set_id, gate_report=None,
                              reason="t", actor="tung")
    ctx.on_published(old, new)
    assert calls == [False]


# --- server luôn có release -------------------------------------------------------------------------------


def test_release_manager_active_without_w05_enabled(client):
    import os

    assert "W05_ENABLED" not in os.environ
    releases = client.get("/api/w05/releases")
    assert releases.status_code == 200
    first = releases.json()[0]
    assert first["release_id"] == "r-0001" and first["legal_snapshot_id"] and first["reason"]
    assert w05_api.current_release_id() == legal_api.get_backend().ctx.releases.current().release_id
    assert w05_api.CONFIG.context() is legal_api.get_backend().ctx       # một bối cảnh duy nhất cho cả server


def test_backend_binds_gateway_before_any_write(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch)
    try:
        backend = legal_api.get_backend()
        assert backend.snapshots.gateway_bound and backend.worker is None       # chưa có worker mà cổng đã gắn
        with pytest.raises(Exception, match="cổng"):
            backend.snapshots.write("x", "y", lambda svc: None)
    finally:
        legal_api.reset()


# --- CLI ------------------------------------------------------------------------------------------------------


def _cli_env(tmp_path, monkeypatch):
    legal = tmp_path / "data" / "legal"
    seed(legal)
    monkeypatch.setattr(cli, "_legal_dir", lambda: legal)
    monkeypatch.setenv("W05_DIR", str(tmp_path / "data" / "w05"))
    monkeypatch.setenv("W05_CONTRACTS_DIR", str(tmp_path / "data" / "contracts"))
    return legal


def test_cli_build_creates_release(tmp_path, monkeypatch, capsys):
    legal = _cli_env(tmp_path, monkeypatch)
    before = SnapshotManager(legal).current().snapshot_id
    assert main(["build"]) == 0
    out = json.loads(capsys.readouterr().out)
    after = SnapshotManager(legal).current()
    assert out["status"] == "applied" and out["snapshot_id"] == after.snapshot_id != before
    assert out["item_id"].startswith("law_change-") and out["digest"] and after.reason == f"gateway:cli:build:{out['item_id']}"
    ctx = cli._context()
    assert ctx.releases.current().release_id == out["release_id"] and ctx.releases.current().legal_snapshot_id == after.snapshot_id
    assert ctx.ws.get(out["item_id"]).state == "applied"
    assert ctx.snapshots.gateway_bound                              # CLI mở bối cảnh = gắn cổng


def test_cli_import_supplement_held_returns_exit_3(tmp_path, monkeypatch, capsys):
    from tests.test_legal_supplement import report

    legal = _cli_env(tmp_path, monkeypatch)
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")                       # chế độ duyệt tay: cổng giữ lại
    before = SnapshotManager(legal).current().snapshot_id
    code = main(["import-supplement", str(report(legal))])
    captured = capsys.readouterr()
    out = json.loads(captured.out)
    assert code == 3 and out["status"] == "held" and out["reasons"] and "snapshot_id" not in out
    assert SnapshotManager(legal).current().snapshot_id == before
    assert out["item_id"] in captured.err and "Thay đổi luật" in captured.err and "python -m rag.watch approve" in captured.err
    ctx = cli._context()
    assert ctx.ws.get(out["item_id"]).state == "held" and ctx.releases.current().legal_snapshot_id == before


def test_cli_import_supplement_applied_and_nothing_to_import(tmp_path, monkeypatch, capsys):
    from tests.test_legal_supplement import report

    legal = _cli_env(tmp_path, monkeypatch)
    path = report(legal)
    assert main(["import-supplement", str(path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "applied" and out["documents"] == ["luat:98/2025/QH15"]
    assert main(["import-supplement", str(path)]) == 1                  # đã có trong kho: không tạo mục nào
    assert "already_present" in capsys.readouterr().err
    assert len(cli._context().ws.list(kind="law_change")) == 1


def test_cli_uses_the_real_contract_store_for_impact(tmp_path, monkeypatch, capsys):
    """Cổng cần kho hợp đồng thật để tính ảnh hưởng: CLI không được thay bằng kho giả."""
    from rag.contracts.store import ContractStore

    _cli_env(tmp_path, monkeypatch)
    ctx = cli._context()
    assert isinstance(ctx.contracts(), ContractStore) and Path(ctx.contracts().root) == tmp_path / "data" / "contracts"


# --- chỉ mục cho CLI (Đợt 3 Task 7) ---------------------------------------------------------------

def test_cli_context_gets_real_prepare_hook(tmp_path, monkeypatch):
    _cli_env(tmp_path, monkeypatch)
    ctx = cli._context()
    assert callable(ctx.prepare_index)


def test_cli_without_embedder_has_no_hook_and_holds(tmp_path, monkeypatch, capsys):
    from rag.temporal import wiring
    monkeypatch.undo()                      # bỏ chỉ mục băm của fixture; dựng lại môi trường CLI
    legal = _cli_env(tmp_path, monkeypatch)

    def no_embedder(settings):
        raise ValueError("thiếu khóa embedding")

    monkeypatch.setattr(wiring, "legal_embedder", no_embedder)
    before = SnapshotManager(legal).current().snapshot_id
    assert cli._context().prepare_index is None
    assert main(["build"]) == 3
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "held" and any("Không có chỉ mục vector" in r for r in out["reasons"])
    assert SnapshotManager(legal).current().snapshot_id == before


def test_cli_prepare_index_builds_dense_without_llm(tmp_path, monkeypatch):
    from rag.index.embedder import HashEmbedder
    from rag.temporal import wiring
    monkeypatch.undo()                      # dùng cli_prepare_index thật, không phải bản băm của fixture
    from types import SimpleNamespace
    legal = tmp_path / "data" / "legal"
    seed(legal)
    monkeypatch.setattr(wiring, "legal_embedder", lambda settings: HashEmbedder(dim=16))
    settings = SimpleNamespace(data_dir=tmp_path / "data")
    snaps = SnapshotManager(legal)
    prepare = wiring.cli_prepare_index(settings, snaps)
    index = prepare(snaps.current().snapshot_id)
    assert index.has_dense and index.snapshot_id == snaps.current().snapshot_id and len(index.chunks) > 0
    assert (wiring.legal_vector_dir(settings)).is_dir()          # cùng đường dẫn với server


def test_cli_prepare_index_lock_error_is_explained(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from rag.index.embedder import HashEmbedder
    from rag.index.vector_index import VectorIndex
    from rag.temporal import wiring
    monkeypatch.undo()
    legal = tmp_path / "data" / "legal"
    seed(legal)
    monkeypatch.setattr(wiring, "legal_embedder", lambda settings: HashEmbedder(dim=16))

    def locked(*a, **kw):
        raise RuntimeError("Storage folder is already accessed by another instance of Qdrant client")

    monkeypatch.setattr(VectorIndex, "open_qdrant", staticmethod(locked))
    snaps = SnapshotManager(legal)
    prepare = wiring.cli_prepare_index(SimpleNamespace(data_dir=tmp_path / "data"), snaps)
    with pytest.raises(RuntimeError, match="dừng server hoặc dùng Qdrant server"):
        prepare(snaps.current().snapshot_id)
