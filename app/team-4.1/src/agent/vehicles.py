"""Nhận diện mẫu xe trong lời người dùng theo tên và alias ở manifest/vehicles.yaml.

Mẫu xe chỉ lấy từ chữ người dùng gõ, không lấy từ LLM hay tài liệu tìm được.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path

import yaml

from src.retrieval.tokenize import strip_accents


def load_vehicle_names(path: Path) -> dict[str, list[str]]:
    """model → [model, *aliases] từ vehicles.yaml."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {v["model"]: [v["model"], *v.get("aliases", [])] for v in data.get("vehicles", [])}


def _fold(text: str) -> str:
    """Bỏ dấu, chữ thường: "Lạc Hồng" và "lac hong" so khớp như nhau."""
    return strip_accents(text.casefold())


@lru_cache(maxsize=512)
def _pattern(name: str) -> re.Pattern[str]:
    # "VF 3" khớp "vf3", "VF-3", "vf 3" nhưng không khớp "vf35" hay "avf 3"
    parts = [re.escape(p) for p in re.findall(r"[a-z]+|\d+(?:[.,]\d+)?", _fold(name))]
    return re.compile(r"(?<![a-z0-9])" + r"[\s\-]*".join(parts) + r"(?![a-z0-9])")


def detect_models(texts: Iterable[str], names: Mapping[str, list[str]]) -> list[str]:
    """Các mẫu xe được nhắc trong `texts`, theo thứ tự xuất hiện đầu tiên."""
    folded = " \n ".join(_fold(t) for t in texts)
    found: list[tuple[int, str]] = []
    for model, aliases in names.items():
        positions = [m.start() for a in aliases for m in _pattern(a).finditer(folded)]
        if positions:
            found.append((min(positions), model))
    return [model for _, model in sorted(found)]
