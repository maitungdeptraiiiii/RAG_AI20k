"""Dữ liệu nghiệp vụ đã đối chiếu nguồn; không suy số liệu từ văn bản LLM sinh."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domain.documents import Chunk

DateBasis = Literal["invoice_date", "deposit_date", "booking_date", "purchase_date", "unspecified"]
FEE_TYPES = (
    "registration_tax",
    "plate_fee",
    "road_maintenance_fee_1y",
    "compulsory_insurance_1y",
    "inspection_fee",
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class SourceRow(StrictModel):
    source_locator: str = Field(min_length=1, max_length=500)
    source_quote: str = Field(min_length=1, max_length=4000)
    from_image: bool = False


class VehicleVersion(SourceRow):
    model: str = Field(min_length=1)
    version_key: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    version_name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list, max_length=30)


class Price(SourceRow):
    version_key: str
    list_price_vnd: int = Field(gt=0)
    vat_included: bool | None = None
    valid_from: date
    valid_to: date | None = None
    date_basis: DateBasis = "unspecified"
    condition: str = ""
    choice_group: str | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to trước valid_from")
        return self


class Spec(SourceRow):
    model: str
    version_key: str | None = None
    attribute: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    variant: str | None = None
    test_cycle: str | None = None
    value_num: Decimal | None = None
    value_text: str | None = None
    value_list: list[str] | None = None
    unit: str | None = None
    raw_value: str = Field(min_length=1)

    @model_validator(mode="after")
    def value(self):
        if sum(x is not None for x in (self.value_num, self.value_text, self.value_list)) != 1:
            raise ValueError("Thông số cần đúng một value_num/value_text/value_list")
        return self


class WarrantyRule(SourceRow):
    model: str
    component_group: str
    aliases: list[str] = Field(default_factory=list)
    max_months: int | None = Field(default=None, gt=0)
    max_km: int | None = Field(default=None, gt=0)
    limit_logic: Literal["whichever_first", "months_only", "km_only"] = "whichever_first"
    start_basis: Literal["purchase_date", "activation_date"] = "purchase_date"

    @model_validator(mode="after")
    def limits(self):
        if self.limit_logic != "km_only" and self.max_months is None:
            raise ValueError("Thiếu giới hạn tháng")
        if self.limit_logic != "months_only" and self.max_km is None:
            raise ValueError("Thiếu giới hạn km")
        return self


class WarrantyExclusion(SourceRow):
    model: str
    component_group: str | None = None
    condition_key: str


class MaintenanceItem(SourceRow):
    model: str
    item: str
    milestone_km: int | None = Field(default=None, ge=0)
    milestone_months: int | None = Field(default=None, ge=0)
    action: Literal["inspect", "replace", "note"]
    raw_value: str

    @model_validator(mode="after")
    def milestone(self):
        if self.action != "note" and self.milestone_km is None and self.milestone_months is None:
            raise ValueError("Hạng mục cần ít nhất một mốc")
        return self


class FeeRule(SourceRow):
    fee_type: Literal[
        "registration_tax",
        "plate_fee",
        "road_maintenance_fee_1y",
        "compulsory_insurance_1y",
        "inspection_fee",
    ]
    region: str = "*"
    vehicle_class: str
    calc: Literal["rate_of_price", "fixed_vnd"]
    rate: Decimal | None = Field(default=None, ge=0, le=1)
    amount_vnd: int | None = Field(default=None, ge=0)
    valid_from: date
    valid_to: date | None = None
    condition: str = ""

    @model_validator(mode="after")
    def calculation(self):
        if self.calc == "rate_of_price" and (self.rate is None or self.amount_vnd is not None):
            raise ValueError("rate_of_price cần rate, không nhận amount_vnd")
        if self.calc == "fixed_vnd" and (self.amount_vnd is None or self.rate is not None):
            raise ValueError("fixed_vnd cần amount_vnd, không nhận rate")
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("Khoảng phí không hợp lệ")
        return self


FACT_MODELS = {
    "vehicle_versions": VehicleVersion,
    "prices": Price,
    "specs": Spec,
    "warranty_rules": WarrantyRule,
    "warranty_exclusions": WarrantyExclusion,
    "maintenance_items": MaintenanceItem,
    "fee_rules": FeeRule,
}


class ReviewedBundle(StrictModel):
    """Bảng đã được người nhập đối chiếu với tài liệu được ingest trước đó."""

    doc_id: str
    checksum_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    doc_family: str = Field(min_length=1)
    source_tier: Literal["official", "synthetic"] = "official"
    reviewed_by: str = Field(min_length=1, max_length=100)
    extractor_version: str = Field(min_length=1, max_length=100)
    valid_from: date | None = None
    validity_review_status: Literal["reviewed"] = "reviewed"
    vehicle_versions: list[VehicleVersion] = Field(default_factory=list)
    prices: list[Price] = Field(default_factory=list)
    specs: list[Spec] = Field(default_factory=list)
    warranty_rules: list[WarrantyRule] = Field(default_factory=list)
    warranty_exclusions: list[WarrantyExclusion] = Field(default_factory=list)
    maintenance_items: list[MaintenanceItem] = Field(default_factory=list)
    fee_rules: list[FeeRule] = Field(default_factory=list)


class ToolDataset(StrictModel):
    """Bản đọc cố định cho một request. Mỗi fact có metadata nguồn và batch bất biến."""

    snapshot_id: str | None = None
    chunk_config_hash: str | None = None
    embedding_model: str | None = None
    catalog: list[dict] = Field(default_factory=list)
    catalog_hash: str = ""
    documents: dict[str, dict] = Field(default_factory=dict)
    chunks: list[Chunk] = Field(default_factory=list)
    facts: dict[str, list[dict]] = Field(default_factory=dict)
