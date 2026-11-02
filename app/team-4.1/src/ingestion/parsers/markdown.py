"""Split Markdown at top-level headings without interpreting headings inside code fences."""

import re
import unicodedata
from pathlib import Path

from src.domain.documents import Document, PageText, ParsedDocument
from src.ingestion.errors import IngestionError

ATX_H1 = re.compile(r"^ {0,3}#(?:[ \t]+(.+?)|[ \t]*)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
SETEXT_H1 = re.compile(r"^ {0,3}=+[ \t]*$")


class MarkdownParser:
    formats = ("markdown",)

    def parse(self, path: Path, document: Document) -> ParsedDocument:
        try:
            text = unicodedata.normalize("NFC", path.read_text(encoding="utf-8-sig"))
        except (UnicodeError, OSError) as exc:
            raise IngestionError(f"Cannot read Markdown as UTF-8: {path.name}") from exc
        lines = text.splitlines(keepends=True)
        pages: list[PageText] = []
        section = unicodedata.normalize("NFC", document.title)
        current: list[str] = []
        fence: str | None = None
        index = 0

        def flush() -> None:
            content = "".join(current).strip()
            if content:
                pages.append(PageText(section_path=[section], text=content))

        while index < len(lines):
            line = lines[index].rstrip("\r\n")
            fence_match = FENCE.match(line)
            if fence is not None:
                current.append(lines[index])
                if re.fullmatch(rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}\s*", line):
                    fence = None
                index += 1
                continue
            if fence_match:
                fence = fence_match.group(1)
                current.append(lines[index])
                index += 1
                continue
            heading = ATX_H1.match(line)
            setext = (
                index + 1 < len(lines)
                and bool(line.strip())
                and not line.startswith(("    ", "\t"))
                and SETEXT_H1.fullmatch(lines[index + 1].rstrip("\r\n"))
            )
            if heading or setext:
                flush()
                current = []
                title = heading.group(1) if heading else line.strip()
                section = re.sub(r"[ \t]+#+[ \t]*$", "", title or "").strip()
                if not section:
                    raise IngestionError("Markdown level-1 headings must not be empty")
                current.append(lines[index])
                if setext and not heading:
                    index += 1
                    current.append(lines[index])
            else:
                current.append(lines[index])
            index += 1
        flush()
        if not pages:
            raise IngestionError("Markdown has no usable text")
        return ParsedDocument(document=document, pages=pages)
