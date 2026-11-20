"""Bảng tool: fact bất biến theo batch, snapshot pin dữ liệu, review và trace."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from src.storage.models import metadata

fact_batches = Table(
    "fact_batches",
    metadata,
    Column("batch_id", Text, primary_key=True),
    Column("revision", BigInteger, Identity(), nullable=False, unique=True),
    Column("doc_id", Text, ForeignKey("documents.doc_id"), nullable=False),
    Column("document_meta", JSONB, nullable=False),
    Column("bundle", JSONB, nullable=False),
    Column("reviewed_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def _fact(name, *columns, constraints=()):
    return Table(
        name,
        metadata,
        Column("row_id", Text, primary_key=True),
        Column("batch_id", Text, ForeignKey("fact_batches.batch_id"), nullable=False),
        Column("doc_id", Text, ForeignKey("documents.doc_id"), nullable=False),
        Column("source_locator", Text, nullable=False),
        Column("source_quote", Text, nullable=False),
        Column("from_image", Boolean, nullable=False),
        *columns,
        *constraints,
        Index(f"ix_{name}_batch", "batch_id"),
    )


vehicle_versions = _fact(
    "vehicle_versions",
    Column("model", Text, nullable=False),
    Column("version_key", Text, nullable=False),
    Column("version_name", Text, nullable=False),
    Column("aliases", JSONB, nullable=False),
    Column("line_key", Text),
    Column("line_name", Text),
    constraints=(
        UniqueConstraint("batch_id", "version_key"),
        CheckConstraint("(line_key IS NULL) = (line_name IS NULL)"),
    ),
)
prices = _fact(
    "prices",
    Column("version_key", Text, nullable=False),
    Column("list_price_vnd", BigInteger, nullable=False),
    Column("vat_included", Boolean),
    Column("valid_from", Date, nullable=False),
    Column("valid_to", Date),
    Column("date_basis", Text, nullable=False),
    Column("condition", Text, nullable=False),
    Column("choice_group", Text),
    constraints=(
        CheckConstraint("list_price_vnd > 0"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from"),
        CheckConstraint(
            "date_basis IN ('invoice_date','deposit_date','booking_date',"
            "'purchase_date','unspecified')"
        ),
        Index("ix_prices_version_date", "version_key", "valid_from"),
    ),
)
specs = _fact(
    "specs",
    Column("model", Text, nullable=False),
    Column("version_key", Text),
    Column("attribute", Text, nullable=False),
    Column("variant", Text),
    Column("test_cycle", Text),
    Column("value_num", Numeric),
    Column("value_text", Text),
    Column("value_list", JSONB(none_as_null=True)),
    Column("unit", Text),
    Column("raw_value", Text, nullable=False),
    constraints=(
        CheckConstraint("num_nonnulls(value_num,value_text,value_list) = 1"),
        Index("ix_specs_model_attribute", "model", "attribute"),
    ),
)
warranty_rules = _fact(
    "warranty_rules",
    Column("model", Text, nullable=False),
    Column("component_group", Text, nullable=False),
    Column("aliases", JSONB, nullable=False),
    Column("max_months", Integer),
    Column("max_km", Integer),
    Column("limit_logic", Text, nullable=False),
    Column("start_basis", Text, nullable=False),
    constraints=(
        CheckConstraint("max_months IS NULL OR max_months > 0"),
        CheckConstraint("max_km IS NULL OR max_km > 0"),
        CheckConstraint("limit_logic IN ('whichever_first','months_only','km_only')"),
        CheckConstraint("start_basis IN ('purchase_date','activation_date')"),
        CheckConstraint(
            "(limit_logic = 'months_only' AND max_months IS NOT NULL) OR "
            "(limit_logic = 'km_only' AND max_km IS NOT NULL) OR "
            "(limit_logic = 'whichever_first' AND max_months IS NOT NULL "
            "AND max_km IS NOT NULL)"
        ),
    ),
)
warranty_exclusions = _fact(
    "warranty_exclusions",
    Column("model", Text, nullable=False),
    Column("component_group", Text),
    Column("condition_key", Text, nullable=False),
)
maintenance_items = _fact(
    "maintenance_items",
    Column("model", Text, nullable=False),
    Column("item", Text, nullable=False),
    Column("milestone_km", Integer),
    Column("milestone_months", Integer),
    Column("action", Text, nullable=False),
    Column("raw_value", Text, nullable=False),
    constraints=(
        CheckConstraint("action IN ('inspect','replace','note')"),
        CheckConstraint("milestone_km IS NULL OR milestone_km >= 0"),
        CheckConstraint("milestone_months IS NULL OR milestone_months >= 0"),
        CheckConstraint(
            "action = 'note' OR milestone_km IS NOT NULL " "OR milestone_months IS NOT NULL"
        ),
    ),
)
fee_rules = _fact(
    "fee_rules",
    Column("fee_type", Text, nullable=False),
    Column("region", Text, nullable=False),
    Column("vehicle_class", Text, nullable=False),
    Column("calc", Text, nullable=False),
    Column("rate", Numeric),
    Column("amount_vnd", BigInteger),
    Column("valid_from", Date, nullable=False),
    Column("valid_to", Date),
    Column("condition", Text, nullable=False),
    constraints=(
        CheckConstraint(
            "fee_type IN ('registration_tax','plate_fee',"
            "'road_maintenance_fee_1y','compulsory_insurance_1y','inspection_fee',"
            "'inspection_certificate_fee')",
            name="fee_rules_fee_type_check",
        ),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from"),
        CheckConstraint(
            "(calc = 'rate_of_price' AND rate IS NOT NULL AND rate BETWEEN 0 AND 1 "
            "AND amount_vnd IS NULL) OR (calc = 'fixed_vnd' "
            "AND amount_vnd IS NOT NULL AND amount_vnd >= 0 AND rate IS NULL)"
        ),
    ),
)
colors = _fact(
    "colors",
    Column("model", Text, nullable=False),
    Column("line_key", Text),
    Column("version_key", Text),
    Column("color_group", Text, nullable=False),
    Column("color_name", Text),
    Column("hex", Text),
    Column("swatch_uri", Text),
    Column("image_uri", Text),
    Column("surcharge_vnd", BigInteger),
    constraints=(
        CheckConstraint("color_group IN ('basic','advanced')"),
        CheckConstraint("surcharge_vnd IS NULL OR surcharge_vnd >= 0"),
        CheckConstraint("num_nonnulls(color_name, hex, swatch_uri) >= 1"),
        Index("ix_colors_model", "model"),
    ),
)
promotions = _fact(
    "promotions",
    Column("model", Text, nullable=False),
    Column("line_key", Text),
    Column("version_key", Text),
    Column("title", Text, nullable=False),
    Column("benefit_type", Text, nullable=False),
    Column("percent", Numeric),
    Column("amount_vnd", BigInteger),
    Column("up_to", Boolean, nullable=False),
    Column("eligibility", Text, nullable=False),
    Column("valid_from", Date, nullable=False),
    Column("valid_to", Date),
    constraints=(
        CheckConstraint(
            "benefit_type IN ('discount_percent','discount_vnd','fee_waiver',"
            "'free_service','gift','other')"
        ),
        CheckConstraint("percent IS NULL OR (percent > 0 AND percent <= 100)"),
        CheckConstraint("amount_vnd IS NULL OR amount_vnd > 0"),
        CheckConstraint("percent IS NULL OR amount_vnd IS NULL"),
        CheckConstraint("benefit_type <> 'discount_percent' OR percent IS NOT NULL"),
        CheckConstraint("benefit_type <> 'discount_vnd' OR amount_vnd IS NOT NULL"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from"),
        Index("ix_promotions_model", "model"),
    ),
)
vehicle_sections = _fact(
    "vehicle_sections",
    Column("model", Text, nullable=False),
    Column("line_key", Text),
    Column("section", Text, nullable=False),
    Column("seq", Integer, nullable=False),
    Column("text", Text, nullable=False),
    constraints=(
        CheckConstraint("section IN ('overview','exterior','interior','safety','performance')"),
        CheckConstraint("seq >= 0"),
        Index("ix_vehicle_sections_model", "model", "section"),
    ),
)
vehicle_images = _fact(
    "vehicle_images",
    Column("model", Text, nullable=False),
    Column("line_key", Text),
    Column("context", Text, nullable=False),
    Column("seq", Integer, nullable=False),
    Column("local_path", Text, nullable=False),
    Column("checksum_sha256", Text, nullable=False),
    Column("content_type", Text, nullable=False),
    constraints=(
        CheckConstraint("context IN ('color','exterior','interior')"),
        CheckConstraint("seq >= 0"),
        Index("ix_vehicle_images_model", "model", "context"),
        Index("ix_vehicle_images_checksum", "checksum_sha256"),
    ),
)
FACT_TABLES = {
    t.name: t
    for t in (
        vehicle_versions,
        prices,
        specs,
        warranty_rules,
        warranty_exclusions,
        maintenance_items,
        fee_rules,
        colors,
        promotions,
        vehicle_sections,
        vehicle_images,
    )
}

snapshots = Table(
    "snapshots",
    metadata,
    Column("snapshot_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("parent_snapshot_id", Text, ForeignKey("snapshots.snapshot_id")),
    Column("chunk_config_hash", Text, nullable=False),
    Column("embedding_model", Text),
    Column("catalog", JSONB, nullable=False),
    Column("catalog_hash", Text, nullable=False),
    Column("chunks_payload", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("activated_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('candidate','active','retired')"),
)
Index(
    "one_active_tool_snapshot",
    snapshots.c.status,
    unique=True,
    postgresql_where=snapshots.c.status == "active",
)
snapshot_documents = Table(
    "snapshot_documents",
    metadata,
    Column("snapshot_id", Text, ForeignKey("snapshots.snapshot_id"), primary_key=True),
    Column("doc_id", Text, ForeignKey("documents.doc_id"), primary_key=True),
    Column("batch_id", Text, ForeignKey("fact_batches.batch_id"), nullable=False),
)
review_items = Table(
    "review_items",
    metadata,
    Column("review_id", Text, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("session_id", Text, nullable=False),
    Column("request_id", Text, nullable=False),
    Column("trace_id", Text, nullable=False),
    Column("snapshot_id", Text, ForeignKey("snapshots.snapshot_id")),
    Column("current_rev", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    Column("contact", JSONB),
    Column("contact_token_hash", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("session_id", "request_id", "kind", name="uq_review_idempotency"),
    CheckConstraint("kind IN ('warranty_request','test_drive_request')"),
    CheckConstraint("state IN ('draft','in_review','approved','rejected','cancelled')"),
)
review_revisions = Table(
    "review_revisions",
    metadata,
    Column("review_id", Text, ForeignKey("review_items.review_id"), primary_key=True),
    Column("rev", Integer, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("evidence", JSONB, nullable=False),
    Column("actor", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
audit_log = Table(
    "audit_log",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("actor", Text, nullable=False),
    Column("action", Text, nullable=False),
    Column("target_id", Text, nullable=False),
    Column("details", JSONB, nullable=False),
)
traces = Table(
    "traces",
    metadata,
    Column("trace_id", Text, primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("snapshot_id", Text),
    Column("payload", JSONB, nullable=False),
)

feedback = Table(
    "feedback",
    metadata,
    Column("id", Text, primary_key=True),
    Column(
        "trace_id",
        Text,
        ForeignKey("traces.trace_id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    ),
    Column("rating", SmallInteger, nullable=False),
    Column("comment", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("rating IN (-1, 1)"),
    CheckConstraint("comment IS NULL OR char_length(comment) <= 1000"),
)
