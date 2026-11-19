"""T2: kiểm tra con số trong câu trả lời theo độ chính xác LLM viết, và lượt sửa trong loop."""

from decimal import Decimal

import pytest

from src.agent.number_check import Num, check, evidence_numbers, extract_numbers
from src.core.config import AgentConfig, NumberCheckConfig
from tests.unit.fakes import load_retrieved
from tests.unit.test_agent import FakeRetriever, ScriptedLLM, _final_json, _run, _search


def pool(*values):
    return [Num(Decimal(v)) for v in values]


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("giá 1.234.567 đồng", "1234567", ""),
        ("hệ số 1,5", "1.5", ""),
        ("giá 326 triệu", "326000000", ""),
        ("khoảng 1,2 tỷ", "1200000000", ""),
        ("trả trước 15%", "15", "%"),
        ("đi được 210 km", "210", "km"),
        ("pin 18,64 kWh", "18.64", "kwh"),
    ],
)
def test_extract_numbers_vietnamese_formats(text, value, unit):
    (number,) = extract_numbers(text)
    assert (number.value, number.unit) == (Decimal(value), unit)


def test_extract_numbers_skips_markers_list_numbers_years_and_dates():
    text = "1. Giá [2] năm 2024, áp dụng từ 01/02/2025 và 2025-03-01\n2) còn 2025 km"
    assert [n.raw for n in extract_numbers(text)] == ["2025 km"]


@pytest.mark.parametrize(
    ("answer", "source", "ok"),
    [
        ("6,84 triệu", "6843217", True),  # Làm tròn tới số chữ số LLM viết
        ("7 triệu", "6843217", False),  # Dưới 3 chữ số có nghĩa
        ("7 triệu", "7000000", True),  # Đúng bằng nguồn thì không cần đủ chữ số
        ("329 triệu", "326000000", False),  # Không có dung sai phần trăm
        ("326 triệu", "326000000", True),
        ("326.000.000 đ", "326000000", True),  # Đổi đơn vị
        ("18,6 kWh", "18.64", True),
        ("10%", "0.1", True),  # Tỷ lệ lưu dạng thập phân
    ],
)
def test_check_by_written_precision(answer, source, ok):
    assert (check(answer, pool(source)) == []) is ok


def test_check_unit_must_match_and_unmatched_listed_once():
    assert check("210 km", [Num(Decimal(210), "kwh")])
    assert [n.raw for n in check("a 5 km, b 5 km", [])] == ["5 km"]


def test_spoken_scales_and_counts_from_w03_false_positives():
    # Báo nhầm trong run W03: "80 nghìn km" người dùng nêu, "7 màu" = 3 + 4, "1 năm" của phí
    assert check("80.000 km", evidence_numbers([], ["chạy được 80 nghìn km"])) == []
    assert check("chênh 150 triệu", evidence_numbers([], ["chênh 150 củ"])) == []
    assert check("VF 3 có 7 màu, 2 phiên bản; phí bảo trì 1 năm", []) == []
    # Thời hạn bảo hành và số chỗ vẫn phải đối chiếu
    assert [n.raw for n in check("bảo hành 10 năm, xe 7 chỗ", pool("8", "5"))] == ["10", "7"]


def test_tool_source_title_counts_as_evidence():
    from src.domain.tools import ToolSource

    source = ToolSource(
        kind="table",
        ref="table:prices/1",
        doc_id="d",
        title="VinFast VF 9: Giá 1,499–1,699 tỷ, pin 123 kWh",
        source_uri="",
        locator="prices",
        quote="Plus 1.529.000.000",
    )
    assert check("tiêu đề ghi 1,699 tỷ, pin 123 kWh", evidence_numbers([source])) == []


def test_evidence_numbers_walks_tool_results():
    values = {v.value for v in evidence_numbers([], [{"result": {"rows": [{"x": 60}, "9%"]}}])}
    assert {Decimal(60), Decimal(9)} <= values


# Loop: bằng chứng có giá 326.000.000
QUESTION_PRICE = "Giá VF8 bao nhiêu?"


def _retriever():
    hits = load_retrieved()[:1]
    chunk = hits[0].chunk.model_copy(update={"text": "Giá niêm yết 326.000.000 đồng."})
    return FakeRetriever([hits[0].model_copy(update={"chunk": chunk})])


