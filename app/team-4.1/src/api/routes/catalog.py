"""Danh mục và độ phủ tài liệu từ cùng tool snapshot mà /chat sử dụng."""

from fastapi import APIRouter

from src.api.deps import Svc
from src.retrieval.filters import same_model
from src.tools.common import current_documents

router = APIRouter()


@router.get("/catalog/vehicles")
def vehicles(svc: Svc):
    ctx = svc.tools.context()
    dataset = ctx.dataset
    indexed = {chunk.doc_id for chunk in dataset.chunks}
    current = current_documents(ctx)
    documents = [
        {
            "doc_id": doc_id,
            "title": doc["title"],
            "doc_type": doc.get("doc_type", "manual"),
            "model": doc.get("model"),
            "model_year": doc.get("model_year"),
            "format": doc.get("format", "pdf"),
            "source_uri": doc["source_uri"],
            "available": doc_id in indexed and doc_id in current,
            "file_url": None,
        }
        for doc_id, doc in sorted(dataset.documents.items())
    ]
    catalog = [
        row
        | {
            "documents": [
                doc for doc in documents if doc["model"] and same_model(doc["model"], row["model"])
            ]
        }
        for row in dataset.catalog
    ]
    return {
        "vehicles": catalog,
        "shared_documents": [
            doc
            for doc in documents
            if not doc["model"]
            or not any(same_model(doc["model"], row["model"]) for row in dataset.catalog)
        ],
        "snapshot_id": dataset.snapshot_id,
        "warnings": []
        if dataset.snapshot_id
        else ["Chưa có snapshot được phát hành; trợ lý chưa có tài liệu để trả lời."],
    }
