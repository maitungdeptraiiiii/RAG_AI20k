"""Mask ở biên: câu hỏi, tool input, trace và text tài liệu lúc ingest; contact ở form riêng."""

import re
from collections import Counter

_PATTERNS = (
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+84|0)[35789](?:[ .-]?\d){8}(?!\d)")),
    # Tổng đài 1800/1900: 8 hoặc 10 chữ số, phân cách bằng dấu cách/chấm. Không nhận "-" để giữ
    # khoảng số như "1800-2000 mm". Số liền không phân cách như giá "18000000" vẫn khớp
    ("HOTLINE", re.compile(r"(?<!\d)1[89]00(?:[ .]?\d){4}(?:(?:[ .]?\d){2})?(?!\d)")),
    ("VIN", re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")),
    ("PLATE", re.compile(r"\b\d{2}[A-Z]{1,2}[- ]?\d{3}[.]?\d{2}\b")),
    ("ID", re.compile(r"(?<!\d)\d{12}(?!\d)")),
)


def mask_counted(value: str, counts: Counter[str]) -> str:
    """Như `mask_text`, cộng số lần mask theo loại vào `counts`; không giữ giá trị gốc."""
    for label, pattern in _PATTERNS:
        value, count = pattern.subn(f"<{label}>", value)
        if count:
            counts[label] += count
    return value


def mask_text(value: str) -> str:
    return mask_counted(value, Counter())


def mask_payload(value):
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, list):
        return [mask_payload(item) for item in value]
    if isinstance(value, dict):
        return {key: mask_payload(item) for key, item in value.items()}
    return value
