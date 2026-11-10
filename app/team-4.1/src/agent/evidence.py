"""Citation chung cho nhiều tool, kiểm tra số liệu và xung đột trước khi trả lời."""

import json
import re
from decimal import Decimal, InvalidOperation

from src.domain.citations import Citation

_MARKER = re.compile(r"\[(\d{1,2})\]")
_NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*(?!\w)")
_PREFIX = re.compile(r"^\s*(?:\*\*)?(CLARIFY|ABSTAIN)(?:\*\*)?:\s*", re.I)


def numbers(text):
    result = set()
    for match in _NUMBER.findall(text):
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", match):
            match = match.replace(".", "").replace(",", "")
        elif "," in match:
            match = match.replace(".", "").replace(",", ".")
        try:
            result.add(str(Decimal(match).normalize()))
        except InvalidOperation:
            continue
    return result


def result_numbers(value):
    if isinstance(value, dict):
        return set().union(
            *(
                result_numbers(v)
                for k, v in value.items()
                if not k.endswith("ref") and k not in ("ref", "row_id", "version_key")
            )
        )
    if isinstance(value, list):
        return set().union(*(result_numbers(v) for v in value))
    return numbers(str(value))


class EvidenceLedger:
    def __init__(self):
        self.sources = {}
        self.by_ref = {}
        self.allowed = {}
        self.conflict = False
        self.warnings = []

    def add(self, result):
        available = result_numbers(result.result)
        self.conflict |= result.status == "conflict" or bool(result.result.get("price_conflict"))
        # Spec conflict có thể nằm trong payload ok.
        if any(item.get("conflict") for item in result.result.get("specs", [])):
            self.conflict = True
        self.warnings.extend(result.warnings)
        markers = {}
        for source in result.sources:
            if source.ref not in self.by_ref:
                marker = len(self.sources) + 1
                self.by_ref[source.ref] = marker
                self.sources[marker] = source
                self.allowed[marker] = set()
            marker = self.by_ref[source.ref]
            self.allowed[marker].update(available | numbers(source.quote))
            markers[source.ref] = marker
        return markers

    def finalize(self, text):
        behavior = "answer"
        if match := _PREFIX.match(text):
            behavior, text = match[1].lower(), text[match.end() :]
        text = _MARKER.sub(lambda m: m[0] if int(m[1]) in self.sources else "", text)
        warnings = []
        if (
            behavior == "answer"
            and self.conflict
            and not re.search(r"mâu thuẫn|khác nhau|conflict", text, re.I)
        ):
            return (
                "abstain",
                "Các văn bản có giá trị mâu thuẫn; cần xác minh trước khi kết luận.",
                [],
                ["conflict"],
            )
        kept = []
        for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
            cited = {int(m) for m in _MARKER.findall(sentence)}
            found = numbers(_MARKER.sub("", sentence))
            allowed = set().union(*(self.allowed[m] for m in cited))
            if behavior == "answer" and sentence.strip() and not cited:
                warnings.append("Đã loại phát biểu không kèm nguồn")
                continue
            if behavior == "answer" and found - allowed:
                warnings.append("Đã loại phát biểu có số liệu không được nguồn/tool hỗ trợ")
                continue
            kept.append(sentence)
        text = "\n".join(kept).strip()
        markers = list(dict.fromkeys(int(m) for m in _MARKER.findall(text)))
        if behavior == "answer" and (
            not markers or not text or all(self.sources[m].generated for m in markers)
        ):
            return (
                "abstain",
                "Tài liệu hiện có không đủ bằng chứng đã xác minh để trả lời.",
                [],
                warnings,
            )
        citations = [
            Citation(
                marker=m,
                chunk_id=self.sources[m].chunk_id,
                doc_id=self.sources[m].doc_id,
                ref=self.sources[m].ref,
                kind=self.sources[m].kind,
                locator=self.sources[m].locator,
                title=self.sources[m].title,
                quote=self.sources[m].quote,
                source_uri=self.sources[m].source_uri,
                page_start=self.sources[m].page_start,
                page_end=self.sources[m].page_end,
            )
            for m in markers
        ]
        return behavior, text, citations, warnings

    def json(self):
        return json.dumps(
            {m: s.model_dump(mode="json") for m, s in self.sources.items()}, ensure_ascii=False
        )
