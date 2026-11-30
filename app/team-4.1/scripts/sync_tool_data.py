"""Đồng bộ bảng dữ kiện cho tool từ dữ liệu đã commit vào DB local, rồi phát hành snapshot.

Chạy từ app/team-4.1 (sau `alembic upgrade head`; mỗi người tự chạy trên Postgres của mình):
    python -m scripts.sync_tool_data
    python -m scripts.sync_tool_data --no-activate      # chỉ tạo snapshot candidate

Thứ tự:
1. Đăng ký văn bản thuế phí (manifest/fee_regulations.yaml) vào documents, không chunk;
   thiếu raw/fees/<doc_id>.pdf thì tải từ source_uri (chỉ nguồn nhà nước), checksum phải khớp.
2. Giá, phiên bản, màu, khuyến mại từ trang vinfastvn (như ingest_tool_data --vinfastvn).
3. Thông số: sinh bundle từ HDSD HTML + reviewed/specs/fixes.yaml vào raw/specs (extract_specs)
   rồi nạp; bundle phí đã duyệt trong reviewed/fees. Bỏ bundle reviewed_by "chua-duyet".
4. Tạo snapshot với chunk config + embedding model của snapshot đang active: cập nhật bảng
   dữ kiện không đòi ingest lại corpus. Chưa có snapshot active thì dùng cấu hình hiện tại.
Chạy lại không tạo trùng: batch trùng nội dung được giữ nguyên.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from scripts import extract_specs
from scripts.extract_specs import PENDING_REVIEWER
from scripts.ingest_tool_data import vinfastvn_bundle
from scripts.scape.common.http import download_source
from scripts.scape.common.paths import source_path
from scripts.scape.inputs import load_manifest
from src.core.config import get_settings
from src.domain.structured import ReviewedBundle
from src.domain.tools import ToolFailure
from src.ingestion.validate import checksum_file
from src.ingestion.wiring import make_chunker
from src.review.service import ReviewService
from src.storage import tool_models as tm
from src.storage.db import make_engine, make_session_factory
from src.storage.repositories.tool_data import ToolDataStore, official_uri
from src.tools.catalog import read_catalog

ACTOR = "sync_tool_data"


def register_fee_sources(store: ToolDataStore, data_dir: Path) -> None:
    for doc in load_manifest(data_dir / "manifest" / "fee_regulations.yaml"):
        path = source_path(data_dir / "raw", doc)
        if not path.is_file():
            try:
                download_source(
                    doc.source_uri,
                    path,
                    expected_checksum=doc.checksum_sha256,
                    file_format=doc.format,
                    allowed_url=lambda uri: official_uri(uri, government=True),
                )
            except OSError as exc:  # vd. moc.gov.vn thiếu chứng chỉ trung gian, proxy công ty
                raise ValueError(
                    f"{doc.doc_id}: không tải được ({exc}); tải bằng trình duyệt từ "
                    f"{doc.source_uri} rồi lưu vào {path}"
                ) from exc
            print(f"{doc.doc_id}: đã tải {path.name}")
        if checksum_file(path) != doc.checksum_sha256:
            raise ValueError(f"{doc.doc_id}: checksum {path} khác manifest")
        state = "đăng ký mới" if store.register_tool_source(doc) else "đã có"
        print(f"{doc.doc_id}: {state}")


def import_vinfastvn(store: ToolDataStore, data_dir: Path) -> None:
    root = data_dir / "processed" / "vinfastvn"
    for doc in load_manifest(data_dir / "manifest" / "vinfastvn.yaml"):
        page_path = root / doc.doc_id.removeprefix("vinfastvn-") / "sections.json"
        if doc.model is None or not page_path.is_file():
            print(f"{doc.doc_id}: bỏ qua, chưa resolve mẫu xe hoặc thiếu {page_path}")
            continue
        page = json.loads(page_path.read_text(encoding="utf-8"))
        bundle = vinfastvn_bundle(doc, page, data_dir)
        print(f"{doc.doc_id}: {len(bundle.prices)} giá → {store.import_bundle(bundle)}")


def import_bundles(store: ToolDataStore, data_dir: Path) -> None:
    specs = extract_specs.run(extract_specs.manual_manifests(data_dir), data_dir)
    fees = [
        ReviewedBundle.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted((data_dir / "reviewed" / "fees").glob("*.yaml"))
    ]
    for bundle in specs + fees:
        if bundle.reviewed_by == PENDING_REVIEWER:
            print(f"{bundle.doc_id}: bỏ qua, chưa duyệt")
            continue
        rows = len(bundle.specs) + len(bundle.fee_rules)
        print(f"{bundle.doc_id}: {rows} dòng → {store.import_bundle(bundle)}")


def serving_config(store: ToolDataStore, settings) -> tuple[str, str | None]:
    with store.sessions() as session:
        active = session.execute(
            select(tm.snapshots.c.chunk_config_hash, tm.snapshots.c.embedding_model).where(
                tm.snapshots.c.status == "active"
            )
        ).first()
    if active is None:
        return make_chunker(settings).config_hash(), settings.embedding_model
    return active.chunk_config_hash, active.embedding_model


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-activate", action="store_true", help="Chỉ tạo snapshot candidate")
    args = parser.parse_args(argv)
    settings = get_settings()
    if not settings.database_url:
        parser.error("Cần DATABASE_URL")
    data_dir = settings.data_dir
    engine = make_engine(settings.database_url)
    try:
        store = ToolDataStore(make_session_factory(engine))
        register_fee_sources(store, data_dir)
        import_vinfastvn(store, data_dir)
        import_bundles(store, data_dir)
        catalog, catalog_hash = read_catalog(data_dir / "manifest" / "vehicles.yaml")
        chunk_config_hash, embedding_model = serving_config(store, settings)
        snapshot_id = store.create_snapshot(
            catalog, catalog_hash, chunk_config_hash, embedding_model
        )
        print(f"snapshot {snapshot_id} (chunk config {chunk_config_hash[:8]})")
        if not args.no_activate:
            ReviewService(store).activate_snapshot(
                snapshot_id, "admin:" + ACTOR, "Đồng bộ bảng dữ kiện từ dữ liệu đã commit"
            )
            print(f"đã kích hoạt {snapshot_id}")
    except SQLAlchemyError:
        print(
            "Không ghi được tool data; kiểm tra kết nối/migration (không in credentials)",
            file=sys.stderr,
        )
        return 1
    except (ValueError, OSError, yaml.YAMLError, ValidationError, ToolFailure) as exc:
        print(f"Đồng bộ tool data: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
