"""Mọi thay đổi review/snapshot có khóa, kiểm tra revision và audit cùng transaction."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from src.core.privacy import mask_payload
from src.domain.tools import ToolFailure
from src.storage import tool_models as tm


class ReviewConflict(ValueError):
    pass


class ReviewService:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def _audit(session, actor, action, target, details):
        session.execute(
            insert(tm.audit_log).values(
                at=datetime.now(UTC),
                actor=actor,
                action=action,
                target_id=target,
                details=mask_payload(details),
            )
        )

    def create_request(self, kind, payload, evidence, ctx):
        now = datetime.now(UTC)
        token = secrets.token_urlsafe(32)
        review_id = "rv-" + uuid.uuid4().hex[:16]
        payload = json.loads(json.dumps(mask_payload(payload), default=str))
        with self.store.sessions.begin() as session:
            session.execute(
                select(
                    func.set_config(
                        "statement_timeout", str(max(1, int(ctx.remaining() * 1000))), True
                    )
                )
            )
            lock = hashlib.sha256(f"{ctx.session_id}/{ctx.request_id}/{kind}".encode()).digest()
            session.execute(
                select(func.pg_advisory_xact_lock(int.from_bytes(lock[:8], signed=True)))
            )
            old = (
                session.execute(
                    select(tm.review_items).where(
                        tm.review_items.c.session_id == ctx.session_id,
                        tm.review_items.c.request_id == ctx.request_id,
                        tm.review_items.c.kind == kind,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if old:
                previous = session.execute(
                    select(tm.review_revisions.c.payload).where(
                        tm.review_revisions.c.review_id == old["review_id"],
                        tm.review_revisions.c.rev == 1,
                    )
                ).scalar_one()
                if previous != payload:
                    raise ReviewConflict("request_id đã được dùng với nội dung khác")
                return old["review_id"], None
            session.execute(
                insert(tm.review_items).values(
                    review_id=review_id,
                    kind=kind,
                    state="draft",
                    session_id=ctx.session_id,
                    request_id=ctx.request_id,
                    trace_id=ctx.trace_id,
                    snapshot_id=ctx.dataset.snapshot_id,
                    current_rev=1,
                    version=1,
                    contact_token_hash=hashlib.sha256(token.encode()).hexdigest(),
                    created_at=now,
                    updated_at=now,
                )
            )
            session.execute(
                insert(tm.review_revisions).values(
                    review_id=review_id,
                    rev=1,
                    payload=payload,
                    evidence=mask_payload(evidence),
                    actor="user:" + ctx.session_id,
                    created_at=now,
                )
            )
            self._audit(session, "user:" + ctx.session_id, "create", review_id, {"kind": kind})
        return review_id, token

    def set_contact(self, review_id: str, token: str, contact: dict):
        with self.store.sessions.begin() as session:
            row = (
                session.execute(
                    select(tm.review_items)
                    .where(tm.review_items.c.review_id == review_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            supplied = hashlib.sha256(token.encode()).hexdigest()
            if row is None or not hmac.compare_digest(row["contact_token_hash"], supplied):
                raise ToolFailure("not_permitted", "Token liên hệ không hợp lệ hoặc đã sử dụng")
            if row["state"] != "draft":
                raise ReviewConflict("Chỉ bổ sung liên hệ cho bản nháp")
            session.execute(
                update(tm.review_items)
                .where(tm.review_items.c.review_id == review_id)
                .values(
                    contact=contact,
                    contact_token_hash="used",
                    version=row["version"] + 1,
                    updated_at=datetime.now(UTC),
                )
            )
            self._audit(session, "user:" + row["session_id"], "contact", review_id, {})

    def get(self, review_id: str):
        with self.store.sessions() as session:
            row = (
                session.execute(
                    select(tm.review_items).where(tm.review_items.c.review_id == review_id)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            result = dict(row)
            result.pop("contact_token_hash")
            result["revisions"] = [
                dict(r)
                for r in session.execute(
                    select(tm.review_revisions)
                    .where(tm.review_revisions.c.review_id == review_id)
                    .order_by(tm.review_revisions.c.rev)
                ).mappings()
            ]
            return result

    def transition(self, review_id, action, actor, version, reason="", payload=None):
        allowed = {
            "submit": ({"draft"}, "in_review"),
            "approve": ({"in_review"}, "approved"),
            "reject": ({"in_review"}, "rejected"),
            "cancel": ({"draft", "in_review"}, "cancelled"),
            "edit": ({"draft", "in_review", "approved", "rejected"}, "in_review"),
        }
        if action not in allowed:
            raise ValueError("Hành động review không hợp lệ")
        if action == "reject" and not reason.strip():
            raise ValueError("Reject cần lý do")
        with self.store.sessions.begin() as session:
            row = (
                session.execute(
                    select(tm.review_items)
                    .where(tm.review_items.c.review_id == review_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ValueError("Không tìm thấy yêu cầu")
            states, target = allowed[action]
            if row["version"] != version or row["state"] not in states:
                raise ReviewConflict("Trạng thái/revision đã đổi; tải lại trước khi thao tác")
            if action in ("submit", "approve") and not row["contact"]:
                raise ValueError("Yêu cầu chưa có thông tin liên hệ")
            revision = row["current_rev"]
            if action == "edit":
                if not isinstance(payload, dict) or not payload:
                    raise ValueError("Edit cần payload")
                old = (
                    session.execute(
                        select(tm.review_revisions).where(
                            tm.review_revisions.c.review_id == review_id,
                            tm.review_revisions.c.rev == revision,
                        )
                    )
                    .mappings()
                    .one()
                )
                revision += 1
                session.execute(
                    insert(tm.review_revisions).values(
                        review_id=review_id,
                        rev=revision,
                        payload=mask_payload(payload),
                        evidence=old["evidence"],
                        actor=actor,
                        created_at=datetime.now(UTC),
                    )
                )
            session.execute(
                update(tm.review_items)
                .where(tm.review_items.c.review_id == review_id)
                .values(
                    state=target,
                    current_rev=revision,
                    version=version + 1,
                    updated_at=datetime.now(UTC),
                )
            )
            self._audit(
                session,
                actor,
                action,
                review_id,
                {
                    "from": row["state"],
                    "to": target,
                    "rev": revision,
                    "reason": reason,
                },
            )
        return {"review_id": review_id, "state": target, "version": version + 1, "rev": revision}

    def activate_snapshot(self, snapshot_id: str, actor: str, reason: str):
        if not reason.strip():
            raise ValueError("Kích hoạt/rollback cần lý do")
        with self.store.sessions.begin() as session:
            session.execute(select(func.pg_advisory_xact_lock(4106001)))
            row = self.store.snapshot_rows(session, snapshot_id)
            old = session.execute(
                select(tm.snapshots.c.snapshot_id).where(tm.snapshots.c.status == "active")
            ).scalar_one_or_none()
            if old == snapshot_id:
                return {"snapshot_id": snapshot_id, "status": "active"}
            if old:
                session.execute(
                    update(tm.snapshots)
                    .where(tm.snapshots.c.snapshot_id == old)
                    .values(status="retired")
                )
            session.execute(
                update(tm.snapshots)
                .where(tm.snapshots.c.snapshot_id == snapshot_id)
                .values(status="active", activated_at=datetime.now(UTC))
            )
            self._audit(
                session,
                actor,
                "rollback" if row["status"] == "retired" else "activate",
                snapshot_id,
                {"previous": old, "reason": reason},
            )
        return {"snapshot_id": snapshot_id, "status": "active"}
