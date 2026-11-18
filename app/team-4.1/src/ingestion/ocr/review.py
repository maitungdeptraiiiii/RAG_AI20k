"""Post-OCR screening: geometric/source-text repairs, preserving all original artifacts."""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from .contract import apply_corrections, atomic_json, load_corrections, sha256
from .geometry import (
    format_columns,
    format_lines,
    groups,
    in_box,
    looks_like_index,
    plain,
    read_words,
    recover_word_spacing,
)


def column_rules(image):
    gray = np.asarray(image.convert("L")).astype(int)
    stroke = (gray < 245) & (
        gray < np.minimum(np.roll(gray, 3, axis=1), np.roll(gray, -3, axis=1)) - 8
    )
    strength = stroke[int(image.height * 0.1) : int(image.height * 0.9)].mean(axis=0)
    points = [int(np.median(g)) for g in groups(np.flatnonzero(strength > 0.55), gap=3)]
    points = [x for x in points if image.width * 0.15 < x < image.width * 0.85]
    pairs = []
    for a, b in combinations(points, 2):
        widths = [a, b - a, image.width - b]
        if all(image.width * 0.2 < w < image.width * 0.45 for w in widths):
            pairs.append((float(strength[a] + strength[b]), a, b))
    if not pairs:
        return []
    score, a, b = max(pairs)
    if score < 1.5:
        return []
    # Real full-width table grids must stay row-oriented.
    horizontal = (gray < 245) & (
        gray < np.minimum(np.roll(gray, 3, axis=0), np.roll(gray, -3, axis=0)) - 8
    )
    rows = np.flatnonzero(horizontal.sum(axis=1) > image.width * 0.7)
    if len(groups(rows)) >= 5:
        return []
    return [0, a, b, image.width]


def number_pairs(primary, secondary):
    a, b = primary.split(), secondary.split()
    result = []
    matcher = SequenceMatcher(None, [plain(w) for w in a], [plain(w) for w in b], autojunk=False)
    for tag, i, j, k, end in matcher.get_opcodes():
        if tag != "replace" or j - i != end - k:
            continue
        for old, new in zip(a[i:j], b[k:end], strict=True):
            if re.search(r"\d", old) and re.search(r"\d", new):
                if re.findall(r"\d+", old) != re.findall(r"\d+", new):
                    result.append({"primary": old, "alternative": new})
    return result


