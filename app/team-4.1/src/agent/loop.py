"""Agent loop chỉ có tool `search_docs` (docs/design/AGENT-TOOLS.md §2, §4.2).

LLM tự viết lại query, tách câu cần nhiều dữ kiện thành nhiều lần tìm, rồi kết thúc bằng tool
`final_answer` (JSON `{behavior, answer}`): trả lời có citation [n], hỏi lại hoặc từ chối. Lượt cuối
bị ép gọi `final_answer`. Mẫu xe chỉ lấy từ lời người dùng (code nhận
diện theo vehicles.yaml) và code áp vào filter; người dùng chưa nêu xe thì chỉ tìm tài liệu dùng
chung. Giới hạn bước, số tool call và chống lặp cũng là code, không phải lời dặn trong prompt.
"""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.agent.vehicles import detect_models
from src.core.config import AgentConfig
from src.domain.citations import Answer, Behavior, Usage
from src.domain.documents import DocType, RetrievedChunk, SearchFilter
from src.domain.ports import Retriever
from src.generation.citation import parse_answer
from src.generation.llm.openai_compat import OpenAICompatibleLLM
from src.generation.prompts import format_pages
from src.retrieval.filters import same_model

logger = logging.getLogger(__name__)

# no_final: hết lượt mà LLM không gửi được kết quả (final_answer hỏng ở lượt cuối, hoặc
# provider bỏ qua tool_choice bắt buộc)
StopReason = Literal["final", "max_steps", "no_final"]
NO_FINAL_ANSWER = (
    "Chưa tạo được câu trả lời trong giới hạn xử lý; vui lòng hỏi lại hoặc diễn đạt cụ thể hơn."
)
OutputFormat = Literal["json", "text"]  # json: qua final_answer; text: LLM trả văn bản thường
_FINAL_NOTE = (
    "Đã hết lượt tìm kiếm. Gọi final_answer ngay từ bằng chứng đã có, nêu rõ phần còn thiếu; "
    "không có bằng chứng thì behavior = abstain."
)
# Mô tả từng loại tài liệu cho LLM; schema chỉ liệt kê các loại có trong snapshot
DOC_TYPE_HINTS: dict[str, str] = {
    "manual": "hướng dẫn sử dụng của từng xe, gồm cả bảng thông số kỹ thuật và lịch bảo dưỡng",
    "warranty_policy": "sổ bảo hành của từng xe và chính sách bảo hành chung",
    "service_policy": "dịch vụ bảo dưỡng, sửa chữa, cứu hộ dùng chung cho mọi ô tô",
    "sales_policy": "chính sách bán hàng, ưu đãi",
    "price_list": "bảng giá",
    "spec_sheet": "brochure thông số kỹ thuật",
    "maintenance_schedule": "lịch bảo dưỡng dạng bảng riêng",
    "faq": "câu hỏi thường gặp",
}


