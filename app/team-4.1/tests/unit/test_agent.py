import json
from pathlib import Path

from src.agent.loop import FINAL_ANSWER_TOOL, NO_FINAL_ANSWER, run_agent, search_docs_tool
from src.core.config import AgentConfig, load_agent_config
from src.domain.documents import RetrievedChunk, SearchFilter
from src.domain.ports import ChatTurn, ToolCall
from src.generation.citation import NO_EVIDENCE
from src.generation.prompts import load_prompt
from tests.unit.fakes import load_documents, load_retrieved

APP_DIR = Path(__file__).parents[2]


class ScriptedLLM:
    """Trả lần lượt các ChatTurn cho trước; ghi lại messages và tool_choice mỗi lượt."""

    model = "fake/agent"

    def __init__(self, *turns: ChatTurn) -> None:
        self.turns = list(turns)
        self.calls: list[dict] = []

    def chat(self, messages, *, tools, tool_choice="auto", max_tokens=1024):
        self.calls.append(
            {"messages": [dict(m) for m in messages], "tool_choice": tool_choice, "tools": tools}
        )
        return self.turns.pop(0)


class FakeRetriever:
    method = "hybrid_rrf"

    def __init__(self, hits: list[RetrievedChunk]) -> None:
        self.hits = hits
        self.calls: list[tuple[str, int, SearchFilter | None]] = []

    def search(self, query, top_k=5, filters=None):
        self.calls.append((query, top_k, filters))
        return self.hits[:top_k]


def _search(*calls: dict) -> ChatTurn:
    return ChatTurn(
        text=None,
        tool_calls=[
            ToolCall(id=f"c{i}", name="search_docs", arguments=json.dumps(a, ensure_ascii=False))
            for i, a in enumerate(calls)
        ],
        model="fake/served",
        input_tokens=10,
        output_tokens=2,
    )


def _final_json(behavior: str, answer: str) -> ChatTurn:
    args = json.dumps({"behavior": behavior, "answer": answer}, ensure_ascii=False)
    return ChatTurn(
        text=None,
        tool_calls=[ToolCall(id="f", name="final_answer", arguments=args)],
        model="fake/served",
        input_tokens=5,
        output_tokens=3,
    )


FORCE = {"type": "function", "function": {"name": "final_answer"}}


def _final(text: str) -> ChatTurn:
    return ChatTurn(text=text, tool_calls=[], model="fake/served", input_tokens=5, output_tokens=3)


NAMES = {"VF 8": ["VF 8", "VF8"], "VF 9": ["VF 9", "VF9"]}
QUESTION = "Đèn áp suất lốp màu vàng trên vf8 là gì?"


def _run(llm, retriever=None, config=None, history=None, question=QUESTION, documents=None):
    version, template = load_prompt(APP_DIR / "configs" / "prompts" / "agent.v3.md")
    return run_agent(
        question,
        llm=llm,
        retriever=retriever or FakeRetriever(load_retrieved()),
        documents=documents or load_documents(),
        template=template,
        prompt_version=version,
        config=config or AgentConfig(top_k=2),
        vehicle_names=NAMES,
        history=history,
    )


