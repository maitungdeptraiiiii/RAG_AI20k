"""Xử lý SearchFilter dùng chung cho các retriever."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.core.errors import RetrievalError
from src.domain.documents import SearchFilter

# Lấy từ chính SearchFilter để trường mới không bị bỏ qua âm thầm
_METADATA_FILTERS = tuple(name for name in SearchFilter.model_fields if name != "doc_ids")
DocumentCatalog = Mapping[str, Mapping[str, Any]]  # doc_id → metadata trong snapshot


def _same_model(a: str, b: str) -> bool:
    """`VF 3`, `VF3`, `vf 3` là cùng một xe."""
    return "".join(a.split()).casefold() == "".join(b.split()).casefold()


def _matches(document: Mapping[str, Any], filters: SearchFilter) -> bool:
    """Tài liệu không ghi `model` là tài liệu chung, luôn được giữ; thiếu đời xe cũng được giữ.

    Tài liệu có `model` nhưng thiếu nhóm không lọt qua bộ lọc nhóm, tránh lẫn xe khác.
    """
    model, year = document.get("model"), document.get("model_year")
    return (
        (filters.doc_type is None or document.get("doc_type") in filters.doc_type)
        and (filters.language is None or document.get("language") == filters.language)
        and (filters.model is None or model is None or _same_model(model, filters.model))
        and (filters.model_year is None or year is None or year == filters.model_year)
        and (
            filters.vehicle_group is None
            or model is None
            or document.get("vehicle_group") == filters.vehicle_group
        )
    )


def allowed_doc_ids(
    filters: SearchFilter | None, documents: DocumentCatalog | None = None
) -> set[str] | None:
    """Tập doc_id được phép tìm; None nghĩa là không lọc.

    `doc_ids=[]` trả về tập rỗng (không cho tìm
    trong tài liệu nào → kết quả rỗng). Lọc metadata mà thiếu `documents` thì báo lỗi, vì bỏ qua
    bộ lọc sẽ làm lẫn tài liệu của xe khác.
    """
    if filters is None:
        return None
    allowed = None if filters.doc_ids is None else set(filters.doc_ids)
    if all(getattr(filters, name) is None for name in _METADATA_FILTERS):
        return allowed
    if not documents:
        raise RetrievalError("Lọc metadata cần danh mục tài liệu của snapshot")
    matched = {doc_id for doc_id, doc in documents.items() if _matches(doc, filters)}
    return matched if allowed is None else matched & allowed
