"""Collect latest-year HTML owner manuals from the official VinFast OM API.

The API returns a menu tree but defers most section HTML. This collector fetches
each section by chapter ID, preserves the API response, and builds one Markdown
document per model/year. Incomplete manuals are never marked ready for ingestion.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import yaml

APP_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = APP_DIR.parents[1] / "data/team-4.1"
SURVEY = DATA_DIR / "manifest/manual_pdfs.yaml"
MANIFEST = DATA_DIR / "manifest/manual_html.yaml"
RAW_DIR = DATA_DIR / "raw/manuals-html"
DERIVED_DIR = DATA_DIR / "derived/manuals"
API_ROOT = "https://omapi.vinfastauto.com/fe/v1"
API_HOST = "omapi.vinfastauto.com"
MAX_RESPONSE_BYTES = 15_000_000
HEADERS = {"User-Agent": "Team4.1-VinFastManualCollector/1.0"}


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds")


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "model"


def _key(model: str, year: int) -> str:
    return f"{_slug(model)}-{year}-{hashlib.sha256(model.encode()).hexdigest()[:8]}"


def _atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temp = output.name
            output.write(content)
        os.replace(temp, path)
        temp = None
    finally:
        if temp:
            Path(temp).unlink(missing_ok=True)


def _atomic_json(path: Path, payload: dict, *, compress: bool = False) -> None:
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    _atomic_bytes(path, gzip.compress(content) if compress else content)


def _api_url(model: str, year: int, chapter: int | str | None = None) -> str:
    params = {
        "carModel": model,  # The website passes model_name, not model_code.
        "version": str(year),
        "lang": "vi",
        "country": "vn",
        "content": "chapter",
    }
    if chapter is not None:
        params["chapter"] = str(chapter)
    return f"{API_ROOT}/menu?{urlencode(params)}"


class RateLimiter:
    def __init__(self, interval: float) -> None:
        self.interval = interval
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self) -> None:
        with self.lock:
            remaining = self.next_at - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            self.next_at = time.monotonic() + self.interval


def _get_api(url: str, limiter: RateLimiter) -> dict:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != API_HOST or not parsed.path.startswith("/fe/v1/menu"):
        raise ValueError(f"Unexpected API URL: {url}")
    last_error: Exception | None = None
    for attempt in range(3):
        limiter.wait()
        try:
            with urlopen(Request(url, headers=HEADERS), timeout=40) as response:
                final = urlsplit(response.geturl())
                if final.scheme != "https" or final.hostname != API_HOST:
                    raise ValueError(f"API redirect left official host: {url}")
                data = response.read(MAX_RESPONSE_BYTES + 1)
                if len(data) > MAX_RESPONSE_BYTES:
                    raise ValueError(f"API response exceeds {MAX_RESPONSE_BYTES} bytes: {url}")
            payload = json.loads(data)
            if not isinstance(payload, dict) or payload.get("success") is not True:
                raise ValueError(f"API returned failure: {url}: {str(payload.get('message'))[:100]}")
            return payload
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1 + 2 * attempt)
    raise ValueError(f"API request failed after 3 attempts: {last_error}")


def _walk(nodes: object, parents: tuple[str, ...] = ()):
    if not isinstance(nodes, list):
        return
    for node in nodes:
        if not isinstance(node, dict):
            continue
        name = " ".join(str(node.get("name") or "").split()) or f"Mục {node.get('id')}"
        path = (*parents, name)
        children = node.get("childs") or []
        if node.get("id") is not None and (
            node.get("level", 0) >= 2
            or any(node.get(field) for field in ("html", "html_web", "html_capp", "html_mhu", "href", "html_deferred"))
            or not children
        ):
            yield node, path
        yield from _walk(children, path)


def _find_node(payload: dict, section_id: str) -> dict | None:
    for node, _ in _walk(payload.get("data")):
        if str(node.get("id")) == section_id:
            return node
    return None


def _html(node: dict) -> str:
    return next((value for field in ("html", "html_web", "html_capp", "html_mhu")
                 if isinstance(value := node.get(field), str) and value.strip()), "")


def _content(node: dict) -> bool:
    return bool(_html(node) or node.get("href"))


class HtmlToMarkdown(HTMLParser):
    """Keep readable text, list/table structure and image/link references."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.list_depth = 0
        self.link_stack: list[str | None] = []
        self.table_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        if tag in {"script", "style"}:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in {"p", "div", "section", "article", "blockquote"}:
            self.parts.append("\n\n")
            if tag == "p" and "Detail-Heading" in (attrs_dict.get("class") or ""):
                self.parts.append("## ")
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n" + "#" * min(int(tag[1]) + 1, 6) + " ")
        elif tag == "br":
            self.parts.append("\n")
        elif tag in {"ul", "ol"}:
            self.list_depth += 1
            self.parts.append("\n")
        elif tag == "li":
            self.parts.append("\n" + "  " * max(self.list_depth - 1, 0) + "- ")
        elif tag == "table":
            self.table_depth += 1
            self.parts.append("\n\n")
        elif tag == "tr":
            self.parts.append("\n| ")
        elif tag in {"td", "th"}:
            if self.parts and not self.parts[-1].endswith("| "):
                self.parts.append(" | ")
        elif tag == "img":
            src = attrs_dict.get("src") or ""
            alt = attrs_dict.get("alt") or "Hình minh họa"
            if src:
                self.parts.append(f" ![{alt}]({urljoin('https://om.vinfastauto.com/', src)}) ")
        elif tag == "a":
            self.link_stack.append(attrs_dict.get("href"))

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in {"p", "div", "section", "article", "blockquote", "table"}:
            self.parts.append("\n\n")
        elif tag in {"ul", "ol"}:
            self.list_depth = max(0, self.list_depth - 1)
            self.parts.append("\n")
        elif tag == "tr":
            self.parts.append(" |\n")
        elif tag == "a" and self.link_stack:
            href = self.link_stack.pop()
            if href and not href.startswith("#"):
                self.parts.append(f" ({urljoin('https://om.vinfastauto.com/', href)})")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data.replace("\xa0", " "))

    def render(self) -> str:
        value = "".join(self.parts)
        value = re.sub(r"[ \t]+", " ", value)
        value = re.sub(r" *\n *", "\n", value)
        value = re.sub(r"\n{3,}", "\n\n", value)
        return value.strip()


