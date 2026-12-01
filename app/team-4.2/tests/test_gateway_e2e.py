"""Đợt 2 Task 9: kịch bản đầu-cuối của cổng duy nhất, đi đường API thật (upload -> cổng -> release -> chat runtime)."""
import pytest

from rag.watch.auto_gates import GateFinding
from tests.test_entrypoints_gateway import _env, client  # noqa: F401  (fixture)
from tests.test_legal_upload_api import TXT_43, TXT_UPLOADED_V2, TXT_UPLOADED_V3, submit, upload_to_step3, wait_job

import legal_api  # noqa: E402


def _upload(client, text, state):
    uid = upload_to_step3(client, text)
    wait_job(client, submit(client, uid), state)
    return client.get(f"/api/legal/uploads/{uid}").json()


def test_gateway_end_to_end(client, monkeypatch):
    backend = legal_api.get_backend()
    rel0 = backend.ctx.releases.current()

    # 1. upload sạch -> applied, release mới, chat runtime theo snapshot mới
    d = _upload(client, TXT_UPLOADED_V2, "done")
    assert d["state"] == "published"
    rel1 = backend.ctx.releases.current()
    assert rel1.release_id != rel0.release_id and rel1.legal_snapshot_id == backend.snapshots.current().snapshot_id
    assert backend.worker.wait_idle(60)
    assert backend.holder.get().snapshot_id == rel1.legal_snapshot_id
    assert backend.holder.get().release_id == rel1.release_id

    # 2. upload có xung đột (thao tác chờ duyệt) -> held, không đổi gì
    pointer = backend.snapshots.current().snapshot_id
    d = _upload(client, TXT_43, "held")
    assert d["state"] == "held"
    assert backend.ctx.releases.current().release_id == rel1.release_id
    assert backend.snapshots.current().snapshot_id == pointer
    item = backend.ctx.ws.get(d["gateway_item"])
    assert item.state == "held"

    # 3. Admin áp dụng: sai digest không công bố, đúng digest -> release mới
    bad = client.post(f"/api/w05/items/{item.item_id}/approve", json={"note": "x", "digest": "sai-digest",
                                                                              "content_version": item.content_version})
    assert bad.status_code == 200 and bad.json()["state"] == "held" and bad.json()["payload"]["digest_changed"], bad.text
    assert backend.ctx.ws.get(item.item_id).state == "held"
    assert backend.ctx.releases.current().release_id == rel1.release_id
    item = backend.ctx.ws.get(item.item_id)
    stale = client.post(f"/api/w05/items/{item.item_id}/approve",
                        json={"note": "x", "digest": item.payload["digest"], "content_version": item.content_version - 1})
    assert stale.status_code == 409 and backend.ctx.ws.get(item.item_id).state == "held", stale.text
    ok = client.post(f"/api/w05/items/{item.item_id}/approve",
                     json={"note": "đã xem", "digest": item.payload["digest"], "content_version": item.content_version})
    assert ok.status_code == 200 and ok.json()["state"] == "applied", ok.text
    rel2 = backend.ctx.releases.current()
    assert rel2.release_id != rel1.release_id and backend.snapshots.current().snapshot_id == rel2.legal_snapshot_id

    # 4. rollback về release 1 -> mục đã áp dụng ở bản sau thành rolled_back
    r = client.post(f"/api/w05/releases/{rel1.release_id}/rollback", json={"reason": "diễn tập"})
    assert r.status_code == 200, r.text
    rel3 = backend.ctx.releases.current()
    assert rel3.rolled_back_to == rel1.release_id
    assert backend.ctx.ws.get(item.item_id).state == "rolled_back"
    assert backend.snapshots.current().snapshot_id == rel3.legal_snapshot_id

    # 5. vượt W_AUTO_MAX_OPS -> held (mở cổng thao tác để chỉ ngưỡng kích hoạt)
    monkeypatch.setattr("rag.watch.gateway.check_ops", lambda old, new: GateFinding("ops", True, "mở cổng cho test", {}))
    monkeypatch.setenv("W_AUTO_MAX_OPS", "0")
    d = _upload(client, TXT_43, "held")
    assert "W_AUTO_MAX_OPS" in d["error"] and backend.ctx.releases.current().release_id == rel3.release_id
    monkeypatch.delenv("W_AUTO_MAX_OPS")

    # 6. LAW_AUTO_APPLY=0 -> thay đổi sạch cũng held
    monkeypatch.setenv("LAW_AUTO_APPLY", "0")
    d = _upload(client, TXT_UPLOADED_V3, "held")
    assert "duyệt tay" in d["error"] and backend.ctx.releases.current().release_id == rel3.release_id