def test_search_then_answer_with_citations_across_steps():
    retriever = FakeRetriever(load_retrieved())
    llm = ScriptedLLM(
        _search({"query": "đèn cảnh báo áp suất lốp", "model": "VF8"}),
        _final("Áp suất lốp thấp [1][2]."),
    )
    result = _run(llm, retriever)
    assert result.stop_reason == "final"
    assert result.answer.behavior == "answer"
    assert [c.marker for c in result.answer.citations] == [1, 2]
    assert result.answer.usage.input_tokens == 15
    # Tên xe được chuẩn hóa về đúng tên trong danh mục trước khi lọc
    assert retriever.calls == [("đèn cảnh báo áp suất lốp", 2, SearchFilter(model="VF 8"))]
    tool_message = llm.calls[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["content"].startswith('<tool_result name="search_docs" trust="data">')
    assert "[1] (fx-vf8-2024-manual-vi, trang 42" in tool_message["content"]


def test_markers_stay_stable_when_chunk_returned_again():
    llm = ScriptedLLM(_search({"query": "a"}), _search({"query": "b"}), _final("Trả lời [2]."))
    result = _run(llm)
    assert len(result.answer.context) == 2
    assert [s.markers for s in result.steps] == [[1, 2], [1, 2]]


def test_user_vehicle_overrides_model_chosen_by_llm():
    retriever = FakeRetriever(load_retrieved())
    llm = ScriptedLLM(_search({"query": "lốp", "model": "VF 9"}), _final("Trả lời [1]."))
    result = _run(llm, retriever)
    assert retriever.calls[0][2] == SearchFilter(model="VF 8")
    assert result.steps[0].arguments["model"] == "VF 8"
    assert "Mẫu xe người dùng đã nêu: VF 8." in llm.calls[0]["messages"][0]["content"]


def test_no_user_vehicle_searches_shared_docs_only():
    documents = {**load_documents(), "chung": {"doc_id": "chung", "model": None}}
    retriever = FakeRetriever(load_retrieved())
    llm = ScriptedLLM(_search({"query": "cứu hộ"}), _final("CLARIFY: Anh dùng mẫu xe nào?"))
    result = _run(llm, retriever, question="Đèn lốp màu vàng là gì?", documents=documents)
    assert retriever.calls[0][2] == SearchFilter(doc_ids=["chung"])
    assert "Mẫu xe người dùng đã nêu: chưa nêu." in llm.calls[0]["messages"][0]["content"]
    assert result.answer.behavior == "clarify"


def test_no_user_vehicle_rejects_model_guessed_by_llm():
    retriever = FakeRetriever(load_retrieved())
    llm = ScriptedLLM(_search({"query": "lốp", "model": "VF 8"}), _final("CLARIFY: mẫu nào?"))
    result = _run(llm, retriever, question="Đèn lốp màu vàng là gì?")
    assert retriever.calls == []
    assert result.steps[0].error.startswith("người dùng chưa nêu mẫu xe")


def test_several_user_vehicles_require_one_of_them():
    retriever = FakeRetriever(load_retrieved())
    llm = ScriptedLLM(
        _search(
            {"query": "lốp"}, {"query": "lốp", "model": "VF 9"}, {"query": "lốp", "model": "vf8"}
        ),
        _final("Trả lời [1]."),
    )
    result = _run(llm, retriever, question="So sánh lốp VF 8 và VF 9")
    assert result.steps[0].error.startswith("`model` phải là một trong")
    assert result.steps[1].error == "chưa có tài liệu cho mẫu VF 9"
    assert retriever.calls == [("lốp", 2, SearchFilter(model="VF 8"))]


def test_vehicle_from_previous_user_turn_when_question_has_none():
    retriever = FakeRetriever(load_retrieved())
    history = [
        {"role": "user", "content": "Xe tôi là VF8"},
        {"role": "assistant", "content": "Bạn hỏi gì về VF 9?"},  # Lời bot không tính
    ]
    llm = ScriptedLLM(_search({"query": "lốp"}), _final("Trả lời [1]."))
    _run(llm, retriever, history=history, question="Đèn lốp màu vàng là gì?")
    assert retriever.calls[0][2] == SearchFilter(model="VF 8")


def test_invalid_input_is_reported_back_not_raised():
    llm = ScriptedLLM(_search({"q": "sai tên trường"}), _final("ABSTAIN: không đủ."))
    result = _run(llm)
    assert result.steps[0].error.startswith("input không hợp lệ")


def test_same_call_blocked_after_limit():
    retriever = FakeRetriever(load_retrieved())
    same = {"query": "lốp"}
    llm = ScriptedLLM(_search(same), _search(same), _search(same), _final("Trả lời [1]."))
    result = _run(llm, retriever, AgentConfig(top_k=2, max_same_call=2))
    assert len(retriever.calls) == 2
    assert result.steps[2].error.startswith("đã tìm đúng truy vấn này")


def test_last_step_forces_final_without_tools():
    llm = ScriptedLLM(_search({"query": "a"}), _search({"query": "b"}), _final("Trả lời [1]."))
    result = _run(llm, config=AgentConfig(top_k=2, max_steps=3))
    assert [c["tool_choice"] for c in llm.calls] == ["auto", "auto", FORCE]
    assert llm.calls[2]["messages"][-1]["content"].startswith("Đã hết lượt tìm kiếm")
    assert result.stop_reason == "max_steps"
    assert result.answer.behavior == "answer"


def test_tool_budget_forces_final():
    llm = ScriptedLLM(_search({"query": "a"}, {"query": "b"}), _final("Trả lời [1]."))
    result = _run(llm, config=AgentConfig(top_k=2, max_tool_calls=2))
    assert llm.calls[1]["tool_choice"] == FORCE
    assert result.stop_reason == "max_steps"


def test_clarify_without_search():
    llm = ScriptedLLM(_final("CLARIFY: Anh/chị đang dùng mẫu xe nào?"))
    result = _run(llm)
    assert result.answer.behavior == "clarify"
    assert result.steps == []


def test_answer_without_citation_becomes_abstain():
    llm = ScriptedLLM(_search({"query": "a"}), _final("Áp suất là 240 kPa."))
    result = _run(llm)
    assert (result.answer.behavior, result.answer.answer) == ("abstain", NO_EVIDENCE)


def test_history_is_trimmed_and_placed_before_question():
    history = [{"role": "user", "content": f"u{i}"} for i in range(5)]
    llm = ScriptedLLM(_final("CLARIFY: mẫu nào?"))
    _run(llm, history=history, config=AgentConfig(max_history_turns=1))
    roles = [m["content"] for m in llm.calls[0]["messages"][1:]]
    assert roles == ["u3", "u4", QUESTION]


def test_tool_schema_and_base_config():
    params = search_docs_tool(["manual", "warranty_policy"])["function"]["parameters"]
    assert params["required"] == ["query"]
    assert params["additionalProperties"] is False
    assert params["$defs"]["DocType"]["enum"] == ["manual", "warranty_policy"]
    assert "warranty_policy: sổ bảo hành" in params["properties"]["doc_types"]["description"]
    final = FINAL_ANSWER_TOOL["function"]["parameters"]
    assert final["required"] == ["behavior", "answer"]
    assert final["properties"]["behavior"]["enum"] == ["answer", "clarify", "abstain"]
    config = load_agent_config(APP_DIR / "configs" / "base.yaml")
    assert config.prompt == APP_DIR / "configs" / "prompts" / "agent.v3.md"
    assert config.prompt.is_file()


def test_final_answer_json_sets_behavior_and_citations():
    llm = ScriptedLLM(_search({"query": "lốp"}), _final_json("answer", "Áp suất thấp [2]."))
    result = _run(llm)
    assert result.output_format == "json"
    assert (result.answer.behavior, result.answer.answer) == ("answer", "Áp suất thấp [2].")
    assert [c.marker for c in result.answer.citations] == [2]
    assert [t["function"]["name"] for t in llm.calls[0]["tools"]] == ["search_docs", "final_answer"]


def test_final_answer_clarify_and_abstain_keep_behavior():
    for behavior in ("clarify", "abstain"):
        result = _run(ScriptedLLM(_final_json(behavior, "Anh/chị dùng mẫu xe nào?")))
        assert result.answer.behavior == behavior
        assert result.answer.answer == "Anh/chị dùng mẫu xe nào?"  # Không bị thay bằng NO_EVIDENCE
        assert result.steps == []
    llm = ScriptedLLM(_search({"query": "lốp"}), _final_json("abstain", "Chỉ thấy nhãn [1]."))
    result = _run(llm)
    assert (result.answer.behavior, [c.marker for c in result.answer.citations]) == ("abstain", [1])


def test_invalid_final_answer_is_reported_then_retried():
    bad = ChatTurn(
        text=None,
        tool_calls=[ToolCall(id="f", name="final_answer", arguments='{"behavior": "maybe"}')],
        model="fake/served",
    )
    llm = ScriptedLLM(_search({"query": "lốp"}), bad, _final_json("answer", "Đúng [1]."))
    result = _run(llm)
    error = llm.calls[2]["messages"][-1]
    assert error["role"] == "tool" and error["content"].startswith("Lỗi: final_answer không hợp lệ")
    assert result.answer.behavior == "answer"


def test_unknown_doc_type_rejected_with_available_types():
    retriever = FakeRetriever(load_retrieved())
    llm = ScriptedLLM(
        _search({"query": "lốp", "doc_types": ["spec_sheet"]}), _final_json("abstain", "Không có.")
    )
    result = _run(llm, retriever)
    assert retriever.calls == []
    assert result.steps[0].error.startswith("không có loại tài liệu ['spec_sheet']")


def test_plain_text_final_still_parsed():
    result = _run(ScriptedLLM(_search({"query": "a"}), _final("ABSTAIN: không đủ.")))
    assert (result.output_format, result.answer.behavior) == ("text", "abstain")


def test_invalid_final_on_last_step_reports_no_final():
    bad = ChatTurn(
        text=None,
        tool_calls=[ToolCall(id="f", name="final_answer", arguments='{"answer": "cắt giữa')],
        model="fake/served",
    )
    llm = ScriptedLLM(_search({"query": "a"}), bad)
    result = _run(llm, config=AgentConfig(top_k=2, max_steps=2))
    assert result.stop_reason == "no_final"
    assert (result.answer.behavior, result.answer.answer) == ("abstain", NO_FINAL_ANSWER)
    assert len(result.answer.context) == 2  # Bằng chứng đã tìm vẫn giữ để phân tích


def test_provider_ignoring_forced_final_reports_no_final():
    llm = ScriptedLLM(_search({"query": "a"}), _search({"query": "b"}))
    result = _run(llm, config=AgentConfig(top_k=2, max_steps=2))
    assert result.stop_reason == "no_final"


def test_vehicle_with_docs_matched_loosely():
    documents = {k: {**v, "model": "VF8"} for k, v in load_documents().items()}
    retriever = FakeRetriever(load_retrieved())
    llm = ScriptedLLM(_search({"query": "lốp"}), _final_json("answer", "Đúng [1]."))
    result = _run(llm, retriever, documents=documents)
    assert retriever.calls[0][2] == SearchFilter(model="VF 8")
    assert result.steps[0].error is None
