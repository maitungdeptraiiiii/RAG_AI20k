"""Materialize explicitly selected, source-reviewed transcripts without rerunning OCR."""

import argparse
import html
import json
import os
from pathlib import Path

from src.ingestion.ocr.contract import apply_corrections, load_corrections, sha256


def curate(source, baseline, transcripts, output, *, baseline_text="reviewed.txt"):
    if baseline_text not in {"reviewed.txt", "text.txt"}:
        raise ValueError("Select reviewed.txt or text.txt explicitly")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new empty output directory")
    original = json.loads((baseline / "manifest.json").read_text(encoding="utf-8"))
    digest = sha256(source)
    if digest != original["source_sha256"]:
        raise ValueError("Source PDF hash mismatch")
    total = original["pages_expected"]
    corrections_path = transcripts / "corrections.json"
    correction_meta = json.loads(corrections_path.read_text(encoding="utf-8"))
    edits = load_corrections(corrections_path, correction_meta["doc_id"], digest, total)
    log_path = transcripts / "review-log.json"
    log = json.loads(log_path.read_text(encoding="utf-8"))
    if sorted(r["pdf_page"] for r in log) != list(range(1, total + 1)):
        raise ValueError("Incomplete page review log")
    if {p.name for p in transcripts.glob("pdf-*.txt")} != {
        f"pdf-{n:03}.txt" for n in range(1, total + 1)
    }:
        raise ValueError("Missing/unexpected page transcript")
    records, texts = [], []
    for row in sorted(log, key=lambda r: r["pdf_page"]):
        n = row["pdf_page"]
        folder = baseline / f"pages/pdf-{n:03}"
        selected = folder / baseline_text
        transcript = transcripts / f"pdf-{n:03}.txt"
        before = selected.read_text(encoding="utf-8")
        after, applied = apply_corrections(before, edits, n)
        record = json.loads((folder / "page.json").read_text(encoding="utf-8"))
        if (
            record["source_sha256"] != digest
            or record["pdf_page"] != n
            or row["source_sha256"] != digest
            or row["before_text_sha256"] != sha256(selected)
            or row["after_text_sha256"] != sha256(transcript)
            or after != transcript.read_text(encoding="utf-8")
        ):
            raise ValueError(f"Transcript/review/source mismatch on PDF {n}")
        records.append(
            {
                "pdf_page": n,
                "source_sha256": digest,
                "baseline_transcript": str(selected),
                "baseline_text_sha256": sha256(selected),
                "raw_ocr_text_sha256": sha256(folder / "text.txt"),
                "baseline_metadata_sha256": sha256(folder / "page.json"),
                "transcript_sha256": sha256(transcript),
                "review_status": row["review_status"],
                "manual_changes": applied,
                "independent_approval": "pending",
                "facts_eligible": False,
                "baseline_geometry": record,
            }
        )
        texts.append(after)
    # Validate every source, transcript and correction before writing any output.
    output.mkdir(parents=True, exist_ok=True)
    links = []
    for record, text in zip(records, texts, strict=True):
        n = record["pdf_page"]
        folder = output / f"pages/pdf-{n:03}"
        folder.mkdir(parents=True)
        (folder / "text.txt").write_text(text, encoding="utf-8", newline="\n")
        (folder / "page.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        source_link = os.path.relpath(source, folder)
        (folder / "READY.md").write_text(
            f"# PDF {n} — chờ người duyệt độc lập\n\n"
            f"[PDF gốc]({source_link}#page={n}) · [Bản chữ](text.txt) · [Provenance](page.json)\n\n"
            f"```text\n{text}\n```\n",
            encoding="utf-8",
            newline="\n",
        )
        links.append(f'<a href="#p{n}">{n}</a>')
    source_link = os.path.relpath(source, output)
    body = "".join(
        f'<section id="p{r["pdf_page"]}"><h2>PDF {r["pdf_page"]}</h2>'
        f'<a href="{html.escape(source_link, quote=True)}#page={r["pdf_page"]}">Mở PDF nguồn</a>'
        f'<pre>{html.escape(t)}</pre></section>'
        for r, t in zip(records, texts, strict=True)
    )
    (output / "REVIEW.html").write_text(
        '<!doctype html><html lang="vi"><meta charset="utf-8"><title>OCR source review</title>'
        "<style>body{max-width:1100px;margin:30px auto;font:17px sans-serif}"
        "pre{white-space:pre-wrap}"
        "nav a{display:inline-block;padding:8px}section{border-top:1px solid #bbb}</style>"
        "<h1>Bản chữ OCR chờ bạn duyệt</h1><p>Đã qua lượt đối chiếu của trợ lý; "
        "chưa phải facts được duyệt. "
        "Xem nhật ký từng trang cho các chi tiết chưa xác minh.</p><nav>"
        + " ".join(links)
        + "</nav>"
        + body
        + "</html>",
        encoding="utf-8",
        newline="\n",
    )
    manifest = {
        "doc_id": correction_meta["doc_id"],
        "source_sha256": digest,
        "pages_expected": total,
        "pages_completed": total,
        "algorithm": "explicit-reviewed-transcript-curation-v1",
        "no_vlm": True,
        "baseline_manifest_sha256": sha256(baseline / "manifest.json"),
        "baseline_text_filename": baseline_text,
        "corrections_sha256": sha256(corrections_path),
        "review_log_sha256": sha256(log_path),
        "curation_code_sha256": sha256(Path(__file__)),
        "independent_approval": "pending",
        "facts_eligible": False,
        "page_text_sha256": {str(r["pdf_page"]): r["transcript_sha256"] for r in records},
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "baseline", "transcripts", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument(
        "--baseline-text", choices=["reviewed.txt", "text.txt"], default="reviewed.txt"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            curate(
                args.source,
                args.baseline,
                args.transcripts,
                args.output,
                baseline_text=args.baseline_text,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
