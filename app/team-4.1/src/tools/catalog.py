"""Danh mục có hash, resolve alias có kiểm tra mơ hồ."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path

import yaml
from pydantic import Field, model_validator

from src.domain.structured import StrictModel


def name_key(value: str) -> str:
    text = unicodedata.normalize("NFD", value.casefold().replace("đ", "d"))
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in text if not unicodedata.combining(c)))


class VehicleEntry(StrictModel):
    model: str = Field(min_length=1)
    group: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)


class Catalog(StrictModel):
    vehicles: list[VehicleEntry]

    @model_validator(mode="after")
    def unique(self):
        names = [name_key(v.model) for v in self.vehicles]
        if len(names) != len(set(names)):
            raise ValueError("Trùng mẫu xe trong danh mục")
        return self


def read_catalog(path: Path) -> tuple[list[dict], str]:
    catalog = Catalog.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    rows = [v.model_dump() for v in catalog.vehicles]
    digest = hashlib.sha256(
        json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return rows, digest


def resolve_model(value: str, catalog: list[dict]) -> str | None:
    key = name_key(value)
    matches = {
        v["model"]
        for v in catalog
        if key in {name_key(x) for x in (v["model"], *v.get("aliases", []))}
    }
    return next(iter(matches)) if len(matches) == 1 else None
