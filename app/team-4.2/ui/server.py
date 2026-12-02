"""FastAPI / Starlette Web Server cho UI RAG Team 4.2.

Chạy server tại gốc repo:
    python app/team-4.2/ui/server.py
Hoặc:
    uvicorn app.team-4.2.ui.server:app --host 0.0.0.0 --port 8501 --reload

Endpoints:
    GET  /           -> Giao diện web Perplexity UI (index.html)
    GET  /upload     -> Trang nạp tài liệu + báo cáo chi tiết sau OCR (upload.html)
    GET  /api/ingest_reports            -> Danh sách báo cáo ingest đã lưu (tóm tắt)
    GET  /api/ingest_reports/{doc_id}   -> Báo cáo chi tiết: từng trang, độ tin cậy OCR, độ đầy đủ
    GET  /contracts  -> chuyển sang /contract-studio/ (trang soát hợp đồng cũ đã gỡ; ?cid=<id> thành ?contract=<id>)
    GET  /review     -> Trang duyệt kho luật có phiên bản (review.html)
    GET  /api/legal/reviews?status=open|resolved|all     -> Danh sách mục cần duyệt
    GET  /api/legal/reviews/{review_id}                  -> Chi tiết: chỉ dẫn gốc, thao tác, trước/sau
    POST /api/legal/reviews/{review_id}/decision         -> approve / reject / correct: vào hàng đợi ghi, 202 {job_id}
    /api/legal/uploads..., /api/legal/jobs/{id}, /api/legal/reindex, /api/legal/pending-base-laws -> ui/legal_api.py
    GET  /api/info   -> Danh sách bộ luật đã index, số chunk, thông tin mô hình
    POST /api/chat   -> Truy vấn RAG, trả lời + căn cứ pháp lý + thống kê ranking
    POST /api/ingest -> Tải lên file mới hoặc nạp URL luật vào kho
    GET  /login, /admin, /api/auth/*  -> đăng nhập / trang Admin (ui/access.py)

Mọi route đều qua bảng chính sách mặc định-từ-chối `access.POLICY`: thêm route mới mà quên khai báo thì server
không khởi động (access.UnclassifiedRoute).
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
import logging
import os
import threading
from pathlib import Path
import sys
from typing import Any
from threading import RLock

# Đảm bảo import được package rag khi chạy trực tiếp từ bất kỳ thư mục nào
_HERE = Path(__file__).resolve().parent
_TEAM_DIR = _HERE.parent
_SRC_DIR = _TEAM_DIR / "src"
_REPO_ROOT = _TEAM_DIR.parent.parent
for _p in (_SRC_DIR, _REPO_ROOT, _HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import hashlib
import html
import json
import re
import time
from contextlib import contextmanager
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response, PlainTextResponse, RedirectResponse, StreamingResponse
from starlette.routing import Route

from rag.config import Settings
from rag.ingest.loaders import is_url
from rag.ingest.netguard import assert_public_http_url
from rag.ingest.user_docs import UserVisibleDocs
from rag.pipeline import AskTrace, IngestReport, RAGPipeline
from rag.quality.pii import MaskState
from rag.agent import AgentConfig, AgentPipeline

import contracts_api
import legal_api
import contract_studio
import contract_dossier
import contract_versions
import w05_api
import access
import manage_users

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("rag.ui.server")

# Thư mục gốc UI
UI_DIR = Path(__file__).resolve().parent
HTML_PATH = UI_DIR / "index.html"
UPLOAD_HTML_PATH = UI_DIR / "upload.html"
UPLOAD_LEGAL_JS_PATH = UI_DIR / "upload_legal.js"
CONTRACTS_JS_PATH = UI_DIR / "contracts.js"
REVIEW_HTML_PATH = UI_DIR / "review.html"
CONTRACT_ASK_HTML_PATH = UI_DIR / "contract_ask.html"
CONTRACT_ASK_JS_PATH = UI_DIR / "contract_ask.js"
CONTRACT_QA_JS_PATH = UI_DIR / "contract_qa.js"
LOGIN_HTML_PATH = UI_DIR / "login.html"
ADMIN_HTML_PATH = UI_DIR / "admin.html"

_pipeline: RAGPipeline | None = None
_settings: Settings | None = None
_executor = ThreadPoolExecutor(max_workers=2)
_agent_pipeline: AgentPipeline | None = None
_pipeline_init_lock = RLock()

# Bảng tra PII (placeholder <-> giá trị gốc) theo phiên chat, chỉ nằm trong RAM của server.
# Cùng một session_id -> cùng một khách hàng luôn là cùng placeholder qua các lượt hỏi.
_MAX_PII_SESSIONS = 500
_pii_states: OrderedDict[str, MaskState] = OrderedDict()
_pii_lock = threading.Lock()


def get_mask_state(session_id: str | None) -> MaskState:
    """Bảng PII theo khóa phiên. Người gọi (handle_chat) khóa theo `tên người dùng:session_id` để hai người dùng có cùng
    session_id không bao giờ dùng chung bảng; không có session_id thì mỗi lần một bảng mới."""
    if not session_id:
        return RAGPipeline.new_query_mask_state()
    with _pii_lock:
        state = _pii_states.pop(session_id, None) or RAGPipeline.new_query_mask_state()
        _pii_states[session_id] = state          # đưa lên cuối = dùng gần nhất
        while len(_pii_states) > _MAX_PII_SESSIONS:
            _pii_states.popitem(last=False)
        return state


def get_pipeline() -> tuple[RAGPipeline, Settings]:
    with _pipeline_init_lock:
        return _get_pipeline()


def _get_pipeline() -> tuple[RAGPipeline, Settings]:
    global _pipeline, _settings
    if _pipeline is None:
        log.info("Khởi tạo RAGPipeline...")
        _settings = Settings.load()
        _pipeline = RAGPipeline.from_settings(_settings)
        log.info(
            "RAGPipeline sẵn sàng: %d chunks, %d docs",
            len(_pipeline.store),
            len(_pipeline.store.docs()),
        )
    return _pipeline, _settings


def get_agent_pipeline() -> AgentPipeline:
    """Reuse the open index; each agent run owns independent state and budgets."""
    global _agent_pipeline
    with _pipeline_init_lock:
        baseline, settings = get_pipeline()
        if _agent_pipeline is None or _agent_pipeline.baseline is not baseline:
            _agent_pipeline = AgentPipeline(baseline, AgentConfig.from_settings(settings))
        return _agent_pipeline


async def handle_index(request: Request) -> HTMLResponse:
    """Trả về file index.html (giao diện User). Admin có trang quản trị riêng nên được chuyển sang /admin."""
    principal = access.principal_of(request)
    if principal is not None and principal.role == "admin":
        return RedirectResponse("/admin", status_code=302)
    if not HTML_PATH.exists():
        return HTMLResponse("<h1>index.html chưa được tạo</h1>", status_code=404)
    content = HTML_PATH.read_text(encoding="utf-8")
    return HTMLResponse(content)


def _legal_store():
    """Kho luật có phiên bản (snapshot đang công bố); None nếu chưa dùng được."""
    try:
        return legal_api.get_backend().snapshots.store()
    except Exception:  # noqa: BLE001 — /api/info không được hỏng vì kho luật
        log.exception("Không đọc được kho luật có phiên bản cho /api/info")
        return None


def _user_docs() -> UserVisibleDocs:
    """Tập tài liệu thường Admin đánh dấu "dùng cho User" (file nằm cạnh kho tài khoản; đọc lại mỗi lần gọi)."""
    return UserVisibleDocs(access.auth_dir() / "user_visible_docs.json")


def _served_release() -> dict:
    """Bản phát hành luật hiện hành (nguồn duy nhất của phiên bản phục vụ); không đọc được thì None, không làm hỏng /api/info."""
    try:
        release = legal_api.get_backend().ctx.releases.current()
        return {"release_id": release.release_id, "legal_snapshot_id": release.legal_snapshot_id}
    except Exception:  # noqa: BLE001
        log.exception("Không đọc được bản phát hành hiện hành cho /api/info")
        return {"release_id": None, "legal_snapshot_id": None}


async def handle_info(request: Request) -> JSONResponse:
    """Thông tin hai kho: văn bản pháp luật (kho có phiên bản) và tài liệu thường (kho cũ, bỏ 6 bộ luật đã chuyển).
    User chỉ nhận kho luật; danh sách tài liệu thường, số chunk và cấu hình mô hình chỉ dành cho Admin."""
    from datetime import date as _date

    principal = access.require_principal(request)

    from rag.temporal.status import legacy_documents, legal_overview

    pipeline, settings = get_pipeline()
    docs = legacy_documents(pipeline.store.docs(), _legacy_map())

    def legal():
        store = _legal_store()
        return legal_overview(store, _date.today()) if store is not None else None
    legal_docs = await asyncio.get_running_loop().run_in_executor(_executor, legal)
    overview = {
        "status": "ready",
        "legal_docs": legal_docs or [],
        "legal_total": len(legal_docs or []),
        "legal_ready": legal_docs is not None,
    }
    if principal.role != "admin":
        return JSONResponse(overview)
    overview |= _served_release()          # phiên bản luật đang phục vụ: chỉ Admin thấy (User nhận bản rút gọn)
    visible = _user_docs().visible_ids()
    adv_parts = []
    if settings.decomp_enabled:
        adv_parts.append("Decomposition")
    if settings.listwise_enabled:
        adv_parts.append("Gated Listwise")
    if settings.advanced:
        adv_parts.append(settings.advanced.upper())
    advanced_str = " + ".join(adv_parts) if adv_parts else "None"

    return JSONResponse({
        **overview,
        "total_chunks": sum(d.n_chunks for d in docs),
        "docs": [
            {
                "doc_id": d.doc_id,
                "source": d.source,
                "n_chunks": d.n_chunks,
                "user_visible": d.doc_id in visible,
            }
            for d in docs
        ],
        "settings": {
            "llm_model": settings.llm_model,
            "embed_model": settings.embed_model,
            "embed_dim": settings.embed_dim,
            "rerank_backend": settings.rerank_backend,
            "advanced": advanced_str,
            "decomp_enabled": settings.decomp_enabled,
            "listwise_enabled": settings.listwise_enabled,
            "listwise_model": settings.listwise_model,
            "condense_model": settings.condense_model,
            "context_min_p": settings.context_min_p,
            "top_k": settings.top_k,
            "ocr": settings.ocr_model if settings.ocr_engine.lower() == "gemini" else None,
        },
    })


def _ordinary_doc_ids() -> set[str]:
    """doc_id của tài liệu thường trong kho cũ (bỏ các bộ luật đã chuyển) — cùng cách tra với `docs` của /api/info."""
    from rag.temporal.status import legacy_documents

    pipeline, _ = get_pipeline()
    return {d.doc_id for d in legacy_documents(pipeline.store.docs(), _legacy_map())}


async def handle_mark_user_visible(request: Request) -> JSONResponse:
    """Admin đánh dấu (hoặc bỏ) một tài liệu thường là "dùng cho User": chỉ tài liệu đã đánh dấu mới vào Think của User."""
    doc_id = request.path_params["doc_id"]
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("visible"), bool):
        return JSONResponse({"error": "Cần gửi {\"visible\": true} hoặc {\"visible\": false}"}, status_code=400)
    if doc_id not in _ordinary_doc_ids():
        return JSONResponse({"error": "Không tìm thấy tài liệu"}, status_code=404)
    await run_in_threadpool(_user_docs().set_visible, doc_id, body["visible"])
    return JSONResponse({"doc_id": doc_id, "visible": body["visible"]})


def _format_hits(hits: list, chunks_map: dict, limit: int = 5) -> list[dict[str, Any]]:
    rows = []
    for h in hits[:limit]:
        c = chunks_map.get(h.chunk_id)
        rows.append({
            "rank": h.rank,
            "score": round(float(h.score), 4),
            "source": c.source if c else "",
            "section": c.section if c else "",
            "page": c.page_start if c else None,
            "text": " ".join(c.text.split())[:180] if c else "",
        })
    return rows


def _sync_ask(query: str, pipeline: RAGPipeline | AgentPipeline, mask_state: MaskState,
              history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if isinstance(pipeline, AgentPipeline):       # agent multi-hop: chưa hỗ trợ che PII câu hỏi
        return pipeline.ask_debug(query, history=history).to_response(query)
    trace: AskTrace = pipeline.ask_debug(query, history=history, mask_state=mask_state)
    chunks = pipeline.retriever.chunks

    # Danh sách các khối context thực tế đưa vào LLM
    scores_map = {h.chunk_id: round(float(h.score), 4) for h in trace.retrieval.ranked}
    sources = []
    for b in trace.context.blocks:
        c = b.chunk
        score = scores_map.get(c.chunk_id, 0.0)
        sources.append({
            "n": b.n,
            "chunk_id": c.chunk_id,
            "source": c.source,
            "section": c.section or "Không có tiêu đề",
            "page": c.page_start,
            "score": score,
            "text": c.text,
        })

    # Citations thực tế trong câu trả lời
    citations = []
    for c in trace.answer.citations:
        chunk_obj = chunks.get(c.chunk_id)
        citations.append({
            "n": c.n,
            "chunk_id": c.chunk_id,
            "source": c.source,
            "section": chunk_obj.section if chunk_obj else "Căn cứ pháp lý",
            "page": c.page,
            "quote": c.quote,
            "score": scores_map.get(c.chunk_id, 0.0),
            "text": chunk_obj.text if chunk_obj else "",
        })

    # Chi tiết từng arm retrieval để minh bạch quá trình tra cứu
    res = trace.retrieval
    arms_data = {}
    for arm_name, arm_hits in res.arms.items():
        arms_data[arm_name] = _format_hits(arm_hits, chunks, limit=5)
    final_hits = _format_hits(res.hits, chunks, limit=5)

    return {
        "query": query,
        "answer": trace.answer.text,
        "refused": trace.answer.refused,
        "query_pii": trace.query_pii,          # số PII đã che trong câu hỏi trước khi gửi đi, theo loại
        "citations": citations,
        "sources": sources,
        "trace": {
            "context_mode": trace.context.mode,
            "n_context_blocks": len(trace.context.blocks),
            "condensed_query": trace.condensed_query,
            "reranked": res.reranked,
            "errors": res.errors,
            "arms": arms_data,
            "final_hits": final_hits,
        },
    }


# --- hỏi đáp theo mốc thời gian (phần 2) -----------------------------------------------------
#
# Chat dùng cặp (snapshot kho luật, chỉ mục) của `RuntimeHolder` (ui/legal_runtime.py), giữ bằng `lease()` suốt
# request. Cặp mới chỉ được gán sau khi hàng đợi ghi công bố snapshot VÀ dựng xong chỉ mục của chính snapshot đó
# (thay cho vòng kiểm tra `index.stale()` cũ). Kho mới lỗi / chưa có chỉ mục -> chat dùng pipeline cũ.

_legal_dense = None                 # VectorIndex Dense dùng chung mọi snapshot (mở một lần)
_legal_dense_lock = threading.Lock()
_legal_reranker = None


def _shared_legal_dense(settings: Settings):
    global _legal_dense
    with _legal_dense_lock:
        if _legal_dense is None:
            from rag.temporal import wiring

            _legal_dense = wiring.open_legal_dense(settings)
        return _legal_dense


def _shared_legal_reranker(settings: Settings):
    global _legal_reranker
    if _legal_reranker is None:
        from rag.retrieve.rerank import make_reranker

        _legal_reranker = make_reranker(settings.rerank_backend, cache_path=settings.cache_dir / "rerank.sqlite")
    return _legal_reranker


def make_legal_runtime_factory(snapshots):
    """`make_runtime(snapshot_id)`: service + VersionedIndex (chỉ dense, vector dùng chung khóa theo nội dung, bộ tìm
    kiếm của pipeline chính -> rerank, lọc hiệu lực trước) + TemporalQA, tất cả từ CÙNG một snapshot.
    Embed / Qdrant lỗi thì ném (không lùi về BM25)."""

    def make_runtime(snapshot_id: str):
        import os

        from legal_runtime import LegalRuntime
        from rag.temporal import wiring
        from rag.temporal.log import QALog
        from rag.temporal.qa import TemporalQA
        from rag.temporal.status import load_legacy_map

        pipeline, settings = get_pipeline()
        service = snapshots.service(snapshot_id)
        if os.environ.get("LEGAL_DENSE") == "0":
            log.warning("LEGAL_DENSE=0 không còn tác dụng: kho luật luôn dùng dense")
        dense = _shared_legal_dense(settings)
        index = wiring.make_versioned_index(settings, pipeline.llm, service.store,
                                            reranker=_shared_legal_reranker(settings), dense=dense,
                                            snapshot_id=snapshot_id)
        n = index.build()
        log.info("Chỉ mục kho luật snapshot %s: %d chunk (dense)", snapshot_id, n)

        # kho cũ chỉ còn tài liệu thường: 6 bộ luật (legacy_map) đã chuyển sang kho có phiên bản
        from rag.temporal.status import document_search

        legacy_map = _legacy_map()
        release = legal_api.get_backend().ctx.releases.current()
        release_id = release.release_id if release.legal_snapshot_id == snapshot_id else None   # chỉ gắn nhãn bản đang phục vụ
        qa = TemporalQA(service, index, pipeline.llm, legacy_search=document_search(pipeline.retriever, legacy_map),
                        legacy_map=legacy_map, release_id=release_id, snapshot_id=snapshot_id,
                        log=QALog(settings.data_dir / "legal" / "qa_log.sqlite"), k_per_anchor=settings.top_k)
        return LegalRuntime(snapshot_id, service, index, qa, release_id=release_id)

    return make_runtime


_LEGACY_MAP_PATH = _REPO_ROOT / "data" / "team-4.2" / "legal" / "legacy_map.yaml"


def _legacy_map():
    from rag.temporal.status import load_legacy_map

    return load_legacy_map(_LEGACY_MAP_PATH) if _LEGACY_MAP_PATH.exists() else {}


def _document_source(role: str):
    """(chunk_id -> Chunk, tìm(query, k) -> [Hit]) của tài liệu thường trong kho cũ (bỏ 6 bộ luật) — nguồn cho agent.
    Admin thấy mọi tài liệu thường; mọi vai trò khác (User) chỉ thấy tài liệu Admin đã đánh dấu "dùng cho User"."""
    pipeline, _ = get_pipeline()
    legacy = _legacy_map()
    allowed = None if role == "admin" else _user_docs().visible_ids()
    chunks = {cid: c for cid, c in pipeline.retriever.chunks.items()
              if c.source not in legacy and (allowed is None or c.doc_id in allowed)}

    def hits(query: str, k: int):
        return [h for h in pipeline.retriever.retrieve(query, k * 3).hits if h.chunk_id in chunks][:k]

    return chunks, hits


def _make_upload_ocr():
    from rag.pipeline import make_ocr_engine

    return make_ocr_engine(Settings.load())


legal_api.CONFIG.make_runtime_for = make_legal_runtime_factory
legal_api.CONFIG.ocr_factory = _make_upload_ocr


# --- hợp đồng đính kèm trong chat (phần 4) ---------------------------------------------------------

@contextmanager
def _lease_legal_runtime():
    """LegalRuntime (snapshot + chỉ mục) giữ suốt một thao tác trên hợp đồng; None nếu kho mới chưa dùng được."""
    holder = _legal_holder()
    if holder is None:
        yield None
        return
    with holder.lease() as rt:
        yield rt


contracts_api.CONFIG.root = lambda: get_pipeline()[1].data_dir / "contracts"   # lazy: không nạp .env lúc import
contracts_api.CONFIG.llm_factory = lambda: get_pipeline()[0].llm
contracts_api.CONFIG.lease = _lease_legal_runtime
contracts_api.CONFIG.legacy_search = None          # căn cứ pháp lý chỉ từ kho có phiên bản (kho cũ = tài liệu thường)


# --- W05: cổng thay đổi luật, bản phát hành, duyệt, phụ lục -------------------------------------------------
# Bản phát hành và cổng LUÔN bật: mọi lần ghi kho luật đi qua cổng nên server luôn có bối cảnh W05 (mở cùng kho luật,
# xem `legal_api.LegalBackend`). `W05_ENABLED=1` chỉ còn điều khiển luồng quét nguồn theo lịch (`W05_WATCH_EVERY_MIN`).
def _contract_owner(cid: str) -> str | None:
    """Chủ của hợp đồng (kho dựng lười ở lần gọi đầu); hợp đồng không còn -> None (không ai là chủ)."""
    try:
        return contracts_api.store().owner(cid)
    except KeyError:
        return None


w05_api.CONFIG.owner_of_contract = _contract_owner


_present_lock = threading.Lock()


def _present_root() -> Path | None:
    import os
    return Path(os.environ["W05_PRESENT_DIR"]) if os.environ.get("W05_PRESENT_DIR") else None


def _present_status() -> dict:
    from rag.watch import present
    root = _present_root()
    return {"enabled": True, **present.state(root), "summary": present.summary(root)}


def _present_switch(which: str) -> dict:
    """Chế độ trình diễn: chép bản mẫu (trước / sau cập nhật luật) ra thư mục mới, trỏ W05 sang đó và bỏ kho luật /
    kho hợp đồng đang mở để lần gọi sau mở lại trên bản chép (đồ thị, chỉ mục vector dùng chung, không đổi)."""
    from rag.watch import present

    def reset() -> None:
        legal_api.reset()
        contracts_api.reset()

    with _present_lock:              # đang có duyệt luật / gói / rollback trên bản hiện tại -> BusyError (409)
        st = present.switch(_present_root(), which, lock=legal_api.get_backend().ctx.releases.lock, reset=reset)
        if st["carried"]:            # hợp đồng User vừa tải lên: tính ảnh hưởng của luật mới cho chúng (chỉ rule)
            present.refresh_impacts(legal_api.get_backend().ctx)
    ready = _wait_chat_ready(90)     # câu hỏi đầu tiên sau cập nhật đã trả lời theo luật mới
    return {**_present_status(), "carried": st["carried"], "chat_ready": ready}


def _wait_chat_ready(timeout_s: float) -> bool:
    """Dựng chỉ mục chat luật của bản phát hành hiện hành ngay (không đợi câu hỏi đầu tiên) và chờ tới khi phục vụ được."""
    import time
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        holder = legal_api.chat_holder()
        if holder is not None and holder.status().get("state") == "ok":
            return True
        time.sleep(1.0)
    return False


def _present_rollback(reason: str, actor: str) -> dict:
    """Rollback trong chế độ trình diễn: chuyển sang bản đã chạy thật sẵn (rollback về bản đầu sau khi duyệt gói), rồi ghi
    lý do + người bấm vào lịch sử của bản phát hành mới."""
    from rag.watch import present
    root = _present_root()
    if present.state(root).get("state") != "after":
        raise ValueError("Chế độ trình diễn: chỉ rollback được sau khi đã Cập nhật luật")
    current = legal_api.get_backend().ctx.releases.current()
    if not current.reason.startswith("pack:"):
        raise ValueError("Chế độ trình diễn: hãy duyệt đề xuất gói luật trước, rồi mới rollback về trước khi cập nhật")
    out = _present_switch("rolledback")
    ctx = legal_api.get_backend().ctx
    ctx.ws.log_event(f"release:{ctx.releases.current().release_id}", actor=actor, action="rollback",
                     from_state=current.release_id, to_state=ctx.releases.current().release_id, reason=reason,
                     diff={"target": "r-0001", "demo": "kết quả rollback chạy thật khi chuẩn bị trình diễn"})
    return out


def _configure_w05() -> None:
    import os
    from rag.watch import open_context
    if _present_root() is not None:          # chế độ trình diễn: mỗi lần khởi động bắt đầu từ bản "trước"
        from rag.watch import present
        st = present.activate(_present_root(), "before")
        present.cleanup_runs(_present_root(), keep=Path(st["run"]))
        w05_api.CONFIG.present_status = _present_status
        w05_api.CONFIG.present_switch = _present_switch
        w05_api.CONFIG.present_rollback = _present_rollback
    if os.environ.get("W05_LEGAL_DIR"):
        legal_api.CONFIG.legal_dir = lambda: Path(os.environ["W05_LEGAL_DIR"])
    if os.environ.get("W05_CONTRACTS_DIR"):
        contracts_api.CONFIG.root = lambda: Path(os.environ["W05_CONTRACTS_DIR"])

    def context_for(snapshots, **kw):
        """Bối cảnh W05 duy nhất của server, mở cùng kho luật (kho hợp đồng thật: cổng cần nó để tính ảnh hưởng). Dữ liệu
        W05 nằm cạnh kho luật (mặc định `DATA_DIR/w05`), nên không cần dựng RAG pipeline chỉ để mở kho luật."""
        return open_context(Path(snapshots.legal_dir).parent, llm_factory=lambda: contracts_api.CONFIG.llm_factory(),
                           contracts=contracts_api.store, snapshots=snapshots,
                           w05_dir=Path(os.environ["W05_DIR"]) if os.environ.get("W05_DIR") else None, **kw)

    legal_api.CONFIG.open_context = context_for
    w05_api.enable(data_dir=lambda: get_pipeline()[1].data_dir, snapshots=lambda: legal_api.get_backend().snapshots,
                   contracts=contracts_api.store, llm_factory=lambda: contracts_api.CONFIG.llm_factory(),
                   reindex=lambda: legal_api.get_backend().request_reindex(),
                   w05_dir=os.environ.get("W05_DIR") or None, context=lambda: legal_api.get_backend().ctx)
    contracts_api.CONFIG.release_id = w05_api.current_release_id
    contracts_api.CONFIG.legal_snapshot_id = lambda: legal_api.get_backend().ctx.releases.current().legal_snapshot_id
    contracts_api.CONFIG.prepare = w05_api.ensure_ready
    if _present_root() is not None:
        # sau khi đã trỏ kho luật / W05 sang bản trình diễn (chạy sớm hơn sẽ mở nhầm kho luật mặc định): dựng chỉ mục chat
        # ngay, câu hỏi đầu tiên của buổi trình diễn không gặp "chưa sẵn sàng"
        threading.Thread(target=lambda: _wait_chat_ready(300), name="present-warm-chat", daemon=True).start()
    if os.environ.get("W05_ENABLED") == "1" and os.environ.get("W05_WATCH_EVERY_MIN"):
        w05_api.CONFIG.cycle_minutes = int(float(os.environ["W05_WATCH_EVERY_MIN"]))
        w05_api.start_watcher(float(os.environ["W05_WATCH_EVERY_MIN"]), os.environ.get("W05_REPLAY") == "1")


_configure_w05()
contracts_api.CONFIG.document_source = lambda: _document_source("user")    # route hợp đồng chỉ mở cho User
contracts_api.CONFIG.ocr_factory = _make_upload_ocr
contracts_api.CONFIG.agent_baseline = lambda: get_pipeline()[0]
contracts_api.CONFIG.agent_config = lambda: AgentConfig.from_settings(get_pipeline()[1])

_contract_graph = None
_contract_graph_lock = threading.Lock()


def _contract_graph_service():
    """Dịch vụ đồ thị hợp đồng, tạo một lần ở lần gọi đầu (lazy: import server không cần Neo4j hay .env).
    Cấu hình sai / Neo4j không chạy -> ghi log và chỉ tách hợp đồng, không ghi đồ thị."""
    global _contract_graph
    with _contract_graph_lock:
        if _contract_graph is None:
            from rag.contracts.graph.neo4j_store import ContractGraphStore, graph_config_from_env
            from rag.contracts.graph.service import ContractGraphService

            Settings.load()                     # chỉ nạp .env (không dựng pipeline) trước khi đọc CONTRACT_GRAPH / NEO4J_*
            try:
                cfg = graph_config_from_env()
            except ValueError as e:
                log.error("Cấu hình đồ thị hợp đồng không hợp lệ: %s", e)
                cfg = None
            store = None
            if cfg is not None:
                try:
                    store = ContractGraphStore(cfg)
                    store.ensure_schema()
                except Exception as e:  # noqa: BLE001 — GraphUnavailable, thiếu gói neo4j...
                    log.warning("Đồ thị hợp đồng tắt: %s", e)
                    store = None
            _contract_graph = ContractGraphService(store)
        return _contract_graph


contracts_api.CONFIG.graph = _contract_graph_service


def _adopt_legacy_contracts(store) -> None:
    """Chạy một lần khi kho hợp đồng được dựng (lần dùng đầu, không phải lúc import; kho tài khoản đã sẵn sàng): gán hợp đồng
    cũ chưa có chủ cho tài khoản User dùng thử `DEMO_USER_USERNAME`. Không có biến / tài khoản thì giữ nguyên: hợp đồng cũ
    không hiện cho ai. Chỉ ghi log số lượng."""
    demo = access.demo_user()
    if demo is None:
        return
    adopted = store.adopt_unowned(demo.username)
    if adopted:
        log.info("Đã gán %d hợp đồng cũ chưa có chủ cho tài khoản dùng thử", len(adopted))


contracts_api.CONFIG.on_store = _adopt_legacy_contracts


def _legal_holder():
    """Gọi trong thread pool (không trên event loop): lần đầu dựng runtime đồng bộ. None -> pipeline cũ."""
    return legal_api.chat_holder()


@contextmanager
def lease_temporal_qa():
    """TemporalQA của cặp (snapshot, chỉ mục) hiện tại, giữ (lease) tới khi request xong; None -> pipeline cũ."""
    holder = _legal_holder()
    if holder is None:
        yield None
        return
    with holder.lease() as rt:
        yield rt.qa if rt is not None else None


def get_temporal_qa():
    """TemporalQA hiện tại (không lease; cho kiểm tra / công cụ). None nếu kho mới chưa dùng được."""
    holder = _legal_holder()
    rt = holder.get() if holder is not None else None
    return rt.qa if rt is not None else None


def _iso(value):
    return value.isoformat() if value is not None else None


def _sync_temporal(query: str, qa, as_of, mask_state: MaskState) -> dict[str, Any]:
    import re as _re

    from rag.legal.store import encode

    result = qa.ask(query, calendar_date=as_of, mask_state=mask_state)
    sources = []
    for it in result.items:
        sources.append({
            "n": it.n, "chunk_id": it.chunk_id,
            "source": it.document_key if it.store == "versioned" else it.title,
            "title": it.title, "section": it.section or "Không có tiêu đề", "page": None, "score": 0.0,
            "text": it.text, "store": it.store, "document_status": it.document_status,
            "provision_status": it.provision_status, "valid_from": _iso(it.valid_from), "valid_to": _iso(it.valid_to),
            "provenance": list(it.provenance), "anchor_roles": list(it.anchor_roles),
        })
    cited = {int(n) for n in _re.findall(r"\[(\d+)\]", result.answer.answer_markdown)}
    citations = [dict(s, quote=s["text"][:300]) for s in sources if s["n"] in cited]
    timeline = encode(result.timeline)
    # Minh bạch đối chiếu: kết quả từng arm + kết quả cuối của lần tìm đầu tiên có dữ liệu (thường là mốc chính);
    # lỗi arm (vd. Dense hết quota) của mọi mốc gộp lại để không bị che.
    rows = getattr(getattr(qa, "index", None), "rows", None) or {}
    first = next((r for r in result.retrievals if r.hits or any(r.arms.values())), None)
    arms_data = {name: _format_hits(hits, rows, limit=5) for name, hits in first.arms.items()} if first else {}
    final_hits = _format_hits(first.hits, rows, limit=5) if first else []
    arm_errors = {k: v for r in result.retrievals for k, v in r.errors.items()}
    return {
        "query": query,
        "answer": result.answer.answer_markdown,
        "refused": not result.llm_called,
        "query_pii": result.query_pii,
        "citations": citations,
        "sources": sources,
        "trace": {"context_mode": "temporal", "n_context_blocks": len(sources),
                  "retrieval": "dense",
                  "reranked": bool(first.reranked) if first else False, "errors": arm_errors,
                  "arms": arms_data, "final_hits": final_hits},
        "timeline": {"anchors": timeline["anchors"], "primary": timeline["primary"], "warnings": timeline["warnings"]},
        "issues": result.answer.issues,
        "certainty": result.answer.certainty,
        "downgrade_reasons": result.answer.downgrade_reasons,
        "transition_assessments": result.answer.transition_assessments,
        "transition_rules": [{k: v for k, v in encode(r).items() if k != "text"} | {"excerpt": r.text[:400]}
                             for r in result.rules],
        "follow_up_questions": result.answer.follow_up_questions,
        "log_id": result.log_id,
    }


def _chat_temporal(qa, query: str, as_of, mask_state: MaskState,
                   history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if history:
        # câu hỏi nối tiếp ("còn năm 2025 thì sao?"): che PII câu hỏi + lịch sử, gộp thành câu độc lập,
        # rồi mới đưa cho TemporalQA (cùng mask_state -> che lại không đổi placeholder, mở che đúng)
        pipeline, _ = get_pipeline()
        condensed, pii = pipeline._prepare_query(query, history, mask_state)
        data = _sync_temporal(condensed, qa, as_of, mask_state)
        data["query"] = query
        data["query_pii"] = {k: pii.get(k, 0) + data["query_pii"].get(k, 0)
                             for k in {*pii, *data["query_pii"]}}
        data["trace"]["condensed_query"] = condensed
        return data
    return _sync_temporal(query, qa, as_of, mask_state)


LEGAL_NOT_READY = "Kho luật có phiên bản chưa sẵn sàng — hãy thử lại sau ít phút hoặc kiểm tra trang /review."


class LegalStoreNotReady(RuntimeError):
    """Kho luật có phiên bản chưa dùng được: báo rõ, KHÔNG trả lời luật bằng kho cũ (kho cũ chỉ còn tài liệu thường)."""


def _sync_chat(query: str, as_of, mask_state: MaskState,
               history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    with lease_temporal_qa() as qa:          # một cặp (snapshot, chỉ mục) cho cả request
        if qa is not None:
            return _chat_temporal(qa, query, as_of, mask_state, history)
    raise LegalStoreNotReady(LEGAL_NOT_READY)


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _sync_stream(query: str, as_of, mask_state: MaskState, history: list[dict[str, Any]] | None = None):
    """SSE: kho có phiên bản đang dùng được -> trả trọn câu trả lời theo mốc trong một sự kiện ``done``
    (TemporalQA chưa stream); không thì pipeline cũ stream token (``sources`` -> ``token``... -> ``done``).
    Starlette chạy generator đồng bộ này trong threadpool nên không block event loop."""
    try:
        with lease_temporal_qa() as qa:
            if qa is not None:
                yield _sse({"type": "done", **_chat_temporal(qa, query, as_of, mask_state, history)})
                return
        yield _sse({"type": "error", "error": LEGAL_NOT_READY})
    except Exception as e:  # noqa: BLE001 — báo lỗi cho UI qua luồng SSE
        log.exception("Lỗi khi stream chat: %s", e)
        yield _sse({"type": "error", "error": f"Lỗi hệ thống: {e}"})


def _think_json(query: str, agent: AgentPipeline, mask_state: MaskState, history: list[dict[str, Any]] | None,
                as_of, role: str) -> dict[str, Any]:
    """Think tự do: agent multi-hop trên luật có phiên bản tại mốc (ngày chọn, không có thì hôm nay) + tài liệu thường;
    câu hỏi che PII bằng bảng tra của phiên chat."""
    from datetime import date as _date

    from rag.contracts.agent_view import run_store_agent

    with _lease_legal_runtime() as rt:
        if rt is None:
            raise LegalStoreNotReady(LEGAL_NOT_READY)
        chunks, hits = _document_source(role)
        return run_store_agent(agent.baseline, agent.config, rt, chunks, hits, query, history or [],
                               anchor=as_of or _date.today(), mask_state=mask_state)


def _think_stream(query: str, agent: AgentPipeline, mask_state: MaskState, history: list[dict[str, Any]] | None,
                  as_of, role: str):
    from datetime import date as _date

    from rag.contracts.agent_view import run_store_agent

    try:
        with _lease_legal_runtime() as rt:
            if rt is None:
                yield _sse({"type": "error", "error": LEGAL_NOT_READY})
                return
            chunks, hits = _document_source(role)
            for event in run_store_agent(agent.baseline, agent.config, rt, chunks, hits, query, history or [],
                                         anchor=as_of or _date.today(), mask_state=mask_state, stream=True):
                yield _sse(event)
    except Exception as e:  # noqa: BLE001 — báo lỗi cho UI qua luồng SSE
        log.exception("Lỗi khi stream chat (Think): %s", e)
        yield _sse({"type": "error", "error": f"Lỗi hệ thống: {e}"})


def _sync_agent_stream(query: str, agent: AgentPipeline, history: list[dict[str, Any]] | None = None):
    try:
        for event in agent.ask_stream(query, history=history):
            yield _sse(event)
    except Exception as e:  # noqa: BLE001 — báo lỗi cho UI qua luồng SSE
        log.exception("Lỗi khi stream chat (Think): %s", e)
        yield _sse({"type": "error", "error": f"Lỗi hệ thống: {e}"})


async def _contract_chat(contract_id: str, query: str, history: list, think: bool, is_stream: bool) -> Response:
    """Hỏi với hợp đồng. think=True -> agent multi-hop trên hợp đồng + luật tại ngày ký (đã che PII)."""
    def run():
        if think:
            return contracts_api.chat_think(contract_id, query, history)
        return contracts_api.chat_answer(contract_id, query, history)

    if is_stream:
        def events():
            try:
                if think:
                    for event in contracts_api.chat_think(contract_id, query, history, stream=True):
                        yield _sse(event)
                    return
                yield _sse({"type": "done", **run()})
            except KeyError:
                yield _sse({"type": "error", "error": contracts_api.GONE})
            except Exception as e:  # noqa: BLE001 — báo lỗi cho UI qua luồng SSE
                log.exception("Lỗi khi hỏi với hợp đồng: %s", e)
                yield _sse({"type": "error", "error": f"Lỗi hệ thống: {e}"})
        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                                          "X-Accel-Buffering": "no"})
    try:
        return JSONResponse(await asyncio.get_running_loop().run_in_executor(_executor, run))
    except KeyError:
        return JSONResponse({"error": contracts_api.GONE}, status_code=404)
    except Exception as e:  # noqa: BLE001
        log.exception("Lỗi khi hỏi với hợp đồng: %s", e)
        return JSONResponse({"error": f"Lỗi hệ thống: {e}"}, status_code=500)


async def _owns_contract(principal: access.Principal, contract_id: str) -> bool:
    """Chỉ User là chủ hợp đồng mới hỏi với hợp đồng đó; Admin không đọc nội dung hợp đồng. Không tồn tại = không phải chủ."""
    if principal.role != "user":
        return False
    try:
        owned = await run_in_threadpool(_OWNERS["cid"], contract_id)
    except LookupError:
        return False
    return owned.owner == principal.username


async def handle_chat(request: Request) -> Response:
    """Xử lý câu hỏi trong thread pool để không block event loop. ``stream: true`` -> SSE, không thì JSON."""
    principal = access.require_principal(request)       # đọc ở đây, trước mọi luồng nền
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Body JSON không hợp lệ"}, status_code=400)

    if not isinstance(body, dict):
        return JSONResponse({"error": "Body JSON phải là object"}, status_code=400)
    think = body.get("think", False)
    if not isinstance(think, bool):
        return JSONResponse({"error": "think phải là boolean (true hoặc false)"}, status_code=400)
    if not isinstance(body.get("query", ""), str):
        return JSONResponse({"error": "Câu hỏi phải là chuỗi"}, status_code=400)
    query = (body.get("query") or "").strip()
    history = body.get("history") or []
    is_stream = bool(body.get("stream", False))
    if not isinstance(history, list):
        history = []
    if not query:
        return JSONResponse({"error": "Câu hỏi không được rỗng"}, status_code=400)
    if think and len(query) > 8000:
        return JSONResponse({"error": "Câu hỏi Think tối đa 8000 ký tự"}, status_code=400)

    session_id = str(body.get("session_id") or "").strip()[:128] or None
    as_of = None
    if body.get("as_of"):
        from datetime import date as _date
        try:
            as_of = _date.fromisoformat(str(body["as_of"]))
        except ValueError:
            return JSONResponse({"error": "as_of phải là ngày hợp lệ dạng YYYY-MM-DD"}, status_code=400)
    contract_id = str(body.get("contract_id") or "").strip()
    if contract_id:                            # Hỏi với hợp đồng (phần 4): hợp đồng + luật tại ngày ký
        if not await _owns_contract(principal, contract_id):
            return JSONResponse({"error": contracts_api.GONE}, status_code=404)   # như hợp đồng không tồn tại, chưa chạy gì
        return await _contract_chat(contract_id, query, history, think, is_stream)
    mask_state = get_mask_state(f"{principal.username}:{session_id}" if session_id else None)
    if think:                                  # Think = agent multi-hop trên kho cũ (không qua kho có phiên bản)
        try:
            agent = get_agent_pipeline()
        except Exception as exc:
            log.error("Agent initialization failed: %s", type(exc).__name__)
            return JSONResponse({"error": "Chưa khởi tạo được Think. Vui lòng kiểm tra cấu hình hoặc thử lại.",
                                 "code": "agent_initialization_failed"}, status_code=503)
        if agent is None:
            return JSONResponse({"error": "Chế độ Think chưa sẵn sàng. Bạn có thể tắt Think để tra cứu thông thường.",
                                 "code": "agent_unavailable"}, status_code=503)
        if is_stream:
            return StreamingResponse(_think_stream(query, agent, mask_state, history, as_of, principal.role),
                                     media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                                              "X-Accel-Buffering": "no"})
        loop = asyncio.get_running_loop()
        try:
            data = await loop.run_in_executor(_executor, _think_json, query, agent, mask_state, history, as_of,
                                              principal.role)
            return JSONResponse(data)
        except LegalStoreNotReady as e:
            return JSONResponse({"error": str(e)}, status_code=503)
        except Exception as e:
            log.exception("Lỗi khi xử lý chat (Think): %s", e)
            return JSONResponse({"error": f"Lỗi hệ thống: {e}"}, status_code=500)

    if is_stream:
        return StreamingResponse(
            _sync_stream(query, as_of, mask_state, history),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    loop = asyncio.get_running_loop()
    try:
        data = await loop.run_in_executor(_executor, _sync_chat, query, as_of, mask_state, history)
        return JSONResponse(data)
    except LegalStoreNotReady as e:
        return JSONResponse({"error": str(e)}, status_code=503)
    except Exception as e:
        log.exception("Lỗi khi xử lý chat: %s", e)
        return JSONResponse({"error": f"Lỗi hệ thống: {e}"}, status_code=500)


# --- báo cáo ingest: lưu JSON theo doc_id để xem lại sau (text trong đó đã mask PII) ------------

_SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]")


def _reports_dir(settings: Settings) -> Path:
    return settings.data_dir / "ingest_reports"


def _report_path(settings: Settings, doc_id: str) -> Path:
    return _reports_dir(settings) / f"{_SAFE_ID.sub('_', doc_id)[:120]}.json"


def _load_report(settings: Settings, doc_id: str) -> dict[str, Any] | None:
    path = _report_path(settings, doc_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("Không đọc được báo cáo ingest %s", path)
        return None


def _save_report(settings: Settings, row: dict[str, Any]) -> None:
    path = _report_path(settings, row["doc_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")


def _ingest_row(r: IngestReport, settings: Settings, origin: str | None = None) -> dict[str, Any]:
    """Kết quả ingest cho UI. Tài liệu đã có (skipped) thì trả báo cáo đã lưu của lần nạp trước.

    ``origin``: đường dẫn file đã upload / URL — để bước "Embedding" chạy lại ``prepare`` nếu server đã
    khởi động lại và mất bản đã trích xuất trong RAM (OCR lấy từ cache nên không tốn thêm)."""
    if r.skipped:
        stored = _load_report(settings, r.doc_id)
        if stored:
            return {**stored, "skipped": True, "indexed": True}
    row = {
        **r.to_dict(),
        # tên trường cũ mà index.html đang dùng
        "pages": r.n_pages, "chunks": r.n_chunks, "tables": r.n_tables,
        "ingested_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "origin": origin,
    }
    if r.indexed:
        row["indexed_at"] = row["ingested_at"]
    if not r.skipped:
        _save_report(settings, row)
    return row


def _report_overview(row: dict[str, Any]) -> dict[str, Any]:
    summary = row.get("summary") or {}
    return {
        "doc_id": row.get("doc_id"),
        "source": row.get("source"),
        "ingested_at": row.get("ingested_at"),
        "status": summary.get("status"),
        "completeness_pct": summary.get("completeness_pct"),
        "mean_confidence": summary.get("mean_confidence"),
        "pages_total": summary.get("pages_total", row.get("n_pages")),
        "ocr_pages": summary.get("ocr_pages", 0),
        "n_chunks": row.get("n_chunks"),
        "n_issues": len(row.get("quality_issues") or []),
        "indexed": row.get("indexed", True),      # báo cáo cũ (trước khi tách 2 bước) đều đã index
    }


async def handle_upload_page(request: Request) -> HTMLResponse:
    if not UPLOAD_HTML_PATH.exists():
        return HTMLResponse("<h1>upload.html chưa được tạo</h1>", status_code=404)
    return HTMLResponse(UPLOAD_HTML_PATH.read_text(encoding="utf-8"))


async def handle_contracts_js(request: Request) -> Response:
    if not CONTRACTS_JS_PATH.exists():
        return Response("", status_code=404)
    return Response(CONTRACTS_JS_PATH.read_text(encoding="utf-8"), media_type="text/javascript",
                    headers={"Cache-Control": "no-cache"})


async def handle_upload_legal_js(request: Request) -> Response:
    if not UPLOAD_LEGAL_JS_PATH.exists():
        return Response("", status_code=404)
    return Response(UPLOAD_LEGAL_JS_PATH.read_text(encoding="utf-8"), media_type="text/javascript",
                    headers={"Cache-Control": "no-cache"})


async def handle_list_reports(request: Request) -> JSONResponse:
    _, settings = get_pipeline()
    rows = []
    for path in _reports_dir(settings).glob("*.json"):
        try:
            rows.append(_report_overview(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    rows.sort(key=lambda r: r.get("ingested_at") or "", reverse=True)
    return JSONResponse({"reports": rows})


async def handle_get_report(request: Request) -> JSONResponse:
    _, settings = get_pipeline()
    row = _load_report(settings, request.path_params["doc_id"])
    if row is None:
        return JSONResponse({"error": "Chưa có báo cáo cho tài liệu này"}, status_code=404)
    return JSONResponse(row)


CONFLICT_SAME_NAME = "Đã có tài liệu cùng tên với nội dung khác — hãy đổi tên file rồi nạp lại"


def _raw_path_for(raw_dir: Path, name: str, content: bytes) -> Path | None:
    """Đường dẫn file trong raw/: chưa có -> đường dẫn mới; cùng nội dung -> dùng lại file cũ; khác nội dung -> None."""
    path = raw_dir / name
    if path.exists() and hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(content).digest():
        return None
    return path


async def handle_ingest(request: Request) -> JSONResponse:
    """Nạp file hoặc URL vào kho tài liệu."""
    pipeline, settings = get_pipeline()
    form = await request.form()
    url = form.get("url")
    files = form.getlist("files")

    if not url and not files:
        return JSONResponse({"error": "Cần cung cấp file hoặc URL để ingest"}, status_code=400)

    raw_dir = settings.data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    results = []

    # mode=prepare (trang upload): chỉ trích xuất / OCR + báo cáo; người dùng bấm "Embedding" sau.
    # mode=index (mặc định, ô upload trong trang chat): làm hết như trước.
    prepare_only = str(form.get("mode") or "index") == "prepare"

    def _do_ingest(target: str | Path, source_name: str | None):
        if not prepare_only:
            return pipeline.ingest(target, source=source_name)
        prepared = pipeline.prepare(target, source=source_name)
        if not prepared.report.skipped:
            _remember_prepared(prepared)
        return prepared.report

    loop = asyncio.get_running_loop()

    # Đọc và kiểm hết tên file trước: một file trùng tên khác nội dung thì cả yêu cầu bị từ chối, chưa nạp gì.
    uploads: list[tuple[str, Path, bytes]] = []
    pending: dict[str, bytes] = {}
    for f in files:
        if hasattr(f, "filename") and f.filename:
            content = await f.read()
            name = Path(f.filename).name
            target_path = _raw_path_for(raw_dir, name, content)
            if target_path is None or pending.setdefault(name, content) != content:
                return JSONResponse({"error": CONFLICT_SAME_NAME}, status_code=409)
            uploads.append((f.filename, target_path, content))

    for filename, target_path, content in uploads:
        if not target_path.exists():
            target_path.write_bytes(content)
        try:
            r = await loop.run_in_executor(_executor, _do_ingest, target_path, filename)
            results.append(_ingest_row(r, settings, origin=str(target_path)))
        except Exception as e:
            results.append({"source": filename, "error": str(e)})

    if url and str(url).strip():
        u = str(url).strip()
        try:
            if not is_url(u):
                raise ValueError("Chỉ nhận URL http/https")
            assert_public_http_url(u)
            r = await loop.run_in_executor(_executor, _do_ingest, u, None)
            results.append(_ingest_row(r, settings, origin=u))
        except Exception as e:
            results.append({"source": u, "error": str(e)})

    return JSONResponse({"status": "ok", "results": results})


def _render_doc_html(title: str, filename: str, content: str, chunks_count: int | None = None) -> HTMLResponse:
    escaped_title = html.escape(title)
    escaped_filename = html.escape(filename)
    escaped_content = html.escape(content)
    badge = f"<span class='text-xs bg-neutral-100 text-neutral-600 px-2 py-0.5 rounded-full font-normal'>{chunks_count} chunks</span>" if chunks_count else ""

    doc_page = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{escaped_title} — Just-ice</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    body {{
      font-family: 'Inter', -apple-system, sans-serif;
      background-color: #f7f7f8;
      color: #171717;
      line-height: 1.7;
    }}
    pre {{
      font-family: 'Inter', -apple-system, sans-serif;
      white-space: pre-wrap;
      word-break: break-word;
    }}
  </style>
</head>
<body class="py-8 px-4 sm:px-6">
  <div class="max-w-4xl mx-auto bg-white rounded-2xl border border-neutral-200 shadow-sm overflow-hidden">
    <!-- Header -->
    <header class="p-6 sm:p-8 border-b border-neutral-100 bg-white sticky top-0 z-10 backdrop-blur-sm bg-white/95 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div>
        <div class="flex items-center space-x-2">
          <span class="text-[11px] font-semibold text-teal-700 tracking-wider uppercase">Căn cứ quy phạm pháp luật</span>
          {badge}
        </div>
        <h1 class="text-xl sm:text-2xl font-bold text-neutral-900 mt-1">{escaped_title}</h1>
        <p class="text-xs text-neutral-500 mt-0.5">Tệp lưu trữ: {escaped_filename}</p>
      </div>
      <div class="flex items-center space-x-2">
        <button onclick="window.print()" class="px-3.5 py-1.5 text-xs font-medium border border-neutral-200 rounded-lg text-neutral-700 hover:bg-neutral-50 hover:text-black transition-colors flex items-center space-x-1.5">
          <svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 17h2a2 2 0 002-2v-4a2 2 0 00-2-2H5a2 2 0 00-2 2v4a2 2 0 002 2h2m2 4h6a2 2 0 002-2v-4a2 2 0 00-2-2H9a2 2 0 00-2 2v4a2 2 0 002 2zm8-12V5a2 2 0 00-2-2H9a2 2 0 00-2 2v4h10z" />
          </svg>
          <span>In / Lưu PDF</span>
        </button>
      </div>
    </header>

    <!-- Content -->
    <main class="p-6 sm:p-10 text-[14.5px] leading-relaxed text-neutral-800 select-text">
      <pre>{escaped_content}</pre>
    </main>
  </div>
</body>
</html>"""
    return HTMLResponse(doc_page)


