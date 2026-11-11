"""Agent loop chỉ có tool `search_docs` (docs/design/AGENT-TOOLS.md §2, §4.2).

LLM tự viết lại query, tách câu cần nhiều dữ kiện thành nhiều lần tìm, rồi kết thúc bằng tool
`final_answer` (JSON `{behavior, answer, figures}`): trả lời có citation [n], hỏi lại hoặc từ chối.
Lượt cuối bị ép gọi `final_answer`. Hình không được mô tả: kết quả tìm kèm danh sách hình trên các
trang tìm được với chú giải đọc bằng code; LLM chỉ chọn mã hình và số, code kiểm tra rồi tự viết
câu "Xem số X trên hình …". Mẫu xe chỉ lấy từ lời người dùng (code nhận
diện theo vehicles.yaml) và code áp vào filter; người dùng chưa nêu xe thì chỉ tìm tài liệu dùng
chung. Giới hạn bước, số tool call và chống lặp cũng là code, không phải lời dặn trong prompt.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.agent.vehicles import detect_models
from src.core.config import AgentConfig
from src.domain.citations import Answer, Behavior, Usage
from src.domain.documents import DocType, RetrievedChunk, SearchFilter
from src.domain.figures import STEP_CAPTION, Figure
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


class FigureRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    figure: str = Field(description="Mã hình trong danh sách hình của search_docs, vd. p016-01")
    callout: str = Field(description="Số chú thích trên hình, vd. 1")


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
    figures: list[FigureRef] = Field(
        default_factory=list,
        description="Hình và số chú thích có tên đúng thứ người dùng hỏi, chỉ lấy từ danh sách "
        "hình của search_docs. Không viết 'Xem số … trên hình …' vào answer: hệ thống tự thêm.",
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
    question_markers: list[int] = Field(default_factory=list)  # Gộp từ lần tìm bằng câu hỏi gốc


class FigureCitation(BaseModel):
    """Hình được trích theo số chú thích, đã kiểm tra có trong danh sách đưa cho LLM."""

    model_config = ConfigDict(frozen=True)

    label: str  # Mã hiển thị, vd. p016-01
    figure_id: str
    doc_id: str
    pdf_page: int | None  # Hình PDF
    section_id: str | None  # Hình sách HTML
    image_path: str  # Tương đối với DATA_DIR/processed
    callout: str
    callout_text: str  # Chú giải đọc bằng code, nội dung nguồn


class AgentResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    answer: Answer
    figures: list[FigureCitation] = Field(default_factory=list)
    steps: list[AgentStep]
    stop_reason: StopReason
    llm_calls: int
    output_format: OutputFormat = "json"
    # Từng bước theo AGENT-TOOLS §5: llm, tool, search câu hỏi gốc, ảnh gửi kèm, post_check
    trace: list[dict[str, Any]] = Field(default_factory=list)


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
    figures: Sequence[Figure] = (),
    image_dir: Path | None = None,
) -> AgentResult:
    """Chạy loop cho một câu hỏi. `history`: các lượt trước `{role, content}` đã mask.
    `vehicle_names`: model → tên và alias (vehicles.yaml), để nhận diện xe trong lời người dùng.
    `figures`: hình của các tài liệu (bảng figures); hình có chú giải được đưa kèm kết quả tìm.
    `image_dir`: thư mục gốc của `Figure.image_path`; có thì gửi kèm ảnh PNG của các hình
    vừa liệt kê.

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
    trace: list[dict[str, Any]] = []
    seen: Counter[str] = Counter()
    catalog = _FigureCatalog(figures)
    tool_calls = input_tokens = output_tokens = llm_calls = 0
    text, served_model, stop_reason = None, llm.model, "final"
    final: FinalAnswer | None = None
    pool = ThreadPoolExecutor(max_workers=max(config.max_tool_calls, 1) + 1)
    # Tìm bằng nguyên câu hỏi song song với lượt LLM đầu (không cần chờ LLM): giữ được từ ngữ
    # và đơn vị mà query viết lại có thể bỏ mất. Kết quả gộp vào lần search_docs đầu tiên.
    question_filters = _question_filters(scope)
    question_search: Future | None = (
        pool.submit(_timed_search, retriever, question, config.top_k, question_filters)
        if question_filters
        else None
    )

    try:
        for step in range(config.max_steps):
            forced = step == config.max_steps - 1 or tool_calls >= config.max_tool_calls
            if forced and step > 0:
                messages.append({"role": "user", "content": _FINAL_NOTE})
                stop_reason = "max_steps"
            llm_start = time.perf_counter()
            turn = llm.chat(messages, tools=tools, tool_choice=_FORCE_FINAL if forced else "auto")
            llm_calls += 1
            served_model = turn.model
            input_tokens += turn.input_tokens
            output_tokens += turn.output_tokens
            trace.append(
                {
                    "type": "llm",
                    "forced": forced,
                    "input_tokens": turn.input_tokens,
                    "output_tokens": turn.output_tokens,
                    "latency_ms": _ms(llm_start),
                    "text": turn.text,
                    "tool_calls": [{"name": c.name, "args": c.arguments} for c in turn.tool_calls],
                }
            )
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
            # Kiểm tra input lần lượt (budget, chống lặp), rồi chạy các lần tìm song song
            planned: list[tuple[str, _Plan, Future | None]] = []
            for call in turn.tool_calls:
                if call is final_call:
                    planned.append((call.id, _Plan(call.name, {}, error=final_error), None))
                    continue
                tool_calls += 1
                plan = _plan_call(call.name, call.arguments, tool_calls, seen, config, scope)
                search = (
                    pool.submit(_timed_search, retriever, plan.query, config.top_k, plan.filters)
                    if plan.error is None
                    else None
                )
                planned.append((call.id, plan, search))
            for call_id, plan, search in planned:
                if search is None:
                    if plan.name != "final_answer":
                        steps.append(
                            AgentStep(tool=plan.name, arguments=plan.arguments, error=plan.error)
                        )
                        trace.append(
                            {
                                "type": "tool",
                                "name": plan.name,
                                "status": "error",
                                "args": plan.arguments,
                                "error": plan.error,
                            }
                        )
                        content = f"Lỗi: {plan.error}"
                    else:
                        content = plan.error
                    messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
                    continue
                hits, latency_ms = search.result()
                numbered = _number(hits, context, markers)
                trace.append(
                    {
                        "type": "tool",
                        "name": plan.name,
                        "status": "ok",
                        "args": plan.arguments,
                        "latency_ms": latency_ms,
                        "results": _trace_hits(numbered),
                    }
                )
                extra: list[tuple[int, RetrievedChunk]] = []
                if question_search is not None:
                    q_hits, q_latency_ms = question_search.result()
                    question_search = None
                    shown = {hit.chunk.chunk_id for _, hit in numbered}
                    extra = _number(
                        [h for h in q_hits if h.chunk.chunk_id not in shown], context, markers
                    )
                    trace.append(
                        {
                            "type": "search",
                            "source": "question",
                            "query": question,
                            "latency_ms": q_latency_ms,
                            "results": _trace_hits(_number(q_hits, context, markers)),
                            "added": [n for n, _ in extra],
                        }
                    )
                steps.append(
                    AgentStep(
                        tool=plan.name,
                        arguments=plan.arguments,
                        markers=[n for n, _ in numbered + extra],
                        question_markers=[n for n, _ in extra],
                    )
                )
                shown_all = numbered + extra
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": _format_result(shown_all) + catalog.offer(shown_all),
                    }
                )
            # Message tool chỉ nhận chữ: ảnh của hình mới liệt kê đi trong một message user sau đó
            images = catalog.take_images(image_dir) if image_dir else None
            if images:
                labels, message = images
                messages.append(message)
                trace.append({"type": "images", "figures": labels})
    finally:
        # Lần tìm câu hỏi gốc chưa dùng (vd. LLM hỏi lại ngay) không cần chờ
        pool.shutdown(wait=False, cancel_futures=True)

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
    cited_figures = catalog.resolve(final.figures) if final and behavior == "answer" else []
    if cited_figures:
        refs = "; ".join(f"số {f.callout} trên hình {f.label}" for f in cited_figures)
        answer = f"{answer}\n\nXem {refs}."
    trace.append(
        {
            "type": "post_check",
            "behavior": behavior,
            "citations": [c.marker for c in citations],
            "figures_requested": [r.model_dump() for r in final.figures] if final else [],
            "figures": [f"{f.label}#{f.callout}" for f in cited_figures],
        }
    )
    for i, entry in enumerate(trace):
        entry["i"] = i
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
        figures=cited_figures,
        trace=trace,
    )


