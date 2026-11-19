"""Build pinned OCR retrieval trial artifacts without changing DB or serving indexes."""

import argparse
import json
from pathlib import Path

from src.ingestion.ocr.handoff import prepare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chunk-size", type=int, default=1200)
    args = parser.parse_args()
    print(
        json.dumps(
            prepare(
                args.root.resolve(),
                args.lock.resolve(),
                args.output.resolve(),
                chunk_size=args.chunk_size,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
