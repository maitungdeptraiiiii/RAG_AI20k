"""CLI: xem tokenizer tách text thế nào, và chunk nào trùng nhiều token nhất với một query.

Chạy từ app/team-4.1:
    python -m scripts.inspect_tokens "Đèn cảnh báo áp suất LỐP"
    python -m scripts.inspect_tokens --chunks tests/fixtures/retrieval/chunks.jsonl
    python -m scripts.inspect_tokens --chunks tests/fixtures/retrieval/chunks.jsonl \
        --query "Pin cao áp được bảo hành bao lâu?" --top 5
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.retrieval.tokenize import tokenize


def _load_chunks(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("text", nargs="?", help="Text cần tách token")
    parser.add_argument("--chunks", type=Path, help="File chunks.jsonl")
    parser.add_argument("--query", help="Query để xếp chunk theo số token trùng")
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

    query = set(tokenize(args.query))
    print(f"query tokens: {sorted(query)}\n")
    scored = sorted(
        ((len(query & set(tokenize(c["text"]))), c) for c in chunks),
        key=lambda x: (-x[0], x[1]["chunk_id"]),
    )
    for rank, (overlap, c) in enumerate(scored[: args.top], start=1):
        matched = sorted(query & set(tokenize(c["text"])))
        print(f"{rank}. [{overlap}] {c['chunk_id']}\n   khớp: {matched}\n   {c['text']}")


if __name__ == "__main__":
    main()
