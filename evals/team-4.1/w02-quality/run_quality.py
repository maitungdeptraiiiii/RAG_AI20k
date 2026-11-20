"""Chạy các bước kiểm tra thật của pipeline trên 15 bộ cài lỗi, ghi findings.jsonl.

Không sửa code pipeline, không gọi API trả phí (describe_figures=False, không embed).
Ghi vào database riêng `QUALITY_DATABASE_URL` (bắt buộc, khác DATABASE_URL đang dùng);
mỗi bộ chạy trên DB đã làm trống.

Các bước, đúng thứ tự như khi nạp thật:
1. `load_source_entries`: đọc manifest (bắt checksum trùng trong một manifest).
2. `prepare_ingest.inspect_document`: file thiếu, sai checksum, PDF cần OCR, lỗi parse, cảnh báo.
3. `IngestionPipeline.ingest` với các mục `ready`: xung đột identity/metadata khi ghi DB,
   cờ chú giải hình (`callout_issues`).

Chạy từ app/team-4.1:
    QUALITY_DATABASE_URL=postgresql+psycopg://…/carassist_quality \
        python ../../evals/team-4.1/w02-quality/run_quality.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[3] / "app" / "team-4.1"
sys.path.insert(0, str(APP))

from sqlalchemy import text  # noqa: E402

from scripts.prepare_ingest import inspect_document  # noqa: E402
from scripts.scape.inputs import load_source_entries  # noqa: E402
from src.core.config import get_settings, load_ingestion_config  # noqa: E402
from src.domain.errors import DocumentConflictError, MetadataConflictError  # noqa: E402
from src.ingestion.errors import IngestionError  # noqa: E402
from src.ingestion.wiring import build_ingestion  # noqa: E402
from src.storage.db import make_engine, make_session_factory  # noqa: E402
from src.storage.repositories.documents import PostgresDocumentStore  # noqa: E402

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
DATA = HERE.parents[2] / "data" / "team-4.1"
# Bộ chép nguyên một tài liệu thật: lỗi hình đã có sẵn trong bản gốc không tính cho lỗi cài vào
BASELINE = {
    "q10": ("vinfast-vf6-2026-manual-vi", "fx-q10"),
    "q13": ("vinfast-vf3-2026-manual-vi", "fx-q13"),
}

# Kết quả của bước kiểm tra → mã lỗi trong labels.jsonl
STATUS_CODES = {
    "missing_file": "source.missing",
    "checksum_mismatch": "source.checksum_mismatch",
    "parse_error": "parse.error",
}
FIGURE_CODES = {
    "badge_order_mismatch": "figure.legend_mismatch",
    "label_without_legend": "figure.legend_missing",
}


def finding(fid: str, code: str, stage: str, detail: str) -> dict:
    return {"fixture_id": fid, "issue_code": code, "stage": stage, "detail": detail[:300]}


def source_figure_issues(fid: str) -> set[tuple[str, str]]:
    """(tên hình, mã lỗi) của bản gốc, chạy cùng bộ kiểm tra hình, không ghi DB."""
    if fid not in BASELINE:
        return set()
    from src.core.config import FigureConfig
    from src.domain.documents import Document
    from src.ingestion.figures import FigureProcessor

    import tempfile

    source_id, _ = BASELINE[fid]
    path = DATA / "processed/manuals/html" / f"{source_id}.html"
    # Bộ kiểm tra hình chép ảnh ra output_dir: dùng thư mục tạm, xóa sau khi đọc cờ
    scratch = tempfile.TemporaryDirectory()
    processor = FigureProcessor(
        config=FigureConfig(enabled=True),
        template="",
        describer=None,
        store=None,
        output_dir=Path(scratch.name),
    )
    document = Document(
        doc_id=source_id,
        title=source_id,
        source_uri="baseline",
        format="html",
        doc_type="manual",
        checksum_sha256="0" * 64,
        retrieved_at="2026-11-12T00:00:00+07:00",
    )
    with scratch:
        return {
            (figure.figure_id.split("#", 1)[1], FIGURE_CODES[key])
            for figure in processor._html_figures(path, document)
            for issue in figure.callout_issues
            if (key := issue.split(":", 1)[0]) in FIGURE_CODES
        }


def reset(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE documents CASCADE"))


def run_fixture(fid: str, settings, parser_config, store) -> list[dict]:
    root = FIXTURES / fid
    out: list[dict] = []
    baseline = source_figure_issues(fid)
    pre_existing: list[str] = []
    for manifest in sorted(root.glob("manifest-*.yaml")):
        # 1. Đọc manifest
        try:
            entries = load_source_entries(manifest)
        except ValueError as exc:
            code = "source.duplicate" if "Duplicate checksum" in str(exc) else "manifest.invalid"
            out.append(finding(fid, code, "load_source_entries", str(exc)))
            continue
        for entry in entries:
            # 2. Kiểm tra trước khi nạp
            row, document = inspect_document(entry, root, "fixtures", parser_config)
            status = row["status"]
            if status == "needs_ocr":
                markdown = "Markdown" in (row.get("error") or "")
                code = "text.empty" if markdown else "pdf.needs_ocr"
                out.append(finding(fid, code, "inspect_document", row.get("error") or status))
            elif status == "parse_error" and "no usable text" in (row.get("error") or "").lower():
                # Markdown rỗng bị chặn nhưng xếp là parse_error (khác PDF: needs_ocr)
                out.append(finding(fid, "text.empty", "inspect_document", row["error"]))
            elif status in STATUS_CODES:
                detail = f"{status}: {row.get('error') or ''}"
                out.append(finding(fid, STATUS_CODES[status], "inspect_document", detail))
            for warning in row["warnings"]:
                if "NUL" in warning:
                    out.append(finding(fid, "text.nul", "inspect_document", warning))
            if status != "ready" or document is None:
                continue
            # 3. Nạp vào DB riêng
            path = root / row["path"]
            pipeline = build_ingestion(settings, store, lambda s: None)
            try:
                pipeline.ingest(path, document, describe_figures=False)
            except MetadataConflictError as exc:
                identity = "identity" in str(exc).lower() or "doc_id" in exc.changes
                code = "store.identity_conflict" if identity else "store.metadata_conflict"
                out.append(finding(fid, code, "store.write", str(exc)))
                continue
            except DocumentConflictError as exc:
                out.append(finding(fid, "store.conflict", "store.write", str(exc)))
                continue
            except IngestionError as exc:
                out.append(finding(fid, "parse.error", "pipeline.ingest", str(exc)))
                continue
            for figure in store.list_figures([document.doc_id]):
                codes = {
                    FIGURE_CODES[key]
                    for issue in figure.callout_issues
                    if (key := issue.split(":", 1)[0]) in FIGURE_CODES
                }
                name = figure.figure_id.split("#", 1)[1]
                for code in sorted(codes):
                    if (name, code) in baseline:
                        pre_existing.append(f"{name}: {code}")
                        continue
                    out.append(finding(fid, code, "figures", f"{figure.figure_id}: {code}"))
    # Mỗi mã lỗi tính một lần cho một bộ; giữ chi tiết mọi hình bị cờ
    unique: dict[str, dict] = {}
    for f in out:
        if f["issue_code"] in unique:
            unique[f["issue_code"]]["detail"] += "; " + f["detail"]
        else:
            unique[f["issue_code"]] = f
    if pre_existing:
        print(f"  {fid}: bỏ {len(pre_existing)} cờ hình có sẵn trong bản gốc: {pre_existing}")
        PRE_EXISTING[fid] = pre_existing
    return list(unique.values())


PRE_EXISTING: dict[str, list[str]] = {}


def main() -> int:
    url = os.environ.get("QUALITY_DATABASE_URL")
    if not url:
        raise SystemExit("Đặt QUALITY_DATABASE_URL tới database riêng cho phép đo")
    if url == get_settings().database_url:
        raise SystemExit("QUALITY_DATABASE_URL trùng DATABASE_URL đang dùng; dùng database khác")
    env = {**os.environ, "DATABASE_URL": url}
    subprocess.run(["alembic", "upgrade", "head"], cwd=APP, env=env, check=True)
    os.environ["DATABASE_URL"] = url
    # Pipeline ghi ảnh hình vào DATA_DIR/processed/figures: dùng thư mục tạm, không đụng data thật
    import tempfile

    scratch = tempfile.TemporaryDirectory()
    os.environ["DATA_DIR"] = scratch.name
    get_settings.cache_clear()
    settings = get_settings()
    parser_config = load_ingestion_config(settings.config_path, "none")
    engine = make_engine(url)
    store = PostgresDocumentStore(make_session_factory(engine))
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", str(APP / "src"), str(APP / "scripts")],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    findings = []
    for root in sorted(p for p in FIXTURES.iterdir() if p.is_dir()):
        reset(engine)
        found = run_fixture(root.name, settings, parser_config, store)
        print(root.name, [f["issue_code"] for f in found] or "-")
        findings += found
    reset(engine)
    (HERE / "findings.jsonl").write_text(
        "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in findings), encoding="utf-8"
    )
    (HERE / "run-config.json").write_text(
        json.dumps(
            {
                "commit": commit + ("-dirty" if dirty else ""),
                "chunk_config_hash": build_ingestion(settings, store, lambda s: None)
                .chunker.config_hash(),
                "describe_figures": False,
                "pre_existing_figure_flags": PRE_EXISTING,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    scratch.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