class _Scope(BaseModel):
    """Phạm vi tìm của một câu hỏi, do code quyết định từ lời người dùng."""

    user_models: list[str]  # Mẫu xe người dùng đã nêu
    with_docs: set[str]  # Mẫu có tài liệu trong snapshot
    shared_ids: list[str]  # Tài liệu dùng chung (model null)
    doc_types: list[str]  # Loại tài liệu có trong snapshot


@dataclass(frozen=True)
class _Plan:
    """Tool call đã kiểm tra: có `error` thì trả lỗi cho LLM, không thì tìm `query`."""

    name: str
    arguments: dict[str, Any]
    query: str = ""
    filters: SearchFilter | None = None
    error: str | None = None


def _plan_call(
    name: str,
    raw_arguments: str,
    call_number: int,
    seen: Counter[str],
    config: AgentConfig,
    scope: _Scope,
) -> _Plan:
    """Kiểm tra một tool call và chọn filter; không raise với input sai."""
    try:
        arguments = json.loads(raw_arguments)
    except json.JSONDecodeError:
        arguments = {}
    if not isinstance(arguments, dict):
        arguments = {}

    def fail(message: str) -> _Plan:
        return _Plan(name, arguments, error=message)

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
    return _Plan(name, args.model_dump(exclude_none=True), query=args.query, filters=filters)