def _latest_html_models() -> list[dict]:
    if not SURVEY.is_file():
        raise ValueError(f"Missing {SURVEY}; run scripts.collect_manual_pdfs discover first")
    payload = yaml.safe_load(SURVEY.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("manuals"), list):
        raise ValueError("Invalid manual_pdfs.yaml")
    selected: dict[str, dict] = {}
    for item in payload["manuals"]:
        model = item.get("model_name")
        if not isinstance(model, str) or not re.fullmatch(r"20[0-9]{2}", str(item.get("year"))):
            raise ValueError(f"Invalid HTML manual entry: {item}")
        if model not in selected or int(item["year"]) > int(selected[model]["year"]):
            selected[model] = item
    return [item for item in selected.values() if item.get("status") == "html_only"]


def _collect_one(item: dict, limiter: RateLimiter, refresh: bool) -> dict:
    model = item["model_name"]
    year = int(item["year"])
    key = _key(model, year)
    raw_path = RAW_DIR / key
    sections_path = raw_path / "sections"
    output_path = DERIVED_DIR / f"{key}.md"
    menu_url = _api_url(model, year)
    result = {
        "model_name": model,
        "model_code": item.get("model_code"),
        "category": item.get("category"),
        "model_year": year,
        "menu_api_url": menu_url,
        "raw_dir": str(raw_path.relative_to(DATA_DIR)),
        "markdown_path": str(output_path.relative_to(DATA_DIR)),
        "status": "incomplete",
    }
    try:
        menu = _get_api(menu_url, limiter)
        _atomic_json(raw_path / "menu.json", {"source_url": menu_url, "retrieved_at": _now(), "response": menu})
        if menu.get("pdf"):
            raise ValueError("API now provides a PDF; re-run PDF discovery")
        sections = [(node, path) for node, path in _walk(menu.get("data"))]
        if not sections:
            raise ValueError("Menu has no sections")
        result["sections_expected"] = len(sections)
        completed: list[tuple[dict, tuple[str, ...], str]] = []
        empty_sections = []
        errors = []
        for menu_node, path in sections:
            section_id = str(menu_node["id"])
            section_url = _api_url(model, year, section_id)
            if not _content(menu_node) and not menu_node.get("html_deferred") and not menu_node.get("content_revision"):
                empty_sections.append({"section_id": section_id, "section_path": list(path)})
                completed.append((menu_node, path, menu_url))
                continue
            cache = sections_path / f"{section_id}.json.gz"
            current_revision = menu_node.get("content_revision")
            cached = None
            if cache.is_file() and not refresh and current_revision:
                try:
                    with gzip.open(cache, "rt", encoding="utf-8") as saved:
                        cached = json.load(saved)
                    if cached.get("content_revision") != current_revision or not _content(_find_node(cached["response"], section_id) or {}):
                        cached = None
                except (OSError, ValueError, KeyError, TypeError):
                    cached = None
            try:
                if cached is not None:
                    node = _find_node(cached["response"], section_id)
                elif _content(menu_node) and not menu_node.get("html_deferred"):
                    node = menu_node
                    _atomic_json(cache, {
                        "source_url": menu_url,
                        "retrieved_at": _now(),
                        "content_revision": current_revision,
                        "response": menu,
                    }, compress=True)
                else:
                    response = _get_api(section_url, limiter)
                    node = _find_node(response, section_id)
                    if str(response.get("chapter_id")) != section_id or not node or not _content(node):
                        raise ValueError("Response does not contain the requested section content")
                    _atomic_json(cache, {
                        "source_url": section_url,
                        "retrieved_at": _now(),
                        "content_revision": current_revision,
                        "response": response,
                    }, compress=True)
                if not node or not _content(node):
                    raise ValueError("Section has no HTML or link")
                completed.append((node, path, section_url))
            except (OSError, ValueError) as exc:
                errors.append({"section_id": section_id, "section_path": list(path), "error": str(exc)[:300]})
        result["sections_collected"] = len(completed) - len(empty_sections)
        result["sections_accounted_for"] = len(completed)
        result["empty_sections"] = empty_sections
        result["missing_sections"] = errors
        if errors:
            return result

        parts = []
        for node, path, section_url in completed:
            raw_html = _html(node)
            converter = HtmlToMarkdown()
            converter.feed(raw_html)
            body = converter.render()
            if not body and node.get("href"):
                body = f"[Mở tài liệu liên kết]({urljoin('https://om.vinfastauto.com/', node['href'])})"
            if not body:
                body = "Mục này có trong mục lục nhưng API VinFast không cung cấp nội dung."
            heading = " / ".join(path).replace("\n", " ")
            parts.append(f"# {heading}\n\nNguồn: {section_url}\n\n{body}\n")
        markdown = "\n".join(parts).encode("utf-8")
        _atomic_bytes(output_path, markdown)
        result.update(
            status="complete",
            checksum_sha256=hashlib.sha256(markdown).hexdigest(),
            retrieved_at=_now(),
            bytes=len(markdown),
        )
        return result
    except (OSError, ValueError) as exc:
        result["error"] = str(exc)[:500]
        return result


