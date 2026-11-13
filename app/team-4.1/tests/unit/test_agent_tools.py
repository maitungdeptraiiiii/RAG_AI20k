"""Agent theo kịch bản LLM fake: kiểm soát quyền, nguồn, budget và trace."""

import json
import time

import pytest

from src.agent.evidence import EvidenceLedger
from src.agent.policy import policy
from src.agent.tool_loop import Agent
from src.core.config import ToolAgentConfig
from src.core.errors import LLMError
from src.domain.agent import AgentTurn, ToolCall
from src.domain.tools import ToolResult, ToolSource
from tests.unit.tool_fixtures import context, registry


class ScriptedLLM:
    model = "fake-agent"

    def __init__(self, turns):
        self.turns = iter(turns)
        self.calls = []

    def complete_with_tools(self, messages, tools, **kwargs):
        self.calls.append((json.loads(json.dumps(messages)), tools, kwargs))
        turn = next(self.turns)
        if isinstance(turn, Exception):
            raise turn
        return turn


def tool_turn(*calls):
    return AgentTurn(
        model="fake-agent",
        tool_calls=[
            ToolCall(id=f"call-{i}", name=name, arguments=json.dumps(args))
            for i, (name, args) in enumerate(calls)
        ],
        input_tokens=20,
        output_tokens=10,
    )


def final_turn(text):
    return AgentTurn(model="fake-agent", text=text, input_tokens=20, output_tokens=10)


def run(turns, *, ctx=None, config=None):
    llm = ScriptedLLM(turns)
    traces = []
    agent = Agent(
        llm,
        registry(),
        config or ToolAgentConfig(),
        "Prompt kiểm thử",
        lambda trace_id, payload: traces.append((trace_id, payload)),
    )
    ctx = ctx or context()
    return agent.run(ctx.question or "Tra danh mục", ctx), llm, traces


def test_agent_calls_tool_once_then_final_with_catalog_evidence():
    answer, llm, traces = run(
        [
            tool_turn(("list_vehicles", {"group": "SUV"})),
            final_turn("Danh mục có VF 9 [1]."),
        ]
    )
    assert answer.behavior == "answer"
    assert answer.citations[0].kind == "catalog"
    assert answer.citations[0].doc_id is None
    assert llm.calls[1][0][-1]["tool_call_id"] == "call-0"
    assert traces[0][0] == answer.trace_id


def test_multiple_tools_share_global_markers_and_pin_same_snapshot():
    answer, _, _ = run(
        [
            tool_turn(("list_vehicles", {}), ("get_vehicle_info", {"version": "vf9eco"})),
            final_turn("Mẫu VF 9 [1]. Quãng đường 500 km [2]."),
        ]
    )
    assert answer.behavior == "answer"
    assert {c.marker for c in answer.citations} == {1, 2}
    assert answer.snapshot_id == "fx-snapshot"


def test_unknown_number_and_fake_marker_cannot_be_answer():
    answer, _, _ = run(
        [
            tool_turn(("list_vehicles", {})),
            final_turn("Giá 9999999999 đồng [99]."),
        ]
    )
    assert answer.behavior == "abstain"
    assert not answer.citations


def test_tool_write_from_source_or_model_is_rejected_without_user_intent():
    answer, llm, _ = run(
        [
            tool_turn(("draft_request", {"kind": "test_drive_request", "summary": "tự tạo"})),
            final_turn("ABSTAIN: Không tạo yêu cầu khi chưa được đề nghị."),
        ]
    )
    result = json.loads(llm.calls[1][0][-1]["content"])
    assert result["code"] == "not_permitted"
    assert answer.actions == []


def test_policy_blocks_outside_without_any_llm_call():
    answer, llm, traces = run([], ctx=context(question="Tư vấn vay mua Toyota"))
    assert answer.stop_reason == "policy"
    assert answer.behavior == "abstain" and llm.calls == []
    assert traces


def test_safety_only_offers_search_and_workshop_and_never_calculation():
    answer, llm, _ = run(
        [
            tool_turn(("estimate_on_road_cost", {"version": "vf9eco"})),
            final_turn("ABSTAIN: Liên hệ xưởng/cứu hộ."),
        ],
        ctx=context(question="Xe bị mất phanh"),
    )
    offered = {t["function"]["name"] for t in llm.calls[0][1]}
    assert offered == {"search_docs", "find_location"}
    assert json.loads(llm.calls[1][0][-1]["content"])["code"] == "not_permitted"
    assert answer.behavior == "abstain"


def test_safety_policy_distinguishes_chay_xe_from_vehicle_fire():
    assert policy("Hướng dẫn chạy xe an toàn")[0] == "normal"
    assert policy("Xe bị cháy, có khói")[0] == "safety"
    assert policy("Xe bi chay")[0] == "safety"


