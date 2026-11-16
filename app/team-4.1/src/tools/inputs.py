"""Input model là nguồn JSON schema duy nhất gửi cho LLM."""

from datetime import date
from typing import Literal

from pydantic import Field

from src.domain.documents import DocType, Language, VehicleGroup
from src.domain.structured import StrictModel


class SearchDocsInput(StrictModel):
    query: str = Field(min_length=1, max_length=2000)
    model: str | None = None
    model_year: int | None = Field(default=None, ge=2018, le=2100)
    doc_types: list[DocType] | None = Field(default=None, max_length=10)
    language: Language | None = None
    vehicle_group: VehicleGroup | None = None
    as_of: date | None = None
    top_k: int = Field(default=5, ge=1, le=8)


class ListVehiclesInput(StrictModel):
    group: str | None = None
    as_of: date | None = None


class DateContext(StrictModel):
    invoice_date: date | None = None
    deposit_date: date | None = None
    booking_date: date | None = None
    purchase_date: date | None = None


class VehicleInfoInput(StrictModel):
    model: str | None = None
    line: str | None = Field(default=None, description="Đời xe, vd. 'VF 8 All New'")
    version: str | None = None
    attributes: list[str] = Field(default_factory=list, max_length=30)
    as_of: date | None = None
    date_context: DateContext = DateContext()


class OnRoadCostInput(StrictModel):
    version: str | None = None
    province: str | None = None
    vehicle_class: str | None = None
    as_of: date | None = None
    date_context: DateContext = DateContext()
    policy_choice_ref: str | None = None


class WarrantyInput(StrictModel):
    model: str | None = None
    purchase_date: date | None = None
    activation_date: date | None = None
    odometer_km: int | None = Field(default=None, ge=0, le=10_000_000)
    component: str | None = None
    as_of: date | None = None


class MaintenanceInput(StrictModel):
    model: str | None = None
    odometer_km: int | None = Field(default=None, ge=0, le=10_000_000)
    months_in_use: int | None = Field(default=None, ge=0, le=1200)


class Coordinates(StrictModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class LocationInput(StrictModel):
    kind: Literal["showroom", "workshop", "charging", "battery_swap"]
    vehicle_segment: str | None = None
    city: str | None = None
    near: Coordinates | None = None
    near_address: str | None = Field(default=None, max_length=300)
    limit: int = Field(default=5, ge=1, le=10)


class DocumentVersionsInput(StrictModel):
    topic: str | None = None
    doc_family: str | None = None
    version: str | None = None


class DraftRequestInput(StrictModel):
    kind: Literal["warranty_request", "test_drive_request"]
    model: str | None = None
    summary: str = Field(min_length=1, max_length=2000)
    warranty_check_ref: str | None = None
    preferred_city: str | None = None
    preferred_date: date | None = None


class PromotionsInput(StrictModel):
    model: str | None = None
    line: str | None = Field(default=None, description="Đời xe, vd. 'VF 8 All New'")
    as_of: date | None = None


class FeaturesInput(StrictModel):
    model: str | None = None
    line: str | None = Field(default=None, description="Đời xe, vd. 'VF 8 All New'")
    sections: list[Literal["overview", "exterior", "interior", "safety", "performance"]] = Field(
        default_factory=list, max_length=5
    )
