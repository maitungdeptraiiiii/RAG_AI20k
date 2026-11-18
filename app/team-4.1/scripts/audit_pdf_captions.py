"""Exercise the existing no-VLM structural caption matcher on all native PDFs in a trial."""

import argparse
import hashlib
import json
from pathlib import Path

from src.core.config import FigureConfig
from src.core.privacy import mask_text
from src.domain.documents import PageText, ParsedDocument
from src.ingestion.figures import FigureProcessor
from src.ingestion.ocr.contract import sha256
from src.ingestion.ocr.trial_store import load_bundle


def run(root, bundle, output):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new empty output directory")
    loaded = load_bundle(bundle)
    pages = [json.loads(line) for line in (bundle / "pages.jsonl").read_text().splitlines()]
    selected = []
    for doc in loaded.documents:
        rows = [p for p in pages if p["doc_id"] == doc.doc_id]
        # OCR transcripts are a separate flow: native PDF geometry cannot certify OCR captions.
        if doc.format != "pdf" or not rows or not rows[0].get("source_artifact"):
            continue
        path = (root / rows[0]["source_artifact"]).resolve()
        if not path.is_relative_to(root.resolve()) or sha256(path) != doc.checksum_sha256:
            raise ValueError("Native PDF source identity mismatch")
        selected.append((doc, path, rows))
    config = FigureConfig()
    config_hash = hashlib.sha256(
        json.dumps(
            {
                "bundle": loaded.manifest["snapshot_id"],
                "code": sha256(Path(__file__)),
                "figure_config": config.model_dump(mode="json"),
                "no_vlm": True,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()[:8]
    output.mkdir(parents=True, exist_ok=True)
    processor = FigureProcessor(config, "", None, None, output)
    all_figures, all_chunks, evidence, counts = [], [], [], []
    for doc, path, rows in selected:
        print(f"Structural PDF captions: {doc.doc_id}", flush=True)
        parsed = ParsedDocument(
            document=doc,
            pages=[
                PageText(page=p["pdf_page"], page_label=p["printed_page"], text=p["text"])
                for p in rows
            ],
        )
        figures, chunks, _ = processor.process(
            path,
            doc,
            config_hash=config_hash,
            start_seq=0,
            describe=False,
            parsed=parsed,
        )
        by_id = {c.chunk_id: c for c in chunks}
        for figure in figures:
            assert figure.vlm_model == "none" and not figure.description.description_vi
            actual_image = output / figure.image_path
            assert actual_image.is_file() and sha256(actual_image) == figure.image_sha256
            all_figures.append(figure.model_dump(mode="json"))
            if figure.chunk_id:
                chunk = by_id[figure.chunk_id]
                evidence.append(
                    {
                        "chunk_id": chunk.chunk_id,
                        "figure_id": figure.figure_id,
                        "doc_id": doc.doc_id,
                        "pdf_page": figure.pdf_page,
                        "bbox": figure.bbox,
                        "source_sha256": doc.checksum_sha256,
                        "source_uri": doc.source_uri,
                        "source_artifact": str(path.relative_to(root)),
                        "evidence_kind": "native_pdf_structural_caption_unverified",
                        "facts_eligible": False,
                        "independent_approval": "pending",
                    }
                )
        all_chunks.extend(c.model_dump(mode="json") | {"text": mask_text(c.text)} for c in chunks)
        counts.append(
            {
                "doc_id": doc.doc_id,
                "figure_regions": len(figures),
                "structural_caption_chunks": len(chunks),
            }
        )
    for name, values in [
        ("figures.jsonl", all_figures),
        ("caption-chunks.jsonl", all_chunks),
        ("provenance.jsonl", evidence),
    ]:
        (output / name).write_text(
            "".join(json.dumps(v, ensure_ascii=False) + "\n" for v in values)
        )
    report = {
        "bundle_snapshot_id": loaded.manifest["snapshot_id"],
        "no_vlm": True,
        "is_quality_eval": False,
        "not_merged_into_retrieval_snapshot": True,
        "native_pdf_documents": len(selected),
        "figure_regions": len(all_figures),
        "structural_caption_chunks": len(all_chunks),
        "documents": counts,
        "excluded_flow": "Three OCR manuals require their own source geometry review",
        "config_hash": config_hash,
        "code_sha256": sha256(Path(__file__)),
        "helpers_sha256": {
            name: sha256(root / "app/team-4.1/src/ingestion" / name)
            for name in ("figures.py", "pdf_layout.py", "icons.py")
        },
        "artifacts_sha256": {
            name: sha256(output / name)
            for name in ("figures.jsonl", "caption-chunks.jsonl", "provenance.jsonl")
        },
    }
    (output / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.root.resolve(), args.bundle.resolve(), args.output.resolve())
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
