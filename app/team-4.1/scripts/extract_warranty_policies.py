"""Extract only warranty-policy pages from locally cached VinFast warranty books.

Run from app/team-4.1 with: python -m scripts.extract_warranty_policies
The page ranges and original PDF checksums live in manifest/warranty_books.yaml.
"""

from __future__ import annotations

import argparse
import hashlib
import unicodedata
from pathlib import Path

import yaml
from pypdf import PdfReader

from scripts.download_sources import _download


REPO_DIR = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_DIR / "data/team-4.1"
DEFAULT_MANIFEST = DATA_DIR / "manifest/warranty_books.yaml"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract(book: dict, raw_dir: Path, derived_dir: Path) -> tuple[Path, str]:
    slug = book["slug"]
    original = raw_dir / "warranty-books" / f"{slug}.pdf"
    if not original.is_file():
        raise FileNotFoundError(f"Missing source PDF: {original}")
    if digest(original) != book["pdf_sha256"]:
        raise ValueError(f"Source PDF checksum mismatch: {slug}")

    reader = PdfReader(original)
    start, end = book["page_start"], book["page_end"]
    if not 1 <= start <= end <= len(reader.pages):
        raise ValueError(f"Invalid policy page range: {slug} {start}-{end}")

    sections = []
    for page_number in range(start, end + 1):
        raw_text = reader.pages[page_number - 1].extract_text() or ""
        text = unicodedata.normalize("NFC", raw_text).strip()
        if len(text) < 100:
            raise ValueError(f"Policy page has too little extractable text: {slug} p{page_number}")
        heading = f"# Chính sách bảo hành {book['model']} — trang PDF {page_number}"
        sections.append(f"{heading}\n\n{text}\n")

    derived_dir.mkdir(parents=True, exist_ok=True)
    output = derived_dir / f"{slug}-warranty-policy-vi.md"
    output.write_text("\n".join(sections), encoding="utf-8")
    return output, digest(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--raw-dir", type=Path, default=DATA_DIR / "raw")
    parser.add_argument("--derived-dir", type=Path, help="Directory for extracted Markdown")
    parser.add_argument("--fetch", action="store_true", help="Download missing original PDFs")
    args = parser.parse_args()
    derived_dir = args.derived_dir or args.raw_dir.parent / "derived" / "warranty-policies"
    payload = yaml.safe_load(args.manifest.read_text(encoding="utf-8"))
    books = payload["books"]
    if len({book["slug"] for book in books}) != len(books):
        raise ValueError("Duplicate warranty-book slug")
    for book in books:
        original = args.raw_dir / "warranty-books" / f"{book['slug']}.pdf"
        if args.fetch and not original.is_file():
            _download(
                {
                    "doc_id": book["slug"],
                    "source_uri": book["url"],
                    "format": "pdf",
                    "checksum_sha256": book["pdf_sha256"],
                },
                original,
            )
        path, checksum = extract(book, args.raw_dir, derived_dir)
        print(f"{book['model']}: {path.name} pages={book['page_start']}-{book['page_end']} sha256={checksum}")


if __name__ == "__main__":
    main()
