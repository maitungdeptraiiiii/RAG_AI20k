"""Screen each OCR page against layout and native PDF text, preserving the raw bundle."""

import argparse
import json
from pathlib import Path


def main(argv=None):
    from src.ingestion.ocr.review import review_book

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--corrections", type=Path)
    parser.add_argument(
        "--separate-running-head",
        action="store_true",
        help="Separate native top-edge page numbers/labels from body columns",
    )
    args = parser.parse_args(argv)
    result = review_book(
        args.source.resolve(),
        args.bundle.resolve(),
        args.output.resolve(),
        args.corrections,
        separate_running_head=args.separate_running_head,
    )
    print(
        json.dumps({k: v for k, v in result.items() if k != "pages"}, ensure_ascii=False, indent=2)
    )


if __name__ == "__main__":
    main()
