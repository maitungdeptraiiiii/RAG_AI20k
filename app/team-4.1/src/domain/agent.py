"""Một lượt LLM có thể chỉ gọi tool, không có text."""

from typing import Literal

from pydantic import Field

from src.domain.citations import Answer
from src.domain.structured import StrictModel


class ToolCall(StrictModel):
    id: str
    name: str
    arguments: str


class AgentTurn(StrictModel):
    text: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class HistoryMessage(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AgentAnswer(Answer):
    trace_id: str
    snapshot_id: str | None = None
    stop_reason: str = "final"
    steps: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    actions: list[dict] = Field(default_factory=list)
