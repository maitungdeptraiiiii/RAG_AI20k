"""Composition dùng chung cho API/CLI: pin snapshot, không indexing khi đọc."""

import time
import uuid

from src.agent.tool_loop import Agent
from src.core.config import load_prompt, load_retrieval_config, load_tool_agent_config
from src.core.errors import RetrievalError
from src.domain.tools import ToolContext, ToolFailure
from src.generation.llm.openai_compat import make_llm
from src.indexing.bm25 import BM25Index
from src.indexing.vector_store import PgVectorStore
from src.retrieval.bm25 import BM25Retriever
from src.retrieval.dense import DenseRetriever
from src.retrieval.embedder import CachingEmbedder, make_embedder
from src.retrieval.hybrid import HybridRRFRetriever
from src.review.service import ReviewService
from src.storage.repositories.tool_data import ToolDataStore
from src.tools.catalog import read_catalog
from src.tools.draft_request import requests_write
from src.tools.registry import build_registry


class PinnedDense:
    method = "dense"

    def __init__(self, inner, chunks):
        self.inner, self.chunks = inner, {c.chunk_id: c for c in chunks}

    def search(self, query, top_k=5, filters=None):
        hits = self.inner.search(query, top_k, filters)
        if any(h.chunk.chunk_id not in self.chunks for h in hits):
            raise RetrievalError("Vector ngoài membership snapshot")
        return [hit.model_copy(update={"chunk": self.chunks[hit.chunk.chunk_id]}) for hit in hits]


class ToolRuntime:
    def __init__(self, settings, sessions):
        self.settings = settings
        self.sessions = sessions
        self.config = load_tool_agent_config(settings.config_path)
        self.store = ToolDataStore(sessions)
        self.review = ReviewService(self.store)
        self.registry = build_registry(self.retriever, self.store, self.review)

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
    ):
        started = time.monotonic()
        catalog, catalog_hash = read_catalog(self.settings.data_dir / "manifest" / "vehicles.yaml")
        dataset = self.store.dataset(catalog, catalog_hash, snapshot_id)
        return ToolContext(
            dataset=dataset,
            trace_id=str(uuid.uuid4()),
            session_id=session_id or str(uuid.uuid4()),
            request_id=request_id or str(uuid.uuid4()),
            question=question,
            method=method,
            top_k=top_k,
            filters=filters,
            write_allowed=requests_write(question),
            deadline=started + self.config.total_timeout_s,
        )

    def retriever(self, dataset, method, remaining):
        index = BM25Index()
        index.rebuild(dataset.chunks)
        bm25 = BM25Retriever(index, dataset.documents)
        if method == "bm25":
            return bm25
        if dataset.embedding_model is None:
            raise ToolFailure(
                "invalid_input",
                "Snapshot chỉ có BM25; chọn method=bm25 hoặc phát hành bản có vector",
            )
        if dataset.embedding_model != self.settings.embedding_model:
            raise ToolFailure("invalid_input", "Embedding model hiện tại không khớp snapshot")
        store = PgVectorStore(
            self.sessions,
            chunk_config_hash=dataset.chunk_config_hash,
            timeout_s=min(remaining, self.config.tool_timeout_s),
        )
        required = {c.chunk_id for c in dataset.chunks}
        if required - store.existing_ids(dataset.embedding_model):
            raise ToolFailure("internal", "Snapshot thiếu embedding; chạy scripts.build_index")
        embedder = CachingEmbedder(
            make_embedder(
                self.settings,
                timeout=min(remaining, self.config.tool_timeout_s),
                max_retries=0,
            )
        )
        dense = PinnedDense(DenseRetriever(embedder, store, dataset.documents), dataset.chunks)
        if method == "dense":
            return dense
        config = load_retrieval_config(self.settings.config_path)
        return HybridRRFRetriever([bm25, dense], rrf_k=config.rrf_k, candidates=config.candidates)

    def answer(self, req):
        ctx = self.context(
            question=req.question,
            session_id=req.session_id,
            request_id=req.request_id,
            method=req.method,
            top_k=req.top_k,
            filters=req.filters,
        )
        version, prompt = load_prompt(self.config.prompt)
        llm = make_llm(self.settings)
        agent = Agent(
            llm, self.registry, self.config, prompt, self.store.record_trace, prompt_version=version
        )
        return agent.run(
            req.question,
            ctx,
            req.history,
        )
