"""Chuẩn hóa data: xem kế hoạch mặc định; thêm --apply để chuyển file local, không ghi DB."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import yaml

from scripts.scape.common.catalog import SourceEntry
from scripts.scape.common.paths import source_path
from src.core.config import get_settings
from src.ingestion.export import _atomic_write
from src.ingestion.validate import checksum_file

APP_DIR = Path(__file__).resolve().parents[1]


def plan_moves(root: Path) -> list[tuple[Path, Path]]:
    moves = []
    for old, new in (
        ("processed/vinfast_cars", "processed/vinfastvn"),
        ("raw/manuals/html", "processed/manuals/markdown"),
        ("derived/manuals", "processed/manuals/markdown"),
        ("derived/warranty-policies", "processed/warranty/markdown"),
        ("processed/manuals/cache", "raw/manuals/api"),
        ("raw/manuals-html", "raw/manuals/api"),
    ):
        directory = root / old
        moves.extend(
            (p, root / new / p.relative_to(directory))
            for p in sorted(directory.rglob("*"))
            if p.is_file()
        )
    for path in sorted((root / "raw/vinfastvn").glob("*.md")):
        slug = path.stem.removeprefix("vinfastvn-")
        moves.append((path, root / "processed/vinfastvn" / slug / "sections.md"))
    for path in sorted((root / "processed/warranty").glob("*/*.html")):
        moves.append((path, root / "raw/discovery/warranty" / path.parent.name / path.name))

    by_checksum = {}
    for path in sorted((root / "manifest").glob("*.yaml")):
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("sources"), list):
            continue
        for entry in payload["sources"]:
            if not isinstance(entry, dict) or "doc_id" not in entry:
                continue
            doc = SourceEntry.model_validate(entry)
            if doc.checksum_sha256:
                by_checksum[doc.checksum_sha256] = doc
            if doc.doc_type == "manual":
                old_cache = root / "raw" / doc.doc_id
                moves.extend(
                    (p, root / "raw/manuals/api" / doc.doc_id / p.relative_to(old_cache))
                    for p in sorted(old_cache.rglob("*"))
                    if p.is_file()
                )
                if doc.format == "html":
                    old_html = root / "raw" / f"{doc.doc_id}.html"
                    if old_html.is_file():
                        moves.append((old_html, source_path(root / "raw", doc)))
    for path in sorted((root / "raw").glob("*.pdf")):
        doc = by_checksum.get(checksum_file(path))
        target = source_path(root / "raw", doc) if doc else root / "raw/samples" / path.name
        moves.append((path, target))
        sidecar = path.with_suffix(".meta.json")
        if sidecar.is_file():
            moves.append((sidecar, target.with_suffix(".meta.json")))
    return list(dict.fromkeys(moves))


def migrate(root: Path, *, apply: bool = False) -> list[dict]:
    results = []
    occupied = {}
    for old, canonical in plan_moves(root):
        digest = checksum_file(old)
        target = canonical
        action = "move"
        if canonical.exists() or canonical in occupied:
            existing = checksum_file(canonical) if canonical.exists() else occupied[canonical]
            action = "archive_duplicate" if existing == digest else "archive_conflict"
            target = root / canonical.relative_to(root).parts[0] / "legacy" / old.relative_to(root)
            number = 1
            while target.exists() or target in occupied:
                target = target.with_name(f"{old.name}.{number}")
                number += 1
        occupied[target] = digest
        result = {
            "source": str(old.relative_to(root)),
            "destination": str(target.relative_to(root)),
            "canonical": str(canonical.relative_to(root)),
            "checksum_sha256": digest,
            "action": action,
            "applied": apply,
        }
        if apply:
            target.parent.mkdir(parents=True, exist_ok=True)
            old.rename(target)
            if checksum_file(target) != digest:
                raise ValueError(f"Checksum changed during migration: {old.name}")
            parent = old.parent
            while parent not in {root, root / "raw", root / "processed", root / "manifest"}:
                try:
                    parent.rmdir()  # Chỉ bỏ thư mục cũ đã rỗng; không xóa file.
                except OSError:
                    break
                parent = parent.parent
        results.append(result)
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument(
        "--apply", action="store_true", help="Chuyển file; mặc định chỉ xem kế hoạch"
    )
    args = parser.parse_args(argv)
    root = args.data_dir or get_settings().data_dir
    root = (root if root.is_absolute() else APP_DIR / root).resolve()
    results = migrate(root, apply=args.apply)
    if args.apply:
        report = (
            root
            / "processed/layout_migration"
            / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ.json")
        )
        report.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(report, json.dumps(results, ensure_ascii=False, indent=2) + "\n")
        print(f"Report: {report}")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