class SearchDocsArgs(BaseModel):
    """Input của `search_docs`; JSON schema gửi cho LLM sinh từ chính model này."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, description="Câu truy vấn đã viết lại bằng thuật ngữ tài liệu")
    model: str | None = Field(
        default=None,
        description="Chỉ dùng khi người dùng nêu nhiều mẫu xe: một trong các mẫu đó. "
        "Một mẫu thì hệ thống tự lọc; chưa nêu mẫu thì chỉ tìm tài liệu dùng chung.",
    )
    doc_types: list[DocType] | None = Field(
        default=None,
        description="Chỉ truyền khi chắc chắn thông tin nằm ở loại tài liệu đó; bỏ trống để tìm "
        "mọi loại (khuyến nghị).",
    )


class FinalAnswer(BaseModel):
    """Input của `final_answer`: kết quả cuối dạng JSON, kết thúc loop."""

    model_config = ConfigDict(extra="forbid")

    behavior: Behavior = Field(
        description="answer: trả lời có bằng chứng. clarify: hỏi lại thông tin còn thiếu, thường "
        "là mẫu xe. abstain: đã tìm mà tài liệu không có, câu hỏi ngoài phạm vi, hoặc mẫu xe "
        "chưa có tài liệu."
    )
    answer: str = Field(
        min_length=1,
        description="Nội dung cho người dùng (Markdown, tiếng Việt). answer: mỗi phát biểu kèm "
        "marker [n] của đoạn trong kết quả search_docs. clarify: câu hỏi lại. abstain: nói rõ "
        "thiếu gì; phần đã tìm thấy vẫn kèm [n].",
    )


FINAL_ANSWER_TOOL = {
    "type": "function",
    "function": {
        "name": "final_answer",
        "description": "Gửi kết quả cuối cho người dùng và kết thúc. Gọi đúng một lần, khi đã đủ "
        "bằng chứng, cần hỏi lại, hoặc đã tìm mà không có.",
        "parameters": FinalAnswer.model_json_schema(),
    },
}
_FORCE_FINAL = {"type": "function", "function": {"name": "final_answer"}}


def search_docs_tool(doc_types: list[str]) -> dict[str, Any]:
    """Schema của `search_docs`; enum `doc_types` chỉ gồm các loại có trong snapshot."""
    schema = SearchDocsArgs.model_json_schema()
    schema["$defs"]["DocType"]["enum"] = doc_types
    hints = "; ".join(f"{t}: {DOC_TYPE_HINTS.get(t, t)}" for t in doc_types)
    schema["properties"]["doc_types"]["description"] += f" Các loại: {hints}."
    return {
        "type": "function",
        "function": {
            "name": "search_docs",
            "description": "Tìm đoạn tài liệu VinFast liên quan tới query, đã lọc theo mẫu xe "
            "người dùng nêu. Trả về <tool_result> gồm các đoạn '[n] (doc_id, trang hoặc mục)' "
            "kèm nội dung; dùng [n] để trích dẫn. Lỗi trả về dạng 'Lỗi: …'.",
            "parameters": schema,
        },
    }


class AgentStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    tool: str
    arguments: dict[str, Any]
    markers: list[int] = Field(default_factory=list)  # Marker [n] của các chunk trả về
    error: str | None = None


class AgentResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    answer: Answer
    steps: list[AgentStep]
    stop_reason: StopReason
    llm_calls: int
    output_format: OutputFormat = "json"


def run_agent(
    question: str,
    *,
    llm: OpenAICompatibleLLM,
    retriever: Retriever,
    documents: Mapping[str, Mapping],
    template: str,
    prompt_version: str,
    config: AgentConfig,
    vehicle_names: Mapping[str, list[str]],
    history: list[dict[str, str]] | None = None,
) -> AgentResult:
    """Chạy loop cho một câu hỏi. `history`: các lượt trước `{role, content}` đã mask.
    `vehicle_names`: model → tên và alias (vehicles.yaml), để nhận diện xe trong lời người dùng.

    Lỗi LLM (`LLMError`) và lỗi retrieval nổi lên cho caller; lỗi input tool được trả lại
    cho LLM dạng thông báo để nó sửa.
    """
    start = time.perf_counter()
    turns = (history or [])[-2 * config.max_history_turns :] if config.max_history_turns else []
    # Xe trong câu hỏi hiện tại được ưu tiên; không có thì lấy từ các lượt người dùng trước đó
    user_models = detect_models([question], vehicle_names) or detect_models(
        [t["content"] for t in turns if t["role"] == "user"], vehicle_names
    )
    scope = _Scope(
        user_models=user_models,
        with_docs={d["model"] for d in documents.values() if d.get("model")},
        shared_ids=sorted(doc_id for doc_id, d in documents.items() if not d.get("model")),
        doc_types=sorted({d["doc_type"] for d in documents.values() if d.get("doc_type")}),
    )
    tools = [search_docs_tool(scope.doc_types), FINAL_ANSWER_TOOL]
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            # replace thay vì format: prompt có ví dụ JSON chứa dấu ngoặc nhọn
            "content": template.replace("{user_vehicles}", ", ".join(user_models) or "chưa nêu"),
        },
        *turns,
        {"role": "user", "content": question},
    ]
    context: list[RetrievedChunk] = []  # Thứ tự = marker [n], dùng chung qua mọi bước
    markers: dict[str, int] = {}
    steps: list[AgentStep] = []
    seen: Counter[str] = Counter()
    tool_calls = input_tokens = output_tokens = llm_calls = 0
    text, served_model, stop_reason = None, llm.model, "final"
    final: FinalAnswer | None = None

    for step in range(config.max_steps):
        forced = step == config.max_steps - 1 or tool_calls >= config.max_tool_calls
        if forced and step > 0:
            messages.append({"role": "user", "content": _FINAL_NOTE})
            stop_reason = "max_steps"
        turn = llm.chat(messages, tools=tools, tool_choice=_FORCE_FINAL if forced else "auto")
        llm_calls += 1
        served_model = turn.model
        input_tokens += turn.input_tokens
        output_tokens += turn.output_tokens
        if not turn.tool_calls:
            text = turn.text  # LLM trả văn bản thay vì gọi final_answer: parse kiểu tiền tố cũ
            break
        final_call = next((c for c in turn.tool_calls if c.name == "final_answer"), None)
        final_error = None
        if final_call is not None:
            try:
                final = FinalAnswer.model_validate_json(final_call.arguments)
                break
            except ValidationError as e:
                final_error = f"Lỗi: final_answer không hợp lệ: {e.errors(include_url=False)}"
                if forced:
                    break
        messages.append(
            {
                "role": "assistant",
                "content": turn.text,
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.name, "arguments": c.arguments},
                    }
                    for c in turn.tool_calls
                ],
            }
        )
        for call in turn.tool_calls:
            if call is final_call:
                messages.append({"role": "tool", "tool_call_id": call.id, "content": final_error})
                continue
            tool_calls += 1
            result, record = _run_call(
                call.name,
                call.arguments,
                tool_calls,
                seen,
                config,
                scope,
                retriever,
                context,
                markers,
            )
            steps.append(record)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    # parse_answer tự chuyển answer không có citation hợp lệ thành abstain (post-check)
    if final:
        behavior, answer, citations = parse_answer(
            final.answer, context, documents, behavior=final.behavior
        )
    elif text:
        behavior, answer, citations = parse_answer(text, context, documents)
    else:
        logger.warning("agent dừng không có kết quả sau %d lượt LLM", llm_calls)
        behavior, answer, citations, stop_reason = "abstain", NO_FINAL_ANSWER, [], "no_final"
    return AgentResult(
        answer=Answer(
            question=question,
            answer=answer,
            behavior=behavior,
            citations=citations,
            context=context,
            llm_model=served_model,
            prompt_version=prompt_version,
            usage=Usage(input_tokens=input_tokens, output_tokens=output_tokens),
            latency_ms=int((time.perf_counter() - start) * 1000),
        ),
        steps=steps,
        stop_reason=stop_reason,
        llm_calls=llm_calls,
        output_format="json" if final else "text",
    )


class _Scope(BaseModel):
    """Phạm vi tìm của một câu hỏi, do code quyết định từ lời người dùng."""

    user_models: list[str]  # Mẫu xe người dùng đã nêu
    with_docs: set[str]  # Mẫu có tài liệu trong snapshot
    shared_ids: list[str]  # Tài liệu dùng chung (model null)
    doc_types: list[str]  # Loại tài liệu có trong snapshot


def _run_call(
    name: str,
    raw_arguments: str,
    call_number: int,
    seen: Counter[str],
    config: AgentConfig,
    scope: _Scope,
    retriever: Retriever,
    context: list[RetrievedChunk],
    markers: dict[str, int],
) -> tuple[str, AgentStep]:
    """Một tool call → (nội dung trả cho LLM, bản ghi bước). Không raise với input sai."""
    try:
        arguments = json.loads(raw_arguments)
    except json.JSONDecodeError:
        arguments = {}
    if not isinstance(arguments, dict):
        arguments = {}

    def fail(message: str) -> tuple[str, AgentStep]:
        return f"Lỗi: {message}", AgentStep(tool=name, arguments=arguments, error=message)

    if name != "search_docs":
        return fail(f"không có tool {name}")
    if call_number > config.max_tool_calls:
        return fail("đã hết lượt gọi tool; hãy trả lời từ kết quả đã có")
    try:
        args = SearchDocsArgs.model_validate(arguments)
    except ValidationError as e:
        return fail(f"input không hợp lệ: {e.errors(include_url=False)}")
    unknown = sorted({str(t) for t in args.doc_types or []} - set(scope.doc_types))
    if unknown:
        return fail(f"không có loại tài liệu {unknown}; các loại có: {scope.doc_types}")
    user_models = scope.user_models
    if not user_models:
        if args.model is not None:
            return fail(
                "người dùng chưa nêu mẫu xe, không được tự chọn xe; bỏ `model` để tìm tài liệu "
                "dùng chung, hoặc hỏi lại người dùng mẫu xe"
            )
        filters = SearchFilter(doc_ids=scope.shared_ids, doc_type=args.doc_types)
    else:
        if len(user_models) == 1:
            model = user_models[0]  # Một xe: luôn lọc theo xe đó, bỏ qua `model` LLM truyền
        else:
            model = next((m for m in user_models if args.model and same_model(m, args.model)), None)
            if model is None:
                return fail(f"`model` phải là một trong các mẫu người dùng nêu: {user_models}")
        if not any(same_model(model, m) for m in scope.with_docs):
            return fail(f"chưa có tài liệu cho mẫu {model}")
        args = args.model_copy(update={"model": model})
        filters = SearchFilter(model=model, doc_type=args.doc_types)
    key = args.model_dump_json()
    seen[key] += 1
    if seen[key] > config.max_same_call:
        return fail("đã tìm đúng truy vấn này; đổi cách diễn đạt hoặc trả lời")

    hits = retriever.search(args.query, top_k=config.top_k, filters=filters)
    numbered = []
    for hit in hits:
        if hit.chunk.chunk_id not in markers:
            context.append(hit)
            markers[hit.chunk.chunk_id] = len(context)
        numbered.append((markers[hit.chunk.chunk_id], hit))
    record = AgentStep(
        tool=name, arguments=args.model_dump(exclude_none=True), markers=[n for n, _ in numbered]
    )
    return _format_result(numbered), record


def _format_result(numbered: list[tuple[int, RetrievedChunk]]) -> str:
    """Kết quả tool bọc `<tool_result>` (AGENT-TOOLS §6.1), thẻ đóng trong text bị escape."""
    if not numbered:
        body = "Không tìm thấy đoạn nào."
    else:
        blocks = []
        for n, hit in numbered:
            c = hit.chunk
            where = [c.doc_id]
            if c.page_start is not None:
                where.append(format_pages(c.page_start, c.page_end))
            if c.section_path:
                where.append(" > ".join(c.section_path))
            text = c.text.replace("</tool_result>", "&lt;/tool_result&gt;")
            blocks.append(f"[{n}] ({', '.join(where)})\n{text}")
        body = "\n\n".join(blocks)
    return f'<tool_result name="search_docs" trust="data">\n{body}\n</tool_result>'
