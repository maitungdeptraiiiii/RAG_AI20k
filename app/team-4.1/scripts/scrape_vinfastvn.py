"""CLI: cào trang xe trên vinfastvn.vn thành các mục nội dung có cấu trúc.

Chạy từ app/team-4.1:
    python -m scripts.scrape_vinfastvn https://vinfastvn.vn/vinfast-vf-9/
    python -m scripts.scrape_vinfastvn URL1 URL2 --out path/output

Kiểm tra robots.txt trước khi tải và nghỉ giữa các trang. Script chỉ lấy phần chữ, bảng giá và
link ảnh. Nhiều ảnh là infographic chứa thông số không có trong phần chữ, nên cần đọc riêng.
Site này không phải kênh chính thức của VinFast; giá và thông số phải đối chiếu trước khi dùng.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from src.core.config import get_settings
from src.ingestion.export import _atomic_write

SITE = "https://vinfastvn.vn"
USER_AGENT = "Team4.1-Scraper/1.0"
TIMEOUT = 30
DELAY_SECONDS = 2
MIN_PARAGRAPH_CHARS = 80

SECTIONS = {
    "Tổng Quan": "tong_quan",
    "Ngoại Thất": "ngoai_that",
    "Nội Thất": "noi_that",
    "An Toàn": "an_toan",
    "Vận Hành": "van_hanh",
    "Thông Số": "thong_so",
}
SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "form", "select"}
BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "br", "table"}
CAPTION = re.compile(r"^(Hình ảnh xe|Sản phẩm xe ô tô|Nội thất xe ô tô)", re.I)
SALES = re.compile(
    r"hotline|liên hệ ngay|đặt cọc|nhận báo giá|bảng giá trên là|tính phí lăn bánh|"
    r"tính lãi trả góp|siêu ưu đãi|giảm tối đa",
    re.I,
)


class CarPage(HTMLParser):
    """Gom đoạn văn, ảnh theo mục h2 và các dòng của bảng giá."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sections: dict[str, dict] = {
            key: {"paragraphs": [], "images": []} for key in SECTIONS.values()
        }
        self.prices: list[list[str]] = []
        self.current: str | None = None
        self._skip = 0
        self._table = 0
        self._text: list[str] = []
        self._heading: str | None = None
        self._cell: list[str] | None = None
        self._row: list[str] | None = None

    def _flush(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self._text)).strip()
        self._text = []
        if not text:
            return
        if self._heading == "h2":
            self.current = next(
                (key for title, key in SECTIONS.items() if text.startswith(title)), None
            )
        elif self.current and not self._table and self._keep(text):
            paragraphs = self.sections[self.current]["paragraphs"]
            if text not in paragraphs:
                paragraphs.append(text)

    def _keep(self, text: str) -> bool:
        if CAPTION.match(text) or SALES.search(text):
            return False
        return self._heading is not None or len(text) >= MIN_PARAGRAPH_CHARS

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIP_TAGS:
            self._skip += 1
        if tag in BLOCK_TAGS:
            self._flush()
        if tag in {"h1", "h2", "h3", "h4"}:
            self._heading = tag
        elif tag == "table":
            self._table += 1
        elif tag == "tr":
            self._row = []
        elif tag in {"td", "th"}:
            self._cell = []
        elif tag == "img" and self.current and not self._skip:
            found = dict(attrs)
            url = found.get("data-src") or found.get("src") or ""
            url = SITE + url if url.startswith("/") else url
            section = self.sections[self.current]
            # Đầu mục Tổng quan là banner khuyến mãi, chưa phải ảnh nội dung.
            started = self.current != "tong_quan" or section["paragraphs"]
            if (
                started
                and "/wp-content/uploads/" in url
                and not url.endswith(".svg")
                and url not in section["images"]
            ):
                section["images"].append(url)

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self._flush()
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        if tag == self._heading:
            self._heading = None
        elif tag == "table" and self._table:
            self._table -= 1
        elif tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", " ".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row:
            if len(self._row) == 3 and "VND" in self._row[1]:
                self.prices.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._cell is not None:
            self._cell.append(data)
        self._text.append(data)


