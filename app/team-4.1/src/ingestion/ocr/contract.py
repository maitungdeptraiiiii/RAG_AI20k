"""Source identity, correction isolation and verifiable OCR checkpoints."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def checkpoint_valid(folder: Path, identity: str, page_number: int) -> bool:
    path = folder / "page.json"
    if not path.exists():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["run_identity"] != identity or record["pdf_page"] != page_number:
            return False
        files = record["artifact_sha256"]
        if not files or not {"text.txt", "raw.txt", "source.png", "READY.md"} <= files.keys():
            return False
        for name, checksum in files.items():
            target = (folder / name).resolve()
            if not target.is_relative_to(folder.resolve()) or not target.is_file():
                return False
            if name == "READY.md":  # User review notes are intentionally editable.
                continue
            if sha256(target) != checksum:
                return False
        return True
    except (KeyError, TypeError, ValueError, OSError):
        return False


def load_corrections(path: Path | None, doc_id: str, checksum: str, total: int) -> list[dict]:
    if path is None:
        return []
    value = json.loads(path.read_text(encoding="utf-8"))
    allowed = {"schema_version", "doc_id", "source_sha256", "replacements"}
    if not isinstance(value, dict) or set(value) != allowed or value["schema_version"] != 1:
        raise ValueError("Corrections need schema_version=1, doc_id, source_sha256, replacements")
    if value["doc_id"] != doc_id or value["source_sha256"] != checksum:
        raise ValueError(
            "Correction document ID/checksum differs from this PDF; refusing cross-document edits"
        )
    if not isinstance(value["replacements"], list):
        raise ValueError("replacements must be a list")
    for row in value["replacements"]:
        if not isinstance(row, dict) or set(row) != {
            "pdf_page",
            "old",
            "new",
            "expected_count",
            "reason",
        }:
            raise ValueError("Each correction needs pdf_page, old, new, expected_count, reason")
        if type(row["pdf_page"]) is not int or not 1 <= row["pdf_page"] <= total:
            raise ValueError("Correction page is outside this PDF")
        if not isinstance(row["old"], str) or not row["old"] or not isinstance(row["new"], str):
            raise ValueError("Correction old must be nonempty and new must be text")
        if type(row["expected_count"]) is not int or row["expected_count"] < 1:
            raise ValueError("Correction occurrence count must be positive")
        if not isinstance(row["reason"], str) or not row["reason"].strip():
            raise ValueError("Correction reason is required")
    return value["replacements"]


def apply_corrections(text: str, rows: list[dict], page_number: int) -> tuple[str, list[dict]]:
    log = []
    for row in rows:
        if row["pdf_page"] != page_number:
            continue
        found = text.count(row["old"])
        if found != row["expected_count"]:
            raise ValueError(
                f'Correction on PDF page {page_number}: '
                f'expected {row["expected_count"]}, got {found}'
            )
        text = text.replace(row["old"], row["new"])
        log.append({**row, "occurrences": found})
    return text, log


def part_boxes(width: float, height: float, layout: str, spread_ratio: float, crop: list[float]):
    spread = layout == "spread" or (layout == "auto" and width / height > spread_ratio)
    parts = ["left", "right"] if spread else ["single"]
    unit = width / len(parts)
    return [
        (
            name,
            [
                i * unit + crop[0] * unit,
                crop[1] * height,
                i * unit + crop[2] * unit,
                crop[3] * height,
            ],
        )
        for i, name in enumerate(parts)
    ]
