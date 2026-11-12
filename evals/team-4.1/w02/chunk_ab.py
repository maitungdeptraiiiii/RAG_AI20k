"""A/B chunking W02-04: tuần 1 (fixed) so với tuần 2 (structured) trên cùng nguồn và câu hỏi.

Cùng 51 tài liệu của index `2b6fa32c`, 147 câu RAG, bộ lọc xe, BM25 mới (+ rerank-3@20).
Chỉ đổi parse/chunk: tuần 1 `PDFParser` + `fixed`; tuần 2 `StructuredPDFParser` + `structured`
(HTML và Markdown dùng cùng parser). Không tính chunk chú thích hình. Chạy trong bộ nhớ,
không ghi DB; cache rerank và kết quả ghi vào thư mục truyền vào.

Chạy từ app/team-4.1 (cần file nguồn local và OPENROUTER_API_KEY):
    python ../../evals/team-4.1/w02/chunk_ab.py <thư-mục-kết-quả>
"""
import collections, json, statistics, sys, time
from pathlib import Path
APP = Path("/home/tts/Projects/agentic-batch-4/app/team-4.1"); sys.path.insert(0, str(APP))
W02 = APP.parents[1] / "evals/team-4.1/w02"; sys.path.insert(0, str(W02))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
from scripts.scape.common.paths import source_path
from src.core.config import RerankConfig, Settings, get_settings, load_ingestion_config
from src.domain.documents import Document, SearchFilter
from src.indexing.bm25 import BM25Index
from src.ingestion.chunkers.fixed import FixedSizeChunker
from src.ingestion.chunkers.structured import StructuredChunker
from src.ingestion.parsers.markdown import MarkdownParser
from src.ingestion.parsers.om_html import OmHtmlParser
from src.ingestion.parsers.pdf import PDFParser
from src.ingestion.parsers.pdf_structured import StructuredPDFParser
from src.retrieval.bm25 import BM25Retriever
from src.retrieval.rerank import RerankingRetriever, make_reranker as app_reranker
from src.retrieval.runfile import load_questions
from run_eval import CachedReranker, in_scope, judge, load_db_snapshot

settings = get_settings()
cfg = load_ingestion_config(settings.config_path, "none")
snap = load_db_snapshot(settings, "2b6fa32c")
documents = snap.documents
raw = settings.data_dir / "raw"
STRATS = {
    "w1-fixed": ({"pdf": PDFParser(), "markdown": MarkdownParser(), "html": OmHtmlParser()},
                 FixedSizeChunker(800, 100)),
    "w2-structured": ({"pdf": StructuredPDFParser(cfg.figures.margin_top_pt, cfg.figures.margin_bottom_pt),
                       "markdown": MarkdownParser(), "html": OmHtmlParser()}, StructuredChunker(800, 100)),
}
kind = {d: f"{v['doc_type']}/{v['format']}" for d, v in documents.items()}
built, stats = {}, {}
for name, (parsers, chunker) in STRATS.items():
    chunks, t0 = [], time.perf_counter()
    for doc_id, meta in documents.items():
        doc = Document.model_validate({k: v for k, v in meta.items() if k in Document.model_fields})
        chunks += chunker.chunk(parsers[doc.format].parse(source_path(raw, doc), doc))
    secs = time.perf_counter() - t0
    lens = [len(c.text) for c in chunks]
    by = collections.Counter(kind[c.doc_id] for c in chunks)
    stats[name] = {"chunks": len(chunks), "median_len": statistics.median(lens), "mean_len": round(statistics.mean(lens)),
                   "under_100": sum(l < 100 for l in lens), "seconds": round(secs, 1), "by_kind": dict(by)}
    built[name] = chunks
    print(name, stats[name])
db_text = sum(1 for c in snap.chunks if c.chunker != "figure_caption")
print("kiểm tra: structured trong DB 2b6fa32c (chunk chữ) =", db_text)

meta = json.loads((W02 / "meta.json").read_text())
qs = in_scope(load_questions(W02 / "cases.jsonl"), meta, "rag")
key = settings.openrouter_api_key.get_secret_value()
results = {}
for name, chunks in built.items():
    idx = BM25Index(); idx.rebuild(chunks)
    bm25 = BM25Retriever(idx, documents)
    inner = app_reranker(Settings(_env_file=None, openrouter_api_key=key),
                         RerankConfig(model="mongodb/rerank-3", candidates=20))
    rr = CachedReranker(inner, OUT / f"cache-{name}.json")
    runners = {"bm25": bm25, "bm25+rerank-3@20": RerankingRetriever(bm25, rr, 20)}
    for rname, runner in runners.items():
        rows = []
        for q in qs:
            info = meta[q.id]
            flt = SearchFilter(**info["filter"]) if info["filter"] else None
            res = judge(q, info, runner.search(q.question, top_k=5, filters=flt), documents)
            rows.append({"qid": q.id, "group": info["group"], "kind": kind.get(q.evidence[0].doc_id) if q.evidence else None, **res})
        results[(name, rname)] = rows
        ev = [r for r in rows if "strict" in r]
        print(f"{name:14} {rname:18} unit {sum(r['unit'] for r in ev)/len(ev):.3f} strict {sum(r['strict'] for r in ev)/len(ev):.3f} MRR {sum(r['rr'] for r in ev)/len(ev):.3f}")
    print("chi phí rerank:", round(rr.cost, 4))
json.dump({"stats": stats, "rows": {f"{a}|{b}": r for (a, b), r in results.items()}}, open(OUT / "ab.json", "w"), ensure_ascii=False)
