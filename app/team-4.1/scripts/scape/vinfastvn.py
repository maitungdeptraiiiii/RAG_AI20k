"""CLI: cào trang xe trên vinfastvn.vn thành các mục nội dung có cấu trúc.

Chạy từ app/team-4.1:
    python -m scripts.scrape vinfastvn --list-urls
    python -m scripts.scrape vinfastvn                         # Tự lấy danh sách rồi cào
    python -m scripts.scrape vinfastvn https://vinfastvn.vn/vinfast-vf-9/
    python -m scripts.scrape vinfastvn URL1 URL2 --out path/output

Kiểm tra robots.txt trước khi tải và nghỉ giữa các trang. Script lấy phần chữ, bảng giá,
chương trình khuyến mại, màu xe, bảng và ảnh gốc trong mọi mục nội dung (chưa OCR).
Site này không phải kênh chính thức của VinFast; giá và thông số phải đối chiếu trước khi dùng.
HTML/ảnh nguồn nằm trong raw/vinfastvn/; Markdown/JSON trích xuất nằm trong processed/vinfastvn/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

import yaml

from scripts.scape.common.catalog import SourceEntry, write_source_manifest
from scripts.scape.inputs import load_source_entries
from src.core.config import get_settings
from src.ingestion.export import _atomic_write
from src.tools.catalog import read_catalog, resolve_model

SITE = "https://vinfastvn.vn"
PRODUCTS_API = f"{SITE}/wp-json/wc/store/v1/products"
USER_AGENT = "Team4.1-Scraper/1.0"
TIMEOUT = 30
DELAY_SECONDS = 2
MIN_PARAGRAPH_CHARS = 80
MAX_IMAGE_BYTES = 25_000_000

SECTIONS = {
    "Tổng Quan": "tong_quan",
    "Ngoại Thất": "ngoai_that",
    "Nội Thất": "noi_that",
    "An Toàn": "an_toan",
    "Vận Hành": "van_hanh",
    "Thông Số": "thong_so",
    "Hình Ảnh": "hinh_anh",
}
SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "form", "select"}
BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "br", "table"}
CAPTION = re.compile(r"^(Hình ảnh xe|Sản phẩm xe ô tô|Nội thất xe ô tô)", re.I)
SALES = re.compile(
    r"hotline|liên hệ ngay|nhận báo giá|bảng giá trên là|tính phí lăn bánh|tính lãi trả góp",
    re.I,
)


def _expand_table(rows: list[list[tuple[str, int, int]]]) -> list[list[str]]:
    """Trải ô gộp để giữ đúng cột phiên bản và nhãn thông số khi xuất Markdown."""
    result: list[list[str]] = []
    pending: dict[int, tuple[str, int]] = {}
    for index, row in enumerate(rows):
        cells = {column: text for column, (text, _) in pending.items()}
        pending = {column: (text, left - 1) for column, (text, left) in pending.items() if left > 1}
        column = 0
        for text, rowspan, colspan in row:
            while column in cells:
                column += 1
            rowspan = rowspan or len(rows) - index
            for _ in range(colspan):
                cells[column] = text
                if rowspan > 1:
                    pending[column] = text, rowspan - 1
                column += 1
        if cells:
            result.append([cells.get(column, "") for column in range(max(cells) + 1)])
    return result


def _markdown_table(rows: list[list[str]]) -> str:
    width = max(map(len, rows))
    lines = []
    for row in rows:
        cells = [cell.replace("|", r"\|") for cell in row] + [""] * (width - len(row))
        lines.append("| " + " | ".join(cells) + " |")
    lines.insert(1, "| " + " | ".join(["---"] * width) + " |")
    return "\n".join(lines)


def image_url(value: str) -> str:
    url = urljoin(SITE + "/", value)
    parts = urlsplit(url)
    if value and parts.scheme in {"http", "https"} and parts.hostname:
        return url
    return ""


def image_candidates(attrs: dict) -> list[str]:
    """Giữ URL ảnh gốc, lazy-load và mọi kích thước srcset để đối chiếu."""
    candidates = [attrs.get("data-large_image")]
    for key in ("data-srcset", "srcset"):
        variants = []
        for part in (attrs.get(key) or "").split(","):
            fields = part.split()
            if fields:
                size = re.search(r"[\d.]+", fields[1]) if len(fields) > 1 else None
                variants.append((float(size[0]) if size else 0, fields[0]))
        candidates.extend(url for _, url in sorted(variants, reverse=True))
    candidates.extend(attrs.get(key) for key in ("data-src", "src"))
    return list(dict.fromkeys(url for value in candidates if value and (url := image_url(value))))


class CarPage(HTMLParser):
    """Gom nội dung theo mục, khuyến mại và bảng thông số trong vùng sản phẩm."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sections: dict[str, dict] = {
            key: {"paragraphs": [], "images": [], "tables": []} for key in SECTIONS.values()
        }
        self.prices: list[list[str]] = []
        self.price_notes: list[str] = []
        self._price_notes_pending = False
        self.promotions: list[str] = []
        self.promotion_tables: list[list[list[str]]] = []
        self.colors: list[dict] = []
        self.color_groups: dict[str, str] = {}
        self.gallery: list[str] = []
        self.images: dict[str, dict] = {}
        self.tables_html: list[dict] = []
        self._table_markup: list[str] = []
        self._gallery_depth = 0
        self._color_gallery_depth = 0
        self._color_images: list[str] = []
        self._color_group_depth = 0
        self._color_group = ""
        self._color_title_depth = 0
        self._image_link = ""
        self.current: str | None = None
        self._section_depth = 0
        self._calculator_depth = 0
        self._promo_depth = 0
        self._skip = 0
        self._table = 0
        self._table_section: str | None = None
        self._table_rows: list[list[tuple[str, int, int]]] = []
        self._text: list[str] = []
        self._heading: str | None = None
        self._cell: list[str] | None = None
        self._cell_span = (1, 1)
        self._row: list[tuple[str, int, int]] | None = None

    def _image(self, url: str, context: str, attrs: dict | None = None) -> None:
        if not url:
            return
        attrs = attrs or {}
        record = self.images.setdefault(
            url,
            {
                "source_uri": url,
                "alt": attrs.get("alt") or "",
                "contexts": [],
                "variants": [],
                "status": "not_downloaded",
            },
        )
        if context not in record["contexts"]:
            record["contexts"].append(context)
        for candidate in image_candidates(attrs):
            if candidate not in record["variants"]:
                record["variants"].append(candidate)
        if not record["alt"]:
            record["alt"] = attrs.get("alt") or ""

    def _flush(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self._text)).strip()
        self._text = []
        if not text:
            return
        if self._color_title_depth:
            self.color_groups[self._color_group] = text
        elif self._promo_depth:
            plain = text.lstrip("📞☎ ").casefold()
            if (
                not self._heading
                and not self._table
                and not plain.startswith(("liên hệ ngay", "đặt cọc ngay"))
                and not re.fullmatch(r"[\d\s.+()-]+", text)
                and text not in self.promotions
            ):
                self.promotions.append(text)
        elif self._heading == "h2":
            section = next(
                (
                    key
                    for title, key in SECTIONS.items()
                    if text.casefold().startswith(title.casefold())
                ),
                None,
            )
            if section is not None or not self._section_depth:
                self.current = section
            elif self.current and self._keep(text):
                paragraphs = self.sections[self.current]["paragraphs"]
                if text not in paragraphs:
                    paragraphs.append(text)
        elif self._price_notes_pending and not self._table and not self._heading:
            if re.match(r"^(?:Giá (?:trên|xe)|\(\*\)\s*Mức giá)", text, re.I):
                if text not in self.price_notes:
                    self.price_notes.append(text)
            else:
                self._price_notes_pending = False
        elif self.current and not self._table and self._keep(text):
            paragraphs = self.sections[self.current]["paragraphs"]
            if text not in paragraphs:
                paragraphs.append(text)

    def _keep(self, text: str) -> bool:
        if CAPTION.match(text) or SALES.match(text):
            return False
        return (
            self._section_depth > 0
            or self.current == "thong_so"
            or self._heading is not None
            or len(text) >= MIN_PARAGRAPH_CHARS
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._calculator_depth:
            if tag == "div":
                self._calculator_depth += 1
            return
        if self._skip:
            if tag in SKIP_TAGS:
                self._skip += 1
            return
        if tag in SKIP_TAGS:
            self._flush()
            self._skip = 1
            return
        if tag in BLOCK_TAGS:
            if self._cell is not None:
                self._cell.append(" ")
            self._flush()
        if tag == "table" and not self._table:
            self._table_markup = [self.get_starttag_text()]
        elif self._table:
            self._table_markup.append(self.get_starttag_text())
        found = dict(attrs)
        if tag == "div":
            classes = (found.get("class") or "").split()
            for attribute, marker in (
                ("_gallery_depth", "woocommerce-product-gallery__wrapper"),
                ("_color_gallery_depth", "custom-mau-xe-gallery"),
                ("_color_group_depth", "mau-xe-group"),
                ("_color_title_depth", "mau-xe-title"),
            ):
                depth = getattr(self, attribute)
                if depth or marker in classes:
                    setattr(self, attribute, depth + 1)
            if "mau-xe-group" in classes:
                self._color_group = "advanced" if "mau-xe-group-advanced" in classes else "basic"
            if "automotive_longvietweb" in classes:
                self._calculator_depth = 1
                return
            if self._section_depth:
                self._section_depth += 1
            elif "the-content-box" in classes and found.get("id") in self.sections:
                self.current = found["id"]
                self._section_depth = 1
            if self._promo_depth:
                self._promo_depth += 1
            elif "product-khuyen-mai-container" in classes:
                self._promo_depth = 1
        if tag == "button" and "mau-xe-button" in (found.get("class") or "").split():
            color = re.search(
                r"background-color\s*:\s*(#[\da-fA-F]{3,8})", found.get("style") or ""
            )
            index = found.get("data-index") or ""
            swatch = image_url(found.get("data-advanced-color") or "")
            self.colors.append(
                {
                    "group": self._color_group,
                    "index": int(index) if index.isdigit() else None,
                    "label": found.get("title") or found.get("aria-label") or "",
                    "hex": color[1] if color else None,
                    "code": found.get("data-color-code") or found.get("data-code"),
                    "swatch_uri": swatch or None,
                }
            )
            self._image(swatch, "colors")
        if tag == "a":
            href = image_url(found.get("href") or "")
            if re.search(r"\.(?:jpe?g|png|webp|gif|avif|svg)(?:[?#]|$)", href, re.I):
                self._image_link = href
        if tag in {"h1", "h2", "h3", "h4"}:
            self._price_notes_pending = False
            self._heading = tag
        elif tag == "table":
            self._table += 1
            if self._table == 1:
                self._table_section = "promotions" if self._promo_depth else self.current
                self._table_rows = []
        elif tag == "tr" and self._table == 1:
            self._row = []
        elif tag in {"td", "th"} and self._table == 1:
            self._cell = []
            self._cell_span = (
                max(0, int(found.get("rowspan") or "1")),
                max(1, int(found.get("colspan") or "1")),
            )
        elif tag in {"img", "source"} and (
            self.current or self._gallery_depth or self._color_gallery_depth or self._promo_depth
        ):
            if "emoji" in (found.get("class") or "").split():
                return
            candidates = image_candidates(found)
            url = self._image_link or (candidates[0] if candidates else "")
            if not url:
                return
            context = "promotions" if self._promo_depth else self.current or "gallery"
            self._image(url, context, found)
            if self.current and url not in self.sections[self.current]["images"]:
                self.sections[self.current]["images"].append(url)
            if self._gallery_depth or self._color_gallery_depth:
                if url not in self.gallery:
                    self.gallery.append(url)
                if self._color_gallery_depth and tag == "img":
                    self._color_images.append(url)

    def handle_endtag(self, tag: str) -> None:
        if self._calculator_depth:
            if tag == "div":
                self._calculator_depth -= 1
            return
        if self._skip:
            if tag in SKIP_TAGS:
                self._skip -= 1
            return
        if self._table:
            self._table_markup.append(f"</{tag}>")
        if tag in BLOCK_TAGS:
            if self._cell is not None:
                self._cell.append(" ")
            self._flush()
        if tag == "div":
            for attribute in (
                "_gallery_depth",
                "_color_gallery_depth",
                "_color_group_depth",
                "_color_title_depth",
            ):
                if getattr(self, attribute):
                    setattr(self, attribute, getattr(self, attribute) - 1)
            if self._section_depth:
                self._section_depth -= 1
                if not self._section_depth:
                    self.current = None
            if self._promo_depth:
                self._promo_depth -= 1
        if tag == "a":
            self._image_link = ""
        if tag == self._heading:
            self._heading = None
        elif tag == "table" and self._table:
            if self._table == 1:
                self.tables_html.append(
                    {
                        "section": self._table_section or "prices",
                        "html": "".join(self._table_markup),
                    }
                )
            if self._table == 1 and self._table_section and self._table_rows:
                target = (
                    self.promotion_tables
                    if self._table_section == "promotions"
                    else self.sections[self._table_section]["tables"]
                )
                target.append(_expand_table(self._table_rows))
            self._table -= 1
        elif tag in {"td", "th"} and self._cell is not None and self._row is not None:
            text = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._row.append((text, *self._cell_span))
            self._cell = None
        elif tag == "tr" and self._row:
            row = [cell[0] for cell in self._row]
            if self._table_section:
                self._table_rows.append(self._row)
            elif len(row) == 3 and re.search(r"VND|VNĐ|₫|\bđ\b", row[1], re.I):
                self.prices.append(row)
                self._price_notes_pending = True
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._skip or self._calculator_depth:
            return
        if self._table:
            self._table_markup.append(escape(data))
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
        or parts.username is not None
        or parts.password is not None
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


def discover_urls(robots: RobotFileParser) -> list[str]:
    """Lấy permalink sản phẩm từ WooCommerce Store API, đọc đủ các trang."""
    urls: list[str] = []
    page, total_pages = 1, 1
    while page <= total_pages:
        url = f"{PRODUCTS_API}?per_page=100&page={page}"
        if not robots.can_fetch(USER_AGENT, url):
            raise ValueError(f"robots.txt không cho phép {url}")
        if page > 1:
            time.sleep(DELAY_SECONDS)
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=TIMEOUT) as response:
            products = json.loads(response.read())
            total_pages = int(response.headers.get("X-WP-TotalPages", "0"))
        if not isinstance(products, list) or total_pages < page:
            raise ValueError("API sản phẩm không trả danh sách hoặc thiếu tổng số trang hợp lệ")
        for product in products:
            if not isinstance(product, dict) or not isinstance(product.get("permalink"), str):
                raise ValueError("API sản phẩm có mục thiếu permalink hợp lệ")
            slug = page_slug(product["permalink"])
            urls.append(f"{SITE}/{slug}/")
        page += 1
    if not urls:
        raise ValueError("không tìm thấy URL xe nào từ API sản phẩm")
    return list(dict.fromkeys(urls))