def page_slug(url: str) -> str:
    """Kiểm tra URL thuộc site và trả slug trang."""
    parts = urlsplit(url)
    slug = parts.path.strip("/")
    if (
        parts.scheme != "https"
        or parts.hostname != "vinfastvn.vn"
        or not re.fullmatch(r"[a-z0-9-]+", slug)
    ):
        raise ValueError(f"URL không phải trang xe của {SITE}: {url}")
    return slug


def fetch(url: str) -> bytes:
    request = Request(quote(url, safe=":/?=&%"), headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=TIMEOUT) as response:
        return response.read()


def load_robots() -> RobotFileParser:
    robots = RobotFileParser()
    robots.parse(fetch(f"{SITE}/robots.txt").decode("utf-8").splitlines())
    return robots


def parse_page(url: str, raw: bytes) -> dict:
    html = raw.decode("utf-8")
    parser = CarPage()
    parser.feed(html)
    parser.close()
    if not any(section["paragraphs"] for section in parser.sections.values()):
        raise ValueError(f"không thấy mục nội dung nào trong {url}")
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    modified = re.search(r'"dateModified":"([^"]+)"', html)
    return {
        "source_uri": url,
        "title": unescape(title.group(1)).strip() if title else None,
        "page_date_modified": modified.group(1) if modified else None,
        "retrieved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "checksum_sha256": hashlib.sha256(raw).hexdigest(),
        "official_vinfast_domain": False,
        "prices": [
            {"version": name, "list_price": listed, "promo_price": promo}
            for name, listed, promo in parser.prices
        ],
        "sections": parser.sections,
    }


def to_markdown(page: dict) -> str:
    titles = {key: title for title, key in SECTIONS.items()}
    lines = [f"# {page['title']}", "", f"Nguồn: {page['source_uri']}"]
    for key, section in page["sections"].items():
        if section["paragraphs"]:
            lines += ["", f"## {titles[key]}", "", "\n\n".join(section["paragraphs"])]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # Console Windows mặc định không in được tiếng Việt.
    sys.stderr.reconfigure(encoding="utf-8")
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("urls", nargs="+")
    parser.add_argument(
        "--out", type=Path, default=settings.data_dir / "processed" / "vinfast_cars"
    )
    args = parser.parse_args(argv)

    try:
        slugs = [page_slug(url) for url in args.urls]
        robots = load_robots()
    except (OSError, URLError, ValueError) as e:
        print(f"không thể bắt đầu cào: {e}", file=sys.stderr)
        return 1

    raw_dir = settings.data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    for index, (url, slug) in enumerate(zip(args.urls, slugs, strict=True)):
        if not robots.can_fetch(USER_AGENT, url):
            print(f"robots.txt không cho phép {url}; dừng lại", file=sys.stderr)
            return 1
        if index:
            time.sleep(DELAY_SECONDS)
        try:
            raw = fetch(url)
            page = parse_page(url, raw)
        except (OSError, URLError, ValueError) as e:
            print(f"không cào được {url}: {e}; dừng lại", file=sys.stderr)
            return 1
        output = args.out / slug
        output.mkdir(parents=True, exist_ok=True)
        _atomic_write(raw_dir / f"vinfastvn-{slug}.html", raw.decode("utf-8"))
        _atomic_write(output / "sections.json", json.dumps(page, ensure_ascii=False, indent=2))
        _atomic_write(output / "sections.md", to_markdown(page))
        counts = {key: len(item["paragraphs"]) for key, item in page["sections"].items()}
        images = sum(len(item["images"]) for item in page["sections"].values())
        print(f"{slug}: {counts}, {len(page['prices'])} phiên bản, {images} ảnh chưa đọc")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
