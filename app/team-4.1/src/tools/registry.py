"""Allowlist cố định; Pydantic validate tại biên trước dispatch."""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.errors import AppError
from src.domain.tools import ToolError, ToolFailure, ToolResult
from src.tools.draft_request import DraftRequest
from src.tools.inputs import (
    DocumentVersionsInput,
    DraftRequestInput,
    FeaturesInput,
    ListVehiclesInput,
    LocationInput,
    MaintenanceInput,
    OnRoadCostInput,
    PromotionsInput,
    SearchDocsInput,
    VehicleInfoInput,
    WarrantyInput,
)
from src.tools.locations import FindLocation
from src.tools.ownership import check_warranty, estimate_on_road_cost, maintenance_schedule
from src.tools.search_docs import SearchDocs
from src.tools.vehicle_content import get_promotions, get_vehicle_features
from src.tools.vehicle_info import get_vehicle_info, list_vehicles
from src.tools.versions import document_versions


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_model: type[BaseModel]
    run: Callable
    writes: bool = False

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


def build_registry(retrievers, store, review) -> ToolRegistry:
    return ToolRegistry(
        [
            ToolDefinition(
                "search_docs",
                "Tìm bằng chứng gốc trong manual/chính sách; không tính số liệu.",
                SearchDocsInput,
                SearchDocs(retrievers).run,
            ),
            ToolDefinition(
                "list_vehicles",
                "Liệt kê mẫu/nhóm xe và dữ liệu đang có; không xác nhận đang bán.",
                ListVehiclesInput,
                list_vehicles,
            ),
            ToolDefinition(
                "get_vehicle_info",
                "Tra một mẫu/đời/phiên bản: giá, màu (phụ phí), specs; so sánh gọi từng xe.",
                VehicleInfoInput,
                get_vehicle_info,
            ),
            ToolDefinition(
                "get_promotions",
                "Ưu đãi đang ghi nhận của một mẫu/đời xe, kèm đối tượng và hạn; không trừ vào giá.",
                PromotionsInput,
                get_promotions,
            ),
            ToolDefinition(
                "get_vehicle_features",
                "Mô tả nguyên văn nội thất/ngoại thất/an toàn/vận hành của một mẫu/đời xe.",
                FeaturesInput,
                get_vehicle_features,
            ),
            ToolDefinition(
                "estimate_on_road_cost",
                "Tính giá và phí có nguồn; trả khoản chưa gồm.",
                OnRoadCostInput,
                estimate_on_road_cost,
            ),
            ToolDefinition(
                "check_warranty",
                "Kiểm tra giới hạn theo sổ tại ngày mua; trả điều kiện loại trừ.",
                WarrantyInput,
                check_warranty,
            ),
            ToolDefinition(
                "maintenance_schedule",
                "Tra mốc km/tháng và hạng mục từ bảng chính thức.",
                MaintenanceInput,
                maintenance_schedule,
            ),
            ToolDefinition(
                "find_location",
                "Tìm showroom/xưởng/trạm theo loại xe, địa chỉ hoặc tọa độ.",
                LocationInput,
                FindLocation(store).run,
            ),
            ToolDefinition(
                "document_versions",
                "Tra phiên bản tài liệu hoặc lịch sử giá trong snapshot.",
                DocumentVersionsInput,
                document_versions,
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