def parse_page(url: str, raw: bytes) -> dict:
    html = raw.decode("utf-8")
    parser = CarPage()
    parser.feed(html)
    parser.close()
    parser._flush()
    for color in parser.colors:
        index = color["index"]
        color["image_uri"] = (
            parser._color_images[index]
            if index is not None and index < len(parser._color_images)
            else None
        )
        color["group_label"] = parser.color_groups.get(color["group"], "")
        if color["image_uri"]:
            parser._image(color["image_uri"], "colors")
    if not (
        parser.prices
        or parser.promotions
        or parser.promotion_tables
        or parser.colors
        or parser.images
        or any(any(section.values()) for section in parser.sections.values())
    ):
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
        "promotions": parser.promotions,
        "promotion_tables": parser.promotion_tables,
        "tables_html": parser.tables_html,
        "colors": parser.colors,
        "gallery": parser.gallery,
        "images": list(parser.images.values()),
        "price_notes": parser.price_notes,
        "prices": [
            {"version": name, "list_price": listed, "promo_price": promo}
            for name, listed, promo in parser.prices
        ],
        "sections": parser.sections,
    }


def to_markdown(page: dict) -> str:
    titles = {key: title for title, key in SECTIONS.items()}
    lines = [f"# {page['title']}", "", f"Nguồn: {page['source_uri']}"]
    if page["prices"]:
        rows = [["Phiên bản", "Giá niêm yết", "Giá ưu đãi"]] + [
            [price["version"], price["list_price"], price["promo_price"]]
            for price in page["prices"]
        ]
        lines += ["", "## Bảng giá", "", _markdown_table(rows)]
        if page["price_notes"]:
            lines += ["", "\n\n".join(page["price_notes"])]
    if page["promotions"]:
        lines += ["", "## Chương trình khuyến mại", ""]
        lines += [f"- {item}" for item in page["promotions"]]
    for table in page.get("promotion_tables", []):
        lines += ["", _markdown_table(table)]
    if page.get("colors"):
        lines += ["", "## Màu xe", ""]
        rows = [["Nhóm", "Nhãn nguồn", "Mã màu", "Màu hiển thị", "Ảnh xe", "Ảnh mẫu màu"]]
        rows += [
            [
                color["group_label"],
                color["label"],
                color["code"] or "",
                color["hex"] or "",
                color["image_uri"] or "",
                color["swatch_uri"] or "",
            ]
            for color in page["colors"]
        ]
        lines.append(_markdown_table(rows))
    for key, section in page["sections"].items():
        images = section["images"]
        if section["paragraphs"] or section["tables"] or images:
            lines += ["", f"## {titles[key]}"]
            if section["paragraphs"]:
                lines += ["", "\n\n".join(section["paragraphs"])]
            for table in section["tables"]:
                lines += ["", _markdown_table(table)]
            if images:
                lines += ["", "Ảnh từ nguồn (chưa OCR):", ""]
                lines += [
                    f"![{'Thông số kỹ thuật' if key == 'thong_so' else titles[key]} {index}]({url})"
                    for index, url in enumerate(images, 1)
                ]
    if page.get("gallery"):
        lines += ["", "## Gallery ảnh xe", ""]
        lines += [f"![Ảnh xe {index}]({url})" for index, url in enumerate(page["gallery"], 1)]
    promotion_images = [
        im["source_uri"] for im in page.get("images", []) if "promotions" in im["contexts"]
    ]
    if promotion_images:
        lines += ["", "## Ảnh khuyến mại", ""]
        lines += [f"![Khuyến mại]({url})" for url in promotion_images]
    return "\n".join(lines) + "\n"


