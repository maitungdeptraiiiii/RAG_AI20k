"""API W05: hàng chờ duyệt, sửa / duyệt / từ chối, phụ lục, cảnh báo, bản phát hành + rollback, monitor.

Văn bản luật phát hiện được đi qua cổng và tự áp dụng; "duyệt" chỉ dành cho mục bị giữ và cần `digest` của bản đã xem.

Lỗi: dữ liệu sai / sai bước -> 400; mục đã bị người khác sửa -> 409; không thấy -> 404; AI lỗi -> 502.
`CONFIG.context` () -> W05Context (server đặt: bối cảnh của kho luật); `CONFIG.watched` () -> danh sách theo dõi | None (mặc định
theo gói); `CONFIG.owner_of_contract` (mã hợp đồng) -> chủ sở hữu | None (server nối vào kho hợp đồng).

Danh tính: người thực hiện (`actor`) luôn là người đăng nhập, không lấy từ body. User chỉ thấy phụ lục và cảnh báo của hợp
đồng mình; Admin thấy tất cả (cổng truy cập chặn Admin sửa phụ lục)."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

import access
from rag.contracts.llm_json import ContractAIError
from rag.watch.releases import DriftError
from rag.watch.store import InvalidTransition, StaleItemError

log = logging.getLogger(__name__)

CONFIG = SimpleNamespace(context=None, watched=lambda: None, cycle_minutes=60, owner_of_contract=lambda cid: None,
                         present_status=None, present_switch=None, present_rollback=None)   # chế độ trình diễn (server gán khi bật)
_CTX = None
_CTX_LOCK = threading.Lock()
_SEEN = None            # (release_id, legal_snapshot_id) server đã kích hoạt lần cuối
_FOLLOWED = None        # bối cảnh `_SEEN` thuộc về (chế độ `context`)


def default_sync_graph(snaps, release=None, base_snapshot_id=None) -> dict:
    from rag.legal.graph.service import open_store, sync_legal_graph
    store = open_store()
    if store is None:
        return {"status": "disabled"}
    try:
        return sync_legal_graph(snaps, store, release=release, base_snapshot_id=base_snapshot_id)
    finally:
        store.close()


def publish_hook(ctx, *, reindex, sync_graph=None):
    """Việc sau mỗi bản phát hành: nối chuỗi W05 -> đồng bộ đồ thị luật -> dựng lại chỉ mục chat (`reindex` không ép)."""
    from rag.watch import after_release
    sync = sync_graph or default_sync_graph

    def hook(old, new) -> None:
        global _SEEN
        after_release(ctx, old, new)
        _SEEN = (new.release_id, new.legal_snapshot_id)
        try:
            graph = default_sync_graph(ctx.snapshots, new, old.legal_snapshot_id) if sync_graph is None else sync(ctx.snapshots)
        except Exception as exc:  # noqa: BLE001 — đồ thị là phần phụ
            log.exception("Chưa đồng bộ được đồ thị luật sau bản phát hành %s", new.release_id)
            graph = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        ctx.releases.record_graph(new.release_id, graph)
        reindex()
    return hook


def enable(*, data_dir, snapshots, contracts, llm_factory, reindex, w05_dir=None, sync_graph=None,
           context=None) -> None:
    """Bật API W05 trên server. `context` () -> W05Context: bối cảnh DUY NHẤT của server, do kho luật mở sẵn (đã gắn cổng
    và hook sau phát hành); không có thì dựng lười ở lần gọi đầu với CHUNG SnapshotManager của kho luật chat: sau mỗi bản
    phát hành: nối chuỗi W05 -> đồng bộ đồ thị luật -> dựng lại chỉ mục chat cho snapshot mới."""
    from rag.watch import open_context

    def follow(ctx) -> None:
        """Bản phát hành có thể do tiến trình khác tạo (CLI): đọc lại con trỏ RELEASE; đổi thì kích hoạt bộ gói, đổi
        snapshot luật thì dựng lại chỉ mục chat."""
        global _SEEN
        rel = ctx.releases.activate()
        seen = (rel.release_id, rel.legal_snapshot_id)
        if _SEEN is not None and seen != _SEEN and seen[1] != _SEEN[1]:
            reindex()
        _SEEN = seen

    def build():
        global _CTX, _SEEN, _FOLLOWED
        with _CTX_LOCK:
            if context is not None:
                ctx = context()                 # không giữ lại: server dựng lại kho luật (backend) thì ctx đổi theo
                if ctx is not _FOLLOWED:
                    _FOLLOWED, _SEEN = ctx, None
                follow(ctx)
                return ctx
            if _CTX is not None:
                follow(_CTX)
                return _CTX
            ctx = open_context(Path(data_dir()), llm_factory=llm_factory, contracts=contracts,
                               snapshots=snapshots(), w05_dir=Path(w05_dir) if w05_dir else None,
                               on_published=lambda c: publish_hook(c, reindex=reindex, sync_graph=sync_graph))
            _CTX = ctx
            rel = ctx.releases.current()
            _SEEN = (rel.release_id, rel.legal_snapshot_id)
            return _CTX
    CONFIG.context = build


def ensure_ready() -> None:
    """Gọi trước mọi lần soát hợp đồng: W05 bật thì bộ gói đúng bản phát hành hiện hành đã được kích hoạt."""
    if CONFIG.context is not None:
        CONFIG.context()


_READY_PREFIXES = ("/api/contracts", "/api/contract-studio", "/api/rules")


class _ReadyMiddleware:
    """Trước mọi request đọc gói luật (hợp đồng, studio, hồ sơ): kích hoạt bộ gói của bản phát hành hiện hành."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        # chỉ người đã đăng nhập mới kích hoạt bộ gói; yêu cầu ẩn danh bị cổng truy cập từ chối ngay, không tốn công này
        if scope["type"] == "http" and scope.get("principal") is not None \
                and scope.get("path", "").startswith(_READY_PREFIXES):
            ensure_ready()
        await self.app(scope, receive, send)