def _question_filters(scope: _Scope) -> SearchFilter | None:
    """Filter cho lần tìm bằng câu hỏi gốc, cùng phạm vi search_docs; nhiều xe thì bỏ qua."""
    if not scope.user_models:
        return SearchFilter(doc_ids=scope.shared_ids) if scope.shared_ids else None
    if len(scope.user_models) == 1 and any(
        same_model(scope.user_models[0], m) for m in scope.with_docs
    ):
        return SearchFilter(model=scope.user_models[0])
    return None  # Nhiều xe: để LLM tìm theo từng xe


def _timed_search(
    retriever: Retriever, query: str, top_k: int, filters: SearchFilter | None
) -> tuple[list[RetrievedChunk], int]:
    start = time.perf_counter()
    return retriever.search(query, top_k=top_k, filters=filters), _ms(start)


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _number(
    hits: list[RetrievedChunk], context: list[RetrievedChunk], markers: dict[str, int]
) -> list[tuple[int, RetrievedChunk]]:
    """Gán marker [n] (chunk mới nối vào context; chunk đã có giữ số cũ)."""
    numbered = []
    for hit in hits:
        if hit.chunk.chunk_id not in markers:
            context.append(hit)
            markers[hit.chunk.chunk_id] = len(context)
        numbered.append((markers[hit.chunk.chunk_id], hit))
    return numbered


def _trace_hits(numbered: list[tuple[int, RetrievedChunk]]) -> list[dict[str, Any]]:
    """Nguồn của một lần tìm cho trace: không lưu toàn văn chunk (AGENT-TOOLS §5)."""
    return [
        {
            "marker": n,
            "chunk_id": hit.chunk.chunk_id,
            "page": hit.chunk.page_start,
            "score": round(hit.score, 4),
        }
        for n, hit in numbered
    ]


