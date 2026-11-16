"""Đọc locator có provenance; không cam kết trạng thái live hoặc geocoding."""

import math

from src.domain.locations import LOCATION_GROUPS
from src.domain.tools import ToolResult, ToolSource
from src.tools.catalog import resolve_model
from src.tools.common import catalog_of, need, no_data
from src.tools.provinces import province_key

_KINDS = {
    "showroom": "showrooms",
    "workshop": "service_workshops",
    "charging": "charging_stations",
    "battery_swap": "battery_swap_stations",
}


def haversine(lat, lng, other_lat, other_lng):
    a = math.sin(math.radians(other_lat - lat) / 2) ** 2 + (
        math.cos(math.radians(lat))
        * math.cos(math.radians(other_lat))
        * math.sin(math.radians(other_lng - lng) / 2) ** 2
    )
    return 6371.0088 * 2 * math.asin(math.sqrt(min(1, max(0, a))))


class FindLocation:
    def __init__(self, store):
        self.store = store

    def run(self, args, ctx):
        if not args.city and not args.near:
            return need("city")
        city = province_key(args.city) if args.city else None  # "Hà Nội", "HN" → hanoi
        if args.city and city not in ("hanoi", "hcmc"):
            return no_data("Bản tra cứu này chỉ xác định thành phố Hà Nội/TP.HCM theo địa chỉ")
        group = LOCATION_GROUPS[_KINDS[args.kind]]
        segment = args.vehicle_segment or ("battery_swap" if args.kind == "battery_swap" else None)
        if ctx.filters and (ctx.filters.model or ctx.filters.vehicle_group):
            catalog = catalog_of(ctx)
            resolved = resolve_model(ctx.filters.model or "", catalog)
            vehicle = next((v for v in catalog if v["model"] == resolved), None)
            selected_group = vehicle["group"] if vehicle else ctx.filters.vehicle_group
            if selected_group:
                expected = "bus" if selected_group == "E-BUS" else "car"
                if segment and segment not in (
                    {"car", "car_partner"} if expected == "car" else {"bus"}
                ):
                    return no_data("Loại địa điểm không phù hợp bộ lọc xe của câu hỏi")
                segment = segment or expected
        if not segment:
            return need("vehicle_segment", result={"segments": sorted(set(group.values()))})
        codes = [code for code, value in group.items() if value == segment]
        if not codes:
            return need("vehicle_segment", result={"segments": sorted(set(group.values()))})
        rows = self.store.search_locations(
            codes,
            city=city,
            near=(args.near.lat, args.near.lng) if args.near else None,
            address=args.near_address,
            limit=args.limit,
            timeout_s=ctx.remaining(),
        )
        result, evidence = [], []
        for row in rows:
            ref = f"locator:{row['source']}/{row['entity_id']}/{row['content_hash']}"
            distance = None
            if args.near and row["latitude"] is not None and row["longitude"] is not None:
                distance = round(
                    haversine(
                        args.near.lat,
                        args.near.lng,
                        row["latitude"],
                        row["longitude"],
                    ),
                    3,
                )
            result.append(
                {
                    "name": row["name"],
                    "address": row["address"],
                    "distance_km": distance,
                    "hotline": row["hotline"],
                    "service_hotline": row["service_hotline"],
                    "hours": row["hours"],
                    "is_active": row["is_active"],
                    "needs_review": row["needs_review"],
                    "data_as_of": row["retrieved_at"],
                    "ref": ref,
                }
            )
            evidence.append(
                ToolSource(
                    kind="locator",
                    ref=ref,
                    title=row["name"],
                    source_uri=row["source_url"],
                    locator="entity " + row["entity_id"],
                    quote=f"{row['name']}: {row['address'] or ''}"[:300],
                    retrieved_at=row["retrieved_at"],
                )
            )
        return ToolResult(
            status="ok" if result else "no_data",
            result={"locations": result},
            sources=evidence,
            warnings=[
                "Trạng thái tại ngày thu thập, không phải trạng thái trực tiếp",
                "Thành phố khớp chữ trong địa chỉ nguồn; chưa xác nhận địa giới",
            ],
        )
