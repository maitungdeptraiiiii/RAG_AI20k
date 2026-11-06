"""Download source PDFs and locate derived Markdown using sources.yaml."""

import argparse
import hashlib
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import yaml

from src.domain.documents import Document

APP_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = APP_DIR.parents[1]
DEFAULT_MANIFEST = REPO_DIR / "data/team-4.1/manifest/sources.yaml"
DEFAULT_DATA_DIR = REPO_DIR / "data/team-4.1"
MAX_BYTES = 100_000_000
DOC_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SUFFIXES = {"pdf": ".pdf", "markdown": ".md"}


def _local_path(data_dir: Path, source: dict) -> Path:
    doc_id = source["doc_id"]
    file_format = source["format"]
    if file_format == "pdf" and source.get("doc_type") == "spec_sheet":
        return data_dir / "raw" / "brochures" / f"{doc_id}.pdf"
    if file_format == "pdf" and source.get("doc_type") == "manual":
        return data_dir / "raw" / "manuals" / f"{doc_id}.pdf"
    if file_format == "markdown" and source.get("doc_type") == "warranty_policy":
        return data_dir / "derived" / "warranty-policies" / f"{doc_id}.md"
    if file_format == "markdown" and source.get("doc_type") == "manual":
        return data_dir / "derived" / "manuals" / f"{doc_id}.md"
    return data_dir / "raw" / f"{doc_id}{SUFFIXES[file_format]}"


def _allowed_url(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    if host == "vinfastauto.com" or host.endswith(".vinfastauto.com"):
        return True
    return host == "storage.googleapis.com" and parsed.path.startswith("/vinfast-data-01/")


def _download(source: dict, destination: Path) -> tuple[str, str]:
    url = source.get("source_uri")
    if not isinstance(url, str) or not _allowed_url(url):
        raise ValueError(f"{source.get('doc_id')}: source_uri is not an approved VinFast URL")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    digest = hashlib.sha256()
    size = 0
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
            temporary = output.name
            headers = {"User-Agent": "Team4.1-SourceDownloader/1.0"}
            if urlsplit(url).hostname == "om.vinfastauto.com":
                headers = {
                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
                    "Referer": "https://om.vinfastauto.com/",
                }
            request = Request(url, headers=headers)
            with urlopen(request, timeout=45) as response:
                final_url = response.geturl()
                if not _allowed_url(final_url):
                    raise ValueError(f"{source['doc_id']}: redirect left the approved domains")
                while block := response.read(64 * 1024):
                    size += len(block)
                    if size > MAX_BYTES:
                        raise ValueError(f"{source['doc_id']}: file exceeds {MAX_BYTES} bytes")
                    digest.update(block)
                    output.write(block)

        if size == 0:
            raise ValueError(f"{source['doc_id']}: downloaded file is empty")
        if source["format"] == "pdf":
            with Path(temporary).open("rb") as downloaded:
                if downloaded.read(5) != b"%PDF-":
                    raise ValueError(f"{source['doc_id']}: response is not a PDF")
        else:
            Path(temporary).read_text(encoding="utf-8")

        checksum = digest.hexdigest()
        expected = source.get("checksum_sha256")
        if expected and expected != checksum:
            raise ValueError(
                f"{source['doc_id']}: checksum changed (expected {expected}, got {checksum}); "
                "use a new doc_id for a new document version"
            )
        os.replace(temporary, destination)
        temporary = None
        retrieved_at = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds")
        return checksum, retrieved_at
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def _write_manifest(path: Path, payload: dict) -> None:
    current = path.read_text(encoding="utf-8").splitlines(keepends=True)
    header_lines = []
    for line in current:
        if line.lstrip().startswith("sources:"):
            break
        if line.startswith("#") or not line.strip():
            header_lines.append(line)
        else:
            header_lines = []
            break
    if not header_lines:
        header_lines = [
            "# Source manifest; checksum_sha256 and retrieved_at are populated by downloader.\n"
        ]
    rendered = yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=1000)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            temporary = output.name
            output.writelines(header_lines)
            output.write(rendered)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download official VinFast sources and populate checksum metadata"
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest_path = args.manifest if args.manifest.is_absolute() else APP_DIR / args.manifest
    data_dir = args.data_dir if args.data_dir.is_absolute() else APP_DIR / args.data_dir
    payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("sources"), list):
        raise ValueError("Manifest must contain a sources list")
    if not payload["sources"]:
        raise ValueError("Manifest sources list is empty")

    seen_ids: set[str] = set()
    for source in payload["sources"]:
        if not isinstance(source, dict):
            raise ValueError("Each source must be a mapping")
        doc_id = source.get("doc_id")
        if not isinstance(doc_id, str) or not DOC_ID_RE.fullmatch(doc_id) or len(doc_id) > 80:
            raise ValueError(f"Invalid doc_id: {doc_id!r}")
        if doc_id in seen_ids:
            raise ValueError(f"Duplicate doc_id: {doc_id}")
        seen_ids.add(doc_id)
        file_format = source.get("format")
        if file_format not in SUFFIXES:
            raise ValueError(f"{doc_id}: format must be pdf or markdown")

        local_path = _local_path(data_dir, source)
        expected = source.get("checksum_sha256")
        if local_path.is_file() and expected and source.get("retrieved_at"):
            local_digest = hashlib.sha256(local_path.read_bytes()).hexdigest()
            if local_digest == expected:
                Document.model_validate(source)
                print(f"present {doc_id}: {local_path} sha256={local_digest}")
                continue
            raise ValueError(
                f"{doc_id}: cached file checksum differs from manifest; "
                "inspect the file or use a new doc_id for a new version"
            )
        source_uri = source.get("source_uri")
        if (
            file_format == "markdown"
            and isinstance(source_uri, str)
            and urlsplit(source_uri).path.lower().endswith(".pdf")
        ):
            raise ValueError(
                f"{doc_id}: Markdown trích từ PDF chưa có trong derived/warranty-policies/; "
                "chạy scripts.extract_warranty_policies sau khi có PDF gốc"
            )
        if file_format == "markdown" and source.get("doc_type") == "manual":
            raise ValueError(
                f"{doc_id}: Markdown trích từ API chưa có trong derived/manuals/; "
                "chạy scripts.collect_manual_html trước khi tải nguồn"
            )
        checksum, retrieved_at = _download(source, local_path)
        source["checksum_sha256"] = checksum
        source["retrieved_at"] = retrieved_at
        Document.model_validate(source)
        _write_manifest(manifest_path, payload)
        print(f"downloaded {doc_id}: {local_path} sha256={checksum} retrieved_at={retrieved_at}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise SystemExit(f"Download failed: {exc}") from exc
