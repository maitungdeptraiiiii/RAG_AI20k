"""Nhập bảng đã duyệt, tạo/phát hành snapshot tool; không tự đoán số liệu PDF.

python -m scripts.ingest_tool_data --bundle reviewed.yaml --reviewed-by Cuong
python -m scripts.ingest_tool_data --manifest ../../data/team-4.1/manifest/manuals.yaml \
    --reviewed-by Cuong --snapshot --activate --reason 'Đã kiểm tra nguồn và index'
python -m scripts.ingest_tool_data --vinfastvn ../../data/team-4.1/manifest/vinfastvn.yaml
    # Giá niêm yết + phiên bản từ trang xe vinfastvn: ghi thẳng, tự tạo và kích hoạt snapshot
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml
from sqlalchemy.exc import SQLAlchemyError

from scripts.scape.inputs import load_manifest
from src.core.config import get_settings
from src.domain.documents import Document
from src.domain.structured import Price, ReviewedBundle, VehicleVersion
from src.domain.tools import ToolFailure
from src.ingestion.wiring import make_chunker
from src.review.service import ReviewService
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.tool_data import ToolDataStore
from src.tools.catalog import name_key, read_catalog

VINFASTVN_EXTRACTOR = "vinfastvn-prices-v1"


def vinfastvn_bundle(doc: Document, page: dict) -> ReviewedBundle:
    """Phiên bản + giá niêm yết từ sections.json; bỏ giá ưu đãi (trang ghi chỉ tham khảo)."""
    notes = " ".join(page.get("price_notes", [])).casefold()
    vat = True if "đã bao gồm vat" in notes else False if "chưa bao gồm vat" in notes else None
    # Trang không ghi ngày hiệu lực: lấy ngày trang cập nhật, thiếu thì ngày thu thập.
    stamp = page.get("page_date_modified") or page["retrieved_at"]
    valid_from = datetime.fromisoformat(stamp).date()
    versions, prices = [], []
    for row in page.get("prices", []):
        name = " ".join(row["version"].split())
        digits = re.sub(r"\D", "", row.get("list_price") or "")
        key = re.sub(r"[^a-z0-9]+", "-", name_key_spaced(name)).strip("-")
        if not digits or not key or key in {v.version_key for v in versions}:
            continue
        locator, quote = f"{doc.source_uri}#prices", f"{name}: {row['list_price']}"
        versions.append(
            VehicleVersion(
                model=doc.model,
                version_key=key,
                version_name=name,
                source_locator=locator,
                source_quote=quote,
            )
        )
        prices.append(
            Price(
                version_key=key,
                list_price_vnd=int(digits),
                vat_included=vat,
                valid_from=valid_from,
                source_locator=locator,
                source_quote=quote,
            )
        )
    return ReviewedBundle(
        doc_id=doc.doc_id,
        checksum_sha256=doc.checksum_sha256,
        doc_family=doc.doc_id,
        reviewed_by="auto:" + VINFASTVN_EXTRACTOR,
        extractor_version=VINFASTVN_EXTRACTOR,
        vehicle_versions=versions,
        prices=prices,
    )


def name_key_spaced(value: str) -> str:
    """name_key nhưng giữ ranh giới từ để tạo version_key dạng a-b-c."""
    return " ".join(name_key(word) for word in value.split())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--bundle", type=Path)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--vinfastvn", type=Path, help="vinfastvn.yaml; nhập giá không qua duyệt")
    parser.add_argument("--reviewed-by")
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--activate", action="store_true")
    parser.add_argument("--reason", default="")
    parser.add_argument("--bm25-only", action="store_true")
    parser.add_argument("--allow-synthetic", action="store_true")
    args = parser.parse_args(argv)
    if not (args.bundle or args.manifest or args.vinfastvn or args.snapshot):
        parser.error("Cần --bundle/--manifest/--vinfastvn hoặc --snapshot")
    if args.vinfastvn:
        args.snapshot, args.activate = True, True
        args.reviewed_by = args.reviewed_by or "auto:" + VINFASTVN_EXTRACTOR
        args.reason = args.reason or "Tự nhập giá vinfastvn, không qua duyệt"
    elif not args.reviewed_by:
        parser.error("Cần --reviewed-by")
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
        elif args.vinfastvn:
            root = settings.data_dir / "processed" / "vinfastvn"
            for doc in load_manifest(args.vinfastvn):
                if doc.model is None:
                    print(f"{doc.doc_id}: bỏ qua, chưa resolve mẫu xe", file=sys.stderr)
                    continue
                page_path = root / doc.doc_id.removeprefix("vinfastvn-") / "sections.json"
                if not page_path.is_file():
                    print(f"{doc.doc_id}: bỏ qua, thiếu {page_path}", file=sys.stderr)
                    continue
                page = json.loads(page_path.read_text(encoding="utf-8"))
                bundle = vinfastvn_bundle(doc, page)
                print(f"{doc.doc_id}: {len(bundle.prices)} giá → {store.import_bundle(bundle)}")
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
