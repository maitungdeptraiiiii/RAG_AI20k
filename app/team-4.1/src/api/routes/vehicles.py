"""Trang quản lý thông tin xe: chỉ đọc bảng nghiệp vụ của snapshot, không đọc tài liệu."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from src.api.deps import Svc
from src.review.vehicle_admin import detail, overview

# Development-only admin page. Re-add admin_actor before exposing this route publicly.
router = APIRouter(prefix="/admin/vehicles")

HIDDEN = {"doc_id", "batch_id", "row_id"}


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()


def _clean(value):
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if k not in HIDDEN}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _facts(svc, snapshot_id: str | None) -> dict:
    try:
        payload = svc.tools.store.vehicle_facts(snapshot_id)
    except SQLAlchemyError as exc:
        raise HTTPException(500, "Không thể đọc dữ liệu xe") from exc
    if payload is None:
        message = "Không tìm thấy snapshot" if snapshot_id else "Chưa có snapshot active"
        raise HTTPException(404, message)
    return payload


@router.get("")
def list_vehicles(svc: Svc, snapshot_id: str | None = None):
    payload, today = _facts(svc, snapshot_id), _today()
    snapshot = payload["snapshot"]
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "activated_at": snapshot["activated_at"],
        "today": today,
        "vehicles": overview(snapshot["catalog"], payload["facts"], today),
    }


@router.get("/{model}")
def vehicle(model: str, svc: Svc, snapshot_id: str | None = None):
    payload, today = _facts(svc, snapshot_id), _today()
    result = detail(model, payload["snapshot"]["catalog"], payload["facts"], today)
    if result is None:
        raise HTTPException(404, "Không tìm thấy mẫu xe trong snapshot")
    return _clean({"snapshot_id": payload["snapshot"]["snapshot_id"], "today": today, **result})
