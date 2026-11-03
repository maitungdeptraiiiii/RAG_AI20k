import json
from pathlib import Path

from src.domain.documents import RetrievedChunk
from src.generation.citation import NO_EVIDENCE, QUOTE_MAX_CHARS, parse_answer

CONTRACT = Path(__file__).parents[1] / "fixtures" / "contract"


def _retrieved() -> list[RetrievedChunk]:
    data = json.loads((CONTRACT / "retrieved.json").read_text(encoding="utf-8"))
    return [RetrievedChunk.model_validate(r) for r in data]


def _documents() -> dict[str, dict]:
    with (CONTRACT / "documents.jsonl").open(encoding="utf-8") as f:
        docs = [json.loads(line) for line in f if line.strip()]
    return {d["doc_id"]: d for d in docs}


def test_markers_become_citations_in_order_of_appearance():
    context = _retrieved()
    behavior, answer, citations = parse_answer(
        "Đèn vàng là áp suất thấp [2]. Giảm tốc độ [1][2].", context, _documents()
    )
    assert behavior == "answer"
    assert answer == "Đèn vàng là áp suất thấp [2]. Giảm tốc độ [1][2]."
    assert [c.marker for c in citations] == [2, 1]
    first = citations[0]
    chunk = context[1].chunk
    doc = _documents()[chunk.doc_id]
    assert first.chunk_id == chunk.chunk_id
    assert (first.page_start, first.page_end) == (42, 43)
    assert first.section_path == chunk.section_path
    assert first.title == doc["title"]
    assert first.source_uri == doc["source_uri"]
    assert first.quote == chunk.text[:QUOTE_MAX_CHARS]


def test_quote_truncated_from_chunk_text():
    r = _retrieved()[0]
    long_chunk = r.chunk.model_copy(update={"text": "x" * 1000})
    _, _, citations = parse_answer("Trả lời [1]", [r.model_copy(update={"chunk": long_chunk})], {})
    assert citations[0].quote == "x" * QUOTE_MAX_CHARS


def test_out_of_range_marker_dropped_from_answer_and_citations(caplog):
    behavior, answer, citations = parse_answer("Trả lời [1] và [9][0].", _retrieved(), {})
    assert behavior == "answer"
    assert answer == "Trả lời [1] và ."
    assert [c.marker for c in citations] == [1]
    assert "[0, 9]" in caplog.text


def test_missing_document_falls_back_to_doc_id():
    context = _retrieved()
    _, _, citations = parse_answer("Trả lời [3]", context, {})
    assert citations[0].title == context[2].chunk.doc_id
    assert citations[0].source_uri == ""


def test_clarify_prefix():
    behavior, answer, citations = parse_answer("CLARIFY: Bạn dùng xe đời nào?", _retrieved(), {})
    assert (behavior, answer, citations) == ("clarify", "Bạn dùng xe đời nào?", [])


def test_abstain_prefix_keeps_citations():
    behavior, answer, citations = parse_answer(
        "  ABSTAIN: Tài liệu chỉ nói về áp suất lốp [1].", _retrieved(), {}
    )
    assert behavior == "abstain"
    assert answer == "Tài liệu chỉ nói về áp suất lốp [1]."
    assert [c.marker for c in citations] == [1]


def test_answer_without_valid_citation_becomes_abstain(caplog):
    for text in ("Áp suất là 250 kPa.", "Áp suất là 250 kPa [7]."):
        assert parse_answer(text, _retrieved(), {}) == ("abstain", NO_EVIDENCE, [])
    assert "250 kPa" in caplog.text


def test_empty_context_has_no_valid_marker():
    assert parse_answer("Trả lời [1]", [], {}) == ("abstain", NO_EVIDENCE, [])
