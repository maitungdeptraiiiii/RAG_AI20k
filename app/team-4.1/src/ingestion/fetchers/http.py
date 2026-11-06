"""Download a manifest source atomically, verifying its expected checksum."""

import hashlib
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from src.domain.documents import Document
from src.ingestion.errors import IngestionError


def fetch_source(
    document: Document, destination: Path, *, timeout: float = 30, max_bytes: int = 100_000_000
) -> Path:
    url = urlsplit(document.source_uri)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
        raise IngestionError("Manifest download requires a public HTTP(S) source_uri")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
            temporary = output.name
            digest = hashlib.sha256()
            size = 0
            headers = {"User-Agent": "Team4.1-Ingestion/1.0"}
            if url.hostname == "om.vinfastauto.com":
                headers = {
                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
                    "Referer": "https://om.vinfastauto.com/",
                }
            request = Request(document.source_uri, headers=headers)
            with urlopen(request, timeout=timeout) as response:
                if urlsplit(response.geturl()).scheme not in {"http", "https"}:
                    raise IngestionError("Download redirected to a non-HTTP(S) URL")
                while block := response.read(64 * 1024):
                    size += len(block)
                    if size > max_bytes:
                        raise IngestionError("Source exceeds download size limit")
                    digest.update(block)
                    output.write(block)
            if not size or digest.hexdigest() != document.checksum_sha256:
                raise IngestionError(f"Downloaded checksum mismatch for {document.doc_id}")
        os.replace(temporary, destination)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return destination