def _write_manifest(payload: dict) -> None:
    content = "# Latest-year VinFast HTML manuals. Only status: complete is ready for review.\n"
    content += yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=1000)
    _atomic_bytes(MANIFEST, content.encode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", help="Collect only this exact model_name (repeatable)")
    parser.add_argument("--refresh", action="store_true", help="Fetch sections even when cached revision matches")
    parser.add_argument("--workers", type=int, default=3, help="Parallel models (1-6; default 3)")
    parser.add_argument("--delay", type=float, default=0.2, help="Minimum seconds between API requests")
    args = parser.parse_args()
    if not 1 <= args.workers <= 6 or args.delay < 0.1:
        parser.error("workers must be 1-6 and delay at least 0.1 seconds")
    selected = _latest_html_models()
    if args.model:
        wanted = set(args.model)
        found = {item["model_name"] for item in selected}
        if wanted - found:
            parser.error(f"Unknown HTML model_name: {sorted(wanted - found)}")
        selected = [item for item in selected if item["model_name"] in wanted]
    if not selected:
        parser.error("No HTML manuals selected")
    old = yaml.safe_load(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    latest_keys = {(item["model_name"], int(item["year"])) for item in _latest_html_models()}
    old_entries = {(entry["model_name"], entry["model_year"]): entry
                   for entry in (old or {}).get("manuals", [])
                   if (entry["model_name"], entry["model_year"]) in latest_keys}
    for item in selected:
        year = int(item["year"])
        old_entries[(item["model_name"], year)] = {
            "model_name": item["model_name"], "model_year": year, "status": "pending"
        }
    payload = {
        "source_page": "https://om.vinfastauto.com/vi_vn/",
        "selection_rule": "latest numeric year per model_name among html_only entries in manual_pdfs.yaml",
        "updated_at": _now(),
        "manuals": list(old_entries.values()),
    }
    _write_manifest(payload)
    limiter = RateLimiter(args.delay)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(_collect_one, item, limiter, args.refresh): item for item in selected}
        for future in as_completed(futures):
            result = future.result()
            old_entries[(result["model_name"], result["model_year"])] = result
            payload["manuals"] = list(old_entries.values())
            payload["updated_at"] = _now()
            _write_manifest(payload)
            print(f"{result['status']:10} {result['model_name']} {result['model_year']}: "
                  f"{result.get('sections_collected', 0)} content, "
                  f"{len(result.get('empty_sections', []))} empty / "
                  f"{result.get('sections_expected', '?')} menu sections",
                  flush=True)
    incomplete = [entry for entry in payload["manuals"] if entry["status"] != "complete"]
    print(f"Saved {MANIFEST}: {len(payload['manuals']) - len(incomplete)} complete, {len(incomplete)} incomplete")
    return 1 if incomplete else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise SystemExit(f"HTML manual collection failed: {exc}") from exc
