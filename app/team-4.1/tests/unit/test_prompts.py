import json
from pathlib import Path

from src.domain.documents import RetrievedChunk
from src.generation.prompts import format_context, load_prompt

APP_DIR = Path(__file__).parents[2]
RETRIEVED = APP_DIR / "tests" / "fixtures" / "contract" / "retrieved.json"


def _retrieved() -> list[RetrievedChunk]:
    data = json.loads(RETRIEVED.read_text(encoding="utf-8"))
    return [RetrievedChunk.model_validate(r) for r in data]


def test_load_prompt_version_and_strips_header_comment():
    version, template = load_prompt(APP_DIR / "configs" / "prompts" / "answer.v2.md")
    assert version == "answer.v2"
    assert "<!--" not in template
    assert template.startswith("Bạn là trợ lý")
    assert "{context}" in template and "{question}" in template


def test_load_prompt_without_comment_keeps_text(tmp_path):
    path = tmp_path / "answer.v9.md"
    path.write_text("Câu hỏi: {question}\n", encoding="utf-8")
    assert load_prompt(path) == ("answer.v9", "Câu hỏi: {question}\n")


def test_format_context_numbers_chunks_with_location():
    context = _retrieved()
    text = format_context(context)
    assert text.startswith(
        "[1] (fx-vf8-2024-manual-vi, trang 42, An toàn > Giám sát áp suất lốp)\n"
        + context[0].chunk.text
    )
    assert "[2] (fx-vf8-2024-manual-vi, trang 42-43, An toàn > Giám sát áp suất lốp)" in text
    assert "\n\n[3] (fx-vf8-2024-manual-vi, trang 57, Vận hành > Phanh)\n" in text


def test_format_context_markdown_chunk_has_only_section():
    r = _retrieved()[0]
    chunk = r.chunk.model_copy(update={"page_start": None, "page_end": None})
    text = format_context([r.model_copy(update={"chunk": chunk})])
    assert text.startswith("[1] (fx-vf8-2024-manual-vi, An toàn > Giám sát áp suất lốp)\n")


def test_format_context_empty():
    assert format_context([]) == ""
