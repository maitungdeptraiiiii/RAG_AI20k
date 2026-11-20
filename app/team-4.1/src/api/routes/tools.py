"""Tool trực tiếp, review/contact và trace; Admin xác thực bằng key cấu hình."""

import hmac
import json

from fastapi import APIRouter, Depends, Header, HTTPException

from src.api.deps import Svc
from src.api.schemas import (
    ActivateSnapshot,
    ContactRequest,
    FeedbackRequest,
    ReviewAction,
    ToolCallRequest,
)
from src.core.config import get_settings
from src.core.privacy import mask_text
from src.domain.tools import ToolFailure
from src.review.service import ReviewConflict

router = APIRouter()


def admin_actor(x_api_key: str = Header(default="")) -> str:
    keys = get_settings().admin_api_keys.get_secret_value()
    for entry in keys.split(","):
        actor, sep, key = entry.partition("=")
        if sep and actor.strip() and key.strip() and hmac.compare_digest(key.strip(), x_api_key):
            return "admin:" + actor.strip()
    raise HTTPException(status_code=403, detail="Cần X-API-Key Admin hợp lệ")


@router.get("/tools")
def list_tools(svc: Svc):
    return {"tools": svc.tools.registry.schemas(allow_write=True)}


@router.post("/tools/{name}")
def call_tool(name: str, req: ToolCallRequest, svc: Svc):
    if len(json.dumps(req.arguments, ensure_ascii=False)) > 24000:
        raise HTTPException(status_code=422, detail="Tool arguments quá dài")
    ctx = svc.tools.context(
        question=req.question,
        session_id=req.session_id,
        request_id=req.request_id,
        method=req.method,
        filters=req.filters,
    )
    result = svc.tools.registry.call(name, req.arguments, ctx, call_id="direct-call")
    payload = {
        "tool": name,
        "result": result.model_dump(mode="json"),
        "snapshot_id": ctx.snapshot_id,
    }
    svc.tools.store.record_trace(ctx.trace_id, payload)
    return payload | {"trace_id": ctx.trace_id, "actions": ctx.actions}


@router.post("/reviews/{review_id}/contact")
def set_contact(
    review_id: str, req: ContactRequest, svc: Svc, x_contact_token: str = Header(default="")
):
    svc.tools.review.set_contact(review_id, x_contact_token, req.model_dump())
    return {"review_id": review_id, "contact_received": True}


@router.get("/reviews/{review_id}")
def get_review(review_id: str, svc: Svc, actor: str = Depends(admin_actor)):
    result = svc.tools.review.get(review_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu")
    return result


@router.post("/reviews/{review_id}/actions")
def review_action(review_id: str, req: ReviewAction, svc: Svc, actor: str = Depends(admin_actor)):
    return svc.tools.review.transition(review_id, actor=actor, **req.model_dump())


@router.post("/snapshots/{snapshot_id}/activate")
def activate(snapshot_id: str, req: ActivateSnapshot, svc: Svc, actor: str = Depends(admin_actor)):
    return svc.tools.review.activate_snapshot(snapshot_id, actor, req.reason)


@router.get("/traces/{trace_id}")
def get_trace(trace_id: str, svc: Svc, actor: str = Depends(admin_actor)):
    value = svc.tools.store.trace(trace_id)
    if value is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy trace")
    return value


@router.post("/feedback")
def feedback(req: FeedbackRequest, svc: Svc):
    """👍/👎 gắn trace của một lượt chat; gửi lại thì ghi đè. Comment mask PII trước khi lưu."""
    if svc.tools.store.trace(req.trace_id) is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy trace")
    comment = mask_text(req.comment.strip()) if req.comment and req.comment.strip() else None
    svc.tools.store.record_feedback(req.trace_id, req.rating, comment)
    return {"trace_id": req.trace_id, "rating": req.rating, "saved": True}


def install_handlers(app):
    from fastapi.responses import JSONResponse

    @app.exception_handler(ToolFailure)
    async def tool_failure(_, exc):
        return JSONResponse(
            status_code=403 if exc.error.code == "not_permitted" else 400,
            content={"error": exc.error.model_dump()},
        )

    @app.exception_handler(ReviewConflict)
    async def conflict(_, exc):
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "validation_error",
                    "message": str(exc),
                }
            },
        )

    @app.exception_handler(ValueError)
    async def invalid_value(_, exc):
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": str(exc)}},
        )