class _FigureCatalog:
    """Hình có chú giải theo (doc_id, trang); nhớ mã đã đưa cho LLM để kiểm tra lựa chọn cuối."""

    def __init__(self, figures: Sequence[Figure]) -> None:
        # Hình PDF theo (doc_id, trang); hình sách HTML theo (doc_id, section_id)
        self._by_place: dict[tuple[str, int | str], list[Figure]] = {}
        for figure in figures:
            # Hình minh họa bước không có số trên hình: không trích theo số
            if figure.callouts and STEP_CAPTION not in figure.callout_issues:
                place = figure.pdf_page if figure.pdf_page is not None else figure.section_id
                self._by_place.setdefault((figure.doc_id, place), []).append(figure)
        self._offered: dict[str, Figure] = {}
        self._pending: list[str] = []  # Mã hình đã liệt kê, chưa gửi ảnh

    def _label(self, figure: Figure) -> str:
        # "<doc_id>#fig-016-01" → "p016-01"; "<doc_id>#om-1272217-01" → "om-1272217-01";
        # trùng mã giữa hai tài liệu thì thêm doc_id
        name = figure.figure_id.rsplit("#", 1)[-1]
        label = "p" + name.removeprefix("fig-") if name.startswith("fig-") else name
        taken = self._offered.get(label)
        return (
            label
            if taken is None or taken.figure_id == figure.figure_id
            else f"{label}@{figure.doc_id}"
        )

    def offer(self, numbered: list[tuple[int, RetrievedChunk]]) -> str:
        """Dòng mô tả hình trên các trang của kết quả, nối sau <tool_result>."""
        lines, listed = [], set()
        for n, hit in numbered:
            c = hit.chunk
            if c.page_start is not None:
                places = [
                    (page, f"trang {page}, cùng trang với [{n}]")
                    for page in range(c.page_start, (c.page_end or c.page_start) + 1)
                ]
            elif c.section_id:
                places = [(c.section_id, f"cùng mục với [{n}]")]
            else:
                continue
            for place, where in places:
                for figure in self._by_place.get((c.doc_id, place), []):
                    if figure.figure_id in listed:
                        continue
                    listed.add(figure.figure_id)
                    label = self._label(figure)
                    if label not in self._offered:
                        self._pending.append(label)
                    self._offered[label] = figure
                    legend = "; ".join(f"số {x.label} = {x.text}" for x in figure.callouts)
                    lines.append(f"- {label} ({where}): {legend}")
        if not lines:
            return ""
        return (
            '\n<figures trust="data">\nHình trên các trang này (chú giải do code đọc từ sách):\n'
            + "\n".join(lines).replace("</figures>", "&lt;/figures&gt;")
            + "\n</figures>"
        )

    def take_images(self, image_dir: Path) -> tuple[list[str], dict[str, Any]] | None:
        """(mã hình, message user chứa ảnh PNG) của các hình mới liệt kê; không có thì None."""
        labels, self._pending = self._pending, []
        if not labels:
            return None
        content: list[dict[str, Any]] = [
            {"type": "text", "text": "Ảnh các hình trong <figures> (dữ liệu tham khảo)."}
        ]
        for label in labels:
            png = (image_dir / self._offered[label].image_path).read_bytes()
            content.append({"type": "text", "text": f"Hình {label}:"})
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()},
                }
            )
        return labels, {"role": "user", "content": content}

    def resolve(self, refs: Sequence[FigureRef]) -> list[FigureCitation]:
        """Giữ lựa chọn có mã hình đã đưa và số có trong chú giải của hình đó."""
        out: list[FigureCitation] = []
        for ref in refs:
            figure = self._offered.get(ref.figure)
            callout = (
                next((c for c in figure.callouts if c.label == ref.callout), None)
                if figure
                else None
            )
            if figure is None or callout is None:
                logger.warning("bỏ tham chiếu hình không hợp lệ: %s số %s", ref.figure, ref.callout)
                continue
            out.append(
                FigureCitation(
                    label=ref.figure,
                    figure_id=figure.figure_id,
                    doc_id=figure.doc_id,
                    pdf_page=figure.pdf_page,
                    section_id=figure.section_id,
                    image_path=figure.image_path,
                    callout=callout.label,
                    callout_text=callout.text,
                )
            )
        return out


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
