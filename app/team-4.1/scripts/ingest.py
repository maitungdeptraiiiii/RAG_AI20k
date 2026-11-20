"""Run from the app directory: python -m scripts.ingest --help."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml
from dotenv import dotenv_values
from sqlalchemy.exc import SQLAlchemyError

from scripts.scape.inputs import load_local_inputs
from src.core.config import Settings
from src.core.errors import AppError
from src.domain.documents import Document
from src.generation.llm.openai_compat import make_llm
from src.ingestion.export import export_snapshot
from src.ingestion.validate import SUPPORTED_SUFFIXES, checksum_file
from src.ingestion.wiring import build_ingestion, make_chunker
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.documents import PostgresDocumentStore

APP_DIR = Path(__file__).resolve().parents[1]


def _app_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else APP_DIR / path


def _upload_document(path: Path, metadata_path: Path) -> Document:
    metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError("Metadata file must contain an object")
    suffix_format = {
        suffix: fmt for fmt, suffixes in SUPPORTED_SUFFIXES.items() for suffix in suffixes
    }
    if path.suffix.lower() not in suffix_format:
        raise ValueError("Week 1 supports PDF and Markdown only")
    checksum = checksum_file(path)
    defaults = {
        "doc_id": f"upload-{checksum[:12]}",
        "title": path.stem,
        "source_uri": f"upload://{path.name}",
        "format": suffix_format[path.suffix.lower()],
        "checksum_sha256": checksum,
        "retrieved_at": datetime.now(UTC),
    }
    return Document.model_validate(defaults | metadata)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ingest PDF/Markdown and describe figures; does not build retrieval indexes"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--manifest", type=Path, help="YAML manifest with complete Document entries")
    mode.add_argument("--file", type=Path, help="Local PDF/Markdown, paired with --metadata")
    mode.add_argument("--export-only", action="store_true", help="Export the existing DB corpus")
    parser.add_argument("--metadata", type=Path, help="YAML/JSON Document metadata for --file")
    parser.add_argument(
        "--update-metadata",
        action="store_true",
        help="Apply metadata corrections to existing documents and all their chunk configs",
    )
    parser.add_argument(
        "--skip-figures",
        action="store_true",
        help="Không gọi VLM mô tả hình cho lượt này (giữ chunk config hash); ghi lại lựa chọn này "
        "trong manifest để ingest lại cho cùng kết quả",
    )
    parser.add_argument("--env-file", type=Path, default=APP_DIR / ".env")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument(
        "--reviewed-ocr",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Use pinned reviewed OCR pages; also enabled by REVIEWED_OCR=1 in .env",
    )
    return parser


def run(args: argparse.Namespace) -> int:
    if bool(args.file) != bool(args.metadata):
        raise ValueError("--file and --metadata must be supplied together")
    if args.update_metadata and args.export_only:
        raise ValueError("--update-metadata requires --file or --manifest")
    environment = dict(dotenv_values(_app_path(args.env_file))) | dict(os.environ)
    database_url = environment.get("DATABASE_URL")
    if not database_url:
        raise ValueError("Set DATABASE_URL or add it to .env")
    config_path = _app_path(args.config or environment.get("CONFIG_PATH") or "configs/base.yaml")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("ingestion"), dict):
        raise ValueError("Config must contain an ingestion mapping")
    data_dir = _app_path(args.data_dir or environment.get("DATA_DIR") or "../../data/team-4.1")
    if args.manifest:
        inputs = load_local_inputs(_app_path(args.manifest), data_dir)
        if not inputs:
            raise ValueError(
                "Manifest is empty or has no downloaded sources; "
                "run the collector or use --file with --metadata"
            )
    elif args.file:
        path = _app_path(args.file)
        inputs = [(path, _upload_document(path, _app_path(args.metadata)))]
    else:
        inputs = []
    engine = make_engine(database_url)
    try:
        store = PostgresDocumentStore(make_session_factory(engine))
        settings = Settings(
            _env_file=_app_path(args.env_file),
            config_path=config_path,
            data_dir=data_dir,
            **(
                {"reviewed_ocr": args.reviewed_ocr}
                if getattr(args, "reviewed_ocr", None) is not None
                else {}
            ),
        )
        chunker = make_chunker(settings)
        # Chỉ dựng pipeline khi có file: --export-only không cần LLM_API_KEY
        pipeline = (
            build_ingestion(settings, store, make_llm, describe_figures=not args.skip_figures)
            if inputs
            else None
        )
        for path, document in inputs:
            result = pipeline.ingest(
                path,
                document,
                update_metadata=args.update_metadata,
                describe_figures=not args.skip_figures,
            )
            print(
                json.dumps(
                    {
                        "doc_id": result.document.doc_id,
                        "status": result.status,
                        "metadata_updated": result.metadata_updated,
                        "num_pages": result.num_pages,
                        "num_chunks": len(result.chunks),
                        "warnings": result.warnings,
                    },
                    ensure_ascii=False,
                )
            )
        documents, chunks = store.read_snapshot(chunk_config_hash=chunker.config_hash())
        snapshot = export_snapshot(documents, chunks, chunker, data_dir / "processed")
        print(
            json.dumps(
                {
                    "snapshot_id": snapshot["snapshot_id"],
                    "num_documents": snapshot["num_documents"],
                    "num_chunks": snapshot["num_chunks"],
                    "output_dir": str(data_dir / "processed"),
                },
                ensure_ascii=False,
            )
        )
    finally:
        engine.dispose()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except SQLAlchemyError:
        # Driver errors can contain credentials and source text; keep CLI output concise.
        print(
            "Database operation failed; check connectivity, migrations and server logs",
            file=sys.stderr,
        )
    except (ValueError, OSError, yaml.YAMLError, AppError) as exc:
        print(f"Ingestion failed: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
