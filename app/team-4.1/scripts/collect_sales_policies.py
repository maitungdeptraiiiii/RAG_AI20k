"""Discover and download VinFast car sales-policy PDFs.

Run from app/team-4.1:
    .venv/bin/python -m scripts.collect_sales_policies discover --year 2026 --browser --headed
    .venv/bin/python -m scripts.collect_sales_policies discover --year 2026 --html-file /tmp/vinfast-policy-2026.html
    .venv/bin/python -m scripts.collect_sales_policies download --year 2026 --limit 3

This script only collects original PDFs. It does not register documents for RAG.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import tempfile
import time
import unicodedata
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import yaml

APP_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = APP_DIR.parents[1] / "data/team-4.1"
MANIFEST = DATA_DIR / "manifest/sales_policies.yaml"
RAW_DIR = DATA_DIR / "raw/sales-policies"
PAGE_ROOT = "https://vinfastauto.com/vn_vi/hop-dong-va-chinh-sach/chinh-sach/cho-xe-oto"
YEARS = tuple(range(2020, 2027))
MAX_HTML_BYTES = 10_000_000
MAX_PDF_BYTES = 100_000_000
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds")


def _allowed_url(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    if host == "vinfastauto.com" or host.endswith(".vinfastauto.com"):
        return True
    return host == "storage.googleapis.com" and parsed.path.startswith("/vinfast-data-01/")


def _get_page(url: str) -> str:
    if not _allowed_url(url):
        raise ValueError(f"Rejected page URL: {url}")
    request = Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://vinfastauto.com/vn_vi/",
    })
    try:
        with urlopen(request, timeout=45) as response:
            if not _allowed_url(response.geturl()):
                raise ValueError(f"Page redirect left approved domains: {url}")
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type not in {"text/html", "application/xhtml+xml"}:
                raise ValueError(f"Expected HTML page, got {content_type or 'unknown'}: {url}")
            data = response.read(MAX_HTML_BYTES + 1)
            if len(data) > MAX_HTML_BYTES:
                raise ValueError(f"HTML page exceeds {MAX_HTML_BYTES} bytes: {url}")
            encoding = response.headers.get_content_charset() or "utf-8"
    except HTTPError as exc:
        if exc.code == 403:
            raise ValueError(
                "HTTP 403: website rejected this automated request. "
                "Open the year page in a browser, save it as HTML Only, then run "
                f"discover --year {urlsplit(url).path.rsplit('/', 1)[-1]} --html-file <saved.html>"
            ) from exc
        raise
    return data.decode(encoding, errors="replace")


def _read_saved_page(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"Saved HTML file does not exist: {path}")
    with path.open("rb") as saved:
        data = saved.read(MAX_HTML_BYTES + 1)
    if len(data) > MAX_HTML_BYTES:
        raise ValueError(f"Saved HTML exceeds {MAX_HTML_BYTES} bytes: {path}")
    return data.decode("utf-8-sig", errors="replace")


def _get_browser_page(url: str, *, headed: bool) -> str:
    """Read the rendered page with the locally installed Google Chrome."""
    if not _allowed_url(url):
        raise ValueError(f"Rejected page URL: {url}")
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError as exc:
        raise ValueError(
            "Playwright is not installed; run: uv pip install --python .venv/bin/python playwright"
        ) from exc
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=not headed)
            try:
                context = browser.new_context(locale="vi-VN")
                page = context.new_page()
                response = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                if response is not None and response.status == 403:
                    raise ValueError(f"Chrome also received HTTP 403: {url}")
                if not _allowed_url(page.url):
                    raise ValueError(f"Browser redirected outside approved domains: {page.url}")
                page.locator("a").filter(
                    has_text=re.compile(r"xem\s+trước", flags=re.IGNORECASE)
                ).first.wait_for(state="attached", timeout=20_000)
                html = page.content()
                if len(html.encode("utf-8")) > MAX_HTML_BYTES:
                    raise ValueError(f"Rendered HTML exceeds {MAX_HTML_BYTES} bytes: {url}")
                return html
            finally:
                browser.close()
    except PlaywrightError as exc:
        raise ValueError(
            f"Chrome could not load PDF preview links at {url}: {exc}. "
            "If Chrome requires a visible window, add --headed; "
            "otherwise use --html-file with a page saved from your browser."
        ) from exc


class PreviewLinks(HTMLParser):
    """Collect PDF preview anchors and the closest preceding document heading."""

    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.links: list[tuple[str, str]] = []
        self.heading_tag: str | None = None
        self.heading_parts: list[str] = []
        self.last_heading = ""
        self.anchor: dict[str, str | list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag in {"h2", "h3", "h4", "h5"}:
            self.heading_tag = tag
            self.heading_parts = []
        elif tag == "a":
            self.anchor = {
                "href": values.get("href") or "",
                "label": values.get("aria-label") or values.get("title") or "",
                "heading": self.last_heading,
                "parts": [],
            }

    def handle_data(self, data: str) -> None:
        if self.heading_tag is not None:
            self.heading_parts.append(data)
        if self.anchor is not None:
            parts = self.anchor["parts"]
            assert isinstance(parts, list)
            parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == self.heading_tag:
            heading = " ".join("".join(self.heading_parts).split())
            if heading:
                self.last_heading = heading
            self.heading_tag = None
        if tag != "a" or self.anchor is None:
            return
        anchor = self.anchor
        self.anchor = None
        parts = anchor["parts"]
        assert isinstance(parts, list)
        label = " ".join((" ".join(parts) + " " + str(anchor["label"])).split())
        if not re.search(r"xem\s+trước|preview", label, flags=re.IGNORECASE):
            return
        href = str(anchor["href"])
        if not href:
            return
        url = urljoin(self.page_url, href)
        if not _allowed_url(url):
            return
        title = str(anchor["heading"])
        if not title or re.fullmatch(r"Năm\s+20\d{2}", title, flags=re.IGNORECASE):
            title = unquote(Path(urlsplit(url).path).stem).replace("_", " ").replace("-", " ")
        self.links.append((title, url))


def _doc_id(year: int, title: str, url: str) -> str:
    plain = unicodedata.normalize("NFKD", title)
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:45].rstrip("-")
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
    return f"sales-{year}-{slug or 'document'}-{digest}"


def _load_manifest() -> dict:
    if not MANIFEST.is_file():
        return {"source_page": PAGE_ROOT, "updated_at": None, "documents": []}
    payload = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("documents"), list):
        raise ValueError(f"Invalid manifest: {MANIFEST}")
    return payload


def _write_manifest(payload: dict) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=MANIFEST.parent, delete=False
        ) as output:
            temporary = output.name
            output.write("# PDF chính sách bán hàng ô tô VinFast; năm là nhóm trên website, không phải ngày hiệu lực.\n")
            yaml.safe_dump(payload, output, allow_unicode=True, sort_keys=False, width=1000)
        os.replace(temporary, MANIFEST)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def discover(
    years: tuple[int, ...], html_file: Path | None = None,
    *, browser: bool = False, headed: bool = False,
) -> int:
    payload = _load_manifest()
    existing = payload["documents"]
    by_url = {item["pdf_url"]: item for item in existing if isinstance(item, dict) and item.get("pdf_url")}
    errors = 0
    for year in years:
        page_url = f"{PAGE_ROOT}/{year}"
        try:
            parser = PreviewLinks(page_url)
            if html_file is not None:
                html = _read_saved_page(html_file)
            elif browser:
                html = _get_browser_page(page_url, headed=headed)
            else:
                html = _get_page(page_url)
            parser.feed(html)
            parser.close()
            found = list(dict.fromkeys(url for _, url in parser.links))
            if not found:
                raise ValueError("No PDF preview links found; page structure may have changed")
            titles = {url: title for title, url in parser.links}
            # Only mark this year's previous links as absent after the page was read successfully.
            for item in existing:
                if item.get("archive_year") == year:
                    item["listed"] = False
            for url in found:
                item = by_url.get(url)
                if item is None:
                    doc_id = _doc_id(year, titles[url], url)
                    item = {
                        "doc_id": doc_id,
                        "title": titles[url],
                        "archive_year": year,
                        "source_page": page_url,
                        "pdf_url": url,
                        "status": "discovered",
                    }
                    existing.append(item)
                    by_url[url] = item
                else:
                    item["title"] = titles[url]
                item["listed"] = True
            payload["updated_at"] = _now()
            _write_manifest(payload)
            print(f"{year}: {len(found)} PDF preview links; saved {MANIFEST}", flush=True)
        except (OSError, ValueError, UnicodeError) as exc:
            print(f"error {year}: {exc}", flush=True)
            errors += 1
        time.sleep(0.3)
    return 1 if errors else 0


def _download_pdf(item: dict, destination: Path, *, refresh: bool) -> str:
    url = item["pdf_url"]
    if not isinstance(url, str) or not _allowed_url(url):
        raise ValueError(f"Rejected PDF URL for {item['doc_id']}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    expected = item.get("checksum_sha256")
    if destination.is_file():
        with destination.open("rb") as existing:
            local_checksum = hashlib.file_digest(existing, "sha256").hexdigest()
        if not expected:
            raise ValueError("Local file exists without a recorded checksum; inspect it first")
        if local_checksum != expected:
            raise ValueError("Local checksum differs from manifest; inspect the file")
        item["local_path"] = str(destination.relative_to(DATA_DIR))
        item["status"] = "downloaded"
        item.pop("last_error", None)
        if not refresh:
            return "present"

    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
            temporary = output.name
            request = Request(url, headers={"User-Agent": USER_AGENT, "Referer": PAGE_ROOT})
            with urlopen(request, timeout=90) as response:
                if not _allowed_url(response.geturl()):
                    raise ValueError("PDF redirect left approved domains")
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if content_type != "application/pdf":
                    raise ValueError(f"Expected application/pdf, got {content_type or 'unknown'}")
                digest = hashlib.sha256()
                size = 0
                first = True
                while block := response.read(128 * 1024):
                    if first and not block.startswith(b"%PDF-"):
                        raise ValueError("Response does not start with PDF signature")
                    first = False
                    size += len(block)
                    if size > MAX_PDF_BYTES:
                        raise ValueError(f"PDF exceeds {MAX_PDF_BYTES} bytes")
                    digest.update(block)
                    output.write(block)
        if size == 0:
            raise ValueError("Empty PDF response")
        checksum = digest.hexdigest()
        if expected and checksum != expected:
            raise ValueError(
                f"Remote PDF changed (expected {expected}, got {checksum}); "
                "keep the old file and register a new version"
            )
        if destination.is_file():
            return "present"
        os.replace(temporary, destination)
        temporary = None
        item.update(
            local_path=str(destination.relative_to(DATA_DIR)),
            checksum_sha256=checksum,
            retrieved_at=_now(),
            bytes=size,
            status="downloaded",
        )
        item.pop("last_error", None)
        return "downloaded"
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def download(years: tuple[int, ...], limit: int | None, refresh: bool) -> int:
    if not MANIFEST.is_file():
        raise ValueError(f"Run discover first to create {MANIFEST}")
    payload = _load_manifest()
    selected = [
        item for item in payload["documents"]
        if item.get("archive_year") in years and item.get("listed", True)
    ]
    if not selected:
        raise ValueError("No documents for selected years; run discover first")
    attempted = 0
    errors = 0
    for item in selected:
        if limit is not None and attempted >= limit:
            break
        attempted += 1
        destination = RAW_DIR / str(item["archive_year"]) / f"{item['doc_id']}.pdf"
        try:
            result = _download_pdf(item, destination, refresh=refresh)
            _write_manifest(payload)
            print(f"{result:10} {item['doc_id']}: {destination}", flush=True)
        except (OSError, ValueError) as exc:
            item["last_error"] = str(exc)[:500]
            if item.get("status") != "downloaded":
                item["status"] = "error"
            _write_manifest(payload)
            print(f"error      {item['doc_id']}: {exc}", flush=True)
            errors += 1
        time.sleep(0.3)
    print(f"Attempted {attempted}; errors {errors}; manifest {MANIFEST}")
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    subparsers = parser.add_subparsers(dest="action", required=True)
    for action in ("discover", "download"):
        command = subparsers.add_parser(action)
        command.add_argument(
            "--year", type=int, action="append", choices=YEARS,
            help="Archive year to process; repeat for multiple years (default: all)",
        )
        if action == "discover":
            command.add_argument(
                "--browser", action="store_true",
                help="Open the year page in installed Google Chrome using Playwright",
            )
            command.add_argument(
                "--headed", action="store_true",
                help="Show the Chrome window (requires --browser and a desktop session)",
            )
            command.add_argument(
                "--html-file", type=Path,
                help="Read a year page saved in the browser as HTML Only (requires one --year)",
            )
        else:
            command.add_argument("--limit", type=int, help="Process only the first N selected entries")
            command.add_argument("--refresh", action="store_true", help="Recheck remote PDF bytes")
    args = parser.parse_args()
    years = tuple(dict.fromkeys(args.year or YEARS))
    if args.action == "discover":
        if args.browser and args.html_file is not None:
            parser.error("--browser and --html-file cannot be used together")
        if args.headed and not args.browser:
            parser.error("--headed requires --browser")
        if args.html_file is not None and len(years) != 1:
            parser.error("--html-file requires exactly one --year")
        return discover(years, args.html_file, browser=args.browser, headed=args.headed)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    return download(years, args.limit, args.refresh)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise SystemExit(f"Sales-policy collection failed: {exc}") from exc