def ready_middleware():
    from starlette.middleware import Middleware
    return Middleware(_ReadyMiddleware)


def current_release_id() -> str | None:
    return CONFIG.context().releases.current().release_id if CONFIG.context is not None else None


def start_watcher(every_minutes: float, replay: bool) -> threading.Thread:
    """Luồng nền kiểm nguồn theo chu kỳ (bonus "lập lịch chạy tự động trong môi trường demo")."""
    def loop() -> None:
        while True:
            try:
                detect({"actor": "scheduler", "replay": replay})
            except Exception:  # noqa: BLE001 — một lần lỗi không dừng lịch; lỗi đã ghi vào watch_runs
                log.exception("Lần kiểm nguồn theo lịch lỗi")
            time.sleep(max(1.0, every_minutes * 60))
    t = threading.Thread(target=loop, name="w05-watcher", daemon=True)
    t.start()
    return t


def _ctx():
    if CONFIG.context is None:
        raise LookupError("W05 chưa bật trên server")
    return CONFIG.context()


def _item(it) -> dict:
    d = asdict(it)
    d["created_at"], d["updated_at"] = it.created_at.isoformat(), it.updated_at.isoformat()
    return d


async def _call(fn, *args) -> Response:
    try:
        out = await asyncio.get_running_loop().run_in_executor(None, fn, *args)
    except (StaleItemError, DriftError) as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    except LookupError as e:
        return JSONResponse({"error": str(e) or "Không tìm thấy"}, status_code=404)
    except KeyError as e:
        return JSONResponse({"error": f"Không tìm thấy {e}"}, status_code=404)
    except ContractAIError as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    except (InvalidTransition, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if isinstance(out, Response):
        return out
    return JSONResponse(out)


async def _body(request: Request) -> dict:
    """Body JSON; `actor` luôn là người đăng nhập (giá trị client gửi bị bỏ)."""
    actor = access.require_principal(request).username
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        data = {}
    return {**(data if isinstance(data, dict) else {}), "actor": actor}


def _actor(body: dict) -> str:
    actor = str(body.get("actor") or "").strip()
    if not actor:
        raise ValueError("Cần tên người thực hiện")
    return actor


# --- thao tác ----------------------------------------------------------------------------

def item_owner(item_id: str) -> access.Owned:
    """Bộ tra chủ cho cổng truy cập: chủ của hợp đồng mà mục gắn vào + loại mục; KeyError nếu mục không có.
    Chưa cấu hình bối cảnh: chưa có chủ, chưa biết loại (User 404, Admin đi tiếp tới lỗi của chính W05)."""
    if CONFIG.context is None:
        return access.Owned(None, None)
    it = CONFIG.context().ws.get(item_id)
    return access.Owned(CONFIG.owner_of_contract(it.contract_id) if it.contract_id else None, it.kind)


def list_items(kind: str | None, state: str | None, viewer: access.Principal) -> list:
    items = _ctx().ws.list(kind=kind or None, states=[state] if state else None)
    if viewer.role != "admin":
        items = [i for i in items if i.kind == "amendment" and i.contract_id
                 and CONFIG.owner_of_contract(i.contract_id) == viewer.username]
    return [_item(i) for i in items]


def list_alerts(open_only: bool, contract_id: str | None, viewer: access.Principal) -> list:
    alerts = _ctx().ws.alerts(open_only=open_only, contract_id=contract_id)
    if viewer.role == "admin":
        return alerts
    owners = {}
    for cid in {a["contract_id"] for a in alerts}:
        owners[cid] = CONFIG.owner_of_contract(cid)
    return [a for a in alerts if owners[a["contract_id"]] == viewer.username]


def item_detail(item_id: str) -> dict:
    ctx = _ctx()
    it = ctx.ws.get(item_id)
    return {"item": _item(it), "audit": [{**asdict(a), "at": a.at.isoformat()} for a in ctx.ws.audit(item_id)]}


def edit(item_id: str, body: dict) -> dict:
    from rag.watch import appendix
    from rag.watch.law_flow import edit_law_change
    from rag.watch.pack_change import edit_pack_change
    ctx, actor = _ctx(), _actor(body)
    version = int(body.get("expected_version") or 0) or None
    if version is None:
        raise ValueError("Thiếu expected_version")
    kind = ctx.ws.get(item_id).kind
    if kind == "law_change":
        return _item(edit_law_change(ctx.ws, item_id, actor=actor, edits=body.get("edits") or {},
                                     expected_version=version))
    if kind == "pack_change":
        return _item(edit_pack_change(ctx, item_id, actor=actor, proposal=body.get("proposal") or {},
                                      expected_version=version))
    if kind == "amendment":
        if "brief" in body:
            return _item(appendix.edit_brief(ctx.ws, item_id, actor=actor, brief=body["brief"], expected_version=version))
        if "outline" in body:
            return _item(appendix.edit_outline(ctx.ws, item_id, actor=actor, outline=body["outline"],
                                               expected_version=version))
        if "draft" in body:
            return _item(appendix.edit_draft(ctx, item_id, actor=actor, draft=body["draft"], expected_version=version))
        raise ValueError("Cần brief, outline hoặc draft")
    raise ValueError(f"Mục loại {kind} không sửa được")


def approve(item_id: str, body: dict) -> dict:
    from rag.watch.appendix import approve_amendment
    from rag.watch.law_flow import apply_law_change
    from rag.watch.pack_change import approve_pack_change
    ctx, actor, note = _ctx(), _actor(body), str(body.get("note") or "").strip()
    kind = ctx.ws.get(item_id).kind
    if not note:
        raise ValueError("Ghi chú duyệt là bắt buộc")
    if kind == "law_change":
        digest = str(body.get("digest") or "").strip()
        if not digest:
            raise ValueError("Cần digest của bản đã xem")
        version = body.get("content_version")
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError("Cần content_version của bản đã xem")
        return _item(apply_law_change(ctx, item_id, actor=actor, note=note, digest=digest, content_version=version))
    if kind == "pack_change":
        return _item(approve_pack_change(ctx, item_id, actor=actor, note=note))
    if kind == "amendment":
        return _item(approve_amendment(ctx.ws, item_id, actor=actor, note=note))
    raise ValueError(f"Mục loại {kind} không có bước duyệt")


def reject(item_id: str, body: dict) -> dict:
    ctx, actor = _ctx(), _actor(body)
    reason = str(body.get("reason") or "")
    kind = ctx.ws.get(item_id).kind
    if kind == "source_error":
        return _item(ctx.ws.transition(item_id, "dismissed", actor=actor, action="dismiss", reason=reason or None))
    if kind == "law_change":
        from rag.watch.law_flow import reject_law_change
        return _item(reject_law_change(ctx, item_id, actor=actor, reason=reason))
    return _item(ctx.ws.transition(item_id, "rejected", actor=actor, action="reject", reason=reason))


def amendment_step(item_id: str, step: str, body: dict) -> dict:
    from rag.watch import appendix
    ctx, actor = _ctx(), _actor(body)
    fn = {"outline": appendix.propose_outline, "draft": appendix.write_draft, "check": appendix.check_draft}[step]
    return _item(fn(ctx, item_id, actor=actor))


def answer(item_id: str, body: dict) -> dict:
    from rag.watch.recheck import answer_missing
    answers = body.get("answers")
    if not isinstance(answers, dict) or not answers:
        raise ValueError("Cần câu trả lời dạng {dữ kiện: giá trị}")
    return _item(answer_missing(_ctx(), item_id, actor=_actor(body), answers=answers))


def publish(item_id: str, body: dict) -> dict:
    from rag.watch.appendix import publish_amendment
    return _item(publish_amendment(_ctx().ws, item_id, actor=_actor(body)))


def download(item_id: str) -> Response:
    from rag.watch.appendix import render_amendment
    name, data = render_amendment(_ctx().ws, item_id)
    return Response(data, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


_REPLAY_FILES = {"main": "replay.json", "conflict": "replay-conflict.json"}


def _replay_path(w05_dir: Path, replay) -> Path | None:
    """Nguồn phát lại: true / "main" -> replay.json (NĐ 293), "conflict" -> replay-conflict.json (2 văn bản DEMO)."""
    if replay is None or replay is False:
        return None
    name = _REPLAY_FILES.get("main" if replay is True else replay) if isinstance(replay, (bool, str)) else None
    if name is None:
        raise ValueError("replay chỉ nhận true / main / conflict")
    path = Path(w05_dir) / name
    if not path.is_file():
        raise ValueError(f"Chưa có dữ liệu phát lại (w05/{name})")
    return path


def detect(body: dict) -> dict:
    from rag.watch.detect import ReplaySource, VbplSource, run_detection
    ctx = _ctx()
    _actor(body)
    path = _replay_path(ctx.w05_dir, body.get("replay"))
    if path is not None:
        src, mode = ReplaySource(path), "replay"
    else:
        from rag.ingest.vbpl import VbplClient
        src, mode = VbplSource(VbplClient(), ctx.snapshots.legal_dir / "raw"), "vbpl"
    return run_detection(ctx.ws, ctx.snapshots, src, mode=mode, watched=CONFIG.watched(), ctx=ctx)


def rollback(release_id: str, body: dict) -> dict:
    from rag.watch.monitor import rollback_and_verify
    reason = str(body.get("reason") or "").strip()
    if not reason:
        raise ValueError("Rollback phải có lý do")
    return rollback_and_verify(_ctx(), release_id, actor=_actor(body), reason=reason)


def reprocess(release_id: str, body: dict) -> dict:
    from rag.watch import reprocess_release
    return reprocess_release(_ctx(), release_id, actor=_actor(body))


def close_alert(alert_id: int, body: dict) -> dict:
    _ctx().ws.close_alert(alert_id, _actor(body))
    return {"closed": alert_id}


def monitor() -> dict:
    from rag.watch.monitor import monitor_summary
    return monitor_summary(_ctx(), cycle_minutes=CONFIG.cycle_minutes)


# --- HTTP ----------------------------------------------------------------------------------

async def h_items(request: Request) -> Response:
    q = request.query_params
    return await _call(list_items, q.get("kind"), q.get("state"), access.require_principal(request))


async def h_item(request: Request) -> Response:
    return await _call(item_detail, request.path_params["item_id"])


def _post(fn):
    async def handler(request: Request) -> Response:
        body = await _body(request)
        return await _call(fn, request.path_params["item_id"], body)
    return handler


def _step(step: str):
    async def handler(request: Request) -> Response:
        body = await _body(request)
        return await _call(amendment_step, request.path_params["item_id"], step, body)
    return handler


async def h_download(request: Request) -> Response:
    return await _call(download, request.path_params["item_id"])


async def h_detect(request: Request) -> Response:
    return await _call(detect, await _body(request))


def list_releases() -> list:
    ctx = _ctx()
    return [{**r.to_json(), "audit": [{**asdict(a), "at": a.at.isoformat()}
                                      for a in ctx.ws.audit(f"release:{r.release_id}")]}
            for r in ctx.releases.list()]


async def h_releases(request: Request) -> Response:
    return await _call(list_releases)


def release_changes(release_id: str) -> dict:
    from rag.watch.release_notes import release_changes as notes
    return notes(_ctx(), release_id)


async def h_release_changes(request: Request) -> Response:
    return await _call(release_changes, request.path_params["release_id"])


async def h_rollback(request: Request) -> Response:
    return await _call(rollback, request.path_params["release_id"], await _body(request))


async def h_reprocess(request: Request) -> Response:
    return await _call(reprocess, request.path_params["release_id"], await _body(request))


async def h_alerts(request: Request) -> Response:
    q = request.query_params
    return await _call(list_alerts, q.get("all") != "1", q.get("contract_id") or None, access.require_principal(request))


async def h_close_alert(request: Request) -> Response:
    return await _call(close_alert, int(request.path_params["alert_id"]), await _body(request))


def demo_status() -> dict:
    return CONFIG.present_status() if CONFIG.present_status is not None else {"enabled": False}


def demo_switch(which: str) -> dict:
    if CONFIG.present_switch is None:
        raise LookupError("Chưa bật chế độ trình diễn (W05_PRESENT_DIR)")
    return CONFIG.present_switch(which)


def demo_rollback(reason: str, actor: str) -> dict:
    if CONFIG.present_rollback is None:
        raise LookupError("Chưa bật chế độ trình diễn (W05_PRESENT_DIR)")
    if not reason.strip():
        raise ValueError("Rollback phải có lý do")
    return CONFIG.present_rollback(reason.strip(), actor)


async def h_demo_rollback(request: Request) -> Response:
    body = await _body(request)
    return await _call(demo_rollback, str(body.get("reason") or ""), body["actor"])


async def h_demo(request: Request) -> Response:
    return await _call(demo_status)


async def h_demo_play(request: Request) -> Response:
    return await _call(demo_switch, "after")


async def h_demo_reset(request: Request) -> Response:
    return await _call(demo_switch, "before")


def my_impacts(viewer: access.Principal) -> list:
    from rag.watch.user_view import impacts_for
    return impacts_for(_ctx(), CONFIG.owner_of_contract, viewer.username, viewer.role)


async def h_my_impacts(request: Request) -> Response:
    return await _call(my_impacts, access.require_principal(request))


async def h_monitor(request: Request) -> Response:
    return await _call(monitor)


routes = [
    Route("/api/w05/items", h_items, methods=["GET"]),
    Route("/api/w05/items/{item_id}", h_item, methods=["GET"]),
    Route("/api/w05/items/{item_id}/edit", _post(edit), methods=["POST"]),
    Route("/api/w05/items/{item_id}/approve", _post(approve), methods=["POST"]),
    Route("/api/w05/items/{item_id}/reject", _post(reject), methods=["POST"]),
    Route("/api/w05/items/{item_id}/answer", _post(answer), methods=["POST"]),
    Route("/api/w05/items/{item_id}/outline", _step("outline"), methods=["POST"]),
    Route("/api/w05/items/{item_id}/draft", _step("draft"), methods=["POST"]),
    Route("/api/w05/items/{item_id}/check", _step("check"), methods=["POST"]),
    Route("/api/w05/items/{item_id}/publish", _post(publish), methods=["POST"]),
    Route("/api/w05/items/{item_id}/download", h_download, methods=["GET"]),
    Route("/api/w05/detect", h_detect, methods=["POST"]),
    Route("/api/w05/releases", h_releases, methods=["GET"]),
    Route("/api/w05/releases/{release_id}/changes", h_release_changes, methods=["GET"]),
    Route("/api/w05/releases/{release_id}/rollback", h_rollback, methods=["POST"]),
    Route("/api/w05/releases/{release_id}/reprocess", h_reprocess, methods=["POST"]),
    Route("/api/w05/alerts", h_alerts, methods=["GET"]),
    Route("/api/w05/alerts/{alert_id:int}/close", h_close_alert, methods=["POST"]),
    Route("/api/w05/my-impacts", h_my_impacts, methods=["GET"]),
    Route("/api/w05/demo", h_demo, methods=["GET"]),
    Route("/api/w05/demo/play", h_demo_play, methods=["POST"]),
    Route("/api/w05/demo/reset", h_demo_reset, methods=["POST"]),
    Route("/api/w05/demo/rollback", h_demo_rollback, methods=["POST"]),
    Route("/api/w05/monitor", h_monitor, methods=["GET"]),
]