_GLOB_CHARS = set("*?[]")
_DOC_SUFFIXES = {".pdf", ".txt", ".md", ".docx", ".csv", ".tsv", ".xlsx", ".png", ".jpg", ".jpeg",
                 ".tif", ".tiff", ".webp", ".html"}


def _find_doc_file(settings: Settings, filename: str) -> Path | None:
    """Tìm file nguồn theo TÊN FILE (không phải đường dẫn) — CHỈ trong thư mục ``raw/``.

    Chặn path traversal (``../../app/team-4.2/.env``, ``..\\``) và ký tự glob (``*.json``) vì route
    dùng ``{filename:path}`` và tên lấy thẳng từ URL. Không quét cả thư mục dữ liệu: hợp đồng đã lưu
    (``contracts/``), bản gốc luật admin tải lên (``legal/``), cache OCR chưa mask PII… đều ngoài ``raw/``.
    """
    if (not filename or filename != Path(filename).name or "/" in filename or "\\" in filename
            or filename in {".", ".."} or _GLOB_CHARS & set(filename)):
        return None
    if Path(filename).suffix.lower() not in _DOC_SUFFIXES:     # không phục vụ cache/index/config
        return None
    roots = [settings.data_dir / "raw", Path("data/team-4.2/raw")]
    for root in roots:
        c = root / filename
        if c.is_file() and c.resolve().is_relative_to(root.resolve()):
            return c
    return None


