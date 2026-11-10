"""Nhập bảng đã duyệt, tạo/phát hành snapshot tool; không tự đoán số liệu PDF.

python -m scripts.ingest_tool_data --bundle reviewed.yaml --reviewed-by Cuong
python -m scripts.ingest_tool_data --manifest ../../data/team-4.1/manifest/manuals.yaml \
    --reviewed-by Cuong --snapshot --activate --reason 'Đã kiểm tra nguồn và index'
"""

import argparse
import sys
from pathlib import Path

import yaml
from sqlalchemy.exc import SQLAlchemyError

from scripts.scape.inputs import load_manifest
from src.core.config import get_settings
from src.domain.structured import ReviewedBundle
from src.domain.tools import ToolFailure
from src.ingestion.wiring import make_chunker
from src.review.service import ReviewService
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.tool_data import ToolDataStore
from src.tools.catalog import read_catalog


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--bundle", type=Path)
    source.add_argument("--manifest", type=Path)
    parser.add_argument("--reviewed-by", required=True)
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--activate", action="store_true")
    parser.add_argument("--reason", default="")
    parser.add_argument("--bm25-only", action="store_true")
    parser.add_argument("--allow-synthetic", action="store_true")
    args = parser.parse_args(argv)
    if not (args.bundle or args.manifest or args.snapshot):
        parser.error("Cần --bundle/--manifest hoặc --snapshot")
    if args.activate and (not args.snapshot or not args.reason.strip()):
        parser.error("--activate cần --snapshot và --reason")
    settings = get_settings()
    if not settings.database_url:
        parser.error("Cần DATABASE_URL")
    engine = make_engine(settings.database_url)
    try:
        store = ToolDataStore(make_session_factory(engine))
        if args.bundle:
            payload = yaml.safe_load(args.bundle.read_text(encoding="utf-8"))
            bundle = ReviewedBundle.model_validate(payload)
            if bundle.reviewed_by != args.reviewed_by:
                raise ValueError("reviewed_by trong bundle khác người xác nhận CLI")
            print(store.import_bundle(bundle, allow_synthetic=args.allow_synthetic))
        elif args.manifest:
            for doc in load_manifest(args.manifest):
                if store.registered(doc.doc_id):
                    print(f"{doc.doc_id}: đã đăng ký, giữ nguyên batch bảng hiện có")
                    continue
                bundle = ReviewedBundle(
                    doc_id=doc.doc_id,
                    checksum_sha256=doc.checksum_sha256,
                    doc_family=doc.doc_id,
                    reviewed_by=args.reviewed_by,
                    extractor_version="manifest-registration-v1",
                )
                print(store.import_bundle(bundle))
        if args.snapshot:
            catalog, catalog_hash = read_catalog(settings.data_dir / "manifest" / "vehicles.yaml")
            snapshot_id = store.create_snapshot(
                catalog,
                catalog_hash,
                make_chunker(settings).config_hash(),
                None if args.bm25_only else settings.embedding_model,
            )
            print(snapshot_id)
            if args.activate:
                print(
                    ReviewService(store).activate_snapshot(
                        snapshot_id,
                        "admin:" + args.reviewed_by,
                        args.reason,
                    )
                )
    except SQLAlchemyError:
        print(
            "Không ghi được tool data; kiểm tra kết nối/migration (không in credentials)",
            file=sys.stderr,
        )
        return 1
    except (ValueError, OSError, yaml.YAMLError, ToolFailure) as exc:
        print(f"Tool data: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
