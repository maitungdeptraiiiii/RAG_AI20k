"""Document-independent OCR/review runner. Optional dependencies load only in workers."""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import re
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from .contract import apply_corrections, atomic_json, checkpoint_valid, part_boxes, sha256

_STATE = {}


def initialize(settings: dict) -> None:
    import pymupdf
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    _STATE["settings"] = settings
    _STATE["pdf"] = pymupdf.open(settings["source"])
    models = Path(settings["models"])
    _STATE["engine"] = RapidOCR(
        params={
            "Det.ocr_version": OCRVersion.PPOCRV5,
            "Det.model_type": ModelType.MOBILE,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
            "Rec.lang_type": LangRec.LATIN,
            "Det.model_path": str(models / "ch_PP-OCRv5_det_mobile.onnx"),
            "Rec.model_path": str(models / "latin_PP-OCRv5_rec_mobile.onnx"),
            "Global.use_cls": False,
            "Global.model_root_dir": str(models),
            "Global.log_level": "error",
            "Global.max_side_len": 3000,
            "Det.limit_type": "max",
            "Det.limit_side_len": 2048,
            "EngineConfig.onnxruntime.intra_op_num_threads": 1,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )


def source_numbers(text: str) -> list[str]:
    return re.findall(r"\d[\d.,:/%]*", text)


def process_page(number: int) -> dict:
    import numpy as np
    import pymupdf
    from PIL import Image

    from .geometry import (
        detect_cells,
        format_columns,
        format_lines,
        in_box,
        looks_like_index,
        read_words,
        reconcile,
        recover_word_spacing,
        ruled_column_boundaries,
        split_spanning_line,
    )

    cfg = _STATE["settings"]
    page = _STATE["pdf"][number - 1]
    folder = Path(cfg["output"]) / "pages" / f"pdf-{number:03}"
    folder.mkdir(parents=True, exist_ok=True)
    page.get_pixmap(dpi=110).save(folder / "source.png")
    (folder / "native.txt").write_text(page.get_text(), encoding="utf-8", newline="\n")
    parts = []
    warnings = []
    artifacts = ["source.png", "native.txt", "text.txt", "raw.txt", "READY.md"]
    env = os.environ.copy()
    env["TESSDATA_PREFIX"] = cfg["tessdata"]
    env["OMP_THREAD_LIMIT"] = "1"
    for part, rect in part_boxes(
        page.rect.width, page.rect.height, cfg["layout"], cfg["spread_ratio"], cfg["crop"]
    ):
        pix = page.get_pixmap(dpi=cfg["dpi"], clip=pymupdf.Rect(rect))
        image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        path = folder / part
        image.save(path.with_suffix(".png"))
        subprocess.run(
            [
                cfg["tesseract"],
                str(path.with_suffix(".png")),
                str(path),
                "-l",
                "vie+eng",
                "--psm",
                "3",
                "txt",
                "tsv",
            ],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        words = read_words(path.with_suffix(".tsv"))
        result = _STATE["engine"](str(path.with_suffix(".png")))
        atomic_json(folder / (part + "-ppocr.json"), result.to_json() or [])
        artifacts += [part + suffix for suffix in [".png", ".txt", ".tsv", "-ppocr.json"]]
        scale = 72 / cfg["dpi"]
        pixels = np.asarray(image)
        margin_candidates = []
        figure_candidates = []

        def marginal(box, image_width=image.width, pixels=pixels):
            x0, y0, x1, y1 = map(int, box)
            cx = (x0 + x1) / 2
            if not (cx < image_width * 0.05 or cx > image_width * 0.95):
                return False
            if y1 - y0 > 2 * max(1, x1 - x0):
                return True
            cut = pixels[max(0, y0) : y1, max(0, x0) : x1].astype(int)
            return bool(
                cut.size
                and (
                    (cut[:, :, 0] > cut[:, :, 1] * 1.4)
                    & (cut[:, :, 0] > cut[:, :, 2] * 1.4)
                    & (cut[:, :, 0] > 120)
                ).mean()
                > 0.5
            )

        usable = []
        for word in words:
            wb = [
                int(word["left"]),
                int(word["top"]),
                int(word["left"]) + int(word["width"]),
                int(word["top"]) + int(word["height"]),
            ]
            if marginal(wb):
                margin_candidates.append(word)
            else:
                usable.append(word)
        words = usable
        image_rects = [
            r
            for item in page.get_images()
            for r in page.get_image_rects(item[0])
            if 500 < r.get_area() < page.rect.get_area() * 0.4
        ]
        matched_ids = set()
        lines = []
        if result.txts:
            for box, candidate, score in zip(
                result.boxes, result.txts, result.scores, strict=False
            ):
                x0, y0 = map(float, box.min(axis=0))
                x1, y1 = map(float, box.max(axis=0))
                bbox = [x0, y0, x1, y1]
                if marginal(bbox):
                    margin_candidates.append({"text": candidate, "bbox_pixels": bbox})
                    continue
                pdf_box = pymupdf.Rect(
                    x0 * scale + rect[0],
                    y0 * scale + rect[1],
                    x1 * scale + rect[0],
                    y1 * scale + rect[1],
                )
                if any(
                    (r & pdf_box).get_area() / max(1, pdf_box.get_area()) > 0.8 for r in image_rects
                ):
                    figure_candidates.append(
                        {
                            "text": candidate,
                            "bbox_pdf_points": list(pdf_box),
                            "status": "image_ocr_candidate",
                        }
                    )
                    continue
                hits = [
                    (i, word)
                    for i, word in enumerate(words)
                    if in_box(
                        (
                            int(word["left"]) + int(word["width"]) / 2,
                            int(word["top"]) + int(word["height"]) / 2,
                        ),
                        [x0 - 3, y0 - 3, x1 + 3, y1 + 3],
                    )
                ]
                matched_ids.update(i for i, _ in hits)
                best = " ".join(word["text"] for _, word in hits)
                spaced = recover_word_spacing(best, candidate)
                proposed, changes = reconcile(spaced, candidate)
                selected = (
                    proposed if cfg["numeric_policy"] == "prefer-pp" else spaced
                ) or candidate
                disagreement = source_numbers(best) != source_numbers(candidate)
                if disagreement:
                    warnings.append("numeric_readings_disagree")
                lines.append(
                    {
                        "text": selected,
                        "tesseract": best,
                        "spacing_repaired": spaced != best,
                        "ppocr": candidate,
                        "ppocr_score": float(score),
                        "proposed_changes": changes,
                        "numeric_review_required": disagreement,
                        "bbox_pixels": bbox,
                        "bbox_pdf_points": [
                            x0 * scale + rect[0],
                            y0 * scale + rect[1],
                            x1 * scale + rect[0],
                            y1 * scale + rect[1],
                        ],
                    }
                )
        # Preserve high-confidence text missed by the second detector instead of dropping it.
        groups = {}
        for i, word in enumerate(words):
            if i not in matched_ids and float(word["conf"]) >= 85:
                key = (word["block_num"], word["par_num"], word["line_num"])
                groups.setdefault(key, []).append(word)
        unmatched = []
        for group in groups.values():
            x0 = min(int(word["left"]) for word in group)
            y0 = min(int(word["top"]) for word in group)
            x1 = max(int(word["left"]) + int(word["width"]) for word in group)
            y1 = max(int(word["top"]) + int(word["height"]) for word in group)
            unmatched.append(
                {
                    "text": " ".join(word["text"] for word in group),
                    "ppocr": "",
                    "tesseract": " ".join(word["text"] for word in group),
                    "bbox_pixels": [x0, y0, x1, y1],
                    "origin": "unmatched_tesseract",
                    "bbox_pdf_points": [
                        x0 * scale + rect[0],
                        y0 * scale + rect[1],
                        x1 * scale + rect[0],
                        y1 * scale + rect[1],
                    ],
                }
            )
        if groups:
            warnings.append("detector_coverage_needs_review")
        boxes = detect_cells(image)
        boxes = boxes if len(boxes) >= 8 else []
        if boxes:
            warnings.append("table_layout_provisional")
        supports_columns = (
            sum(line["bbox_pixels"][2] < image.width * 0.55 for line in lines) >= 5
            and sum(line["bbox_pixels"][0] > image.width * 0.45 for line in lines) >= 5
        )
        repaired = []
        for line in lines:
            # Shared helper uses a 300-DPI conversion; limit repairs to that DPI.
            if not boxes and supports_columns and cfg["dpi"] == 300:
                repaired.extend(split_spanning_line(line, words, image.width))
            else:
                repaired.append(line)
        edges = ruled_column_boundaries(image) if not boxes else []
        splits = []
        if edges:
            text, splits = format_columns(repaired, words, edges, rect, cfg["dpi"])
            cells, layout = [], f"ruled_{len(edges)-1}_columns"
        else:
            text, cells, layout = format_lines(
                repaired, image.width, boxes, looks_like_index(repaired, image.width)
            )
        parts.append(
            {
                "part": part,
                "bbox_pdf_points": rect,
                "layout": layout,
                "text": text,
                "lines": repaired,
                "cells": cells,
                "column_limits_pixels": edges,
                "column_splits": splits,
                "unmatched_tesseract": unmatched,
                "margin_candidates": margin_candidates,
                "figure_candidates": figure_candidates,
            }
        )
    raw_text = "\n\n".join(part["text"] for part in parts)
    text, corrections = apply_corrections(raw_text, cfg["corrections"], number)
    (folder / "raw.txt").write_text(raw_text, encoding="utf-8", newline="\n")
    (folder / "text.txt").write_text(text, encoding="utf-8", newline="\n")
    if len(text.split()) < 30:
        warnings.append("low_text")
    ready = folder / "READY.md"
    notes = "- Trạng thái: chưa kiểm\n- Lỗi/vị trí:\n- Người/ngày kiểm:\n"
    if ready.exists() and "## Ghi nhận của bạn\n" in ready.read_text(encoding="utf-8"):
        notes = ready.read_text(encoding="utf-8").split("## Ghi nhận của bạn\n", 1)[1]
    ready.write_text(
        f'# {cfg["doc_id"]} — PDF {number}\n\n'
        '**OCR nháp, cần review; không phải facts đã xác minh.**\n\n'
        '[Mục lục](../../READY.md) · [Text](text.txt) · [OCR thô](raw.txt) · '
        '[Tọa độ và cảnh báo](page.json)\n\n'
        + " · ".join(f'[Tesseract {p["part"]}]({p["part"]}.txt)' for p in parts)
        + "\n\n"
        "![PDF nguồn](source.png)\n\n## Text\n\n```text\n"
        + text
        + "\n```\n\n## Ghi nhận của bạn\n"
        + notes,
        encoding="utf-8",
        newline="\n",
    )
    record = {
        "doc_id": cfg["doc_id"],
        "source_sha256": cfg["source_sha256"],
        "run_identity": cfg["run_identity"],
        "pdf_page": number,
        "review_status": "pending",
        "words": len(text.split()),
        "warnings": sorted(set(warnings)),
        "parts": parts,
        "corrections": corrections,
        "artifact_sha256": {name: sha256(folder / name) for name in artifacts},
    }
    atomic_json(folder / "page.json", record)
    return {"pdf_page": number, "words": record["words"], "warnings": record["warnings"]}


def run(settings: dict, pages: list[int], total: int, workers: int) -> dict:
    output = Path(settings["output"])
    completed = {}
    pending = []
    for number in pages:
        folder = output / "pages" / f"pdf-{number:03}"
        if checkpoint_valid(folder, settings["run_identity"], number):
            row = json.loads((folder / "page.json").read_text(encoding="utf-8"))
            completed[number] = {key: row[key] for key in ["pdf_page", "words", "warnings"]}
        else:
            pending.append(number)
    if pending:
        with ProcessPoolExecutor(
            max_workers=workers,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=initialize,
            initargs=(settings,),
        ) as pool:
            futures = {pool.submit(process_page, number): number for number in pending}
            for future in as_completed(futures):
                row = future.result()
                completed[row["pdf_page"]] = row
                print(
                    f'{settings["doc_id"]}: PDF {row["pdf_page"]}; {row["words"]} words', flush=True
                )
    # Include previously completed pages outside a sample selection in the document manifest.
    verified = []
    for number in range(1, total + 1):
        folder = output / "pages" / f"pdf-{number:03}"
        if checkpoint_valid(folder, settings["run_identity"], number):
            record = json.loads((folder / "page.json").read_text(encoding="utf-8"))
            verified.append({key: record[key] for key in ["pdf_page", "words", "warnings"]})
    manifest = {
        "doc_id": settings["doc_id"],
        "source_sha256": settings["source_sha256"],
        "run_identity": settings["run_identity"],
        "pages_expected": total,
        "pages_completed": len(verified),
        "requested_pages": pages,
        "status": "complete_draft" if len(verified) == total else "partial_draft",
        "human_review": "pending",
        "pages": verified,
    }
    atomic_json(output / "manifest.json", manifest)
    rows = [
        f'# {settings["doc_id"]} — OCR để review',
        "",
        f"{len(verified)}/{total} trang PDF đã xử lý; tất cả chưa duyệt.",
        "",
        "Số/mã bất đồng, bảng và nội dung trong hình cần đối chiếu PDF. Không có correction "
        "tự động lấy từ tài liệu khác.",
        "",
        "| PDF | Từ | Cảnh báo |",
        "|---|---:|---|",
    ]
    for row in verified:
        number = row["pdf_page"]
        rows.append(
            f'| [{number:03}](pages/pdf-{number:03}/READY.md) | {row["words"]} | '
            f'{", ".join(row["warnings"])} |'
        )
    (output / "READY.md").write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    return manifest


def identity(config: dict) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
