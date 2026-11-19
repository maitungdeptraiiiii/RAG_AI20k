"""Create an isolated, resumable local OCR draft for an explicitly selected PDF."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import re
import subprocess
from pathlib import Path

from src.ingestion.ocr.contract import atomic_json, load_corrections, sha256


def parse_pages(value: str | None, total: int) -> list[int]:
    if value is None:
        return list(range(1, total + 1))
    pages = set()
    for token in value.split(","):
        endpoints = token.strip().split("-")
        try:
            if len(endpoints) == 1:
                start = end = int(endpoints[0])
            elif len(endpoints) == 2:
                start, end = map(int, endpoints)
            else:
                raise ValueError
        except ValueError as error:
            raise ValueError("Pages must be comma-separated numbers or inclusive ranges") from error
        if not 1 <= start <= end <= total:
            raise ValueError(f"Pages must be within 1..{total}")
        pages.update(range(start, end + 1))
    return sorted(pages)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--doc-id", required=True)
    parser.add_argument("--tesseract", type=Path, required=True)
    parser.add_argument("--tessdata", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--pages", help="Example: 1-4,15,80; omit to process the complete PDF")
    parser.add_argument("--layout", choices=["auto", "single", "spread"], default="auto")
    parser.add_argument("--spread-ratio", type=float, default=2.0)
    parser.add_argument(
        "--crop",
        type=float,
        nargs=4,
        default=[0, 0, 1, 1],
        metavar=("X0", "Y0", "X1", "Y1"),
        help="Normalized per-part crop; default preserves all content",
    )
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--numeric-policy", choices=["conservative", "prefer-pp"], default="conservative"
    )
    parser.add_argument("--corrections", type=Path)
    args = parser.parse_args(argv)
    try:
        import fcntl

        import pymupdf

        from src.ingestion.ocr.runner import identity, run

        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.doc_id):
            raise ValueError("doc-id must contain only letters, digits, underscore, dot or hyphen")
        if not 1 <= args.workers <= 8 or not 150 <= args.dpi <= 600:
            raise ValueError("workers must be 1..8 and DPI must be 150..600")
        x0, y0, x1, y1 = args.crop
        if not 0 <= x0 < x1 <= 1 or not 0 <= y0 < y1 <= 1 or not 1 < args.spread_ratio < 5:
            raise ValueError("Invalid normalized crop or spread ratio")
        source = args.source.resolve(strict=True)
        output = args.output.resolve()
        if source.is_relative_to(output):
            raise ValueError("Output directory must not contain the source PDF")
        with pymupdf.open(source) as document:
            if document.needs_pass or len(document) == 0:
                raise ValueError("PDF is encrypted or has no pages")
            total = len(document)
        pages = parse_pages(args.pages, total)
        checksum = sha256(source)
        corrections = load_corrections(args.corrections, args.doc_id, checksum, total)
        artifacts = {
            "vie": args.tessdata / "vie.traineddata",
            "eng": args.tessdata / "eng.traineddata",
            "detector": args.models / "ch_PP-OCRv5_det_mobile.onnx",
            "recognizer": args.models / "latin_PP-OCRv5_rec_mobile.onnx",
        }
        models = {name: sha256(path) for name, path in artifacts.items()}
        for name in ["txt", "tsv"]:
            if not (args.tessdata / "configs" / name).is_file():
                raise ValueError(f"Missing Tesseract output config: {name}")
        engine = subprocess.check_output(
            [str(args.tesseract.resolve()), "--version"], text=True
        ).splitlines()[0]
        packages = {
            name: importlib.metadata.version(name)
            for name in ["rapidocr", "onnxruntime", "pymupdf", "Pillow", "numpy", "scipy"]
        }
        config = {
            "schema_version": 1,
            "entrypoint_sha256": sha256(Path(__file__)),
            "doc_id": args.doc_id,
            "source_sha256": checksum,
            "models": models,
            "engine": engine,
            "packages": packages,
            "dpi": args.dpi,
            "layout": args.layout,
            "spread_ratio": args.spread_ratio,
            "crop": args.crop,
            "numeric_policy": args.numeric_policy,
            "corrections": corrections,
            "code": {
                p.name: sha256(p)
                for p in Path(__file__).parents[1].joinpath("src/ingestion/ocr").glob("*.py")
            },
        }
        run_identity = identity(config)
        output.mkdir(parents=True, exist_ok=True)
        with (output / ".run.lock").open("w") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            cfg_path = output / "config.json"
            if cfg_path.exists():
                if json.loads(cfg_path.read_text(encoding="utf-8")) != config:
                    raise ValueError(
                        "Output belongs to another source/configuration; "
                        "choose a new output directory"
                    )
            elif any(p.name != ".run.lock" for p in output.iterdir()):
                raise ValueError("Nonempty unrecognized output directory; refusing to overwrite")
            atomic_json(cfg_path, config)
            settings = {
                **config,
                "source": str(source),
                "output": str(output),
                "tesseract": str(args.tesseract.resolve()),
                "tessdata": str(args.tessdata.resolve()),
                "models": str(args.models.resolve()),
                "run_identity": run_identity,
            }
            atomic_json(output / "run-state.json", {"status": "running", "requested_pages": pages})
            try:
                result = run(settings, pages, total, args.workers)
            except Exception:
                atomic_json(
                    output / "run-state.json", {"status": "failed", "requested_pages": pages}
                )
                raise
            atomic_json(
                output / "run-state.json",
                {"status": result["status"], "run_identity": run_identity},
            )
            print(
                json.dumps(
                    {key: value for key, value in result.items() if key != "pages"},
                    ensure_ascii=False,
                )
            )
    except (ValueError, OSError, subprocess.SubprocessError, ImportError) as error:
        parser.exit(1, f"OCR: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
