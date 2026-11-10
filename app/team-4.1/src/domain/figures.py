"""Figure — hình trong tài liệu nguồn kèm mô tả do VLM sinh (DATA-CONTRACT mục 3.5)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Chunk mô tả hình: nhận ra bằng `chunker`, dòng đầu `text` cho LLM và người đọc thấy khi trích dẫn
FIGURE_CHUNKER = "figure_vlm"
GENERATED_PREFIX = "[Mô tả do AI sinh, chưa xác minh]"

# Hình lưu không mô tả (ingest --skip-figures): chỉ có ảnh, vị trí và chú giải đọc bằng code
NO_VLM = "none"

# Cờ trong `Figure.callout_issues`
STEP_CAPTION = "step_caption"  # Cả hình minh họa một bước "N. …", không có số trên hình
PAGE_LEGEND = "callouts_from_page_legend"  # Số nằm trong ảnh, chú giải lấy theo vị trí chữ

FigureStatus = Literal["draft", "approved", "rejected", "published"]  # SPEC mục 6


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Callout(_Frozen):
    """Nhãn trong hình ↔ chú giải: nội dung nguồn, ghép bằng code, không qua LLM."""

    label: str
    text: str


class CalloutPosition(_Frozen):
    label: str
    position_vi: str


class FigureDescription(_Frozen):
    """Phần do VLM sinh, không phải nguồn đã xác minh."""

    description_vi: str
    callout_positions: list[CalloutPosition] = Field(default_factory=list)
    text_in_image: str = ""


class Figure(_Frozen):
    figure_id: str  # f"{doc_id}#fig-{pdf_page:03d}-{thứ tự:02d}"
    doc_id: str
    pdf_page: int = Field(ge=1)
    bbox: list[float] = Field(min_length=4, max_length=4)  # Point PDF: x0, y0, x1, y1
    image_path: str  # Tương đối với DATA_DIR, ảnh gốc giữ nguyên
    image_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    callouts: list[Callout] = Field(default_factory=list)
    callout_issues: list[str] = Field(default_factory=list)
    description: FigureDescription
    status: FigureStatus = "draft"
    vlm_model: str
    prompt_version: str


class IconOccurrence(_Frozen):
    pdf_page: int = Field(ge=1)
    bbox: list[float] = Field(min_length=4, max_length=4)
    name_vi: str


class CalloutRef(_Frozen):
    figure_id: str
    label: str


class Icon(_Frozen):
    """Một biểu tượng, gộp các lần xuất hiện giống nhau. Tên và mô tả là nội dung nguồn."""

    icon_id: str  # f"{doc_id}#icon-{4 ký tự đầu của phash}"
    doc_id: str
    phash: str
    image_path: str  # Tương đối với DATA_DIR/processed
    name_vi: str
    description_vi: str
    occurrences: list[IconOccurrence] = Field(min_length=1)
    callout_refs: list[CalloutRef] = Field(default_factory=list)
