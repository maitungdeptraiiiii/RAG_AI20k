"""Discover and download original owner-manual PDFs from VinFast OM API."""

import argparse
import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import yaml

APP_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = APP_DIR.parents[1] / "data/team-4.1"
MANIFEST = DATA_DIR / "manifest/manual_pdfs.yaml"
API_ROOT = "https://omapi.vinfastauto.com/fe/v1"
MAX_PDF_BYTES = 200_000_000
USER_AGENT = "Team4.1-VinFastManualCollector/1.0"
PDF_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://om.vinfastauto.com/",
}


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds")


def _api_json(path: str, params: dict[str, str]) -> dict:
    url = f"{API_ROOT}/{path}?{urlencode(params)}"
    last_error = None
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30) as response:
                if response.geturl().split("?", 1)[0] != url.split("?", 1)[0]:
                    raise ValueError(f"Unexpected API redirect: {url}")
                data = json.loads(response.read(15_000_000))
            if not isinstance(data, dict) or data.get("success") is not True:
                raise ValueError(f"Invalid API response: {url}")
            return data
        except (OSError, ValueError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1 + attempt * 2)
    raise ValueError(f"API request failed: {url}: {last_error}")


def _pdf_url(url: object) -> bool:
    if not isinstance(url, str):
        return False
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.hostname == "om.vinfastauto.com"
        and parsed.username is None
        and parsed.password is None
        and parsed.path.lower().endswith(".pdf")
    )


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _write_manifest(payload: dict) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=MANIFEST.parent, delete=False
        ) as output:
            name = output.name
            output.write("# VinFast OM API survey. Only pdf_url entries are downloaded.\n")
            yaml.safe_dump(payload, output, allow_unicode=True, sort_keys=False, width=1000)
        os.replace(name, MANIFEST)
        name = None
    finally:
        if name:
            Path(name).unlink(missing_ok=True)


def discover() -> int:
    response = _api_json("carModel", {"lang": "vi", "country": "vn"})
    groups = response.get("data", {}).get("models")
    if not isinstance(groups, dict):
        raise ValueError("carModel response has no models")
    old = {}
    if MANIFEST.exists():
        previous = yaml.safe_load(MANIFEST.read_text(encoding="utf-8")) or {}
        old = {
            (item["model_code"], str(item["year"])): item
            for item in previous.get("manuals", [])
        }
    manuals = []
    for category, models in groups.items():
        for model in models:
            for year in model.get("versions", []):
                code = str(model["model_code"])
                # The website uses model_name as the carModel query value.
                # model_code is only the display label in the selector.
                api_name = str(model["model_name"])
                year = str(year)
                params = {"carModel": api_name, "version": year, "lang": "vi", "country": "vn", "content": "chapter"}
                menu_url = f"{API_ROOT}/menu?{urlencode(params)}"
                item = {
                    "model_name": model["model_name"],
                    "model_code": code,
                    "category": category,
                    "year": year,
                    "menu_api_url": menu_url,
                }
                try:
                    menu = _api_json("menu", params)
                    primary = menu.get("pdf")
                    downloads = menu.get("downloads") or []
                    links = [d.get("href") for d in downloads if isinstance(d, dict)] if isinstance(downloads, list) else []
                    candidates = [url for url in [primary, *links] if _pdf_url(url)]
                    item["pdf_url"] = candidates[0] if candidates else None
                    item["other_pdf_urls"] = list(dict.fromkeys(url for url in candidates[1:] if url != item["pdf_url"]))
                    item["status"] = "pdf" if item["pdf_url"] else ("html_only" if menu.get("data") else "no_content")
                    prior = old.get((code, year))
                    if prior and prior.get("pdf_url") == item["pdf_url"]:
                        for field in ("local_path", "checksum_sha256", "retrieved_at", "bytes"):
                            if prior.get(field) is not None:
                                item[field] = prior[field]
                except ValueError as exc:
                    item["status"] = "error"
                    item["error"] = str(exc)
                manuals.append(item)
                print(f"{item['status']:9} {model['model_name']} {year}", flush=True)
                time.sleep(0.2)
    payload = {"source_page": "https://om.vinfastauto.com/vi_vn/", "surveyed_at": _now(), "manuals": manuals}
    _write_manifest(payload)
    summary = {status: sum(x["status"] == status for x in manuals) for status in ("pdf", "html_only", "no_content", "error")}
    print(f"Saved {MANIFEST}: {len(manuals)} model-year entries, {summary}")
    return 1 if summary["error"] else 0


def _download(item: dict, path: Path) -> None:
    url = item["pdf_url"]
    if not _pdf_url(url):
        raise ValueError(f"Rejected PDF URL: {url}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    digest = hashlib.sha256()
    size = 0
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temp = output.name
            with urlopen(Request(url, headers=PDF_HEADERS), timeout=90) as response:
                if not _pdf_url(response.geturl()):
                    raise ValueError(f"PDF redirect left official OM host: {url}")
                if response.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/pdf":
                    raise ValueError(f"Non-PDF response: {url}")
                while block := response.read(128 * 1024):
                    size += len(block)
                    if size > MAX_PDF_BYTES:
                        raise ValueError(f"PDF exceeds {MAX_PDF_BYTES} bytes: {url}")
                    digest.update(block)
                    output.write(block)
        with open(temp, "rb") as downloaded:
            if downloaded.read(5) != b"%PDF-":
                raise ValueError(f"Invalid PDF header: {url}")
        checksum = digest.hexdigest()
        if item.get("checksum_sha256") and checksum != item["checksum_sha256"]:
            raise ValueError(f"PDF changed for {item['model_name']} {item['year']}; review before replacing")
        os.replace(temp, path)
        temp = None
        item.update(local_path=str(path.relative_to(DATA_DIR)), checksum_sha256=checksum, retrieved_at=_now(), bytes=size)
    finally:
        if temp:
            Path(temp).unlink(missing_ok=True)


def download() -> int:
    if not MANIFEST.exists():
        raise ValueError("Run discover first to create manifest/manual_pdfs.yaml")
    payload = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("manuals"), list):
        raise ValueError("Invalid manual_pdfs.yaml")
    errors = 0
    for item in payload["manuals"]:
        if item.get("status") != "pdf":
            continue
        filename = f"{_slug(item['model_code'])}-{item['year']}-{hashlib.sha256(item['model_code'].encode()).hexdigest()[:8]}.pdf"
        path = DATA_DIR / "raw/manuals" / filename
        if path.is_file() and item.get("checksum_sha256"):
            with path.open("rb") as existing:
                local_checksum = hashlib.file_digest(existing, "sha256").hexdigest()
            if local_checksum == item["checksum_sha256"]:
                print(f"present    {item['model_name']} {item['year']}: {path}", flush=True)
                continue
            print(f"error      {item['model_name']} {item['year']}: local checksum differs", flush=True)
            errors += 1
            continue
        try:
            _download(item, path)
            _write_manifest(payload)
            print(f"downloaded {item['model_name']} {item['year']}: {path} sha256={item['checksum_sha256']}", flush=True)
        except (OSError, ValueError) as exc:
            print(f"error      {item['model_name']} {item['year']}: {exc}", flush=True)
            errors += 1
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("discover", "download"))
    args = parser.parse_args()
    return discover() if args.action == "discover" else download()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise SystemExit(f"Manual PDF collection failed: {exc}") from exc
