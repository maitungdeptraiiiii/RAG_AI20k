"""Inventory local source images and structural captions, without VLM or remote calls."""

import argparse
import hashlib
import html
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

from src.core.config import FigureConfig
from src.core.privacy import mask_text
from src.domain.documents import PageText, ParsedDocument
from src.ingestion.figures import FigureProcessor
from src.ingestion.ocr.contract import sha256
from src.ingestion.ocr.trial_store import load_bundle
from src.ingestion.om_figures import read_figures


def _inside(root, value):
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Source/image path escapes repository")
    return path


def pdf_image_bytes(pdf, page, info):
    """Keep original bitmap bytes; inline images need a literal PDF-region render."""
    if info["xref"]:
        raw = pdf.extract_image(info["xref"])
        return raw["image"], raw["ext"], "original_bitmap"
    rect = pymupdf.Rect(info["bbox"]) & page.rect
    if rect.is_empty or rect.is_infinite:
        raise ValueError("Invalid inline image bounds")
    return page.get_pixmap(clip=rect, dpi=200).tobytes("png"), "png", "source_region_render_200dpi"


def audit(root: Path, bundle: Path, output: Path):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new empty output directory")
    loaded = load_bundle(bundle)
    pages = [json.loads(line) for line in (bundle / "pages.jsonl").read_text().splitlines()]
    by_doc = defaultdict(list)
    for page in pages:
        by_doc[page["doc_id"]].append(page)
    sources = {}
    for doc in loaded.documents:
        rows = by_doc[doc.doc_id]
        value = next(
            (
                p.get("source_artifact") or p.get("source_pdf")
                for p in rows
                if p.get("source_artifact") or p.get("source_pdf")
            ),
            None,
        )
        if value:
            path = _inside(root, value)
            if sha256(path) != doc.checksum_sha256:
                raise ValueError(f"Source hash drift: {doc.doc_id}")
            sources[doc.doc_id] = path
    output.mkdir(parents=True, exist_ok=True)
    audit_config_hash = hashlib.sha256(
        json.dumps(
            {
                "bundle": loaded.manifest["snapshot_id"],
                "code": sha256(Path(__file__)),
                "kind": "image_caption_audit_only",
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()[:8]
    # No describer/store: this branch must never call a model or a database.
    processor = FigureProcessor(FigureConfig(), "", None, None, output)
    inventory, caption_chunks, counts, pending = [], [], [], []
    for doc in loaded.documents:
        if doc.doc_id not in sources or doc.format == "markdown":
            continue
        path = sources[doc.doc_id]
        units = by_doc[doc.doc_id]
        if doc.format == "html":
            found = read_figures(path.read_text())
            parsed = ParsedDocument(
                document=doc,
                pages=[
                    PageText(
                        section_id=p["section_id"], section_path=p["section_path"], text=p["text"]
                    )
                    for p in units
                ],
            )
            figures, chunks, _ = processor.process(
                path,
                doc,
                config_hash=audit_config_hash,
                start_seq=0,
                describe=False,
                parsed=parsed,
            )
            # Separate config identity prevents collisions with text snapshot chunk IDs.
            chunk_map = {c.chunk_id: c for c in chunks}
            actual = {f.figure_id: f for f in figures}
            page_map = {p["section_id"]: p for p in units}
            matched = 0
            for item in found:
                figure_id = f"{doc.doc_id}#{item.section_id}-{item.order:02d}"
                figure = actual.get(figure_id)
                page = page_map.get(item.section_id)
                caption = (
                    mask_text(chunk_map[figure.chunk_id].text) if figure and figure.chunk_id else ""
                )
                matched += bool(caption)
                inventory.append(
                    {
                        "figure_id": figure_id,
                        "doc_id": doc.doc_id,
                        "source_sha256": doc.checksum_sha256,
                        "source_uri": doc.source_uri,
                        "pdf_page": None,
                        "section_id": item.section_id,
                        "evidence_unit": f"{doc.doc_id}@s{item.section_id}",
                        "section_path": page["section_path"] if page else [],
                        "source_image_uri": item.url,
                        "image_path": figure.image_path if figure else None,
                        "image_sha256": figure.image_sha256 if figure else None,
                        "caption": caption,
                        "caption_kind": "source_legend_structural_match"
                        if caption
                        else "section_context_only",
                        "context": mask_text(page["text"][:500]) if page else "",
                        "issues": figure.callout_issues if figure else ["local_image_missing"],
                        "content_verified": False,
                        "facts_eligible": False,
                        "independent_approval": "pending",
                    }
                )
            caption_chunks.extend(
                c.model_dump(mode="json") | {"text": mask_text(c.text)} for c in chunks
            )
            counts.append(
                {
                    "doc_id": doc.doc_id,
                    "format": "html",
                    "image_occurrences": len(found),
                    "local_images": len(figures),
                    "with_source_legend": matched,
                }
            )
        else:
            # Bitmap occurrence inventory; vector-only drawings are explicitly not covered.
            occurrences = 0
            with pymupdf.open(path) as pdf:
                for page in units:
                    n = page["pdf_page"]
                    pdf_page = pdf[n - 1]
                    for order, info in enumerate(pdf_page.get_image_info(xrefs=True), 1):
                        xref = info["xref"]
                        figure_id = f"{doc.doc_id}#bitmap-{n:03}-{order:03}"
                        issues = []
                        image_path, image_hash, artifact_kind = None, None, "outside_visible_page"
                        if not xref and (pymupdf.Rect(info["bbox"]) & pdf_page.rect).is_empty:
                            # Some PDFs contain inline references completely outside the crop box.
                            # Keep the record without inventing pixels for invisible content.
                            issues.append("inline_image_outside_visible_page")
                        else:
                            raw, extension, artifact_kind = pdf_image_bytes(pdf, pdf_page, info)
                            name = str(xref) if xref else f"inline-{n:03}-{order:03}"
                            relative = f"bitmaps/{doc.doc_id}/{name}.{extension}"
                            target = output / relative
                            target.parent.mkdir(parents=True, exist_ok=True)
                            target.write_bytes(raw)
                            image_path, image_hash = relative, hashlib.sha256(raw).hexdigest()
                        area = pymupdf.Rect(info["bbox"]).get_area() / pdf_page.rect.get_area()
                        if area >= 0.8:
                            issues.append("likely_full_page_scan_not_an_individual_figure")
                        if page["excluded_reason"]:
                            issues.append("page_excluded_from_retrieval")
                        inventory.append(
                            {
                                "figure_id": figure_id,
                                "doc_id": doc.doc_id,
                                "source_sha256": doc.checksum_sha256,
                                "source_uri": doc.source_uri,
                                "pdf_page": n,
                                "section_id": None,
                                "evidence_unit": f"{doc.doc_id}@p{n}",
                                "bbox": info["bbox"],
                                "section_path": page["section_path"]
                                if "section_path" in page
                                else [],
                                "image_path": image_path,
                                "image_sha256": image_hash,
                                "image_artifact_kind": artifact_kind,
                                "caption": "",
                                "caption_kind": "page_context_only",
                                "context": page["text"][:500],
                                "issues": issues,
                                "content_verified": False,
                                "facts_eligible": False,
                                "independent_approval": "pending",
                            }
                        )
                        occurrences += 1
            counts.append(
                {
                    "doc_id": doc.doc_id,
                    "format": "pdf",
                    "image_occurrences": occurrences,
                    "with_source_legend": 0,
                }
            )
            pending.append(
                {
                    "doc_id": doc.doc_id,
                    "reason": "PDF vector drawings and semantic caption matching not evaluated",
                }
            )
    for name, rows in [("images.jsonl", inventory), ("caption-chunks.jsonl", caption_chunks)]:
        (output / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    cards = []
    for item in inventory:
        location = " › ".join(item["section_path"]) or f"PDF {item['pdf_page']}"
        query = " ".join([item["doc_id"], location, item["caption"], item["context"]])
        image_tag = (
            f'<img loading="lazy" src="{html.escape(item["image_path"], quote=True)}">'
            if item["image_path"]
            else "<p>Thiếu ảnh local</p>"
        )
        source = sources[item["doc_id"]]
        source_url = os.path.relpath(source, output)
        if item["pdf_page"]:
            source_url += f'#page={item["pdf_page"]}'
        cards.append(
            f'<article data-search="{html.escape(query.casefold(), quote=True)}">'
            f'<h2>{html.escape(item["doc_id"])} — {html.escape(location)}</h2>'
            f'{image_tag}<p>{html.escape(item["figure_id"])}</p>'
            f'<p>{html.escape(item["caption_kind"])}</p><pre>{html.escape(item["caption"])}</pre>'
            f'<details><summary>Ngữ cảnh nguồn, chưa xác minh nội dung ảnh</summary>'
            f'<pre>{html.escape(item["context"])}</pre></details>'
            f'<a href="{html.escape(source_url, quote=True)}">Mở nguồn</a></article>'
        )
    (output / "REVIEW.html").write_text(
        '<!doctype html><html lang="vi"><meta charset="utf-8">'
        "<title>Image structural review</title>"
        "<style>body{font:16px sans-serif;margin:24px}input{padding:12px;width:90%}"
        "article{border:1px solid #aaa;padding:15px;margin:15px 0}"
        "img{max-width:600px;max-height:360px}"
        "pre{white-space:pre-wrap}</style><h1>Kiểm hình theo cấu trúc nguồn — không VLM</h1>"
        "<p>Ngữ cảnh trang/mục không xác nhận nội dung hình. Chưa duyệt độc lập.</p>"
        '<input id="q" placeholder="Tìm theo doc_id, mục hoặc chữ chú giải"><div id="cards">'
        + "".join(cards)
        + '</div><script>document.getElementById("q").oninput=e=>{'
        "const terms=e.target.value.toLocaleLowerCase().split(/\s+/).filter(Boolean);"
        'for(const card of document.querySelectorAll("article"))'
        "card.hidden=!terms.every(t=>card.dataset.search.includes(t));};</script></html>"
    )
    summary = {
        "bundle_snapshot_id": loaded.manifest["snapshot_id"],
        "audit_chunk_config_hash": audit_config_hash,
        "no_vlm": True,
        "is_quality_eval": False,
        "purpose": "structural_caption_coverage_spike",
        "total_image_occurrences": len(inventory),
        "html_caption_count": len(caption_chunks),
        "caption_kind_counts": dict(Counter(r["caption_kind"] for r in inventory)),
        "issues": dict(Counter(i for r in inventory for i in r["issues"])),
        "documents": counts,
        "pending": pending,
        "code_sha256": sha256(Path(__file__)),
        "helpers_sha256": {
            name: sha256(root / "app/team-4.1/src/ingestion" / name)
            for name in ("figures.py", "om_figures.py")
        },
        "artifacts_sha256": {
            name: sha256(output / name)
            for name in ("images.jsonl", "caption-chunks.jsonl", "REVIEW.html")
        },
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.root.resolve(), args.bundle.resolve(), args.output.resolve())
    print(
        json.dumps(
            {k: v for k, v in result.items() if k not in {"documents", "pending"}},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
