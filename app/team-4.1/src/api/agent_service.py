"""Service cho POST /agent/chat: nối retriever (kèm rerank) + figures + vehicles.yaml + tool bảng
(giá, màu, ưu đãi, mô tả xe qua ToolRuntime) vào run_agent.

Dựng giống evals/team-4.1/w02/run_agent_eval.py, nhưng đọc snapshot đang phục vụ của API.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError

from src.agent.loop import AgentResult, run_agent
from src.agent.vehicles import load_vehicle_names
from src.api.schemas import (
    AgentChatRequest,
    AgentChatResponse,
    FigureOut,
    LocationCardOut,
    OfferedFigure,
    VehicleImageOut,
)
from src.core.config import Settings, load_agent_config
from src.core.errors import AppError
from src.core.privacy import mask_text
from src.domain.figures import Figure
from src.domain.ports import LLMClient, Retriever
from src.generation.llm.openai_compat import make_llm
from src.generation.prompts import load_prompt

logger = logging.getLogger(__name__)


class NotFound(AppError):
    code = "not_found"
    status_code = 404


MAX_VEHICLE_IMAGES = 6  # Ảnh ngoại/nội thất; ảnh màu lấy đủ cho bộ chọn màu
_IMAGE_LABEL = {"exterior": "Ngoại thất", "interior": "Nội thất"}


def vehicle_image_url(checksum: str) -> str:
    return f"/api/v1/vehicle-images/{checksum}"


def vehicle_images(rows: list[dict], refs: list[str], names: dict) -> list[VehicleImageOut]:
    """Ảnh theo thứ tự nguồn được trích rồi thứ tự trên trang; bỏ trùng.

    Ảnh màu: đủ màu của mỗi đời xe được trích (bộ chọn màu). Ảnh ngoại/nội thất: tối đa
    `MAX_VEHICLE_IMAGES`. `names`: (model, line_key) → tên đời xe. Chú thích chỉ nói ảnh thuộc mục
    nào, không mô tả nội dung ảnh.
    """
    order = {ref: i for i, ref in enumerate(refs)}
    out, seen, gallery = [], set(), 0
    for row in sorted(rows, key=lambda r: (order.get(r["cited_ref"], len(order)), r["seq"])):
        if row["checksum_sha256"] in seen:
            continue
        name = names.get((row["model"], row["line_key"])) or row["model"]
        if row["context"] == "color":
            advanced = row.get("color_group") == "advanced"
            caption = "Nâng cao" if advanced else "Cơ bản"
        else:
            if gallery == MAX_VEHICLE_IMAGES:
                continue
            gallery += 1
            caption = f"{_IMAGE_LABEL[row['context']]} {name}"
        seen.add(row["checksum_sha256"])
        out.append(
            VehicleImageOut(
                image_url=vehicle_image_url(row["checksum_sha256"]),
                context=row["context"],
                vehicle=name,
                caption=caption,
                color_group=row.get("color_group"),
                hex=row.get("hex"),
                surcharge_vnd=row.get("surcharge_vnd"),
                source_uri=row["source_locator"].split("#", 1)[0],
                cited_ref=row["cited_ref"],
            )
        )
    return out


MAX_LOCATION_CARDS = 20  # 4 loại × 5 điểm mặc định


def location_cards(found: Mapping[str, dict]) -> list[LocationCardOut]:
    """Thẻ địa điểm: mọi điểm find_location đã trả trong lượt, theo thứ tự tool (theo loại, gần
    trước). Thẻ là phần chính; câu trả lời chỉ tóm tắt vài điểm nên không lọc theo trích dẫn."""
    return [
        LocationCardOut.model_validate(item) for item in list(found.values())[:MAX_LOCATION_CARDS]
    ]


def figure_url(doc_id: str, figure_id: str) -> str:
    return "/api/v1/figures/image?" + urlencode({"doc_id": doc_id, "figure_id": figure_id})


def to_response(
    req: AgentChatRequest,
    result: AgentResult,
    *,
    debug: bool,
    images: list[VehicleImageOut] = (),
    tool_ctx=None,
    trace_id: str = "",
) -> AgentChatResponse:
    cards, needs_location, accuracy = [], False, None
    if tool_ctx is not None:
        needs_location = tool_ctx.location_requested and tool_ctx.user_location is None
        if result.answer.behavior == "answer":
            cards = location_cards(tool_ctx.locations)
            if tool_ctx.user_location is not None and cards:
                accuracy = tool_ctx.user_location_accuracy_m
    return AgentChatResponse(
        **result.answer.model_dump(),
        trace_id=trace_id,
        session_id=req.session_id,
        request_id=req.request_id,
        stop_reason=result.stop_reason,
        llm_calls=result.llm_calls,
        figures=[
            FigureOut(
                **f.model_dump(exclude={"image_path"}),
                image_url=figure_url(f.doc_id, f.figure_id),
            )
            for f in result.figures
        ],
        figures_offered=[
            OfferedFigure(
                label=label,
                figure_id=figure_id,
                doc_id=figure_id.rsplit("#", 1)[0],
                image_url=figure_url(figure_id.rsplit("#", 1)[0], figure_id),
            )
            for label, figure_id in result.figures_offered.items()
        ],
        figures_requested=result.figures_requested,
        vehicle_images=list(images),
        locations=cards,
        needs_user_location=needs_location,
        user_location_accuracy_m=accuracy,
        steps=[s.model_dump(exclude_defaults=True) for s in result.steps],
        tool_outputs=result.tool_outputs if result.answer.behavior == "answer" else [],
        warnings=result.warnings,
        trace=result.trace if debug else [],
    )


class AgentChatService:
    """`live`: retriever theo method + `documents` của snapshot hiện tại (LiveRetrievers).
    `record_trace(trace_id, payload)`: lưu trace mọi request (bảng traces, tự mask PII).
    `tools`: ToolRuntime (registry + context snapshot bảng); None thì agent chỉ có search_docs.
    """

    def __init__(
        self,
        settings: Settings,
        live,
        rerank: Callable[[Retriever], Retriever],
        list_figures: Callable[[list[str]], list[Figure]],
        record_trace: Callable[[str, dict], None],
        tools=None,
    ) -> None:
        self._settings = settings
        self._tools = tools
        self._record_trace = record_trace
        self._live = live
        self._rerank = rerank
        self._list_figures = list_figures
        self._image_dir = settings.data_dir / "processed"
        self._llm: LLMClient | None = None
        self._lock = threading.Lock()
        self._figures_key: tuple[str, ...] | None = None
        self._figures: list[Figure] = []

    def _figures_for(self, documents: Mapping[str, Mapping]) -> list[Figure]:
        key = tuple(sorted(documents))
        with self._lock:
            if key != self._figures_key:
                self._figures = self._list_figures(list(key)) if key else []
                self._figures_key = key
            return self._figures

    def answer(
        self, req: AgentChatRequest, *, debug: bool = False, on_event=None
    ) -> AgentChatResponse:
        trace_id = str(uuid4())
        if self._llm is None:
            self._llm = make_llm(self._settings)
        config = load_agent_config(self._settings.config_path)
        version, template = load_prompt(config.prompt)
        started = time.perf_counter()
        result: AgentResult | None = None
        error: Exception | None = None
        images: list[VehicleImageOut] = []
        try:
            retriever = self._rerank(self._live["hybrid_rrf"])  # Truy cập trước để nạp snapshot
            documents = self._live.documents
            question = mask_text(req.question)
            tool_ctx = self._tool_context(req, question)
            if tool_ctx is not None:
                tool_ctx.trace_id = trace_id
            # Mask PII trước khi câu hỏi và lịch sử đi vào LLM, trace và câu trả lời (như /chat)
            result = run_agent(
                question,
                llm=self._llm,
                retriever=retriever,
                documents=documents,
                template=template,
                prompt_version=version,
                config=config,
                vehicle_names=load_vehicle_names(
                    self._settings.data_dir / "manifest" / "vehicles.yaml"
                ),
                history=[{**m.model_dump(), "content": mask_text(m.content)} for m in req.history],
                figures=self._figures_for(documents),
                image_dir=self._image_dir,
                table_tools=self._tools.registry if tool_ctx is not None else None,
                tool_ctx=tool_ctx,
                on_event=on_event,
            )
            images = self._images_for(result, tool_ctx)
        except Exception as e:
            error = e
            raise
        finally:
            self._save_trace(req, version, started, result, error, trace_id)
        return to_response(
            req, result, debug=debug, images=images, tool_ctx=tool_ctx, trace_id=trace_id
        )

    def _images_for(self, result: AgentResult, tool_ctx) -> list[VehicleImageOut]:
        """Ảnh theo nguồn bảng được trích (màu, ngoại/nội thất); lỗi DB thì bỏ ảnh, giữ trả lời."""
        if tool_ctx is None or tool_ctx.snapshot_id is None or result.answer.behavior != "answer":
            return []
        refs = [c.ref for c in result.answer.citations if c.kind == "table" and c.ref]
        if not refs:
            return []
        try:
            queries = self._tools.queries
            rows = queries.images_for_refs(tool_ctx.snapshot_id, refs)
            names = {
                (r["model"], r["line_key"]): r["line_name"]
                for r in queries.lines(tool_ctx.snapshot_id)
            }
        except SQLAlchemyError:
            logger.exception("không đọc được ảnh xe; trả lời không kèm ảnh")
            return []
        return vehicle_images(rows, refs, names)

    def vehicle_image(self, checksum: str) -> tuple[Path, str]:
        """(file, content type) của ảnh thuộc snapshot đang dùng; ngoài DATA_DIR/raw thì 404."""
        snapshot = self._tools.queries.snapshot() if self._tools is not None else None
        row = self._tools.queries.image(snapshot["snapshot_id"], checksum) if snapshot else None
        if row is None:
            raise NotFound(f"Không có ảnh {checksum}")
        root = (self._settings.data_dir / "raw").resolve()
        path = (self._settings.data_dir / row["local_path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise NotFound(f"Thiếu file ảnh {checksum}")
        return path, row["content_type"]

    def _tool_context(self, req: AgentChatRequest, question: str):
        """Context snapshot bảng, không nạp chunk. DB bảng lỗi thì chạy tiếp chỉ với search_docs."""
        if self._tools is None:
            return None
        try:
            ctx = self._tools.context(
                question=question,
                session_id=req.session_id,
                request_id=req.request_id,
            )
        except SQLAlchemyError:
            logger.exception("không đọc được snapshot bảng; /agent/chat chỉ dùng search_docs")
            return None
        if req.user_location is not None:
            ctx.user_location = (req.user_location.lat, req.user_location.lng)
            ctx.user_location_accuracy_m = req.user_location.accuracy_m
        return ctx

    def _save_trace(self, req, version, started, result, error, trace_id: str) -> None:
        """Ghi trace cả khi lỗi; lỗi ghi trace chỉ log, không làm hỏng câu trả lời."""
        payload = {
            "endpoint": "/agent/chat",
            "request_id": req.request_id,
            "session_id": req.session_id,
            "index": self._settings.chunk_config_hash,
            "prompt_version": version,
            "question": req.question,  # record_trace mask PII trước khi lưu
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
        if result is not None:
            usage = result.answer.usage
            payload.update(
                status="ok",
                stop_reason=result.stop_reason,
                behavior=result.answer.behavior,
                llm_calls=result.llm_calls,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                answer=result.answer.answer,
                steps=result.trace,
            )
        else:
            # Chỉ tên lỗi: message của provider có thể chứa input/credential
            payload.update(status="error", error=type(error).__name__)
        try:
            self._record_trace(trace_id, payload)
        except Exception:
            logger.exception("không ghi được trace /agent/chat %s", req.request_id)

    def figure_image(self, doc_id: str, figure_id: str) -> Path:
        figure = next(
            (
                f
                for f in self._figures_for(self._live.documents)
                if f.doc_id == doc_id and f.figure_id == figure_id
            ),
            None,
        )
        if figure is None:
            raise NotFound(f"Không có hình {doc_id}/{figure_id}")
        path = (self._image_dir / figure.image_path).resolve()
        if not path.is_relative_to(self._image_dir.resolve()) or not path.is_file():
            raise NotFound(f"Thiếu file ảnh của hình {figure_id}")
        return path
