"""Số liệu cài sẵn để test, không phải giá/chính sách VinFast."""

from datetime import UTC, date, datetime
from decimal import Decimal

from src.api.fakes import InMemoryVehicleQueries
from src.domain.structured import ToolDataset
from src.domain.tools import ToolContext
from src.tools.provinces import name_key_spaced
from src.tools.registry import build_registry

TODAY = date(2026, 11, 9)


def row(kind, *, doc_id="fx-source", **values):
    return {
        "row_id": f"fx-{kind}-{len(str(values))}",
        "batch_id": "fx-batch",
        "doc_id": doc_id,
        "source_locator": "trang 1, bảng kiểm thử",
        "source_quote": "Dữ liệu giả lập kiểm thử",
        "from_image": False,
    } | values


def dataset():
    return ToolDataset(
        snapshot_id="fx-snapshot",
        catalog_hash="fx-catalog",
        catalog=[
            {"model": "VF 9", "group": "SUV", "aliases": ["VF9"]},
            {"model": "VF 3", "group": "MINICAR", "aliases": ["VF3"]},
        ],
        documents={
            "fx-source": {
                "doc_id": "fx-source",
                "title": "Nguồn giả lập",
                "doc_family": "fx-family",
                "model": None,
                "model_year": None,
                "source_uri": "https://example.test/source",
                "effective_date": "2020-01-01",
                "retrieved_at": "2026-01-01T00:00:00+00:00",
            }
        },
        facts={
            "vehicle_versions": [
                row(
                    "version",
                    model="VF 9",
                    version_key="vf9-eco",
                    version_name="VF 9 Eco",
                    aliases=["vf9eco"],
                )
            ],
            "prices": [
                row(
                    "price",
                    version_key="vf9-eco",
                    list_price_vnd=100_000_000,
                    vat_included=True,
                    valid_from=date(2026, 1, 1),
                    valid_to=None,
                    date_basis="unspecified",
                    condition="",
                    choice_group=None,
                )
            ],
            "specs": [
                row(
                    "spec",
                    model="VF 9",
                    version_key=None,
                    attribute="range_km",
                    variant=None,
                    test_cycle="WLTP",
                    value_num=Decimal("500"),
                    value_text=None,
                    value_list=None,
                    unit="km",
                    raw_value="500",
                )
            ],
            "warranty_rules": [
                row(
                    "warranty",
                    model="VF 9",
                    component_group="battery",
                    aliases=["pin"],
                    max_months=12,
                    max_km=10000,
                    limit_logic="whichever_first",
                    start_basis="purchase_date",
                )
            ],
            "warranty_exclusions": [
                row(
                    "exclusion",
                    model="VF 9",
                    component_group="battery",
                    condition_key="damage",
                    source_quote="Hư hỏng do tác động ngoài",
                )
            ],
            "maintenance_items": [
                row(
                    "maintenance",
                    model="VF 9",
                    item="Hạng mục kiểm thử",
                    milestone_km=km,
                    milestone_months=month,
                    action="inspect",
                    raw_value="O",
                )
                for km, month in ((1000, 1), (5000, 6), (10000, 12))
            ],
            "fee_rules": [],
        },
    )


def context(**values):
    """Ngữ cảnh như ToolRuntime.context(): snapshot + catalog + queries. `ctx.dataset` là cùng
    ToolDataset mà `queries` đọc, nên test sửa `ctx.dataset.facts` thì tool thấy ngay."""
    data = dataset()
    return ToolContext(
        trace_id="fx-trace",
        session_id="fx-session",
        request_id="fx-request",
        snapshot_id=data.snapshot_id,
        catalog=data.catalog,
        queries=InMemoryVehicleQueries(data),
        dataset=data,
        as_of=TODAY,
        **values,
    )


class FixtureLive:
    """Giống LiveRetrievers cho search_docs: một retriever cho mọi method + metadata tài liệu."""

    def __init__(self, retriever, documents):
        self.retriever, self.documents = retriever, documents

    def __getitem__(self, method):
        return self.retriever


HANOI = {"province_id": "2483", "points": 3, "lat": 21.03, "lng": 105.79}


class FakeStore:
    """Store địa điểm giả: một tỉnh "Hà Nội" (mã 2483); `anchors` là kết quả gom điểm theo tỉnh."""

    def __init__(self, anchors=None):
        self.created = []
        self.locations_args = []
        self.anchor_args = []
        self.anchors = [HANOI] if anchors is None else anchors

    def match_provinces(self, area, **kwargs):
        key = name_key_spaced(area)
        return key, [{"province_id": "2483", "name_key": "ha noi"}] if "ha noi" in key else []

    def area_anchors(self, term, province_id, **kwargs):
        self.anchor_args.append((term, province_id))
        return [a for a in self.anchors if province_id in (None, a["province_id"])]

    def province_names(self, province_ids, **kwargs):
        return {"2483": "Hà Nội", "5072": "Hồ Chí Minh"}

    def nearby_locations(self, codes, center, **kwargs):
        self.locations_args.append((codes, center, kwargs))
        return [
            {
                "source": "fixture",
                "entity_id": "fx-1",
                "content_hash": "a" * 64,
                "name": "Địa điểm giả lập",
                "address": "Hà Nội",
                "latitude": 21.02,
                "longitude": 105.84,
                "distance_km": 1.234,
                "hotline": None,
                "service_hotline": None,
                "hours": {},
                "attributes": {"get_direction": "https://www.google.com/maps/search/?q=1"},
                "is_active": None,
                "needs_review": True,
                "retrieved_at": datetime(2026, 11, 1, tzinfo=UTC),
                "source_url": "https://example.test/locator",
            }
        ]

    def create_request(self, kind, payload, evidence, ctx):
        self.created.append((kind, payload, evidence))
        return "rv-fixture", "secret-contact-token"


def registry(retriever=None, store=None, documents=None):
    store = store or FakeStore()
    live = FixtureLive(retriever, dataset().documents if documents is None else documents)
    return build_registry(live, store, store)
