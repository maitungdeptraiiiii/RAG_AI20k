"""Kiểm tra con số trong câu trả lời có trong bằng chứng (FEATURES-PLAN-W03 T2).

So khớp theo độ chính xác LLM viết ra, không theo phần trăm: số nguồn làm tròn tới đúng số chữ số
LLM viết phải ra cùng giá trị. Số từ 100 trở lên mà khác nguồn thì phải viết ít nhất 3 chữ số có
nghĩa (`7 triệu` cho `6.843.217` bị báo). Không xóa nội dung, chỉ trả danh sách số chưa khớp.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

_SCALE = {"tỷ": Decimal(1_000_000_000), "triệu": Decimal(1_000_000)}
_NUMBER = re.compile(
    r"(?<![\w\[.,])(\d{1,3}(?:[.,]\d{3})+(?![.,]?\d)|\d+(?:[.,]\d+)?)"
    r"(?:\s*(tỷ|triệu|%|km|kwh|kw|kg|lít|mm|giờ|phút))?(?!\w)",
    re.IGNORECASE,
)
# Ngày (01/02/2025, 2025-01-02) và số thứ tự đầu dòng không phải số liệu cần đối chiếu
_DATE = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\b\d{4}-\d{2}-\d{2}\b")
_LIST_ITEM = re.compile(r"(?m)^\s*\d+[.)]\s+")
MIN_SIGNIFICANT = 3  # Số >= 100 khác nguồn thì phải viết ít nhất 3 chữ số có nghĩa


@dataclass(frozen=True)
class Num:
    value: Decimal  # Đã quy về đơn vị gốc (tỷ, triệu → đồng)
    unit: str = ""  # Đơn vị đo (%, km, kwh…); tỷ/triệu chỉ là hệ số nên để trống
    raw: str = ""
    quantum: Decimal = Decimal(1)  # Bước làm tròn theo số chữ số LLM viết
    significant: int = 0


def _decimal(raw: str) -> Decimal:
    """`1.234.567` / `1,234,567` là phân cách nghìn; `1,5` / `1.5` là thập phân."""
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw) and (raw.count(".") + raw.count(",") > 1):
        return Decimal(re.sub(r"[.,]", "", raw))
    if re.fullmatch(r"\d{1,3}[.]\d{3}", raw):  # `1.500` theo kiểu Việt Nam là một nghìn rưỡi
        return Decimal(raw.replace(".", ""))
    return Decimal(raw.replace(",", "."))


def extract_numbers(text: str) -> list[Num]:
    text = _LIST_ITEM.sub("", _DATE.sub(" ", text))
    out = []
    for match in _NUMBER.finditer(text):
        raw, unit = match.group(1), (match.group(2) or "").lower()
        try:
            written = _decimal(raw)
        except InvalidOperation:
            continue
        if not unit and written == written.to_integral() and 1900 <= written <= 2100:
            continue  # Năm đứng riêng
        scale = _SCALE.get(unit, Decimal(1))
        digits = written.as_tuple()
        out.append(
            Num(
                value=written * scale,
                unit="" if unit in _SCALE else unit,
                raw=match.group(0).strip(),
                quantum=Decimal(1).scaleb(digits.exponent) * scale,
                significant=len("".join(map(str, digits.digits)).lstrip("0")),
            )
        )
    return out


def evidence_numbers(evidence, extra: Any = ()) -> list[Num]:
    """Số trong chunk/quote của nguồn và trong `extra` (kết quả tool, câu hỏi…), duyệt đệ quy."""
    values: list[Num] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            values.extend(extract_numbers(value))
        elif isinstance(value, dict):
            for child in value.values():
                walk(child)
        elif isinstance(value, list | tuple):
            for child in value:
                walk(child)
        elif isinstance(value, int | float | Decimal) and not isinstance(value, bool):
            values.append(Num(Decimal(str(value))))

    for item in evidence:  # RetrievedChunk (chunk.text) hoặc ToolSource (quote)
        chunk = getattr(item, "chunk", None)
        values.extend(extract_numbers(chunk.text if chunk is not None else item.quote))
    walk(extra)
    return values


def _candidates(number: Num, pool: list[Num]):
    for c in pool:
        if number.unit and c.unit and c.unit != number.unit:
            continue
        yield c.value
        if number.unit == "%" and not c.unit:
            yield c.value * 100  # Tỷ lệ lưu dạng 0.1 trong bảng, LLM viết 10%


def check(answer: str, pool: list[Num]) -> list[Num]:
    """Số trong `answer` không khớp số nào trong `pool`; mỗi cách viết báo một lần."""
    unmatched: dict[str, Num] = {}
    for number in extract_numbers(answer):
        values = list(_candidates(number, pool))
        if number.value in values:
            continue
        if abs(number.value) >= 100 and number.significant < MIN_SIGNIFICANT:
            unmatched.setdefault(number.raw, number)
            continue
        q = number.quantum
        if any((v / q).quantize(Decimal(1), ROUND_HALF_UP) * q == number.value for v in values):
            continue
        unmatched.setdefault(number.raw, number)
    return list(unmatched.values())