def download_images(page: dict, raw_dir: Path, slug: str, robots: RobotFileParser) -> int:
    """Tải một bản ảnh gốc cho mỗi URL; lưu checksum và lỗi để không báo đủ giả."""
    failures = 0
    for index, record in enumerate(page["images"], start=1):
        url = record["source_uri"]
        suffix = Path(urlsplit(url).path).suffix.lower()
        if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".svg"}:
            suffix = ".img"
        relative = Path("images") / slug / (hashlib.sha256(url.encode()).hexdigest()[:20] + suffix)
        destination = raw_dir / relative
        try:
            if urlsplit(url).hostname == urlsplit(SITE).hostname and not robots.can_fetch(
                USER_AGENT, url
            ):
                raise ValueError("robots.txt không cho phép tải ảnh")
            if destination.is_file() and destination.stat().st_size:
                content = destination.read_bytes()
                record["status"] = "present"
            else:
                time.sleep(0.2)
                request = Request(quote(url, safe=":/?=&%"), headers={"User-Agent": USER_AGENT})
                with urlopen(request, timeout=TIMEOUT) as response:
                    mime = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                    if not mime.startswith("image/"):
                        raise ValueError("URL ảnh không trả về nội dung image/*")
                    content = response.read(MAX_IMAGE_BYTES + 1)
                if not content or len(content) > MAX_IMAGE_BYTES:
                    raise ValueError("Ảnh rỗng hoặc vượt giới hạn 25 MB")
                destination.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write(destination, content)
                record["content_type"] = mime
                record["status"] = "downloaded"
            record.update(
                {
                    "local_path": relative.as_posix(),
                    "bytes": len(content),
                    "checksum_sha256": hashlib.sha256(content).hexdigest(),
                }
            )
        except (OSError, ValueError) as exc:
            record.update({"status": "error", "error": str(exc)})
            failures += 1
        if index % 10 == 0 or index == len(page["images"]):
            print(f"  Ảnh {index}/{len(page['images'])}, lỗi: {failures}", flush=True)
    return failures


