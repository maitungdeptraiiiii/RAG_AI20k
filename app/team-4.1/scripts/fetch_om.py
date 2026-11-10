"""Tải sách hướng dẫn từ API om.vinfastauto.com, gộp thành một file HTML để ingest.

Chạy từ app/team-4.1; tuần tự, có giãn cách, mục đã có thì bỏ qua:
    python -m scripts.fetch_om --car VF3 --version 2026 --chapter 1272216 \\
        --doc-id vinfast-vf3-2026-manual-vi
`--chapter` là id một mục bất kỳ của sách, lấy từ URL trang (`lv2`).
"""

from __future__ import annotations

import argparse
import html
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path

from scripts.ingest import _app_path
from scripts.scape.common.paths import artifact_path
from src.core.config import get_settings
from src.ingestion.export import _atomic_write

API = "https://omapi.vinfastauto.com/fe/v1/menu"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
DELAY_SECONDS = 1.0


def fetch(car: str, version: str, chapter: int) -> dict:
    name = urllib.parse.quote_plus(car)
    params = f"lang=vi&country=vn&content=chapter&chapter={chapter}"
    query = f"carModel={name}&version={version}&{params}"
    request = urllib.request.Request(f"{API}?{query}", headers=HEADERS)
    with urllib.request.urlopen(request, timeout=40) as response:
        data = json.load(response)
    if not data.get("success") or not data.get("data"):
        raise ValueError(f"API không trả nội dung cho mục {chapter}")
    return data


def children(menu: dict) -> Iterator[tuple[dict, dict]]:
    """(chương, mục) theo thứ tự của sách."""
    for parent in menu["data"]:
        for child in parent.get("childs") or []:
            yield parent, child


def section(data: dict, chapter: int) -> tuple[str, str, str]:
    """(tên chương, tên mục, html) của một mục; html rỗng nếu mục trống ở nguồn."""
    for parent, child in children(data):
        if child["id"] == chapter:
            return parent["name"], child["name"], child.get("html") or ""
    raise ValueError(f"Response không có mục {chapter}")


def bundle(cache: Path, menu: dict, out: Path) -> int:
    parts = []
    for _, child in children(menu):
        data = json.loads((cache / f"{child['id']}.json").read_text(encoding="utf-8"))
        chapter, title, body = section(data, child["id"])
        if not body:
            print(f"mục {child['id']} trống ở nguồn, bỏ qua: {title}", file=sys.stderr)
            continue
        names = f'data-chapter="{html.escape(chapter)}" data-title="{html.escape(title)}"'
        parts.append(f'<article data-id="{child["id"]}" {names}>\n{body}\n</article>\n')
    _atomic_write(out, "".join(parts))
    return len(parts)


def _cached(path: Path, car: str, version: str, chapter: int) -> dict:
    """Đọc mục đã tải; chưa có thì tải rồi ghi atomic để lần chạy bị ngắt không để lại file dở."""
    if not path.exists():
        time.sleep(DELAY_SECONDS)
        _atomic_write(path, json.dumps(fetch(car, version, chapter)))
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--car", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--chapter", type=int, required=True)
    parser.add_argument("--doc-id", required=True)
    args = parser.parse_args()
    raw = _app_path(get_settings().data_dir) / "raw"
    cache = raw / "manuals" / "api" / args.doc_id
    cache.mkdir(parents=True, exist_ok=True)
    try:
        menu = _cached(cache / "menu.json", args.car, args.version, args.chapter)
        for _, child in children(menu):
            _cached(cache / f"{child['id']}.json", args.car, args.version, child["id"])
    except (urllib.error.URLError, ValueError) as exc:
        print(f"lỗi tải: {exc}", file=sys.stderr)
        return 1
    output = artifact_path(raw, args.doc_id, "html", "manual")
    output.parent.mkdir(parents=True, exist_ok=True)
    print(f"gộp {bundle(cache, menu, output)} mục → {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
