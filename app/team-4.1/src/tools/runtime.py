"""Composition dùng chung cho API, CLI và MCP: ngữ cảnh snapshot, không nạp dataset mỗi request.

Mỗi request chỉ một truy vấn lấy (snapshot_id, catalog). Tool bảng đọc SQL qua `queries`;
`search_docs` dùng retriever đang phục vụ (`live`, kèm `rerank`), không dựng lại index.
"""

import time
import uuid

from src.core.config import load_tools_config
from src.domain.structured import ToolDataset
from src.domain.tools import ToolContext
from src.review.service import ReviewService
from src.storage.repositories.tool_data import ToolDataStore
from src.storage.repositories.vehicle_queries import VehicleQueries
from src.tools.draft_request import requests_write
from src.tools.registry import build_registry


class ToolRuntime:
    def __init__(self, settings, sessions, live=None, rerank=None):
        self.settings = settings
        self.sessions = sessions
        self.config = load_tools_config(settings.config_path)
        self.store = ToolDataStore(sessions)
        self.queries = VehicleQueries(sessions, timeout_ms=int(self.config.tool_timeout_s * 1000))
        self.review = ReviewService(self.store)
        self.registry = build_registry(live, self.store, self.review, rerank)

    def context(
        self,
        *,
        question="",
        session_id=None,
        request_id=None,
        method="hybrid_rrf",
        top_k=5,
        filters=None,
        snapshot_id=None,
        timeout_s=None,
    ):
        started = time.monotonic()
        snapshot = self.queries.snapshot(snapshot_id)
        pinned = snapshot["snapshot_id"] if snapshot else None
        catalog = snapshot["catalog"] if snapshot else []

        def load_dataset():
            # Chỉ cho tool cũ (needs_dataset); không nạp chunk.
            if pinned is None:
                return ToolDataset(catalog=catalog)
            return self.store.dataset(catalog, "", pinned, with_chunks=False)

        return ToolContext(
            trace_id=str(uuid.uuid4()),
            session_id=session_id or str(uuid.uuid4()),
            request_id=request_id or str(uuid.uuid4()),
            snapshot_id=pinned,
            catalog=catalog,
            queries=self.queries,
            load_dataset=load_dataset,
            question=question,
            method=method,
            top_k=top_k,
            filters=filters,
            write_allowed=requests_write(question),
            deadline=started + (timeout_s or self.config.total_timeout_s),
        )