def _content_disposition(filename: str, kind: str = "inline") -> str:
    """Header chỉ nhận Latin-1: tên ASCII dự phòng + ``filename*`` UTF-8 theo RFC 5987/6266."""
    from urllib.parse import quote
    import unicodedata

    ascii_name = unicodedata.normalize("NFKD", filename.replace("đ", "d").replace("Đ", "D"))
    ascii_name = "".join(c for c in ascii_name if ord(c) < 128 and c not in '"\\') or "document"
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"


async def handle_view_doc(request: Request) -> Response:
    filename = request.path_params.get("filename", "").strip()
    if not filename:
        return HTMLResponse("<h1>Tên tài liệu không hợp lệ</h1>", status_code=400)

    # Nếu tài liệu là đường link (URL) -> mở ra đường link luôn
    if filename.startswith("http://") or filename.startswith("https://"):
        return RedirectResponse(filename, status_code=302)

    pipeline, settings = get_pipeline()
    target = _find_doc_file(settings, filename)

    clean_title = filename.replace(".txt", "").replace(".md", "").replace(".pdf", "").replace(".docx", "")
    clean_title = clean_title.replace("bo_luat_", "Bộ luật ").replace("luat_", "Luật ").replace("_", " ").title()

    if not target:
        matching_chunks = [c for c in pipeline.store.all() if c.source == filename]
        if not matching_chunks:
            return HTMLResponse(f"<h1>Không tìm thấy tài liệu: {html.escape(filename)}</h1>", status_code=404)
        full_text = "\n\n".join(c.text for c in matching_chunks)
        return _render_doc_html(clean_title, filename, full_text, len(matching_chunks))

    suffix = target.suffix.lower()
    if suffix == ".pdf":
        return Response(
            content=target.read_bytes(),
            media_type="application/pdf",
            headers={"Content-Disposition": _content_disposition(filename)}
        )

    content = target.read_text(encoding="utf-8", errors="replace")
    chunks_count = len([c for c in pipeline.store.all() if c.source == filename])
    return _render_doc_html(clean_title, filename, content, chunks_count=chunks_count or None)


