"""Allowlist cố định; Pydantic validate tại biên trước dispatch.

`READ_TOOLS`: tool đọc dùng cho agent /agent/chat và MCP server. `check_warranty`,
`maintenance_schedule`, `draft_request` giữ nguyên, chưa đưa cho agent/MCP.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.errors import AppError
from src.domain.tools import ToolError, ToolFailure, ToolResult
from src.tools.draft_request import DraftRequest
from src.tools.inputs import (
    DraftRequestInput,
    FilterVehiclesInput,
    InstallmentInput,
    LocationInput,
    MaintenanceInput,
    OnRoadCostInput,
    SearchDocsInput,
    VehicleInfoInput,
    WarrantyInput,
)
from src.tools.locations import FindLocation
from src.tools.ownership import check_warranty, maintenance_schedule
from src.tools.purchase import estimate_installment, estimate_on_road_cost
from src.tools.search_docs import SearchDocs
from src.tools.vehicle_info import filter_vehicles, get_vehicle_info

READ_TOOLS = (
    "search_docs",
    "get_vehicle_info",
    "filter_vehicles",
    "estimate_on_road_cost",
    "estimate_installment",
    "find_location",
)


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable
    writes: bool = False
    needs_dataset: bool = False  # Tool cũ đọc ctx.dataset; registry nạp khi gọi lần đầu

    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_model.model_json_schema(),
            },
        }


class ToolRegistry:
    def __init__(self, definitions):
        self.tools = {tool.name: tool for tool in definitions}
        if len(self.tools) != len(definitions):
            raise ValueError("Trùng tên tool")

    def schemas(self, *, allow_write=False):
        return [tool.schema() for tool in self.tools.values() if allow_write or not tool.writes]

    def call(self, name, arguments, ctx, *, call_id=None) -> ToolResult | ToolError:
        try:
            ctx.remaining()
            tool = self.tools.get(name)
            if tool is None:
                raise ToolFailure("invalid_input", "Tool không có trong allowlist")
            if tool.writes and not ctx.write_allowed:
                raise ToolFailure("not_permitted", "Tool ghi chưa được cho phép")
            if tool.needs_dataset and ctx.dataset is None:
                if ctx.load_dataset is None:
                    raise ToolFailure("internal", "Tool cần dữ liệu snapshot nhưng không có nguồn")
                ctx.dataset = ctx.load_dataset()
            if isinstance(arguments, str) and len(arguments.encode()) > 24000:
                raise ToolFailure("invalid_input", "Tool arguments quá dài")
            args = (
                tool.input_model.model_validate_json(arguments)
                if isinstance(arguments, str)
                else tool.input_model.model_validate(arguments)
            )
            result = tool.run(args, ctx)
            ctx.remaining()
            if name == "check_warranty" and call_id:
                ctx.warranty_checks[call_id] = result
            return result
        except ValidationError as exc:
            fields = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})
            return ToolError(
                code="invalid_input", message="Input không hợp lệ: " + ", ".join(fields)
            )
        except ToolFailure as exc:
            return exc.error
        except AppError:
            return ToolError(
                code="internal",
                message="Dịch vụ truy xuất thất bại; kiểm tra cấu hình và log máy chủ",
            )
        except (SQLAlchemyError, ValueError, OSError):
            return ToolError(
                code="internal", message="Tool thất bại; kiểm tra dữ liệu và log máy chủ"
            )


def build_registry(live, store, review, rerank=None) -> ToolRegistry:
    """`live`: retriever đang phục vụ (`LiveRetrievers`) cho search_docs; `store` cho find_location
    và draft_request; `review` tạo yêu cầu nháp."""
    return ToolRegistry(
        [
            ToolDefinition(
                "search_docs",
                "Tìm đoạn gốc trong hướng dẫn sử dụng, sổ bảo hành, chính sách; không tính số.",
                SearchDocsInput,
                SearchDocs(live, rerank).run,
            ),
            ToolDefinition(
                "get_vehicle_info",
                "Tra 1–4 xe theo mẫu/đời/phiên bản: giá niêm yết, màu và phụ phí, ưu đãi, mô tả "
                "nội/ngoại thất, thông số (chọn bằng include). Từ hai xe trở lên trả thêm phần so "
                "sánh do hệ thống tính.",
                VehicleInfoInput,
                get_vehicle_info,
            ),
            ToolDefinition(
                "filter_vehicles",
                "Lọc mẫu xe theo nhóm và khoảng giá niêm yết; không xác nhận xe đang bán.",
                FilterVehiclesInput,
                filter_vehicles,
            ),
            ToolDefinition(
                "estimate_on_road_cost",
                "Ước tính chi phí lăn bánh một phiên bản: giá + phụ phí màu + các khoản phí có "
                "nguồn; liệt kê khoản chưa có nguồn. Không trừ ưu đãi.",
                OnRoadCostInput,
                estimate_on_road_cost,
            ),
            ToolDefinition(
                "estimate_installment",
                "Tính lịch trả góp một phiên bản theo trả trước, kỳ hạn và lãi suất người dùng "
                "nhập. Không tư vấn vay.",
                InstallmentInput,
                estimate_installment,
            ),
            ToolDefinition(
                "find_location",
                "Tìm showroom/xưởng/trạm theo loại xe, địa chỉ hoặc tọa độ.",
                LocationInput,
                FindLocation(store).run,
            ),
            ToolDefinition(
                "check_warranty",
                "Kiểm tra giới hạn theo sổ tại ngày mua; trả điều kiện loại trừ.",
                WarrantyInput,
                check_warranty,
                needs_dataset=True,
            ),
            ToolDefinition(
                "maintenance_schedule",
                "Tra mốc km/tháng và hạng mục từ bảng chính thức.",
                MaintenanceInput,
                maintenance_schedule,
                needs_dataset=True,
            ),
            ToolDefinition(
                "draft_request",
                "Tạo nháp khi người dùng yêu cầu; contact qua form riêng.",
                DraftRequestInput,
                DraftRequest(review).run,
                writes=True,
            ),
        ]
    )