def overlay_native(words, native, origin, dpi):
    result = []
    changes = []
    scale = 72 / dpi
    for original in words:
        word = dict(original)
        old = word["text"]
        if not re.search(r"\d", old):
            result.append(word)
            continue
        box = pymupdf.Rect(
            int(word["left"]) * scale + origin[0],
            int(word["top"]) * scale + origin[1],
            (int(word["left"]) + int(word["width"])) * scale + origin[0],
            (int(word["top"]) + int(word["height"])) * scale + origin[1],
        )
        candidates = []
        for item in native:
            rect = pymupdf.Rect(item[:4])
            text = item[4]
            if not re.fullmatch(r"(?:T[.,]?)?\d[\d.,:/%A-Za-z°()-]*[.]?", text):
                continue
            overlap = (rect & box).get_area() / max(1, box.get_area())
            if overlap >= 0.5 and in_box(
                ((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2),
                list(box + (-1.5, -1.5, 1.5, 1.5)),
            ):
                candidates.append((overlap, text, rect))
        if candidates and len({candidate[1] for candidate in candidates}) == 1:
            _, text, rect = max(candidates, key=lambda c: c[0])
            if text != old:
                changes.append(
                    {
                        "old": old,
                        "new": text,
                        "bbox_pdf_points": list(box),
                        "native_bbox_pdf_points": list(rect),
                        "reason": "pdf_native_text_at_same_position",
                    }
                )
                word["text"] = text
        result.append(word)
    return result, changes


def native_running_head(native, width, height):
    """Find a single printed page number and same-row label at the outer top edge.

    Opt-in for Fadil-style heads. No number is inferred from physical PDF order.
    Bottom folios, central form numbers and ambiguous double folios are untouched.
    """
    candidates = [
        item
        for item in native
        if re.fullmatch(r"[0-9]{1,3}", item[4])
        and 0.03 * height < item[1] < item[3] < 0.11 * height
        and (item[2] < 0.13 * width or item[0] > 0.87 * width)
    ]
    if len(candidates) != 1:
        return None
    number = candidates[0]
    middle = (number[1] + number[3]) / 2
    row = sorted(
        [item for item in native if abs((item[1] + item[3]) / 2 - middle) < 3],
        key=lambda item: item[0],
    )
    return {
        "printed_page": int(number[4]),
        "label": " ".join(item[4] for item in row if item is not number),
        "bbox_pdf_points": [
            min(w[0] for w in row),
            min(w[1] for w in row),
            max(w[2] for w in row),
            max(w[3] for w in row),
        ],
        "basis": "single_native_outer_top_folio_and_same_row_words",
    }


def in_running_head(box, head):
    """Accept only boxes wholly inside the detected source row, with a small tolerance."""
    if head is None:
        return False
    row = head["bbox_pdf_points"]
    return row[1] - 2.5 <= box[1] < box[3] <= row[3] + 2.5


def review_book(
    source: Path,
    bundle: Path,
    output: Path,
    corrections: Path | None = None,
    separate_running_head: bool = False,
) -> dict:
    config = json.loads((bundle / "config.json").read_text(encoding="utf-8"))
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    if sha256(source) != config["source_sha256"] or manifest["status"] != "complete_draft":
        raise ValueError("Source or completed OCR bundle does not match")
    if output.resolve() == bundle.resolve() or bundle.resolve().is_relative_to(output.resolve()):
        raise ValueError("Review output must be separate from raw OCR")
    output.mkdir(parents=True, exist_ok=True)
    edits = load_corrections(
        corrections, config["doc_id"], config["source_sha256"], manifest["pages_expected"]
    )
    identity = {
        "source_sha256": config["source_sha256"],
        "doc_id": config["doc_id"],
        "raw_run_identity": manifest["run_identity"],
        "separate_running_head": separate_running_head,
        "source_corrections": edits,
        "review_code_sha256": sha256(Path(__file__)),
        "helper_sha256": {
            name: sha256(Path(__file__).with_name(name)) for name in ("geometry.py", "contract.py")
        },
    }
    if (output / "config.json").exists() and json.loads(
        (output / "config.json").read_text(encoding="utf-8")
    ) != identity:
        raise ValueError("Review version changed; choose a new output directory")
    atomic_json(output / "config.json", identity)
    document = pymupdf.open(source)
    records = []
    import os

    for n, page in enumerate(document, 1):
        folder = bundle / "pages" / f"pdf-{n:03}"
        raw = json.loads((folder / "page.json").read_text(encoding="utf-8"))
        dest = output / "pages" / f"pdf-{n:03}"
        dest.mkdir(parents=True, exist_ok=True)
        native = page.get_text("words")
        head = (
            native_running_head(native, page.rect.width, page.rect.height)
            if separate_running_head
            else None
        )
        changes = []
        parts = []
        issues = []
        for part in raw["parts"]:
            image = Image.open(folder / (part["part"] + ".png"))
            origin = part["bbox_pdf_points"]
            words = read_words(folder / (part["part"] + ".tsv"))
            margins = {
                (r.get("left"), r.get("top"), r.get("text"))
                for r in part.get("margin_candidates", [])
                if "left" in r
            }
            words = [w for w in words if (w["left"], w["top"], w["text"]) not in margins]
            words, native_changes = overlay_native(words, native, origin, config["dpi"])
            changes.extend(native_changes)
            if head is not None:
                scale = 72 / config["dpi"]
                words = [
                    w
                    for w in words
                    if not in_running_head(
                        [
                            int(w["left"]) * scale + origin[0],
                            int(w["top"]) * scale + origin[1],
                            (int(w["left"]) + int(w["width"])) * scale + origin[0],
                            (int(w["top"]) + int(w["height"])) * scale + origin[1],
                        ],
                        head,
                    )
                ]
            lines = []
            pixels = np.asarray(image)
            for line in part["lines"]:
                if in_running_head(line["bbox_pdf_points"], head):
                    changes.append(
                        {
                            "old": line["text"],
                            "new": "",
                            "bbox_pdf_points": line["bbox_pdf_points"],
                            "reason": "native_running_head_separated",
                        }
                    )
                    continue
                box = line["bbox_pixels"]
                matched = [
                    w
                    for w in words
                    if in_box(
                        (
                            int(w["left"]) + int(w["width"]) / 2,
                            int(w["top"]) + int(w["height"]) / 2,
                        ),
                        [box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3],
                    )
                ]
                text = " ".join(w["text"] for w in matched) or line["text"]
                text = recover_word_spacing(text, line.get("ppocr", ""))
                cut = pixels[
                    max(0, int(box[1])) : int(box[3]), max(0, int(box[0])) : int(box[2])
                ].astype(int)
                if len(text.strip()) <= 2 and text.strip() in {"A", "!", "▲", "△"} and cut.size:
                    colored = (
                        (cut[:, :, 0] > 140)
                        & (
                            ((cut[:, :, 0] > cut[:, :, 1] * 1.4) & (cut[:, :, 2] < 120))
                            | ((cut[:, :, 1] > 100) & (cut[:, :, 2] < 100))
                        )
                    ).mean()
                    if colored > 0.08 and box[2] - box[0] < 120:
                        changes.append(
                            {
                                "old": text,
                                "new": "",
                                "bbox_pdf_points": line["bbox_pdf_points"],
                                "reason": "warning_icon_kept_in_image_not_prose",
                            }
                        )
                        continue
                updated = {**line, "text": text}
                for pair in number_pairs(text, line.get("ppocr", "")):
                    issues.append(
                        {
                            **pair,
                            "text": text,
                            "bbox_pdf_points": line["bbox_pdf_points"],
                            "reason": "unresolved_numeric_readings",
                        }
                    )
                if re.match(r"^\.\s+\S", text):
                    issues.append(
                        {
                            "text": text,
                            "bbox_pdf_points": line["bbox_pdf_points"],
                            "reason": "missing_step_marker",
                        }
                    )
                lines.append(updated)
            edges = column_rules(image)
            if edges:
                text, splits = format_columns(lines, words, edges, origin, config["dpi"])
                layout = f"ruled_{len(edges)-1}_columns"
                if layout != part["layout"] or splits:
                    changes.append(
                        {
                            "reason": "column_reading_order_repaired",
                            "old_layout": part["layout"],
                            "new_layout": layout,
                            "edges_pixels": edges,
                            "split_count": len(splits),
                        }
                    )
            else:
                cells = [cell["bbox_pixels"] for cell in part["cells"]]
                text, _, layout = format_lines(
                    lines, image.width, cells, looks_like_index(lines, image.width)
                )
            parts.append(
                {
                    "part": part["part"],
                    "layout": layout,
                    "text": text,
                    "lines": lines,
                    "column_edges": edges,
                }
            )
        text = "\n\n".join(p["text"] for p in parts)
        if head is not None:
            label = (head["label"] + " | ") if head["label"] else ""
            text = f'[Đầu trang nguồn: {label}{head["printed_page"]}]\n\n' + text
        text, manual_changes = apply_corrections(text, edits, n)
        resolved_issues = []
        pending = []
        for issue in issues:
            resolved = any(
                edit["old"] == issue["text"]
                and (
                    (issue["reason"] == "missing_step_marker" and edit["new"].startswith("•"))
                    or (issue.get("primary") and issue["primary"] not in edit["new"])
                )
                for edit in manual_changes
            )
            (resolved_issues if resolved else pending).append(issue)
        issues = pending
        changes.extend(
            {**row, "reason": "assistant_source_checked: " + row["reason"]}
            for row in manual_changes
        )
        (dest / "text.txt").write_text(text, encoding="utf-8", newline="\n")
        source_link = os.path.relpath(folder / "source.png", dest)
        original_link = os.path.relpath(folder / "READY.md", dest)
        notes = "- Trạng thái: chưa kiểm độc lập\n- Lỗi/vị trí:\n"
        if (dest / "READY.md").exists() and "## Ghi nhận của bạn\n" in (
            dest / "READY.md"
        ).read_text(encoding="utf-8"):
            notes = (
                (dest / "READY.md").read_text(encoding="utf-8").split("## Ghi nhận của bạn\n", 1)[1]
            )
        (dest / "READY.md").write_text(
            f'# {config["doc_id"]} — PDF {n}, sau quét\n\n'
            '**Đã kiểm tra tự động theo trang; chưa đồng nghĩa duyệt từng chữ.**\n\n'
            '[Mục lục](../../READY.md) · [Text](text.txt) · [Nhật ký](page.json) · '
            f'[OCR trước quét]({original_link})\n\n![PDF]({source_link})\n\n'
            '## Text sau quét\n\n```text\n' + text + "\n```\n\n## Ghi nhận của bạn\n" + notes,
            encoding="utf-8",
            newline="\n",
        )
        record = {
            "pdf_page": n,
            "doc_id": config["doc_id"],
            "source_sha256": config["source_sha256"],
            "screening_status": "screened_automatically",
            "visual_review": "not_claimed_by_script",
            "running_head": head,
            "changes": changes,
            "issues": issues,
            "resolved_issues": resolved_issues,
            "parts": parts,
        }
        atomic_json(dest / "page.json", record)
        records.append(
            {
                "pdf_page": n,
                "changes": len(changes),
                "issues": len(issues),
                "numeric_issues": sum(r["reason"] == "unresolved_numeric_readings" for r in issues),
            }
        )
    result = {
        **identity,
        "pages_expected": len(document),
        "pages_screened": len(records),
        "pages_with_issues": sum(bool(r["issues"]) for r in records),
        "pages": records,
        "character_accuracy": "not established by automatic screening",
    }
    atomic_json(output / "manifest.json", result)
    rows = [
        f'# {config["doc_id"]} — sau quét từng trang',
        "",
        "Cột “nghi vấn” không phải lỗi đã xác nhận. Không sửa số theo engine mù. "
        "Xem ảnh và nhật ký; chưa duyệt facts/RAG.",
        "",
        "| PDF | Sửa từ nguồn/layout | Nghi vấn còn lại |",
        "|---|---:|---:|",
    ]
    rows += [
        f'| [{r["pdf_page"]:03}](pages/pdf-{r["pdf_page"]:03}/READY.md) | '
        f'{r["changes"]} | {r["issues"]} |'
        for r in records
    ]
    (output / "READY.md").write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    return result