async def handle_doc_content(request: Request) -> JSONResponse:
    """Trả về nội dung văn bản dưới dạng JSON để Canvas frontend highlight trích dẫn."""
    filename = request.path_params.get("filename", "").strip()
    if not filename:
        return JSONResponse({"error": "Tên tài liệu không hợp lệ"}, status_code=400)

    is_link = filename.startswith("http://") or filename.startswith("https://")
    pipeline, settings = get_pipeline()

    clean_title = filename.replace(".txt", "").replace(".md", "").replace(".pdf", "").replace(".docx", "")
    clean_title = clean_title.replace("bo_luat_", "Bộ luật ").replace("luat_", "Luật ").replace("_", " ").title()

    matching_chunks = [c for c in pipeline.store.all() if c.source == filename]

    content = ""
    if not is_link:
        target = _find_doc_file(settings, filename)
        if target and target.suffix.lower() != ".pdf":
            try:
                content = target.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass

    if not content and matching_chunks:
        content = "\n\n".join(c.text for c in matching_chunks)

    return JSONResponse({
        "source": filename,
        "title": clean_title,
        "content": content,
        "is_url": is_link,
        "n_chunks": len(matching_chunks),
    })


_IMAGE_TYPES = legal_api.IMAGE_TYPES


def _load_extracted(pipeline: RAGPipeline, settings: Settings, doc_id: str) -> tuple[dict[str, Any] | None, bool]:
    """Toàn văn đã index theo trang. Tài liệu nạp trước khi có tính năng này: dựng lại từ chunk
    (gộp theo trang, có thể lặp đoạn do overlap) -> trả cờ ``rebuilt=True`` để UI ghi chú."""
    from rag.pipeline import extracted_path

    path = extracted_path(settings.data_dir / "extracted", doc_id)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8")), False
    chunks = pipeline.store.by_doc(doc_id) if hasattr(pipeline.store, "by_doc") else []
    if not chunks:
        return None, False
    by_page: dict[Any, list[str]] = OrderedDict()
    for c in chunks:
        by_page.setdefault(c.page_start, []).append(c.text)
    pages = [{"index": i, "page": page, "kind": "text", "text": "\n\n".join(texts)}
             for i, (page, texts) in enumerate(by_page.items())]
    return {"doc_id": doc_id, "source": chunks[0].source, "pages": pages}, True


