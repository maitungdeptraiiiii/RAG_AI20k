"""Agent loop: `search_docs` + tool bảng giá/màu/ưu đãi/mô tả (docs/design/AGENT-TOOLS.md §2, §4.2).

Tool bảng (`TABLE_TOOLS`) chạy qua registry trên snapshot bảng nghiệp vụ; nguồn của chúng
dùng chung dãy marker [n] với chunk tài liệu. Tool tra theo xe (`MODEL_TOOLS`) chỉ nhận mẫu xe
người dùng đã nêu.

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
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.agent.number_check import check as check_numbers
from src.agent.number_check import evidence_numbers
from src.agent.policy import policy
from src.agent.vehicles import detect_models
from src.core.config import AgentConfig
from src.core.errors import LLMError
from src.domain.citations import Answer, Behavior, Usage
from src.domain.documents import DocType, RetrievedChunk, SearchFilter
from src.domain.figures import STEP_CAPTION, Figure
from src.domain.ports import Retriever, ToolCall
from src.domain.tools import ToolContext, ToolError, ToolResult, ToolSource
from src.generation.citation import parse_answer
from src.generation.llm.openai_compat import OpenAICompatibleLLM
from src.generation.prompts import format_pages
from src.retrieval.filters import same_model
from src.tools.catalog import name_key

if TYPE_CHECKING:
    from src.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# no_final: hết lượt mà LLM không gửi được kết quả (final_answer hỏng ở lượt cuối, hoặc
# provider bỏ qua tool_choice bắt buộc). timeout: hết total_timeout_s. budget: ép final_answer vì
# tới 80% max_total_tokens. policy: policy() chặn trước khi gọi LLM.
StopReason = Literal["final", "max_steps", "no_final", "timeout", "budget", "policy"]
NO_FINAL_ANSWER = (
    "Chưa tạo được câu trả lời trong giới hạn xử lý; vui lòng hỏi lại hoặc diễn đạt cụ thể hơn."
)
TIMEOUT_ANSWER = "Đã hết thời gian xử lý câu hỏi; vui lòng hỏi lại hoặc diễn đạt cụ thể hơn."
_BUDGET_RATIO = 0.8  # Phần max_total_tokens được dùng trước khi ép trả lời
OutputFormat = Literal["json", "text"]  # json: qua final_answer; text: LLM trả văn bản thường
# Tool bảng agent được dùng (registry còn tool khác cho /tools); thứ tự = thứ tự đưa cho LLM
TABLE_TOOLS = (
    "get_vehicle_info",
    "filter_vehicles",
    "estimate_on_road_cost",
    "estimate_installment",
    "find_location",
)
MODEL_TOOLS = {"get_vehicle_info", "estimate_on_road_cost", "estimate_installment"}
SAFETY_TOOLS = {"find_location"}  # Nhánh safety: chỉ tìm tài liệu và xưởng/cứu hộ
# Nhãn tiến trình cho /agent/chat/stream
_TOOL_LABELS = {
    "search_docs": "Đang tìm trong tài liệu",
    "get_vehicle_info": "Đang tra thông tin xe",
    "filter_vehicles": "Đang lọc xe theo nhu cầu",
    "estimate_on_road_cost": "Đang tính chi phí lăn bánh",
    "estimate_installment": "Đang tính trả góp",
    "find_location": "Đang tìm địa điểm",
}
_NUMBER_REPAIR_NOTE = (
    "Các con số sau không có trong bằng chứng hay kết quả tool: {}. Sửa đúng những số này theo "
    "bằng chứng (không tự tính) hoặc bỏ chúng, giữ nguyên phần còn lại, rồi gọi lại final_answer."
)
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
        "marker [n] trong kết quả tool (đoạn của search_docs hoặc nguồn của tool bảng). clarify: "
        "câu hỏi lại. abstain: nói rõ thiếu gì; phần đã tìm thấy vẫn kèm [n].",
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
    markers: list[int] = Field(default_factory=list)  # Marker [n] của chunk/nguồn bảng trả về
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
    # Mã hiển thị → figure_id của mọi hình đã liệt kê cho LLM (trước khi LLM chọn)
    figures_offered: dict[str, str] = Field(default_factory=dict)
    # Lựa chọn thô của LLM trong final_answer, trước khi code kiểm tra
    figures_requested: list[dict[str, str]] = Field(default_factory=list)
    # Từng bước theo AGENT-TOOLS §5: llm, tool, search câu hỏi gốc, ảnh gửi kèm, post_check
    trace: list[dict[str, Any]] = Field(default_factory=list)
    tool_outputs: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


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
    table_tools: ToolRegistry | None = None,
    tool_ctx: ToolContext | None = None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
) -> AgentResult:
    """Chạy loop cho một câu hỏi. `history`: các lượt trước `{role, content}` đã mask.
    `vehicle_names`: model → tên và alias (vehicles.yaml), để nhận diện xe trong lời người dùng.
    `figures`: hình của các tài liệu (bảng figures); hình có chú giải được đưa kèm kết quả tìm.
    `image_dir`: thư mục gốc của `Figure.image_path`; có thì gửi kèm ảnh PNG của các hình
    vừa liệt kê.
    `table_tools` + `tool_ctx`: registry và ngữ cảnh snapshot bảng; có cả hai thì LLM được gọi
    `TABLE_TOOLS` (nhánh safety chỉ `SAFETY_TOOLS`). Thiếu thì loop chỉ có `search_docs`.

    Lỗi LLM (`LLMError`) và lỗi retrieval nổi lên cho caller; lỗi input tool được trả lại
    cho LLM dạng thông báo để nó sửa.
    """
    start = time.perf_counter()
    emit = on_event or (lambda event: None)
    deadline = start + config.total_timeout_s
    trace: list[dict[str, Any]] = []
    tool_outputs: list[dict[str, Any]] = []
    tool_values: list[dict[str, Any]] = []  # Đối số + kết quả mọi tool bảng: nguồn số cho T2
    branch, policy_message = policy(question)
    trace.append({"type": "policy", "branch": branch, "i": 0})
    if branch == "outside":
        return AgentResult(
            answer=Answer(
                question=question,
                answer=policy_message,
                behavior="abstain",
                llm_model=llm.model,
                prompt_version=prompt_version,
                latency_ms=int((time.perf_counter() - start) * 1000),
            ),
            steps=[],
            stop_reason="policy",
            llm_calls=0,
            output_format="text",
            trace=trace,
        )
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
    table_names: set[str] = set()
    tools = [search_docs_tool(scope.doc_types)]
    if table_tools is not None and tool_ctx is not None:
        allowed = SAFETY_TOOLS if branch == "safety" else set(TABLE_TOOLS)
        offered = [s for s in table_tools.schemas() if s["function"]["name"] in allowed]
        tools += sorted(offered, key=lambda s: TABLE_TOOLS.index(s["function"]["name"]))
        table_names = {s["function"]["name"] for s in offered}
    tools.append(FINAL_ANSWER_TOOL)
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            # replace thay vì format: prompt có ví dụ JSON chứa dấu ngoặc nhọn
            "content": template.replace("{user_vehicles}", ", ".join(user_models) or "chưa nêu")
            + (f"\n{policy_message}" if policy_message else ""),
        },
        *turns,
        {"role": "user", "content": question},
    ]
    # Thứ tự = marker [n], dùng chung qua mọi bước: chunk tài liệu và nguồn bảng của tool
    evidence: list[RetrievedChunk | ToolSource] = []
    markers: dict[str, int] = {}  # chunk_id hoặc ref nguồn bảng → marker
    steps: list[AgentStep] = []
    seen: Counter[str] = Counter()
    catalog = _FigureCatalog(figures)
    tool_calls = input_tokens = output_tokens = llm_calls = 0
    text, served_model, stop_reason = None, llm.model, "final"
    final: FinalAnswer | None = None
    final_call: ToolCall | None = None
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
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                stop_reason = "timeout"
                break
            over_budget = input_tokens + output_tokens >= _BUDGET_RATIO * config.max_total_tokens
            forced = (
                step == config.max_steps - 1 or tool_calls >= config.max_tool_calls or over_budget
            )
            if forced and step > 0:
                messages.append({"role": "user", "content": _FINAL_NOTE})
                stop_reason = "budget" if over_budget else "max_steps"
            llm_start = time.perf_counter()
            emit({"type": "status", "status": "llm", "label": "Đang phân tích câu hỏi"})
            try:
                turn = llm.chat(
                    messages,
                    tools=tools,
                    tool_choice=_FORCE_FINAL if forced else "auto",
                    max_tokens=config.max_output_tokens,
                    timeout=remaining,
                )
            except LLMError:
                if time.perf_counter() < deadline:
                    raise
                stop_reason = "timeout"  # Lượt LLM bị cắt bởi deadline của request
                break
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
                plan = _plan_call(
                    call.name, call.arguments, tool_calls, seen, config, scope, table_names
                )
                if plan.error is not None:
                    search = None
                elif plan.name in table_names:
                    search = pool.submit(_timed_table, table_tools, plan, tool_ctx)
                else:
                    search = pool.submit(
                        _timed_search, retriever, plan.query, config.top_k, plan.filters
                    )
                planned.append((call.id, plan, search))
                if search is not None:  # Chỉ tên tool, không gửi đối số (có thể chứa PII)
                    emit(
                        {
                            "type": "status",
                            "status": "tool",
                            "tool": plan.name,
                            "label": _TOOL_LABELS.get(plan.name, "Đang tra cứu dữ liệu"),
                        }
                    )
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
                if plan.name in table_names:
                    result, latency_ms = search.result(
                        timeout=max(deadline - time.perf_counter(), 0)
                    )
                    emit({"type": "status", "status": "tool_done", "tool": plan.name})
                    if isinstance(result, ToolResult):
                        tool_values.append({"arguments": plan.arguments, "result": result.result})
                    if (
                        isinstance(result, ToolResult)
                        and result.status == "ok"
                        and plan.name
                        in {
                            "get_vehicle_info",
                            "estimate_on_road_cost",
                            "estimate_installment",
                            "filter_vehicles",
                        }
                        and len(tool_outputs) < 4
                    ):
                        tool_outputs.append(
                            {
                                "tool": plan.name,
                                "call_id": call_id,
                                "arguments": plan.arguments,
                                "result": result.result,
                                "warnings": result.warnings,
                                # Map nguồn rút gọn: dòng LLM không trích vẫn có link trên UI
                                "sources": {
                                    s.ref: s.model_dump(
                                        mode="json",
                                        include={
                                            "title",
                                            "source_uri",
                                            "effective_date",
                                            "valid_to",
                                        },
                                    )
                                    for s in result.sources
                                },
                            }
                        )
                    content = _record_table(
                        plan, result, latency_ms, evidence, markers, steps, trace
                    )
                    messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
                    continue
                hits, latency_ms = search.result(timeout=max(deadline - time.perf_counter(), 0))
                emit({"type": "status", "status": "tool_done", "tool": plan.name})
                numbered = _number(hits, evidence, markers)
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
                    q_hits, q_latency_ms = question_search.result(
                        timeout=max(deadline - time.perf_counter(), 0)
                    )
                    question_search = None
                    shown = {hit.chunk.chunk_id for _, hit in numbered}
                    extra = _number(
                        [h for h in q_hits if h.chunk.chunk_id not in shown], evidence, markers
                    )
                    trace.append(
                        {
                            "type": "search",
                            "source": "question",
                            "query": question,
                            "latency_ms": q_latency_ms,
                            "results": _trace_hits(_number(q_hits, evidence, markers)),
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
    except FutureTimeout:
        stop_reason = "timeout"  # Lần tìm chưa xong khi hết deadline
    finally:
        # Lần tìm câu hỏi gốc chưa dùng (vd. LLM hỏi lại ngay) không cần chờ
        pool.shutdown(wait=False, cancel_futures=True)

    number_pool = None
    if final and final.behavior != "clarify" and config.number_check.enabled:
        emit({"type": "status", "status": "check", "label": "Đang đối chiếu số liệu với nguồn"})
        # Số người dùng nêu (trả trước 30%, 5 năm…) cũng là nguồn hợp lệ
        number_pool = evidence_numbers(evidence, [question, turns, tool_values])
        unmatched = check_numbers(final.answer, number_pool)
        first, repairs = [n.raw for n in unmatched], 0
        while (
            unmatched
            and final_call is not None
            and repairs < config.number_check.max_repairs
            and time.perf_counter() < deadline
            and input_tokens + output_tokens < config.max_total_tokens
        ):
            repairs += 1
            messages += [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": final_call.id,
                            "type": "function",
                            "function": {"name": "final_answer", "arguments": final_call.arguments},
                        }
                    ],
                },
                {
                    "role": "tool",
                    "tool_call_id": final_call.id,
                    "content": _NUMBER_REPAIR_NOTE.format(", ".join(n.raw for n in unmatched)),
                },
            ]
            llm_start = time.perf_counter()
            try:
                turn = llm.chat(
                    messages,
                    tools=tools,
                    tool_choice=_FORCE_FINAL,
                    max_tokens=config.max_output_tokens,
                    timeout=deadline - time.perf_counter(),
                )
            except LLMError:
                break  # Giữ câu trả lời đã có, chỉ gắn cảnh báo
            llm_calls += 1
            input_tokens += turn.input_tokens
            output_tokens += turn.output_tokens
            trace.append(
                {
                    "type": "llm",
                    "forced": True,
                    "repair": "number_check",
                    "input_tokens": turn.input_tokens,
                    "output_tokens": turn.output_tokens,
                    "latency_ms": _ms(llm_start),
                    "text": turn.text,
                    "tool_calls": [{"name": c.name, "args": c.arguments} for c in turn.tool_calls],
                }
            )
            final_call = next((c for c in turn.tool_calls if c.name == "final_answer"), None)
            try:
                repaired = FinalAnswer.model_validate_json(final_call.arguments)
            except (AttributeError, ValidationError):
                break
            served_model, final = turn.model, repaired
            unmatched = check_numbers(final.answer, number_pool)
        trace.append(
            {
                "type": "number_check",
                "unmatched": first,
                "repairs": repairs,
                "remaining": [n.raw for n in unmatched],
                "repaired": bool(first) and not unmatched,
            }
        )
    # parse_answer tự chuyển answer không có citation hợp lệ thành abstain (post-check)
    if final:
        behavior, answer, citations = parse_answer(
            final.answer, evidence, documents, behavior=final.behavior
        )
    elif text:
        behavior, answer, citations = parse_answer(text, evidence, documents)
    elif stop_reason == "timeout":
        behavior, answer, citations = "abstain", TIMEOUT_ANSWER, []
    else:
        logger.warning("agent dừng không có kết quả sau %d lượt LLM", llm_calls)
        behavior, answer, citations, stop_reason = "abstain", NO_FINAL_ANSWER, [], "no_final"
    cited_figures = catalog.resolve(final.figures) if final and behavior == "answer" else []
    warnings: list[str] = []
    if number_pool is not None and behavior != "clarify":
        unmatched = check_numbers(answer, number_pool)
        if unmatched:
            shown = ", ".join(n.raw for n in unmatched[:8])
            warnings.append(f"Một số con số chưa đối chiếu được với nguồn: {shown}")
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
            context=[e for e in evidence if isinstance(e, RetrievedChunk)],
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
        figures_offered=catalog.offered(),
        figures_requested=[r.model_dump() for r in final.figures] if final else [],
        trace=trace,
        tool_outputs=tool_outputs,
        warnings=warnings,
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
    table_names: set[str] | frozenset[str] = frozenset(),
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

    if name != "search_docs" and name not in table_names:
        return fail(f"không có tool {name}")
    if call_number > config.max_tool_calls:
        return fail("đã hết lượt gọi tool; hãy trả lời từ kết quả đã có")
    if name in table_names:
        return _plan_table(name, arguments, seen, config, scope)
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


def _plan_table(
    name: str, arguments: dict[str, Any], seen: Counter[str], config: AgentConfig, scope: _Scope
) -> _Plan:
    """Tool tra theo xe (`MODEL_TOOLS`) chỉ nhận mẫu xe người dùng đã nêu (giống search_docs).

    `model` có thể là tên đời xe ("VF 8 All New"): chấp nhận khi tên bắt đầu bằng một mẫu đã nêu.
    Người dùng nêu đúng một mẫu mà LLM bỏ trống `model` thì điền mẫu đó. Input còn lại do registry
    validate. `filter_vehicles`, `find_location` không gắn với một xe nên không kiểm tra.
    """
    if name in MODEL_TOOLS:
        user_models = scope.user_models
        if not user_models:
            return _Plan(
                name,
                arguments,
                error="người dùng chưa nêu mẫu xe; hỏi lại mẫu xe trước khi tra hoặc tính",
            )
        if name == "get_vehicle_info":
            refs = arguments.get("vehicles")
            if not isinstance(refs, list) or not all(isinstance(r, dict) for r in refs):
                return _Plan(name, arguments, error="`vehicles` phải là danh sách {model, line?}")
            checked = []
            for ref in refs:
                ref, error = _scope_model(ref, user_models)
                if error:
                    return _Plan(name, arguments, error=error)
                checked.append(ref)
            arguments = {**arguments, "vehicles": checked}
        else:
            arguments, error = _scope_model(arguments, user_models)
            if error:
                return _Plan(name, arguments, error=error)
    key = json.dumps([name, arguments], sort_keys=True, ensure_ascii=False)
    seen[key] += 1
    if seen[key] > config.max_same_call:
        return _Plan(name, arguments, error="đã tra đúng input này; dùng kết quả đã có")
    return _Plan(name, arguments)


def _scope_model(ref: dict[str, Any], user_models: list[str]) -> tuple[dict[str, Any], str | None]:
    """Điền hoặc kiểm `model` của một xe theo các mẫu người dùng đã nêu."""
    value = ref.get("model")
    if value is None:
        if len(user_models) > 1:
            return ref, f"truyền `model` là một trong: {user_models}"
        return {**ref, "model": user_models[0]}, None
    if not isinstance(value, str) or not any(
        same_model(m, value) or name_key(value).startswith(name_key(m)) for m in user_models
    ):
        return ref, f"`model` phải là một trong các mẫu người dùng nêu: {user_models}"
    return ref, None


def _timed_table(
    registry: ToolRegistry, plan: _Plan, ctx: ToolContext
) -> tuple[ToolResult | ToolError, int]:
    start = time.perf_counter()
    return registry.call(plan.name, plan.arguments, ctx), _ms(start)


def _record_table(
    plan: _Plan,
    result: ToolResult | ToolError,
    latency_ms: int,
    evidence: list[RetrievedChunk | ToolSource],
    markers: dict[str, int],
    steps: list[AgentStep],
    trace: list[dict[str, Any]],
) -> str:
    """Đánh số nguồn bảng nối tiếp dãy [n], ghi step/trace, trả nội dung message tool."""
    if isinstance(result, ToolError):
        steps.append(AgentStep(tool=plan.name, arguments=plan.arguments, error=result.message))
        trace.append(
            {
                "type": "tool",
                "name": plan.name,
                "status": "error",
                "args": plan.arguments,
                "latency_ms": latency_ms,
                "error": result.message,
            }
        )
        return f"Lỗi: {result.message}"
    source_markers: dict[str, int] = {}
    for source in result.sources:
        if source.ref not in markers:
            evidence.append(source)
            markers[source.ref] = len(evidence)
        source_markers[source.ref] = markers[source.ref]
    steps.append(
        AgentStep(tool=plan.name, arguments=plan.arguments, markers=list(source_markers.values()))
    )
    trace.append(
        {
            "type": "tool",
            "name": plan.name,
            "status": result.status,
            "args": plan.arguments,
            "latency_ms": latency_ms,
            "sources": [{"marker": n, "ref": ref} for ref, n in source_markers.items()],
        }
    )
    return _format_table(plan.name, result, source_markers)


def _compact(value: Any) -> Any:
    """Bỏ trường None và chuỗi rỗng (đệ quy) cho gọn payload LLM; giữ list, số 0, False."""
    if isinstance(value, dict):
        return {k: _compact(v) for k, v in value.items() if v is not None and v != ""}
    if isinstance(value, list):
        return [_compact(v) for v in value]
    return value


def _format_table(name: str, result: ToolResult, source_markers: dict[str, int]) -> str:
    """Kết quả tool bảng bọc `<tool_result>`: dòng [n] cho từng nguồn, rồi JSON kết quả.

    Mỗi mục trong JSON có `ref`; `source_markers` ánh xạ ref → [n] để trích dẫn. Trường rỗng bị
    bỏ (`_compact`) để giảm token.
    """
    by_ref = {s.ref: s for s in result.sources}
    lines = [
        f"[{n}] ({by_ref[ref].title}; {by_ref[ref].locator})" for ref, n in source_markers.items()
    ]
    body = json.dumps(
        {
            "status": result.status,
            "result": _compact(result.model_dump(mode="json")["result"]),
            "missing_fields": result.missing_fields,
            "warnings": result.warnings,
            "source_markers": source_markers,
        },
        ensure_ascii=False,
    )
    text = "\n".join([*lines, body]).replace("</tool_result>", "&lt;/tool_result&gt;")
    return f'<tool_result name="{name}" trust="data">\n{text}\n</tool_result>'


def _timed_search(
    retriever: Retriever, query: str, top_k: int, filters: SearchFilter | None
) -> tuple[list[RetrievedChunk], int]:
    start = time.perf_counter()
    return retriever.search(query, top_k=top_k, filters=filters), _ms(start)


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _number(
    hits: list[RetrievedChunk],
    evidence: list[RetrievedChunk | ToolSource],
    markers: dict[str, int],
) -> list[tuple[int, RetrievedChunk]]:
    """Gán marker [n] (chunk mới nối vào evidence; chunk đã có giữ số cũ)."""
    numbered = []
    for hit in hits:
        if hit.chunk.chunk_id not in markers:
            evidence.append(hit)
            markers[hit.chunk.chunk_id] = len(evidence)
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
    """Hình theo chunk riêng của nó (`Figure.chunk_id`); nhớ mã đã đưa cho LLM để kiểm tra."""

    def __init__(self, figures: Sequence[Figure]) -> None:
        # Chỉ hình có chunk: tìm thấy chunk chú thích của hình thì mới đưa hình ra
        self._by_chunk: dict[str, Figure] = {f.chunk_id: f for f in figures if f.chunk_id}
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
        """Dòng mô tả hình của các chunk chú thích trong kết quả, nối sau <tool_result>."""
        lines = []
        for n, hit in numbered:
            figure = self._by_chunk.get(hit.chunk.chunk_id)
            if figure is None:
                continue
            label = self._label(figure)
            if label not in self._offered:
                self._pending.append(label)
            self._offered[label] = figure
            if STEP_CAPTION in figure.callout_issues:
                step = figure.callouts[0]
                legend = f"hình minh họa bước {step.label}: {step.text}; không có số trên hình"
            else:
                legend = "; ".join(f"số {x.label} = {x.text}" for x in figure.callouts)
            lines.append(f"- {label} (hình của [{n}]): {legend}")
        if not lines:
            return ""
        return (
            '\n<figures trust="data">\nHình của các kết quả trên (chú giải do code đọc từ sách):\n'
            + "\n".join(lines).replace("</figures>", "&lt;/figures&gt;")
            + "\n</figures>"
        )

    def offered(self) -> dict[str, str]:
        return {label: f.figure_id for label, f in self._offered.items()}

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