def _price_run(*finals, config=None):
    llm = ScriptedLLM(_search({"query": "giá"}), *finals)
    return llm, _run(llm, _retriever(), config=config, question=QUESTION_PRICE)


def test_correct_numbers_need_no_repair():
    llm, result = _price_run(_final_json("answer", "Giá 326 triệu [1]."))
    assert len(llm.calls) == 2 and result.warnings == []
    step = next(e for e in result.trace if e["type"] == "number_check")
    assert (step["unmatched"], step["repairs"]) == ([], 0)


def test_wrong_number_repaired_without_warning():
    llm, result = _price_run(
        _final_json("answer", "Giá 329 triệu [1]."), _final_json("answer", "Giá 326 triệu [1].")
    )
    assert result.answer.answer.startswith("Giá 326 triệu")
    assert result.warnings == [] and result.llm_calls == 3
    assert result.answer.usage.input_tokens == 20  # Tính cả lượt sửa
    assert "329 triệu" in llm.calls[2]["messages"][-1]["content"]
    step = next(e for e in result.trace if e["type"] == "number_check")
    assert step["repaired"] is True


def test_repair_still_wrong_keeps_answer_and_warns():
    _, result = _price_run(
        _final_json("answer", "Giá 329 triệu [1]."), _final_json("answer", "Giá 330 triệu [1].")
    )
    assert result.answer.answer.startswith("Giá 330 triệu")
    assert result.warnings == ["Một số con số chưa đối chiếu được với nguồn: 330 triệu"]


def test_no_budget_means_no_repair_only_warning():
    config = AgentConfig(top_k=2, max_total_tokens=100)
    llm = ScriptedLLM(
        _search({"query": "giá"}).model_copy(update={"input_tokens": 100}),
        _final_json("answer", "Giá 329 triệu [1]."),
    )
    result = _run(llm, _retriever(), config=config, question=QUESTION_PRICE)
    assert result.llm_calls == 2 and "329 triệu" in result.warnings[0]


def test_abstain_checked_clarify_and_disabled_not():
    _, result = _price_run(
        _final_json("abstain", "Chỉ thấy giá 329 triệu [1]."),
        _final_json("abstain", "Chỉ thấy giá 329 triệu [1]."),
    )
    assert result.warnings
    _, result = _price_run(_final_json("clarify", "Trả trước 20% hay 30%?"))
    assert result.warnings == []
    off = AgentConfig(top_k=2, number_check=NumberCheckConfig(enabled=False))
    llm, result = _price_run(_final_json("answer", "Giá 329 triệu [1]."), config=off)
    assert len(llm.calls) == 2 and result.warnings == []


def test_table_tool_output_carries_short_source_map_and_its_numbers_count():
    import json

    from src.agent.loop import run_agent
    from src.domain.ports import ChatTurn, ToolCall
    from src.generation.prompts import load_prompt
    from tests.unit import tool_fixtures
    from tests.unit.fakes import load_documents
    from tests.unit.test_agent import APP_DIR, NAMES

    args = {"vehicles": [{"model": "VF 9"}], "include": ["prices"]}
    call = ToolCall(id="t", name="get_vehicle_info", arguments=json.dumps(args))
    llm = ScriptedLLM(
        ChatTurn(text=None, tool_calls=[call], model="m", input_tokens=1, output_tokens=1),
        _final_json("answer", "VF 9 Eco giá 100 triệu [1]."),
    )
    version, template = load_prompt(APP_DIR / "configs" / "prompts" / "agent.v9.md")
    result = run_agent(
        "Giá VF 9?",
        llm=llm,
        retriever=FakeRetriever([]),
        documents=load_documents(),
        template=template,
        prompt_version=version,
        config=AgentConfig(top_k=2),
        vehicle_names=NAMES,
        table_tools=tool_fixtures.registry(),
        tool_ctx=tool_fixtures.context(),
    )
    (output,) = result.tool_outputs
    assert output["tool"] == "get_vehicle_info"
    (source,) = output["sources"].values()
    assert set(source) == {"title", "source_uri", "effective_date", "valid_to"}
    assert result.warnings == []