async def handle_view_extracted(request: Request) -> HTMLResponse:
    """Toàn văn SAU OCR / trích xuất (đúng thứ đã index, đã che PII), đặt cạnh ảnh trang gốc."""
    doc_id = request.path_params.get("doc_id", "")
    pipeline, settings = get_pipeline()
    data, rebuilt = _load_extracted(pipeline, settings, doc_id)
    if data is None:
        return HTMLResponse(f"<h1>Chưa có bản trích xuất cho {html.escape(doc_id)}</h1>", status_code=404)
    report = _load_report(settings, doc_id) or {}
    details = {d.get("index"): d for d in report.get("pages_detail") or []}
    source = data.get("source") or report.get("source") or doc_id
    src_file = _find_doc_file(settings, source)
    has_image = src_file is not None and (src_file.suffix.lower() == ".pdf" or src_file.suffix.lower() in _IMAGE_TYPES)
    kind_label = {"text": "Text layer", "ocr": "OCR", "flagged": "Nghi vỡ dấu", "table": "Bảng", "empty": "Trống"}
    reason_label = {"empty": "trang scan", "bad_chars": "font cũ vỡ dấu", "image": "file ảnh"}

    cards = []
    n_review = 0
    for p in data["pages"]:
        d = details.get(p["index"], {})
        kind = d.get("kind", p.get("kind", "text"))
        issues = d.get("issues") or []
        review = bool(issues) or kind in ("flagged", "empty")
        n_review += review
        label = f"Trang {p['page']}" if p.get("page") else ("Bảng" if kind == "table" else "Văn bản")
        badges = [f"<span class='b'>{html.escape(kind_label.get(kind, kind))}</span>"]
        if kind == "ocr":
            conf = d.get("confidence")
            badges.append(f"<span class='b {'warn' if d.get('confidence_status') == 'low' else ''}'>"
                          f"Tin cậy {f'{conf:.1f}' if isinstance(conf, (int, float)) else 'không đo được'}</span>")
            if d.get("ocr_reason"):
                badges.append(f"<span class='b'>OCR vì {html.escape(reason_label.get(d['ocr_reason'], d['ocr_reason']))}</span>")
            if d.get("ocr_model"):
                badges.append(f"<span class='b'>{html.escape(d['ocr_model'])}</span>")
        badges += [f"<span class='b warn'>{html.escape(i.get('detail', i.get('code', '')))}</span>" for i in issues]
        image = ""
        if has_image and p.get("page") and kind != "table":
            img_url = f"/api/page_image/{quote(doc_id, safe='')}/{int(p['page'])}"
            image = (f"<a href='{img_url}' target='_blank'><img loading='lazy' src='{img_url}' "
                     f"alt='Ảnh {html.escape(label)}'></a>")
        text = p.get("text") or ""
        cards.append(f"""
<section id="p{p['index']}" class="card {'review' if review else ''}" data-review="{int(review)}">
  <header><h2>{html.escape(label)}</h2><div class="badges">{''.join(badges)}</div>
    <span class="count">{len(text.split())} từ</span></header>
  <div class="cols{'' if image else ' one'}">
    {f'<div class="img">{image}</div>' if image else ''}
    <pre>{html.escape(text) if text.strip() else '<i>Không có chữ</i>'}</pre>
  </div>
</section>""")

    note = ("<p class='note'>Tài liệu này nạp trước khi có bản trích xuất theo trang: nội dung được dựng lại từ "
            "các chunk đã index (có thể lặp đoạn do overlap). Nạp lại tài liệu để có bản chính xác.</p>"
            if rebuilt else "")
    page = f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bản trích xuất — {html.escape(source)}</title>
