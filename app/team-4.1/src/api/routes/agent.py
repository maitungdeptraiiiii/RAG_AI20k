"""Agent RAG cho UI: POST /agent/chat (run_agent, prompt `agent.prompt`) và ảnh hình trích dẫn."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

from src.api.deps import Svc
from src.api.schemas import AgentChatRequest, AgentChatResponse

router = APIRouter()


@router.post("/agent/chat", response_model=AgentChatResponse)
def agent_chat(req: AgentChatRequest, svc: Svc, debug: bool = False) -> AgentChatResponse:
    return svc.agent.answer(req, debug=debug)


@router.get("/figures/image")  # Query param: figure_id có thể chứa "#" hoặc "/"
def figure_image(doc_id: str, figure_id: str, svc: Svc) -> FileResponse:
    return FileResponse(svc.agent.figure_image(doc_id, figure_id), media_type="image/png")