def register_document(data_dir: Path, page: dict, markdown: str) -> SourceEntry:
    """Register an ingestion-shaped candidate; source eligibility is decided by prepare_ingest."""
    path = data_dir / "manifest/vinfastvn.yaml"
    payload = yaml.safe_load(path.read_text()) if path.exists() else {"sources": []}
    if not isinstance(payload, dict) or set(payload) != {"sources"}:
        raise ValueError("vinfastvn.yaml must contain a sources list")
    sources = load_source_entries(path) if path.exists() else []
    identity = "vinfastvn-" + page_slug(page["source_uri"])
    previous = next((doc for doc in sources if doc.doc_id == identity), None)
    fields = (
        previous.model_dump(mode="json")
        if previous
        else {
            "doc_id": identity,
            "format": "markdown",
            "doc_type": "vehicle_profile",
            "license_note": "Nguồn phân phối vinfastvn.vn; ứng viên để đối chiếu, "
            "chưa duyệt vào corpus trả lời.",
        }
    )
    if previous is None and (data_dir / "manifest/vehicles.yaml").is_file():
        catalog, _ = read_catalog(data_dir / "manifest/vehicles.yaml")
        model = resolve_model(
            page_slug(page["source_uri"]).removeprefix("vinfast-").replace("-", " "), catalog
        )
        if model:
            fields.update(
                model=model,
                vehicle_group=next(row["group"] for row in catalog if row["model"] == model),
            )
    document = SourceEntry.model_validate(
        fields
        | {
            "title": page["title"] or page_slug(page["source_uri"]),
            "source_uri": page["source_uri"],
            "retrieved_at": page["retrieved_at"],
            "checksum_sha256": hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
        }
    )
    updated = [doc.model_dump(mode="json") for doc in sources if doc.doc_id != identity]
    updated.append(document.model_dump(mode="json"))
    write_source_manifest(path, {"sources": sorted(updated, key=lambda row: row["doc_id"])})
    return document


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # Console Windows mặc định không in được tiếng Việt.
    sys.stderr.reconfigure(encoding="utf-8")
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("urls", nargs="*", help="URL xe; bỏ trống để tự lấy từ API sản phẩm")
    parser.add_argument(
        "--list-urls",
        action="store_true",
        help="Chỉ xuất danh sách URL xe, không tải từng trang xe",
    )
    parser.add_argument(
        "--out", type=Path, help="Thư mục processed; mặc định DATA_DIR/processed/vinfastvn"
    )
    parser.add_argument("--data-dir", type=Path, help="Ghi đè DATA_DIR cho cả raw và processed")
    parser.add_argument(
        "--skip-images", action="store_true", help="Chỉ lưu URL ảnh, bỏ qua tải file ảnh"
    )
    args = parser.parse_args(argv)
    data_dir = args.data_dir or settings.data_dir
    args.out = args.out or data_dir / "processed" / "vinfastvn"
    if args.list_urls and args.urls:
        parser.error("--list-urls tự lấy URL từ API, không dùng cùng URL nhập tay")

    try:
        slugs = [page_slug(url) for url in args.urls]
        robots = load_robots()
        urls = args.urls or discover_urls(robots)
        if not args.urls:
            slugs = [page_slug(url) for url in urls]
    except (OSError, URLError, ValueError) as e:
        print(f"không thể bắt đầu cào: {e}", file=sys.stderr)
        return 1

    if not args.urls:
        args.out.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            args.out / "car_urls.json", json.dumps(urls, ensure_ascii=False, indent=2) + "\n"
        )
    if args.list_urls:
        print(json.dumps(urls, ensure_ascii=False, indent=2))
        return 0

    raw_dir = data_dir / "raw" / "vinfastvn"
    raw_dir.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    report = {
        "started_at": datetime.now().astimezone().isoformat(),
        "url_count": len(urls),
        "completed": 0,
        "failed": 0,
        "partial": 0,
        "pages": [],
    }
    for index, (url, slug) in enumerate(zip(urls, slugs, strict=True)):
        if index or not args.urls:
            time.sleep(DELAY_SECONDS)
        try:
            if not robots.can_fetch(USER_AGENT, url):
                raise ValueError(f"robots.txt không cho phép {url}")
            raw = fetch(url)
            page = parse_page(url, raw)
        except (OSError, URLError, ValueError) as e:
            print(f"không cào được {url}: {e}; tiếp tục xe khác", file=sys.stderr)
            report["failed"] += 1
            report["pages"].append({"url": url, "slug": slug, "status": "error", "error": str(e)})
            _atomic_write(
                args.out / "crawl-report.json",
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            )
            continue
        output = args.out / slug
        output.mkdir(parents=True, exist_ok=True)
        _atomic_write(raw_dir / f"vinfastvn-{slug}.html", raw)
        _atomic_write(
            raw_dir / f"vinfastvn-{slug}.meta.json",
            json.dumps(
                {
                    "source_uri": page["source_uri"],
                    "retrieved_at": page["retrieved_at"],
                    "checksum_sha256": page["checksum_sha256"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
        print(f"{slug}: đã đọc trang, {len(page['images'])} URL ảnh", flush=True)
        image_errors = 0 if args.skip_images else download_images(page, raw_dir, slug, robots)
        markdown = to_markdown(page)
        markdown_path = output / "sections.md"
        _atomic_write(output / "sections.json", json.dumps(page, ensure_ascii=False, indent=2))
        _atomic_write(markdown_path, markdown)
        register_document(data_dir, page, markdown)
        counts = {key: len(item["paragraphs"]) for key, item in page["sections"].items()}
        images = len(page["images"])
        tables = len(page["tables_html"])
        missing = [key for key, item in page["sections"].items() if not any(item.values())]
        report["partial" if image_errors else "completed"] += 1
        report["pages"].append(
            {
                "slug": slug,
                "url": url,
                "status": "partial" if image_errors else "complete",
                "paragraphs": sum(counts.values()),
                "tables": tables,
                "prices": len(page["prices"]),
                "promotions": len(page["promotions"]),
                "colors": len(page["colors"]),
                "images": images,
                "images_saved": sum(
                    image["status"] in {"downloaded", "present"} for image in page["images"]
                ),
                "image_errors": image_errors,
                "images_skipped": args.skip_images,
                "missing_sections": missing,
            }
        )
        _atomic_write(
            args.out / "crawl-report.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        )
        print(
            f"{slug}: {counts}, {len(page['prices'])} phiên bản, "
            f"{len(page['promotions'])} dòng khuyến mại, "
            f"{tables} bảng, {len(page['colors'])} màu, {images} ảnh, "
            f"{image_errors} lỗi tải ảnh"
        )
        print(f"Markdown: {markdown_path}")
    print(f"Báo cáo: {args.out / 'crawl-report.json'}")
    return int(bool(report["failed"] or report["partial"]))


if __name__ == "__main__":
    raise SystemExit(main())