<style>
  :root {{ --bg:#fafafa; --card:#fff; --line:#e5e5e5; --text:#171717; --muted:#737373; --warn:#b45309; --warnbg:#fffbeb; }}
  * {{ box-sizing:border-box }} body {{ margin:0; font:14px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg); color:var(--text) }}
  .top {{ position:sticky; top:0; z-index:5; background:var(--card); border-bottom:1px solid var(--line); padding:12px 24px;
         display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between }}
  .top h1 {{ font-size:16px; margin:0 }} .top .sub {{ color:var(--muted); font-size:12.5px }}
  .top a, .top button {{ font:inherit; font-size:12.5px; border:1px solid var(--line); background:var(--card); border-radius:8px;
         padding:5px 10px; color:var(--text); text-decoration:none; cursor:pointer }}
  .top button.on {{ background:var(--text); color:#fff; border-color:var(--text) }}
  main {{ max-width:1400px; margin:0 auto; padding:20px 24px 60px; display:flex; flex-direction:column; gap:16px }}
  .note {{ background:var(--warnbg); color:var(--warn); border:1px solid #fde68a; border-radius:10px; padding:10px 14px; margin:0 }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; overflow:hidden; scroll-margin-top:80px }}
  .card.review {{ border-color:#f59e0b }}
  .card header {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; padding:10px 16px; border-bottom:1px solid var(--line) }}
  .card h2 {{ font-size:14px; margin:0 8px 0 0 }} .badges {{ display:flex; flex-wrap:wrap; gap:6px; flex:1 }}
  .b {{ font-size:11.5px; background:#f5f5f5; border-radius:999px; padding:1px 8px; color:#404040 }}
  .b.warn {{ background:var(--warnbg); color:var(--warn) }} .count {{ color:var(--muted); font-size:12px }}
  .cols {{ display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr) }} .cols.one {{ grid-template-columns:1fr }}
  .img {{ border-right:1px solid var(--line); background:#f5f5f5; padding:12px; max-height:80vh; overflow:auto }}
  .img img {{ width:100%; height:auto; display:block; background:#fff; box-shadow:0 1px 3px rgba(0,0,0,.12) }}
  pre {{ margin:0; padding:16px; white-space:pre-wrap; word-break:break-word; font:13.5px/1.7 ui-sans-serif,system-ui,"Segoe UI",sans-serif;
         max-height:80vh; overflow:auto }}
  body.only-review .card:not(.review) {{ display:none }}
  @media (max-width: 900px) {{ .cols {{ grid-template-columns:1fr }} .img {{ border-right:0; border-bottom:1px solid var(--line) }} }}
</style></head>
<body>
<div class="top">
  <div><h1>{html.escape(source)}</h1>
    <div class="sub">Bản trích xuất (sau OCR, bỏ header/footer, đã che PII) — đúng nội dung được embedding · {'đã trong kho tra cứu' if report.get('indexed', True) else 'CHƯA vào kho tra cứu'} · {len(data['pages'])} trang/phần · {n_review} cần xem</div></div>
  <div style="display:flex;gap:8px">
    <button id="flt" type="button">Chỉ trang cần xem ({n_review})</button>
    {f'<a href="/doc/{quote(source, safe="")}" target="_blank" rel="noopener">Mở file gốc</a>' if src_file else ''}
  </div>
</div>
<main>{note}{''.join(cards)}</main>
<script>
  const b = document.getElementById('flt');
  b.onclick = () => {{ document.body.classList.toggle('only-review'); b.classList.toggle('on'); }};
</script>
</body></html>"""
    return HTMLResponse(page)


async def handle_page_image(request: Request) -> Response:
    """Ảnh trang gốc (PDF render 1.5x, hoặc file ảnh) để đặt cạnh text trích xuất."""
    doc_id = request.path_params.get("doc_id", "")
    try:
        page_no = int(request.path_params.get("page", "0"))
    except ValueError:
        return Response(status_code=400)
    pipeline, settings = get_pipeline()
    data, _ = _load_extracted(pipeline, settings, doc_id)
    report = _load_report(settings, doc_id) or {}
    source = (data or {}).get("source") or report.get("source")
    src_file = _find_doc_file(settings, source) if source else None
    return await legal_api.page_image_response(src_file, page_no)


# --- bước 2 sau khi trích xuất: embedding / tải bản OCR / bỏ ------------------------------------

_PREPARED: OrderedDict[str, Any] = OrderedDict()      # doc_id -> PreparedDoc (RAM, tối đa 20)
_PREPARED_LOCK = threading.Lock()


def _remember_prepared(prepared: Any) -> None:
    with _PREPARED_LOCK:
        _PREPARED[prepared.report.doc_id] = prepared
        _PREPARED.move_to_end(prepared.report.doc_id)
        while len(_PREPARED) > 20:
            _PREPARED.popitem(last=False)


def _raw_upload(settings: Settings, origin: str | None) -> Path | None:
    """File upload nằm trong DATA_DIR/raw (không xoá / không đọc file ở chỗ khác)."""
    if not origin or origin.startswith(("http://", "https://")):
        return None
    path = Path(origin)
    raw = (settings.data_dir / "raw").resolve()
    return path if path.is_file() and path.resolve().is_relative_to(raw) else None


async def handle_index_doc(request: Request) -> JSONResponse:
    """Embedding + đưa tài liệu đã trích xuất vào kho tra cứu."""
    doc_id = request.path_params["doc_id"]
    pipeline, settings = get_pipeline()
    row = _load_report(settings, doc_id)
    if row is None:
        return JSONResponse({"error": "Chưa có báo cáo trích xuất cho tài liệu này"}, status_code=404)
    if row.get("indexed", True):
        return JSONResponse({**row, "indexed": True})
    with _PREPARED_LOCK:
        prepared = _PREPARED.pop(doc_id, None)

    def run():
        p = prepared
        if p is None:                                   # server đã khởi động lại: trích xuất lại (OCR cache)
            origin = row.get("origin") or ""
            target = origin if origin.startswith(("http://", "https://")) else _raw_upload(settings, origin)
            if target is None:
                raise FileNotFoundError("Không còn file đã upload để embedding; hãy upload lại")
            p = pipeline.prepare(target, source=row.get("source"))
        if p.report.doc_id != doc_id:
            raise ValueError("File đã thay đổi so với lần trích xuất; hãy upload lại")
        return pipeline.commit(p)

    try:
        report = await asyncio.get_running_loop().run_in_executor(_executor, run)
    except Exception as e:  # noqa: BLE001 — trả lỗi cho UI
        return JSONResponse({"error": str(e)}, status_code=400)
    row.update(indexed=True, n_chunks=report.n_chunks, chunks=report.n_chunks,
               indexed_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    _save_report(settings, row)
    return JSONResponse(row)


async def handle_download_extracted(request: Request) -> Response:
    """Tải bản đã OCR / trích xuất (đã che PII): ?format=md (mặc định) | txt | json."""
    doc_id = request.path_params["doc_id"]
    fmt = request.query_params.get("format", "md")
    pipeline, settings = get_pipeline()
    data, _ = _load_extracted(pipeline, settings, doc_id)
    if data is None or fmt not in {"md", "txt", "json"}:
        return Response(status_code=404)
    stem = Path(data.get("source") or doc_id).stem or doc_id
    if fmt == "json":
        body, media = json.dumps(data, ensure_ascii=False, indent=1), "application/json"
    else:
        nl = "\n"
        parts = [f"# {data.get('source')}{nl}" if fmt == "md" else f"{data.get('source')}{nl}"]
        for p in data["pages"]:
            label = f"Trang {p['page']}" if p.get("page") else ("Bảng" if p.get("kind") == "table" else "Nội dung")
            text = p.get("text", "")
            parts.append(f"{nl}## {label}{nl}{nl}{text}{nl}" if fmt == "md" else f"{nl}===== {label} ====={nl}{text}{nl}")
        body, media = "".join(parts), "text/markdown" if fmt == "md" else "text/plain"
    return Response(body.encode("utf-8"), media_type=f"{media}; charset=utf-8",
                    headers={"Content-Disposition": _content_disposition(f"{stem}_ocr.{fmt}", "attachment")})


async def handle_discard_doc(request: Request) -> JSONResponse:
    """Bỏ tài liệu CHƯA index: xoá báo cáo, bản trích xuất và file đã upload. Không đụng kho tra cứu."""
    from rag.pipeline import extracted_path

    doc_id = request.path_params["doc_id"]
    _, settings = get_pipeline()
    row = _load_report(settings, doc_id)
    if row is None:
        return JSONResponse({"error": "Không có tài liệu này"}, status_code=404)
    if row.get("indexed", True):
        return JSONResponse({"error": "Tài liệu đã ở trong kho tra cứu, không bỏ ở đây được"}, status_code=409)
    with _PREPARED_LOCK:
        _PREPARED.pop(doc_id, None)
    for path in (_report_path(settings, doc_id), extracted_path(settings.data_dir / "extracted", doc_id),
                 _raw_upload(settings, row.get("origin"))):
        if path is not None and path.is_file():
            path.unlink()
    return JSONResponse({"status": "discarded", "doc_id": doc_id})


# --- kho luật có phiên bản: duyệt -------------------------------------------------------------

def get_legal_service():
    """LegalService trên snapshot đang công bố — chỉ để đọc ở /review; mọi lần ghi đi qua hàng đợi ghi
    (`legal_api.handle_review_decision`). Không cần khởi tạo RAG pipeline."""
    return legal_api.get_backend().snapshots.service()


def _review_title(item, op) -> str:
    if op is not None:
        target = op.target
        where = ""
        if target is not None:
            where = f" → Điều {target.article}" + (f" khoản {target.clause}" if target.clause else "")                 + (f" điểm {target.point}" if target.point else "")
        return f"{op.source_locator} · {op.operation_type}{where}"
    return f"{item.kind} · {item.provision_id or item.document_key}"


def _sync_list_reviews(status: str | None) -> dict[str, Any]:
    from rag.legal.store import encode

    svc = get_legal_service()
    out = []
    for item in svc.store.review_items(status):
        op = svc.store.operation(item.operation_id) if item.operation_id else None
        row = encode(item)
        row.pop("payload", None)
        row["title"] = _review_title(item, op)
        row["target_law_name"] = op.target_law_name if op else None
        out.append(row)
    return {"items": out}


async def handle_list_reviews(request: Request) -> JSONResponse:
    status = request.query_params.get("status", "open")
    loop = asyncio.get_running_loop()
    data = await loop.run_in_executor(_executor, _sync_list_reviews, None if status == "all" else status)
    return JSONResponse(data)


def _sync_review_detail(review_id: str) -> dict[str, Any] | None:
    from datetime import timedelta

    from rag.legal.keys import provision_id
    from rag.legal.store import encode

    svc = get_legal_service()
    item = svc.store.review_item(review_id)
    if item is None:
        return None
    op = svc.store.operation(item.operation_id) if item.operation_id else None
    data = encode(item)
    data["operation"] = encode(op) if op else None
    data["source_excerpt"] = item.payload.get("source_excerpt")
    data["target_before"] = data["target_after"] = None
    if op is not None:
        data["target_after"] = op.new_text
        if op.target is not None and op.target_document_key and op.effective_from:
            kind = ("article_title" if op.target.part == "title" else "clause_lead_in" if op.target.part == "lead_in"
                    else "point" if op.target.point else "clause" if op.target.clause else "article")
            pid = provision_id(op.target_document_key, op.target, kind)
            before = [v for v in svc.store.provisions_as_of(op.target_document_key, op.effective_from - timedelta(days=1))
                      if v.provision_id == pid]
            data["target_before"] = before[0].text if before else None
    if item.kind == "vbhn_mismatch":
        data["vbhn"] = item.payload
    return data


async def handle_review_detail(request: Request) -> JSONResponse:
    loop = asyncio.get_running_loop()
    data = await loop.run_in_executor(_executor, _sync_review_detail, request.path_params["review_id"])
    if data is None:
        return JSONResponse({"error": "Không có mục duyệt này"}, status_code=404)
    return JSONResponse(data)


async def handle_review_page(request: Request) -> HTMLResponse:
    if not REVIEW_HTML_PATH.exists():
        return HTMLResponse("<h1>review.html chưa được tạo</h1>", status_code=404)
    return HTMLResponse(REVIEW_HTML_PATH.read_text(encoding="utf-8"))


async def handle_contracts_page(request: Request) -> RedirectResponse:
    """Link và bookmark của trang soát cũ: chuyển sang Contract Studio, giữ id hợp đồng nếu có."""
    cid = request.query_params.get("cid")
    return RedirectResponse(f"/contract-studio/?contract={quote(cid, safe='')}" if cid else "/contract-studio/")


def _js(path: Path) -> Response:
    if not path.exists():
        return Response("", status_code=404)
    return Response(path.read_text(encoding="utf-8"), media_type="text/javascript", headers={"Cache-Control": "no-cache"})


async def handle_contract_ask_page(request: Request) -> HTMLResponse:
    if not CONTRACT_ASK_HTML_PATH.exists():
        return HTMLResponse("<h1>contract_ask.html chưa được tạo</h1>", status_code=404)
    return HTMLResponse(CONTRACT_ASK_HTML_PATH.read_text(encoding="utf-8"))


async def handle_contract_ask_js(request: Request) -> Response:
    return _js(CONTRACT_ASK_JS_PATH)


async def handle_contract_qa_js(request: Request) -> Response:
    return _js(CONTRACT_QA_JS_PATH)


async def handle_login_page(request: Request) -> HTMLResponse:
    if not LOGIN_HTML_PATH.exists():
        return HTMLResponse("<h1>login.html chưa được tạo</h1>", status_code=404)
    return HTMLResponse(LOGIN_HTML_PATH.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


async def handle_admin_page(request: Request) -> HTMLResponse:
    if not ADMIN_HTML_PATH.exists():
        return HTMLResponse("<h1>admin.html chưa được tạo</h1>", status_code=404)
    return HTMLResponse(ADMIN_HTML_PATH.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


# Bộ tra chủ cho chính sách truy cập (access.secure): mỗi hàm raise KeyError / LookupError khi không tồn tại.
def _owner_of_contract(cid: str) -> access.Owned:
    return access.Owned(contracts_api.store().owner(cid))


def _owner_of_draft(did: str) -> access.Owned:
    return access.Owned(contract_dossier.draft_owner(did))


_OWNERS = {"cid": _owner_of_contract, "did": _owner_of_draft, "item": w05_api.item_owner}


# Thư mục tài khoản: AUTH_DIR hoặc <data_dir>/auth — tra lười ở lần dùng đầu (import không dựng gì cả).
access.configure(auth_dir=manage_users.auth_dir)

routes = access.secure([
    Route("/api/index/{doc_id}", handle_index_doc, methods=["POST"]),
    Route("/api/discard/{doc_id}", handle_discard_doc, methods=["POST"]),
    Route("/api/extracted/{doc_id}/download", handle_download_extracted, methods=["GET"]),
    Route("/extracted/{doc_id}", handle_view_extracted, methods=["GET"]),
    Route("/api/page_image/{doc_id}/{page}", handle_page_image, methods=["GET"]),
    Route("/", handle_index, methods=["GET"]),
    Route("/upload", handle_upload_page, methods=["GET"]),
    Route("/upload_legal.js", handle_upload_legal_js, methods=["GET"]),
    Route("/contracts.js", handle_contracts_js, methods=["GET"]),
    Route("/review", handle_review_page, methods=["GET"]),
    Route("/contracts", handle_contracts_page, methods=["GET"]),
    Route("/contracts/ask", handle_contract_ask_page, methods=["GET"]),
    Route("/contract_ask.js", handle_contract_ask_js, methods=["GET"]),
    Route("/contract_qa.js", handle_contract_qa_js, methods=["GET"]),
    Route("/api/legal/reviews", handle_list_reviews, methods=["GET"]),
    Route("/api/legal/reviews/{review_id:path}/decision", legal_api.handle_review_decision, methods=["POST"]),
    Route("/api/legal/reviews/{review_id:path}", handle_review_detail, methods=["GET"]),
    Route("/api/ingest_reports", handle_list_reports, methods=["GET"]),
    Route("/api/ingest_reports/{doc_id:path}", handle_get_report, methods=["GET"]),
    Route("/api/info", handle_info, methods=["GET"]),
    Route("/api/admin/docs/{doc_id}/user-visible", handle_mark_user_visible, methods=["POST"]),
    Route("/api/chat", handle_chat, methods=["POST"]),
    Route("/api/ingest", handle_ingest, methods=["POST"]),
    Route("/api/doc_content/{filename:path}", handle_doc_content, methods=["GET"]),
    Route("/doc/{filename:path}", handle_view_doc, methods=["GET"]),
    *legal_api.routes,
    *contracts_api.routes,
    *contract_studio.routes,
    *contract_dossier.routes,
    *contract_versions.routes,
    *w05_api.routes,
    *access.auth_routes(),
    Route("/login", handle_login_page, methods=["GET"]),
    Route("/admin", handle_admin_page, methods=["GET"]),
], owners=_OWNERS)

# CORS chỉ cho nguồn dev khai báo (Vite :5173); cùng nguồn (:8501) không cần CORS. Đổi bằng CORS_ORIGINS (phân tách dấu phẩy).
_CORS_ORIGINS = [o.strip() for o in (os.environ.get("CORS_ORIGINS") or "http://127.0.0.1:5173,http://localhost:5173").split(",") if o.strip()]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=_CORS_ORIGINS,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    ),
    *access.session_middleware(),      # Origin / Host -> phiên ký -> scope["principal"]
    w05_api.ready_middleware(),        # chỉ chạy khi đã đăng nhập: kích hoạt bộ gói của bản phát hành hiện hành
]

app = Starlette(debug=False, routes=routes, middleware=middleware)


def bind_address(env) -> tuple[str, int]:
    """Địa chỉ nghe: HOST / PORT (Docker đặt HOST=0.0.0.0); mặc định chỉ máy này, cổng 8501."""
    return env.get("HOST") or "127.0.0.1", int(env.get("PORT") or 8501)


def startup_check() -> None:
    """Dựng kho tài khoản + khóa phiên ngay: thư mục tài khoản hỏng thì dừng sớm, không đợi request đầu."""
    access.ensure_ready()


if __name__ == "__main__":
    import os

    import uvicorn

    try:
        startup_check()
    except access.AccessSetupError as exc:
        log.error("%s", exc)
        raise SystemExit(1) from None
    host, port = bind_address(os.environ)
    log.info("Chạy server tại http://%s:%s ...", host, port)
    uvicorn.run(app, host=host, port=port, log_level="info")
