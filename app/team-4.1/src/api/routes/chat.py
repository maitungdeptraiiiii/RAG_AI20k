"""Endpoint chat có citation."""

from __future__ import annotations

from fastapi import APIRouter

from src.api.deps import Svc
from src.api.schemas import ChatRequest, ChatResponse

router = APIRouter()


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, svc: Svc) -> ChatResponse:
    return ChatResponse.model_validate(svc.chat.answer(req).model_dump())
