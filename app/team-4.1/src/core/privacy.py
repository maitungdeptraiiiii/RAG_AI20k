"""Mask ở biên câu hỏi, tool input và trace; contact nằm trong form riêng."""

import re

_PATTERNS = (
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+84|0)[35789](?:[ .-]?\d){8}(?!\d)")),
    ("VIN", re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")),
    ("PLATE", re.compile(r"\b\d{2}[A-Z]{1,2}[- ]?\d{3}[.]?\d{2}\b")),
    ("ID", re.compile(r"(?<!\d)\d{12}(?!\d)")),
)


def mask_text(value: str) -> str:
    for label, pattern in _PATTERNS:
        value = pattern.sub(f"<{label}>", value)
    return value


def mask_payload(value):
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, list):
        return [mask_payload(item) for item in value]
    if isinstance(value, dict):
        return {key: mask_payload(item) for key, item in value.items()}
    return value
