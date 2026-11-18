"""Service giả chạy trên fixture (tests/fixtures/contract) để E làm việc không chờ A/B/C.

Chỉ dùng khi USE_FAKES=1. Thay bằng implement thật trong deps.py khi A/B/C merge.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
import uuid
from datetime import UTC, datetime
from pathlib import Path

from src.api.schemas import IngestMetadata, IngestResponse
from src.core.errors import UnsupportedFormat, ValidationFailed
from src.domain.citations import Answer, Citation, Usage
from src.domain.documents import (
    Chunk,
    Document,
    RetrievalMethod,
    RetrievedChunk,
    SearchFilter,
    SourceFormat,
)
from src.domain.structured import ToolDataset
from src.domain.tools import ToolContext, ToolFailure
from src.tools.catalog import read_catalog
from src.tools.draft_request import requests_write
from src.tools.registry import build_registry

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "contract"
FAKE_CONFIG_HASH = "00000000"
RRF_K = 60


class FakeAgentService:
    """USE_FAKES=1 cho POST /agent/chat: một lần tìm hybrid_rrf + FakeGenerator, không có hình."""

    def __init__(self, retrievers, generator):
        self.retrievers, self.generator = retrievers, generator

    def answer(self, req, *, debug=False, on_event=None):
        from src.api.schemas import AgentChatResponse

        if on_event:
            on_event({"type": "status", "status": "tool", "tool": "search_docs"})
        hits = self.retrievers["hybrid_rrf"].search(req.question, 5, None)
        answer = self.generator.generate(req.question, hits)
        return AgentChatResponse(
            **answer.model_dump(),
            trace_id=str(uuid.uuid4()),
            session_id=req.session_id,
            request_id=req.request_id,
            stop_reason="fake",
            llm_calls=0,
            steps=[{"tool": "search_docs", "arguments": {"query": req.question}}],
        )

    def figure_image(self, doc_id, figure_id):
        from src.api.agent_service import NotFound

        raise NotFound(f"Không có hình {doc_id}/{figure_id}")

    def vehicle_image(self, checksum):
        from src.api.agent_service import NotFound

        raise NotFound(f"Không có ảnh {checksum}")


class InMemoryVehicleQueries:
    """Cùng hợp đồng với `VehicleQueries` nhưng lọc trên một `ToolDataset` (USE_FAKES và unit test).

    Mỗi hàm làm đúng điều kiện WHERE của câu SQL tương ứng; thêm cột `doc_*` như join fact_batches.
    """

    def __init__(self, dataset: ToolDataset):
        self.dataset = dataset

    def _meta(self, row: dict) -> dict:
        doc = self.dataset.documents.get(row["doc_id"], {})
        return row | {
            "doc_title": doc.get("title"),
            "doc_source_uri": doc.get("source_uri"),
            "doc_retrieved_at": doc.get("retrieved_at"),
            "doc_effective_date": doc.get("effective_date"),
        }

    def _rows(self, kind, keep, key=None):
        rows = [self._meta(r) for r in self.dataset.facts.get(kind, []) if keep(r)]
        return sorted(rows, key=key) if key else rows

    @staticmethod
    def _line(row, line_key):
        return line_key is None or row.get("line_key") in (None, line_key)

    @staticmethod
    def _current(row, at):
        from src.tools.common import day

        return day(row["valid_from"]) <= at and (
            row["valid_to"] is None or day(row["valid_to"]) >= at
        )

    def snapshot(self, snapshot_id=None):
        if self.dataset.snapshot_id and snapshot_id in (None, self.dataset.snapshot_id):
            return {"snapshot_id": self.dataset.snapshot_id, "catalog": self.dataset.catalog}
        return None

    def lines(self, snapshot_id):
        seen = {
            (r["model"], r["line_key"], r["line_name"])
            for r in self.dataset.facts.get("vehicle_versions", [])
            if r.get("line_key")
        }
        return [{"model": m, "line_key": k, "line_name": n} for m, k, n in sorted(seen)]

    def versions(self, snapshot_id, model):
        return self._rows(
            "vehicle_versions", lambda r: r["model"] == model, key=lambda r: r["version_key"]
        )

    def prices(self, snapshot_id, version_keys):
        return self._rows(
            "prices", lambda r: r["version_key"] in version_keys, key=lambda r: str(r["valid_from"])
        )

    def colors(self, snapshot_id, model, line_key):
        return self._rows(
            "colors", lambda r: r["model"] == model and self._line(r, line_key)
        )

    def promotions(self, snapshot_id, model, line_key, at):
        return self._rows(
            "promotions",
            lambda r: r["model"] == model and self._line(r, line_key) and self._current(r, at),
        )

    def sections(self, snapshot_id, model, line_key, sections):
        return self._rows(
            "vehicle_sections",
            lambda r: r["model"] == model and self._line(r, line_key) and r["section"] in sections,
            key=lambda r: (r.get("line_key") or "", r["section"], r["seq"]),
        )

    def specs(self, snapshot_id, model, version_keys, attributes=None):
        return self._rows(
            "specs",
            lambda r: r["model"] == model
            and (r["version_key"] is None or r["version_key"] in version_keys)
            and (not attributes or r["attribute"] in attributes),
            key=lambda r: r["attribute"],
        )

    def cheapest_prices(
        self, snapshot_id, at, models=None, budget_min=None, budget_max=None, version_keys=None
    ):
        versions = {
            v["version_key"]: v
            for v in self.dataset.facts.get("vehicle_versions", [])
            if (models is None or v["model"] in models)
            and (version_keys is None or v["version_key"] in version_keys)
        }
        best = {}
        for price in self._rows(
            "prices",
            lambda r: r["version_key"] in versions
            and r["date_basis"] == "unspecified"
            and self._current(r, at),
        ):
            version = versions[price["version_key"]]
            key = (version["model"], version.get("line_key"))
            if key not in best or price["list_price_vnd"] < best[key]["list_price_vnd"]:
                best[key] = price | {
                    "model": version["model"],
                    "line_key": version.get("line_key"),
                    "line_name": version.get("line_name"),
                    "version_name": version["version_name"],
                }
        rows = [
            r
            for r in best.values()
            if (budget_min is None or r["list_price_vnd"] >= budget_min)
            and (budget_max is None or r["list_price_vnd"] <= budget_max)
        ]
        return sorted(rows, key=lambda r: r["list_price_vnd"])

    def version_specs(self, snapshot_id, models, attributes):
        versions = self.dataset.facts.get("vehicle_versions", [])
        return [
            spec | {"for_version": v["version_key"], "version_name": v["version_name"]}
            for spec in self._rows(
                "specs",
                lambda r: r["model"] in models
                and r["attribute"] in attributes
                and r["value_num"] is not None,
            )
            for v in versions
            if v["model"] == spec["model"] and spec["version_key"] in (None, v["version_key"])
        ]

    def images_for_refs(self, snapshot_id, refs):
        facts = self.dataset.facts
        colors = {f"table:colors/{c['row_id']}": c for c in facts.get("colors", [])}
        sections = {
            f"table:vehicle_sections/{r['row_id']}": r for r in facts.get("vehicle_sections", [])
        }
        rows = []
        for ref in refs:
            if ref in colors:
                cited = colors[ref]
                by_locator = {c["source_locator"]: c for c in facts.get("colors", [])}
                rows += [
                    i
                    | {
                        k: by_locator.get(i["source_locator"], {}).get(k)
                        for k in ("color_group", "hex", "surcharge_vnd")
                    }
                    | {"cited_ref": ref}
                    for i in facts.get("vehicle_images", [])
                    if i["context"] == "color"
                    and (i["model"], i.get("line_key")) == (cited["model"], cited.get("line_key"))
                ]
            elif ref in sections:
                s = sections[ref]
                rows += [
                    i | {"cited_ref": ref}
                    for i in facts.get("vehicle_images", [])
                    if (i["model"], i.get("line_key"), i["context"])
                    == (s["model"], s.get("line_key"), s["section"])
                ]
        return rows

    def image(self, snapshot_id, checksum):
        return next(
            (
                {"local_path": i["local_path"], "content_type": i["content_type"]}
                for i in self.dataset.facts.get("vehicle_images", [])
                if i["checksum_sha256"] == checksum
            ),
            None,
        )

    def fee_rules(self, snapshot_id, regions, at):
        return self._rows(
            "fee_rules", lambda r: r["region"] in regions and self._current(r, at)
        )


class _FakeLive:
    """Giống `LiveRetrievers` cho search_docs: retriever theo method + metadata tài liệu."""

    def __init__(self, documents, retrievers):
        self._documents, self._retrievers = documents, retrievers

    @property
    def documents(self):
        return {d.doc_id: d.model_dump(mode="json") for d in self._documents.list_documents()}

    def __getitem__(self, method):
        return self._retrievers[method]


class FakeToolRuntime:
    """USE_FAKES=1: tool đọc trên fixture, không có bảng nghiệp vụ hay ghi DB thật."""

    def __init__(self, documents, retrievers):
        self.documents, self.retrievers = documents, retrievers
        self.store = self
        self.review = self
        self.traces = {}
        self.feedback = {}
        self.registry = build_registry(_FakeLive(documents, retrievers), self, self)
        path = Path(__file__).resolve().parents[4] / "data/team-4.1/manifest/vehicles.yaml"
        self.catalog, self.catalog_hash = read_catalog(path)  # Đọc một lần khi khởi tạo

    def context(self, **kwargs):
        dataset = ToolDataset(
            snapshot_id="fake-fixture",
            catalog=self.catalog,
            catalog_hash=self.catalog_hash,
            documents={
                d.doc_id: d.model_dump(mode="json") for d in self.documents.list_documents()
            },
        )
        return ToolContext(
            trace_id=str(uuid.uuid4()),
            session_id=kwargs.get("session_id") or str(uuid.uuid4()),
            request_id=kwargs.get("request_id") or str(uuid.uuid4()),
            snapshot_id=dataset.snapshot_id,
            catalog=dataset.catalog,
            queries=InMemoryVehicleQueries(dataset),
            dataset=dataset,
            question=kwargs.get("question", ""),
            method=kwargs.get("method", "hybrid_rrf"),
            filters=kwargs.get("filters"),
            write_allowed=requests_write(kwargs.get("question", "")),
        )

    def match_provinces(self, area, **kwargs):
        return "", []

    def area_anchors(self, *args, **kwargs):
        return []

    def province_names(self, *args, **kwargs):
        return {}

    def nearby_locations(self, *args, **kwargs):
        return []

    def create_request(self, *args, **kwargs):
        raise ToolFailure("not_permitted", "Chế độ fake không lưu yêu cầu; dùng PostgreSQL thật")

    def record_trace(self, trace_id, payload):
        from src.core.privacy import mask_payload

        self.traces[trace_id] = mask_payload(payload)

    def record_feedback(self, trace_id, rating, comment):
        self.feedback[trace_id] = {"rating": rating, "comment": comment}

    def trace(self, trace_id):
        return self.traces.get(trace_id)

    def get(self, review_id):
        return None

    def transition(self, *args, **kwargs):
        raise ToolFailure("not_permitted", "Chế độ fake không thay đổi review")

    def set_contact(self, *args, **kwargs):
        raise ToolFailure("not_permitted", "Chế độ fake không nhận thông tin liên hệ")

    def activate_snapshot(self, *args, **kwargs):
        raise ToolFailure("not_permitted", "Chế độ fake không kích hoạt snapshot")

    def vehicle_facts(self, snapshot_id=None):
        return None


def _read_jsonl(name: str) -> list[dict]:
    lines = (FIXTURE_DIR / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


# Từ chức năng tiếng Việt, bỏ đi để không "khớp" giả theo từ phổ biến.
STOPWORDS = frozenset(
    "là gì của và có được bao nhiêu nào thế làm sao cho các một những khi này đó "
    "ở trong với để hay hoặc bị như thì mà đã sẽ cần xin hỏi cách xe trường hợp".split()
)
MIN_DENSE_SCORE = 0.05


def _tokens(text: str) -> list[str]:
    words = re.findall(r"\w+", unicodedata.normalize("NFC", text).lower())
    return [w for w in words if w not in STOPWORDS]


class FakeDocumentStore:
    """DocumentStore trong RAM, nạp sẵn từ fixture."""

    def __init__(self) -> None:
        self._docs: dict[str, Document] = {}
        self._chunks: dict[str, Chunk] = {}
        for d in _read_jsonl("documents.jsonl"):
            self._docs[d["doc_id"]] = Document.model_validate(d)
        for c in _read_jsonl("chunks.jsonl"):
            self._chunks[c["chunk_id"]] = Chunk.model_validate(c)

    def add(self, document: Document, chunks: list[Chunk]) -> bool:
        if any(d.checksum_sha256 == document.checksum_sha256 for d in self._docs.values()):
            return False
        self._docs[document.doc_id] = document
        self._chunks.update({c.chunk_id: c for c in chunks})
        return True

    def get_document(self, doc_id: str) -> Document | None:
        return self._docs.get(doc_id)

    def list_documents(self) -> list[Document]:
        return sorted(self._docs.values(), key=lambda d: d.doc_id)

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        return self._chunks.get(chunk_id)

    def list_chunks(self, doc_id: str | None = None) -> list[Chunk]:
        chunks = [c for c in self._chunks.values() if doc_id in (None, c.doc_id)]
        return sorted(chunks, key=lambda c: c.chunk_id)

    def delete_doc(self, doc_id: str) -> None:
        self._docs.pop(doc_id, None)
        for cid in [c for c, ch in self._chunks.items() if ch.doc_id == doc_id]:
            del self._chunks[cid]


class FakeRetriever:
    """Xếp hạng giả: bm25 = trùng từ, dense = Jaccard 3-gram ký tự, hybrid_rrf = RRF của hai."""

    def __init__(self, store: FakeDocumentStore, method: RetrievalMethod) -> None:
        self.store = store
        self.method: RetrievalMethod = method

    def _scored(self, query: str, method: RetrievalMethod, filters: SearchFilter | None):
        chunks = self.store.list_chunks()
        if filters:
            if filters.doc_ids:
                chunks = [c for c in chunks if c.doc_id in filters.doc_ids]
            if filters.model:
                chunks = [c for c in chunks if c.model in (None, filters.model)]
            if filters.model_year is not None:
                chunks = [c for c in chunks if c.model_year in (None, filters.model_year)]
        q_tokens = set(_tokens(query))
        q_bigrams = _word_ngrams(query, 2)
        scored = []
        for c in chunks:
            c_tokens = set(_tokens(c.text))
            c_bigrams = _word_ngrams(c.text, 2)
            shared_tokens = q_tokens & c_tokens
            shared_bigrams = q_bigrams & c_bigrams
            query_weight = len(q_tokens) + 2 * len(q_bigrams)
            matched_query_weight = len(shared_tokens) + 2 * len(shared_bigrams)
            # Require enough of the question's distinctive words/phrases to match.
            if query_weight and matched_query_weight / query_weight < 0.5:
                continue
            if method == "bm25":
                score = float(len(shared_tokens) + 2 * len(shared_bigrams))
            else:
                score = _weighted_jaccard(q_tokens, q_bigrams, c_tokens, c_bigrams)
            scored.append((score, c))
        # BM25 giả: phải khớp ít nhất 40% từ khóa của câu hỏi (tối thiểu 1, và 2 nếu câu có >=3 từ)
        need = max(2 if len(q_tokens) >= 3 else 1, round(0.4 * len(q_tokens)))
        floor = MIN_DENSE_SCORE if method == "dense" else float(need)
        scored = [s for s in scored if s[0] >= floor]
        scored.sort(key=lambda s: (-s[0], s[1].chunk_id))
        return scored

    def search(
        self, query: str, top_k: int = 5, filters: SearchFilter | None = None
    ) -> list[RetrievedChunk]:
        if self.method == "hybrid_rrf":
            fused: dict[str, float] = {}
            by_id: dict[str, Chunk] = {}
            for m in ("bm25", "dense"):
                for rank, (_, c) in enumerate(self._scored(query, m, filters), start=1):
                    fused[c.chunk_id] = fused.get(c.chunk_id, 0.0) + 1 / (RRF_K + rank)
                    by_id[c.chunk_id] = c
            ranked = sorted(fused.items(), key=lambda kv: (-kv[1], kv[0]))
            pairs = [(score, by_id[cid]) for cid, score in ranked]
        else:
            pairs = self._scored(query, self.method, filters)
        return [
            RetrievedChunk(chunk=c, rank=i, score=round(s, 4), method=self.method)
            for i, (s, c) in enumerate(pairs[:top_k], start=1)
        ]


def _word_ngrams(text: str, size: int) -> set[tuple[str, ...]]:
    tokens = _tokens(text)
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def _weighted_jaccard(
    left_tokens: set[str],
    left_bigrams: set[tuple[str, ...]],
    right_tokens: set[str],
    right_bigrams: set[tuple[str, ...]],
) -> float:
    shared = len(left_tokens & right_tokens) + 2 * len(left_bigrams & right_bigrams)
    total = len(left_tokens | right_tokens) + 2 * len(left_bigrams | right_bigrams)
    return shared / total if total else 0.0


class FakeGenerator:
    """Trả lời giả: ghép chunk top đầu, abstain khi không có context."""

    prompt_version = "answer.v2"
    model = "fake-llm"

    def __init__(self, store: FakeDocumentStore) -> None:
        self.store = store

    def generate(self, question: str, context: list[RetrievedChunk]) -> Answer:
        start = time.perf_counter()
        context = context[:5]
        if not context:
            return self._build(
                question,
                "ABSTAIN: Không tìm thấy bằng chứng trong tài liệu hiện có.",
                "abstain",
                [],
                context,
                start,
            )
        citations = []
        for n, r in enumerate(context[:1], start=1):
            doc = self.store.get_document(r.chunk.doc_id)
            citations.append(
                Citation(
                    marker=n,
                    chunk_id=r.chunk.chunk_id,
                    doc_id=r.chunk.doc_id,
                    title=doc.title if doc else r.chunk.doc_id,
                    page_start=r.chunk.page_start,
                    page_end=r.chunk.page_end,
                    section_path=r.chunk.section_path,
                    quote=r.chunk.text[:300],
                    source_uri=doc.source_uri if doc else "",
                )
            )
        text = " ".join(f"{c.quote} [{c.marker}]" for c in citations)
        return self._build(question, text, "answer", citations, context, start)

    def _build(self, question, text, behavior, citations, context, start) -> Answer:
        return Answer(
            question=question,
            answer=text,
            behavior=behavior,
            citations=citations,
            context=context,
            llm_model=self.model,
            prompt_version=self.prompt_version,
            usage=Usage(),
            latency_ms=int((time.perf_counter() - start) * 1000),
        )


class FakeIngestService:
    """Ingest giả: Markdown tách theo heading; PDF chỉ tạo 1 chunk giữ chỗ."""

    def __init__(self, store: FakeDocumentStore) -> None:
        self.store = store

    def ingest(self, filename: str, content: bytes, meta: IngestMetadata) -> IngestResponse:
        suffix = Path(filename).suffix.lower()
        if suffix not in (".pdf", ".md"):
            raise UnsupportedFormat("Chỉ hỗ trợ .pdf và .md")
        if not content:
            raise ValidationFailed("File rỗng")
        sha = hashlib.sha256(content).hexdigest()
        doc_id = f"upload-{sha[:12]}"
        document = Document(
            doc_id=doc_id,
            title=meta.title or Path(filename).stem,
            source_uri=f"upload://{filename}",
            format=SourceFormat.PDF if suffix == ".pdf" else SourceFormat.MARKDOWN,
            doc_type=meta.doc_type,
            model=meta.model,
            model_year=meta.model_year,
            language=meta.language,
            effective_date=meta.effective_date,
            checksum_sha256=sha,
            retrieved_at=datetime.now(UTC),
        )
        warnings: list[str] = []
        if suffix == ".pdf":
            warnings.append("Ingest giả: chưa đọc nội dung PDF (chờ module Ingestion).")
            sections = [(None, ["(pdf)"], "Nội dung PDF giữ chỗ")]
        else:
            text = unicodedata.normalize("NFC", content.decode("utf-8", errors="replace"))
            sections = [(None, [h], body) for h, body in _split_markdown(text)]
        chunks = [
            Chunk(
                chunk_id=f"{doc_id}#{FAKE_CONFIG_HASH}#{i:05d}",
                doc_id=doc_id,
                seq=i,
                text=body,
                page_start=1 if suffix == ".pdf" else None,
                page_end=1 if suffix == ".pdf" else None,
                section_path=path,
                chunker="fake",
                chunk_config_hash=FAKE_CONFIG_HASH,
                doc_type=meta.doc_type,
                model=meta.model,
                model_year=meta.model_year,
                language=meta.language,
            )
            for i, (_, path, body) in enumerate(sections)
            if body.strip()
        ]
        if not chunks:
            raise ValidationFailed("Không trích được nội dung từ file")
        added = self.store.add(document, chunks)
        return IngestResponse(
            doc_id=doc_id,
            status="indexed" if added else "duplicate",
            num_pages=1 if suffix == ".pdf" else len(chunks),
            num_chunks=len(chunks) if added else 0,
            warnings=warnings,
        )


def _split_markdown(text: str) -> list[tuple[str, str]]:
    parts: list[tuple[str, list[str]]] = [("Mở đầu", [])]
    for line in text.splitlines():
        m = re.match(r"^#\s+(.+)", line)
        if m:
            parts.append((m.group(1).strip(), []))
        else:
            parts[-1][1].append(line)
    return [(h, "\n".join(lines).strip()) for h, lines in parts if "".join(lines).strip()]
