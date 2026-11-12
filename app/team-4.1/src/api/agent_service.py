"""Service cho POST /agent/chat: nối retriever (kèm rerank) + figures + vehicles.yaml vào run_agent.

Dựng giống evals/team-4.1/w02/run_agent_eval.py, nhưng đọc snapshot đang phục vụ của API.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from urllib.parse import urlencode

from src.agent.loop import AgentResult, run_agent
from src.agent.vehicles import load_vehicle_names
from src.api.schemas import AgentChatRequest, AgentChatResponse, FigureOut, OfferedFigure
from src.core.config import Settings, load_agent_config
from src.core.errors import AppError
from src.core.privacy import mask_text
from src.domain.figures import Figure
from src.domain.ports import LLMClient, Retriever
from src.generation.llm.openai_compat import make_llm
from src.generation.prompts import load_prompt


class NotFound(AppError):
    code = "not_found"
    status_code = 404


def figure_url(doc_id: str, figure_id: str) -> str:
    return "/api/v1/figures/image?" + urlencode({"doc_id": doc_id, "figure_id": figure_id})


def to_response(req: AgentChatRequest, result: AgentResult, *, debug: bool) -> AgentChatResponse:
    return AgentChatResponse(
        **result.answer.model_dump(),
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
        steps=[s.model_dump(exclude_defaults=True) for s in result.steps],
        trace=result.trace if debug else [],
    )


class AgentChatService:
    """`live`: retriever theo method + `documents` của snapshot hiện tại (LiveRetrievers)."""

    def __init__(
        self,
        settings: Settings,
        live,
        rerank: Callable[[Retriever], Retriever],
        list_figures: Callable[[list[str]], list[Figure]],
    ) -> None:
        self._settings = settings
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

    def answer(self, req: AgentChatRequest, *, debug: bool = False) -> AgentChatResponse:
        if self._llm is None:
            self._llm = make_llm(self._settings)
        config = load_agent_config(self._settings.config_path)
        version, template = load_prompt(config.prompt)
        retriever = self._rerank(self._live["hybrid_rrf"])  # Truy cập trước để nạp snapshot
        documents = self._live.documents
        # Mask PII trước khi câu hỏi và lịch sử đi vào LLM, trace và câu trả lời (như /chat)
        result = run_agent(
            mask_text(req.question),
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
        )
        return to_response(req, result, debug=debug)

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