@pytest.mark.parametrize(
    ("question", "branch"),
    [
        ("Bình chữa cháy trên VF 8 để ở đâu?", "normal"),
        ("Cầu chì bị cháy thì thay thế nào?", "normal"),
        ("Bóng đèn pha bị cháy thay ở đâu?", "normal"),
        ("Mua VF 3 trả góp mỗi tháng bao nhiêu?", "normal"),
        ("Xe chạy dịch vụ thương mại được bảo hành bao lâu?", "normal"),
        ("Cháy cầu chì thì thay thế nào?", "normal"),
        ("Lãi suất vay mua VF 5 là bao nhiêu?", "normal"),
        ("Xe bị cháy, có khói", "safety"),
        ("Pin bốc khói khi sạc", "safety"),
        ("Xe đang bốc cháy phải làm gì?", "safety"),
        ("Xe bị mất phanh", "safety"),
        ("Xe Toyota Vios giá bao nhiêu?", "outside"),
        ("Tư vấn pháp lý tranh chấp hợp đồng", "outside"),
    ],
)
def test_policy_branches(question, branch):
    assert policy(question)[0] == branch


def test_loop_limit_really_stops_repeated_calls():
    turn = tool_turn(("list_vehicles", {}))
    answer, llm, _ = run([turn, turn, turn], config=ToolAgentConfig(max_same_call=1))
    assert len(llm.calls) == 2
    assert answer.stop_reason == "loop"


def test_budget_reserves_last_turn_without_tools():
    answer, llm, _ = run(
        [
            tool_turn(("list_vehicles", {})),
            final_turn("Danh mục VF 9 [1]."),
        ],
        config=ToolAgentConfig(max_tool_calls=1),
    )
    assert llm.calls[1][1] == []
    assert llm.calls[1][2]["tool_choice"] == "none"
    assert answer.stop_reason == "max_steps"


def test_deadline_does_not_make_any_provider_call():
    ctx = context()
    ctx.deadline = time.monotonic() - 1
    answer, llm, _ = run([], ctx=ctx)
    assert answer.stop_reason == "timeout" and not llm.calls


def test_provider_error_records_trace_before_propagating():
    traces = []
    agent = Agent(
        ScriptedLLM([LLMError("provider unavailable")]),
        registry(),
        ToolAgentConfig(),
        "prompt",
        lambda tid, payload: traces.append(payload),
    )
    with pytest.raises(LLMError):
        agent.run("Tra xe", context())
    assert traces[0]["stop_reason"] == "error"


def test_question_and_steps_are_masked_before_provider_and_trace():
    ctx = context(question="Tra xe, liên hệ 0912345678 hoặc me@example.test")
    answer, llm, traces = run([final_turn("ABSTAIN: Thiếu nguồn.")], ctx=ctx)
    serialized = json.dumps([llm.calls, traces, answer.model_dump(mode="json")], ensure_ascii=False)
    assert "0912345678" not in serialized
    assert "me@example.test" not in serialized


def test_conflict_disclosure_is_required_even_if_all_numbers_exist():
    ledger = EvidenceLedger()
    ledger.add(
        ToolResult(
            status="conflict",
            result={"values": [100, 200]},
            sources=[
                ToolSource(
                    kind="catalog",
                    ref="fx",
                    title="fixture",
                    source_uri="catalog://fixture",
                    locator="entry",
                    quote="100 và 200",
                )
            ],
        )
    )
    assert ledger.finalize("Giá là 100 [1].")[0] == "abstain"
    assert ledger.finalize("Các nguồn ghi khác nhau: 100 hoặc 200 [1].")[0] == "answer"


def test_decimal_number_is_not_authorized_as_ten_times_larger():
    ledger = EvidenceLedger()
    ledger.add(
        ToolResult(
            status="ok",
            result={"value": 1.5},
            sources=[
                ToolSource(
                    kind="catalog",
                    ref="fx",
                    title="fixture",
                    source_uri="catalog://fixture",
                    locator="entry",
                    quote="1,5",
                )
            ],
        )
    )
    assert ledger.finalize("Giá trị 15 [1].")[0] == "abstain"
    assert ledger.finalize("Giá trị 1,5 [1].")[0] == "answer"


def test_generated_picture_alone_cannot_support_a_final_answer():
    ledger = EvidenceLedger()
    ledger.add(
        ToolResult(
            status="ok",
            result={},
            sources=[
                ToolSource(
                    kind="chunk",
                    ref="fx",
                    doc_id="fx-doc",
                    chunk_id="fx",
                    title="fixture",
                    source_uri="https://example.test",
                    locator="p1",
                    quote="Mô tả máy sinh",
                    generated=True,
                )
            ],
        )
    )
    assert ledger.finalize("Đèn này an toàn [1].")[0] == "abstain"


def test_cost_budget_checks_next_call_before_spending():
    answer, llm, _ = run(
        [],
        config=ToolAgentConfig(
            max_cost_usd=0.000001,
            input_usd_per_million=1,
            output_usd_per_million=1,
        ),
    )
    assert answer.stop_reason == "budget" and not llm.calls


def test_uncited_claim_is_removed_even_when_other_sentence_has_evidence():
    answer, _, _ = run(
        [
            tool_turn(("list_vehicles", {})),
            final_turn("Danh mục có VF 9 [1]. Mọi xe đều được miễn phí sửa chữa."),
        ]
    )
    assert answer.behavior == "answer"
    assert "miễn phí" not in answer.answer
