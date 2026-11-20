"""Reviewed import và snapshot bất biến. Tool chỉ đọc tập đã được phát hành."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import bindparam, column, func, literal_column, or_, select, table, text
from sqlalchemy.dialects.postgresql import insert

from src.domain.documents import Chunk, DocType, Document
from src.domain.sources import is_vinfast_url
from src.domain.structured import FACT_MODELS, ReviewedBundle, ToolDataset
from src.domain.tools import ToolFailure
from src.storage import tool_models as tm
from src.storage.models import chunk_embeddings, chunks, documents, locations

# Materialized view (migration 0012): mã tỉnh của nguồn locator → tên tỉnh xuất hiện trong địa chỉ
_provinces = table(
    "location_province_names",
    column("province_id"),
    column("name_key"),
    column("display"),
    column("points"),
)
# Không bind khóa JSON: GROUP BY phải trùng nguyên văn biểu thức trong SELECT
_PROVINCE_ID = literal_column("locations.source_admin_codes ->> 'province_id'")
_MATCH_PROVINCES = text(
    r"""
WITH q AS (SELECT vn_search_key(:area) AS key)
SELECT q.key, p.province_id, p.name_key
FROM q LEFT JOIN location_province_names p ON q.key ~ ('\m' || p.name_key || '\M')
ORDER BY length(p.name_key) DESC NULLS LAST, p.points DESC
"""
)

VEHICLE_FACTS = (
    "vehicle_versions",
    "prices",
    "specs",
    "warranty_rules",
    "warranty_exclusions",
    "maintenance_items",
    "colors",
    "promotions",
    "vehicle_sections",
)


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()


def official_uri(uri: str, *, government: bool = False) -> bool:
    parsed = urlparse(uri)
    host = (parsed.hostname or "").casefold()
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return False
    if government:
        # Văn bản trung ương nằm trên cổng Chính phủ (*.chinhphu.vn), không phải .gov.vn.
        return host.endswith(".gov.vn") or host == "chinhphu.vn" or host.endswith(".chinhphu.vn")
    # vinfastvn.vn (đại lý) được team chấp nhận như nguồn chính thức cho giá và thông số
    return is_vinfast_url(uri) or host == "vinfastvn.vn"


class ToolDataStore:
    def __init__(self, sessions):
        self.sessions = sessions

    def vehicle_facts(self, snapshot_id: str | None = None) -> dict | None:
        """Read only the business facts pinned by a snapshot; never load chunks."""
        with self.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            session.execute(select(func.set_config("statement_timeout", "10000", True)))
            s = tm.snapshots.c
            query = select(s.snapshot_id, s.activated_at, s.catalog)
            query = query.where(
                s.snapshot_id == snapshot_id if snapshot_id else s.status == "active"
            )
            snapshot = session.execute(query).mappings().one_or_none()
            if snapshot is None:
                return None
            batches = select(tm.snapshot_documents.c.batch_id).where(
                tm.snapshot_documents.c.snapshot_id == snapshot["snapshot_id"]
            )
            facts = {
                kind: [
                    dict(row)
                    for row in session.execute(
                        select(tm.FACT_TABLES[kind]).where(
                            tm.FACT_TABLES[kind].c.batch_id.in_(batches)
                        )
                    ).mappings()
                ]
                for kind in VEHICLE_FACTS
            }
            return {"snapshot": dict(snapshot), "facts": facts}

    def import_bundle(self, bundle: ReviewedBundle, *, allow_synthetic: bool = False) -> str:
        payload = bundle.model_dump(mode="json")
        batch_id = "batch-" + digest(payload)[:24]
        with self.sessions.begin() as session:
            doc = (
                session.execute(
                    select(documents).where(documents.c.doc_id == bundle.doc_id).with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if doc is None or doc["checksum_sha256"] != bundle.checksum_sha256:
                raise ValueError("Tài liệu chưa ingest hoặc checksum nguồn không khớp")
            if bundle.source_tier == "synthetic":
                if not allow_synthetic:
                    raise ValueError("Dữ liệu synthetic chỉ được nhập khi bật chế độ kiểm thử")
            elif not official_uri(doc["source_uri"]):
                if not bundle.fee_rules or not official_uri(doc["source_uri"], government=True):
                    raise ValueError("Nguồn không phải HTTPS của hãng hoặc văn bản nhà nước")
            if bundle.fee_rules and bundle.source_tier == "official":
                if not official_uri(doc["source_uri"], government=True):
                    raise ValueError("Quy tắc thuế phí cần nguồn nhà nước")
            if (
                bundle.source_tier == "official"
                and any(getattr(bundle, kind) for kind in FACT_MODELS if kind != "fee_rules")
                and not official_uri(doc["source_uri"])
            ):
                raise ValueError("Dữ liệu xe cần nguồn chính hãng")
            meta = dict(doc)
            meta.update(
                doc_family=bundle.doc_family,
                source_tier=bundle.source_tier,
                effective_date=bundle.valid_from or doc["effective_date"],
            )
            meta = json.loads(json.dumps(meta, default=str))
            created = session.execute(
                insert(tm.fact_batches)
                .values(
                    batch_id=batch_id,
                    doc_id=bundle.doc_id,
                    document_meta=meta,
                    bundle=payload,
                    reviewed_by=bundle.reviewed_by,
                    created_at=datetime.now(UTC),
                )
                .on_conflict_do_nothing()
                .returning(tm.fact_batches.c.batch_id)
            ).scalar_one_or_none()
            if created is None:
                return batch_id
            for kind in FACT_MODELS:
                rows = getattr(bundle, kind)
                values = [
                    row.model_dump(mode="python")
                    | {
                        "row_id": f"{batch_id}#{kind}#{seq:05d}",
                        "batch_id": batch_id,
                        "doc_id": bundle.doc_id,
                    }
                    for seq, row in enumerate(rows)
                ]
                if values:
                    session.execute(insert(tm.FACT_TABLES[kind]), values)
        return batch_id

    def register_tool_source(self, document: Document) -> bool:
        """Đăng ký văn bản nhà nước chỉ làm nguồn cho fee_rules: có dòng documents, không chunk.

        Trả True khi vừa thêm; đã có thì checksum phải khớp (không ghi đè nguồn đã đăng ký).
        """
        if document.doc_type != DocType.FEE_REGULATION:
            raise ValueError("Chỉ đăng ký không chunk cho văn bản fee_regulation")
        if not official_uri(document.source_uri, government=True):
            raise ValueError("Văn bản thuế phí cần nguồn nhà nước")
        with self.sessions.begin() as session:
            created = session.execute(
                insert(documents)
                .values(**document.model_dump())
                .on_conflict_do_nothing(index_elements=[documents.c.doc_id])
                .returning(documents.c.doc_id)
            ).scalar_one_or_none()
            stored = session.execute(
                select(documents.c.checksum_sha256).where(documents.c.doc_id == document.doc_id)
            ).scalar_one()
            if stored != document.checksum_sha256:
                raise ValueError(f"{document.doc_id}: checksum khác bản đã đăng ký")
            return created is not None

    def registered(self, doc_id: str) -> bool:
        with self.sessions() as session:
            return (
                session.execute(
                    select(tm.fact_batches.c.batch_id)
                    .where(tm.fact_batches.c.doc_id == doc_id)
                    .limit(1)
                ).first()
                is not None
            )

    def create_snapshot(
        self,
        catalog: list[dict],
        catalog_hash: str,
        chunk_config_hash: str,
        embedding_model: str | None,
    ) -> str:
        with self.sessions.begin() as session:
            session.execute(select(func.pg_advisory_xact_lock(4106001)))
            batches = (
                session.execute(select(tm.fact_batches).order_by(tm.fact_batches.c.revision))
                .mappings()
                .all()
            )
            latest = {row["doc_id"]: row for row in batches}
            if not latest:
                raise ValueError("Chưa có tài liệu/bảng được duyệt; chạy ingest_tool_data trước")
            ids = sorted(latest)
            available = set(
                session.execute(
                    select(chunks.c.doc_id).where(
                        chunks.c.chunk_config_hash == chunk_config_hash, chunks.c.doc_id.in_(ids)
                    )
                ).scalars()
            )
            # Văn bản thuế phí chỉ cấp fee_rules cho tool, không vào corpus tìm kiếm.
            available |= set(
                session.execute(
                    select(documents.c.doc_id).where(
                        documents.c.doc_type == DocType.FEE_REGULATION.value,
                        documents.c.doc_id.in_(ids),
                    )
                ).scalars()
            )
            if missing := set(ids) - available:
                raise ValueError(
                    f"Nguồn chưa có chunk config yêu cầu: {', '.join(sorted(missing))}"
                )
            # Version và alias phải được ánh xạ rõ ràng, không ghép theo tên file.
            selected = [row["batch_id"] for row in latest.values()]
            versions = (
                session.execute(
                    select(tm.vehicle_versions).where(tm.vehicle_versions.c.batch_id.in_(selected))
                )
                .mappings()
                .all()
            )
            known = {row["version_key"] for row in versions}
            models = {row["model"] for row in catalog}
            if any(row["model"] not in models for row in versions):
                raise ValueError("Phiên bản không thuộc mẫu xe trong catalog")
            version_models, version_lines, line_models = {}, {}, {}
            for row in versions:
                key, model = row["version_key"], row["model"]
                if key in version_models and version_models[key] != model:
                    raise ValueError("version_key ánh xạ tới nhiều mẫu xe")
                version_models[key] = model
                # Một phiên bản thuộc đúng một đời; một đời thuộc đúng một mẫu xe.
                if version_lines.setdefault(key, row["line_key"]) != row["line_key"]:
                    raise ValueError("version_key ánh xạ tới nhiều đời xe")
                if row["line_key"] and line_models.setdefault(row["line_key"], model) != model:
                    raise ValueError("line_key ánh xạ tới nhiều mẫu xe")
            for table in (
                tm.specs,
                tm.warranty_rules,
                tm.warranty_exclusions,
                tm.maintenance_items,
                tm.colors,
                tm.promotions,
                tm.vehicle_sections,
                tm.vehicle_images,
            ):
                rows = session.execute(
                    select(table).where(table.c.batch_id.in_(selected))
                ).mappings()
                for row in rows:
                    if row["model"] not in models:
                        raise ValueError("Dữ liệu không thuộc mẫu xe trong catalog")
                    if (
                        row.get("version_key")
                        and version_models.get(row["version_key"]) != row["model"]
                    ):
                        raise ValueError("Phiên bản không thuộc mẫu xe của thông số")
                    if row.get("line_key") and line_models.get(row["line_key"]) != row["model"]:
                        raise ValueError(f"Đời xe chưa khai báo hoặc khác mẫu: {row['line_key']}")
            for table in (tm.prices, tm.specs, tm.colors, tm.promotions):
                keys = set(
                    session.execute(
                        select(table.c.version_key).where(
                            table.c.batch_id.in_(selected), table.c.version_key.is_not(None)
                        )
                    ).scalars()
                )
                if keys - known:
                    raise ValueError(f"Chưa ánh xạ phiên bản: {', '.join(sorted(keys - known))}")
            identity = {
                "batches": sorted(selected),
                "catalog_hash": catalog_hash,
                "chunk_config_hash": chunk_config_hash,
                "embedding_model": embedding_model,
            }
            frozen_chunks = [
                Chunk.model_validate(dict(r)).model_dump(mode="json")
                for r in session.execute(
                    select(chunks)
                    .where(
                        chunks.c.chunk_config_hash == chunk_config_hash,
                        chunks.c.doc_id.in_(ids),
                    )
                    .order_by(chunks.c.chunk_id)
                ).mappings()
            ]
            identity["chunks_hash"] = digest(frozen_chunks)
            snapshot_id = "tool-snap-" + digest(identity)[:24]
            parent = session.execute(
                select(tm.snapshots.c.snapshot_id).where(tm.snapshots.c.status == "active")
            ).scalar_one_or_none()
            created = session.execute(
                insert(tm.snapshots)
                .values(
                    snapshot_id=snapshot_id,
                    status="candidate",
                    parent_snapshot_id=parent,
                    chunk_config_hash=chunk_config_hash,
                    embedding_model=embedding_model,
                    catalog=catalog,
                    catalog_hash=catalog_hash,
                    created_at=datetime.now(UTC),
                    chunks_payload=frozen_chunks,
                )
                .on_conflict_do_nothing()
                .returning(tm.snapshots.c.snapshot_id)
            ).scalar_one_or_none()
            if created:
                session.execute(
                    insert(tm.snapshot_documents),
                    [
                        {"snapshot_id": snapshot_id, "doc_id": doc_id, "batch_id": row["batch_id"]}
                        for doc_id, row in latest.items()
                    ],
                )
            return snapshot_id

    def dataset(
        self, catalog: list[dict], catalog_hash: str, snapshot_id=None, *, with_chunks=True
    ) -> ToolDataset:
        """`with_chunks=False`: chỉ bảng nghiệp vụ, không nạp chunks_payload (tool bảng không cần;
        agent /agent/chat tìm chunk qua retriever riêng)."""
        with self.sessions.begin() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            session.execute(select(func.set_config("statement_timeout", "10000", True)))
            columns = [c for c in tm.snapshots.c if with_chunks or c.name != "chunks_payload"]
            query = select(*columns)
            query = (
                query.where(tm.snapshots.c.snapshot_id == snapshot_id)
                if snapshot_id
                else (query.where(tm.snapshots.c.status == "active"))
            )
            snapshot = session.execute(query).mappings().one_or_none()
            if snapshot is None:
                return ToolDataset(catalog=catalog, catalog_hash=catalog_hash)
            memberships = (
                session.execute(
                    select(tm.fact_batches)
                    .join(
                        tm.snapshot_documents,
                        tm.snapshot_documents.c.batch_id == tm.fact_batches.c.batch_id,
                    )
                    .where(tm.snapshot_documents.c.snapshot_id == snapshot["snapshot_id"])
                )
                .mappings()
                .all()
            )
            doc_meta = {row["doc_id"]: row["document_meta"] for row in memberships}
            batches = [row["batch_id"] for row in memberships]
            facts = {
                kind: [
                    dict(row)
                    for row in session.execute(
                        select(table).where(table.c.batch_id.in_(batches))
                    ).mappings()
                ]
                for kind, table in tm.FACT_TABLES.items()
            }
            return ToolDataset(
                snapshot_id=snapshot["snapshot_id"],
                chunk_config_hash=snapshot["chunk_config_hash"],
                embedding_model=snapshot["embedding_model"],
                catalog=snapshot["catalog"],
                catalog_hash=snapshot["catalog_hash"],
                documents=doc_meta,
                facts=facts,
                chunks=snapshot["chunks_payload"] if with_chunks else [],
            )

    def _read_locations(self, query, timeout_s):
        with self.sessions.begin() as session:
            session.execute(
                select(
                    func.set_config("statement_timeout", str(max(1, int(timeout_s * 1000))), True)
                )
            )
            return [dict(r) for r in session.execute(query).mappings()]

    def match_provinces(self, area: str, *, timeout_s=10) -> tuple[str, list[dict]]:
        """(khu vực đã chuẩn hóa, các tên tỉnh có trong đó): tên dài khớp trước, rồi tỉnh nhiều
        điểm mang tên đó hơn (tên tỉnh cũ có thể nằm trong địa chỉ của hai mã)."""
        rows = self._read_locations(_MATCH_PROVINCES.bindparams(area=area), timeout_s)
        return (rows[0]["key"] if rows else "") or "", [r for r in rows if r["province_id"]]

    def province_names(self, province_ids: list[str], *, timeout_s=10) -> dict[str, str]:
        """Tên hiển thị của mỗi mã tỉnh: cách viết của tên nhiều điểm nhất."""
        rows = self._read_locations(
            select(_provinces.c.province_id, _provinces.c.display)
            .where(_provinces.c.province_id.in_(province_ids))
            .order_by(_provinces.c.province_id, _provinces.c.points.desc()),
            timeout_s,
        )
        names: dict[str, str] = {}
        for row in rows:
            names.setdefault(row["province_id"], row["display"])
        return names

    def area_anchors(self, term: str | None, province_id: str | None, *, timeout_s=10):
        """Điểm có tên/địa chỉ chứa `term` (nguyên từ, đã chuẩn hóa), gom theo tỉnh: số điểm và
        trung vị tọa độ. `term` None: mọi điểm của tỉnh."""
        province = _PROVINCE_ID
        query = select(
            province.label("province_id"),
            func.count().label("points"),
            func.percentile_cont(0.5).within_group(locations.c.latitude).label("lat"),
            func.percentile_cont(0.5).within_group(locations.c.longitude).label("lng"),
        ).where(locations.c.latitude.is_not(None), province.is_not(None))
        if term:
            pattern = func.concat(r"\m", bindparam("term", term), r"\M")  # Nguyên từ
            query = query.where(locations.c.search_text.op("~")(pattern))
        if province_id:
            query = query.where(province == province_id)
        return self._read_locations(
            query.group_by(province).order_by(func.count().desc()), timeout_s
        )

    def nearby_locations(
        self,
        type_codes: list[str],
        center: tuple[float, float],
        *,
        province_id: str | None = None,
        exclude_charging: tuple[str, ...] = (),
        limit=5,
        timeout_s=10,
    ):
        """Địa điểm của các mã loại, gần `center` nhất, kèm `distance_km` (haversine)."""
        lat, lng = center
        cosine = func.sin(func.radians(lat)) * func.sin(
            func.radians(locations.c.latitude)
        ) + func.cos(func.radians(lat)) * func.cos(func.radians(locations.c.latitude)) * func.cos(
            func.radians(locations.c.longitude - lng)
        )
        distance = 6371.0088 * func.acos(func.greatest(-1.0, func.least(1.0, cosine)))
        status = locations.c.attributes["charging_status"].astext
        query = select(locations, distance.label("distance_km")).where(
            locations.c.type_codes.overlap(type_codes),
            locations.c.latitude.is_not(None),
            locations.c.is_active.is_not(False),
        )
        if exclude_charging:
            query = query.where(or_(status.is_(None), status.not_in(exclude_charging)))
        if province_id:
            query = query.where(locations.c.source_admin_codes["province_id"].astext == province_id)
        return self._read_locations(query.order_by(distance).limit(limit), timeout_s)

    def record_trace(self, trace_id: str, payload: dict):
        from src.core.privacy import mask_payload

        with self.sessions.begin() as session:
            session.execute(
                insert(tm.traces).values(
                    trace_id=trace_id,
                    at=datetime.now(UTC),
                    snapshot_id=payload.get("snapshot_id"),
                    payload=mask_payload(payload),
                )
            )

    def trace(self, trace_id: str):
        with self.sessions() as session:
            return session.execute(
                select(tm.traces.c.payload).where(tm.traces.c.trace_id == trace_id)
            ).scalar_one_or_none()

    def record_feedback(self, trace_id: str, rating: int, comment: str | None):
        """Mỗi trace một phản hồi: gửi lại thì ghi đè rating, comment và thời điểm (upsert).
        `comment` đã được mask ở route."""
        from uuid import uuid4

        values = {"rating": rating, "comment": comment, "created_at": datetime.now(UTC)}
        with self.sessions.begin() as session:
            session.execute(
                insert(tm.feedback)
                .values(id=str(uuid4()), trace_id=trace_id, **values)
                .on_conflict_do_update(index_elements=[tm.feedback.c.trace_id], set_=values)
            )

    def snapshot_rows(self, session, snapshot_id: str):
        row = (
            session.execute(
                select(tm.snapshots)
                .where(tm.snapshots.c.snapshot_id == snapshot_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ValueError("Snapshot không tồn tại")
        members = (
            session.execute(
                select(tm.fact_batches.c.document_meta)
                .join(
                    tm.snapshot_documents,
                    tm.snapshot_documents.c.batch_id == tm.fact_batches.c.batch_id,
                )
                .where(tm.snapshot_documents.c.snapshot_id == snapshot_id)
            )
            .scalars()
            .all()
        )
        if any(meta["source_tier"] != "official" for meta in members):
            raise ToolFailure("not_permitted", "Snapshot người dùng không nhận dữ liệu synthetic")
        if row["embedding_model"]:
            required = {chunk["chunk_id"] for chunk in row["chunks_payload"]}
            present = set(
                session.execute(
                    select(chunk_embeddings.c.chunk_id).where(
                        chunk_embeddings.c.chunk_id.in_(required),
                        chunk_embeddings.c.embedding_model == row["embedding_model"],
                    )
                ).scalars()
            )
            if required - present:
                raise ValueError("Snapshot thiếu vector; chạy scripts.build_index trước")
        return row
