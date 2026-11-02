"""CLI: xem tokenizer tách text thế nào, và chunk nào khớp nhất với một query.

Chạy từ app/team-4.1:
    python -m scripts.inspect_tokens "Đèn cảnh báo áp suất LỐP"
    python -m scripts.inspect_tokens --chunks tests/fixtures/retrieval/chunks.jsonl
    python -m scripts.inspect_tokens --chunks tests/fixtures/retrieval/chunks.jsonl \
        --query "Pin cao áp được bảo hành bao lâu?" --top 5
    python -m scripts.inspect_tokens --chunks tests/fixtures/retrieval/chunks.jsonl \
        --query "Pin cao áp được bảo hành bao lâu?" --method bm25

--method overlap (mặc định): đếm số token trùng, chỉ cần thư viện chuẩn.
--method bm25: điểm BM25 thật từ BM25Index, kèm IDF của từng token; cần rank-bm25 + pydantic.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.retrieval.tokenize import tokenize


def _load_chunks(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _print_overlap(chunks: list[dict], query_text: str, top: int) -> None:
    query = set(tokenize(query_text))
    print(f"query tokens: {sorted(query)}\n")
    scored = sorted(
        ((len(query & set(tokenize(c["text"]))), c) for c in chunks),
        key=lambda x: (-x[0], x[1]["chunk_id"]),
    )
    for rank, (overlap, c) in enumerate(scored[:top], start=1):
        matched = sorted(query & set(tokenize(c["text"])))
        print(f"{rank}. [{overlap}] {c['chunk_id']}\n   khớp: {matched}\n   {c['text']}")


def _print_bm25(chunks: list[dict], query_text: str, top: int) -> None:
    # Import muộn để chế độ overlap vẫn chạy khi chưa cài rank-bm25/pydantic
    from src.domain.documents import Chunk
    from src.indexing.bm25 import BM25Index

    index = BM25Index()
    index.rebuild(Chunk.model_validate(c) for c in chunks)

    query = tokenize(query_text)
    print("query tokens (IDF):", {t: round(index.idf(t), 3) for t in dict.fromkeys(query)})
    print(f"corpus: {len(index)} chunk\n")

    ranked = sorted(index.get_scores(query_text), key=lambda x: (-x[1], x[0].chunk_id))
    for rank, (c, score) in enumerate(ranked[:top], start=1):
        tokens = set(tokenize(c.text))
        matched = {t: round(index.idf(t), 3) for t in dict.fromkeys(query) if t in tokens}
        print(f"{rank}. {score:7.3f}  {c.chunk_id}\n   khớp (IDF): {matched}\n   {c.text}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("text", nargs="?", help="Text cần tách token")
    parser.add_argument("--chunks", type=Path, help="File chunks.jsonl")
    parser.add_argument("--query", help="Query để xếp hạng chunk")
    parser.add_argument("--method", choices=["overlap", "bm25"], default="overlap")
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()

    if args.text:
        print(tokenize(args.text))

    if args.chunks is None:
        if not args.text:
            parser.print_help()
        return

    chunks = _load_chunks(args.chunks)
    if args.query is None:
        for c in chunks:
            print(f"{c['chunk_id']}\n  {tokenize(c['text'])}")
        return

    if args.method == "bm25":
        _print_bm25(chunks, args.query, args.top)
    else:
        _print_overlap(chunks, args.query, args.top)


if __name__ == "__main__":
    main()
