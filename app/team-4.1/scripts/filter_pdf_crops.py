"""Filter existing PDF crops using source-matched local OCR geometry; no new OCR or VLM."""

import argparse
import html
import json
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image
from scipy import ndimage

from src.core.config import FigureConfig
from src.ingestion.ocr.contract import sha256
from src.ingestion.ocr.figure_assets import crop_plan
from src.ingestion.ocr.trial_store import load_bundle


def classify(image, bbox, lines, inline_icons=()):
    """Conservatively reject text regions; preserve residual illustrations and short labels."""
    image = image.convert("RGB")
    image.thumbnail((1000, 1000))
    rgb = np.asarray(image).astype(int)
    ink = (rgb.mean(axis=2) < 160) & (rgb.max(axis=2) - rgb.min(axis=2) < 65)
    height, width = ink.shape
    for box in inline_icons:
        x0, y0, x1, y1 = box
        if x1 <= bbox[0] or x0 >= bbox[2] or y1 <= bbox[1] or y0 >= bbox[3]:
            continue
        xs = [int((x - bbox[0]) * width / (bbox[2] - bbox[0])) for x in (x0, x1)]
        ys = [int((y - bbox[1]) * height / (bbox[3] - bbox[1])) for y in (y0, y1)]
        ink[
            max(0, ys[0] - 2) : min(height, ys[1] + 3), max(0, xs[0] - 2) : min(width, xs[1] + 3)
        ] = False
    # Repeated boxed pictograms and varying grayscale fills are positive visual
    # evidence, unlike uniform notice-heading backgrounds or ordinary letters.
    pictograms = []
    components, _ = ndimage.label(ink, structure=np.ones((3, 3)))
    for box in ndimage.find_objects(components):
        if box is None:
            continue
        ys, xs = box
        wp = (xs.stop - xs.start) * (bbox[2] - bbox[0]) / width
        hp = (ys.stop - ys.start) * (bbox[3] - bbox[1]) / height
        if 14 <= wp <= 36 and 14 <= hp <= 36 and 0.65 <= wp / hp <= 1.5:
            pictograms.append((xs.start, ys.start))
    icon_grid = len(pictograms) >= 3
    luminance = rgb.mean(axis=2)
    light = (luminance > 165) & (luminance < 245) & (rgb.max(axis=2) - rgb.min(axis=2) < 30)
    dense = ndimage.uniform_filter(light.astype(float), size=7) > 0.75
    shading_labels, _ = ndimage.label(dense)
    shaded = False
    for index, box in enumerate(ndimage.find_objects(shading_labels), start=1):
        if box is None:
            continue
        ys, xs = box
        pixels = luminance[box][(shading_labels[box] == index) & light[box]]
        if (
            (xs.stop - xs.start) * (bbox[2] - bbox[0]) / width >= 20
            and (ys.stop - ys.start) * (bbox[3] - bbox[1]) / height >= 20
            and pixels.size >= max(100, width * height * 0.003)
            and float(pixels.std()) > 5
        ):
            shaded = True
            break
    mask = np.zeros_like(ink)
    count = 0
    notice_heading = False
    for line in lines:
        box = line.get("bbox_pdf_points")
        if not box:
            continue
        x0, y0, x1, y1 = box
        if not (bbox[0] <= (x0 + x1) / 2 <= bbox[2] and bbox[1] <= (y0 + y1) / 2 <= bbox[3]):
            continue
        text = " ".join(line.get("text", "").casefold().split()).strip(" :!.")
        notice_heading |= text in {"chú", "chú ý", "lưu ý", "cảnh báo", "nguy hiểm"}
        letters = sum(c.isalpha() for c in text)
        if y1 - y0 > 18:
            continue  # Tall OCR hallucinations over pictograms are not prose lines.
        if letters < 2:
            continue  # Single-letter and numeric callouts remain visual evidence.
        x0, x1 = [(x - bbox[0]) * width / (bbox[2] - bbox[0]) for x in (x0, x1)]
        y0, y1 = [(y - bbox[1]) * height / (bbox[3] - bbox[1]) for y in (y0, y1)]
        mask[
            max(0, int(y0) - 3) : min(height, int(y1) + 4),
            max(0, int(x0) - 3) : min(width, int(x1) + 4),
        ] = True
        count += int(letters >= 6)
    # Long straight borders in notices/tables are not evidence of an illustration.
    horizontal = ndimage.grey_opening(ink, size=(1, max(25, width // 3)))
    vertical = ndimage.grey_opening(ink, size=(max(25, height // 3), 1))
    h = np.flatnonzero(horizontal.sum(axis=1) >= width * 0.55)
    v = np.flatnonzero(vertical.sum(axis=0) >= height * 0.4)
    framed_panel = bool(
        h.size >= 2 and v.size >= 2 and h[-1] - h[0] >= height * 0.4 and v[-1] - v[0] >= width * 0.4
    )
    ink = ink & ~horizontal & ~vertical
    residual = ink & ~mask
    labels, _ = ndimage.label(residual)
    areas = np.bincount(labels.ravel())[1:]
    largest = int(areas.max()) if areas.size else 0
    covered = float((ink & mask).sum() / max(1, ink.sum()))
    residual_ratio = float(residual.mean())
    # A substantial connected drawing survives masking; isolated OCR misses do not.
    reject = (
        count >= 2
        and covered >= 0.65
        and (residual_ratio < 0.008 or largest < max(45, width * height * 0.003))
    )
    # Dotted TOC leaders and OCR-missed letter fragments are disconnected marks,
    # not a drawing. Require several prose lines before using this fallback.
    reject |= count >= 2 and covered >= 0.35 and largest < 100 and residual_ratio < 0.08
    # Dark heading backgrounds and warning triangles may survive the text mask.
    # Only relax the residual test for an OCR notice heading and dominant body text.
    reject |= (
        count >= 4
        and (notice_heading or framed_panel)
        and covered >= 0.7
        and residual_ratio < 0.025
    )
    reject &= not (shaded or icon_grid)
    return {
        "shaded_visual": shaded,
        "pictogram_grid": icon_grid,
        "notice_heading": bool(notice_heading),
        "framed_panel": framed_panel,
        "decision": "text_panel" if reject else "keep",
        "text_lines": count,
        "text_ink_coverage": round(covered, 4),
        "residual_ink_ratio": round(residual_ratio, 4),
        "largest_residual_component": largest,
    }


def embedded_regions(region, images):
    """Select substantial source images; inline buttons alone are not illustrations."""
    inside = [
        r for r in images if r.get_area() > 0 and (r & region).get_area() >= r.get_area() * 0.85
    ]
    large = [r for r in inside if r.width >= 40 and r.height >= 35]
    icons = [
        r for r in inside if r.width >= 16 and r.height >= 16 and 0.5 <= r.width / r.height <= 2
    ]
    return large + (icons if len(icons) >= 3 else [])


def check_final_crop(image, bbox, lines, images):
    """A large embedded bitmap alone does not certify that the final crop is a figure."""
    region = pymupdf.Rect(bbox)
    inline = [list(r) for r in images if r.width <= 30 and r.height <= 20]
    result = classify(image, bbox, lines, inline_icons=inline)
    icons = [
        r
        for r in images
        if r.get_area() > 0
        and (r & region).get_area() >= r.get_area() * 0.85
        and r.width >= 16
        and r.height >= 16
        and 0.5 <= r.width / r.height <= 2
    ]
    result["icon_group_protected"] = len(icons) >= 3
    if result["icon_group_protected"]:
        result["decision"] = "keep"
    return result


def visual_core(page, area, lines, anchors=()):
    """Remove text baked into a bitmap's outer whitespace, without erasing image pixels."""
    pix = page.get_pixmap(dpi=100, clip=area, alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    ink = rgb.min(axis=2) < 245
    scale = 100 / 72
    for line in lines:
        if sum(c.isalpha() for c in line.get("text", "")) < 6:
            continue
        box = line.get("bbox_pdf_points")
        if not box:
            continue
        x0, y0, x1, y1 = box
        if not pymupdf.Rect(box).intersects(area):
            continue
        xs = [int(x * scale - pix.x) for x in (x0, x1)]
        ys = [int(y * scale - pix.y) for y in (y0, y1)]
        ink[
            max(0, ys[0] - 1) : min(pix.height, ys[1] + 2),
            max(0, xs[0] - 1) : min(pix.width, xs[1] + 2),
        ] = False
    labels, _ = ndimage.label(ink)
    areas = np.bincount(labels.ravel())
    boxes = []
    for index, box in enumerate(ndimage.find_objects(labels), start=1):
        if box is None:
            continue
        y, x = box
        if areas[index] >= 40 and x.stop - x.start >= 12 and y.stop - y.start >= 12:
            boxes.append(
                pymupdf.Rect(
                    (pix.x + x.start) / scale,
                    (pix.y + y.start) / scale,
                    (pix.x + x.stop) / scale,
                    (pix.y + y.stop) / scale,
                )
            )
    if not boxes:
        return area
    if anchors:
        boxes = [
            box
            for box in boxes
            if any(box.intersects(anchor + (-4, -4, 4, 4)) for anchor in anchors)
            or (box.get_area() >= area.get_area() * 0.06 and box.height >= area.height * 0.15)
        ]
        boxes.extend(anchors)
    result = boxes[0]
    for box in boxes[1:]:
        result |= box
    # Include nearby short labels/callouts as complete lines, never half a glyph.
    for line in lines:
        box = line.get("bbox_pdf_points")
        if box and len(line.get("text", "")) <= 24:
            label = pymupdf.Rect(box)
            if (result + (-5, -5, 5, 5)).contains((label.tl + label.br) / 2):
                result |= label & area
    return result & area


def tight_region(region, frame, lines, anchors):
    """Recover the complete source bitmap and limit padding to neighbouring text gaps."""
    core = pymupdf.Rect(region)
    if anchors:
        core = pymupdf.Rect(anchors[0])
        for anchor in anchors[1:]:
            core |= anchor
    area = (core + (-2, -2, 2, 2)) & frame
    for line in lines:
        if sum(c.isalpha() for c in line.get("text", "")) < 6:
            continue
        box = line.get("bbox_pdf_points")
        if not box:
            continue
        text = pymupdf.Rect(box)
        if text.x1 <= core.x0 or text.x0 >= core.x1:
            continue
        if text.y1 <= core.y0:
            area.y0 = max(area.y0, min(core.y0, text.y1 + 0.4))
        elif text.y0 >= core.y1:
            area.y1 = min(area.y1, max(core.y1, text.y0 - 0.4))
    return area


def gallery(output, name, rows, source):
    import os

    body = [
        "<!doctype html><meta charset='utf-8'><style>body{font-family:sans-serif}"
        "article{display:inline-block;width:300px;margin:8px;vertical-align:top}"
        "img{width:100%;height:220px;object-fit:contain}</style>",
        f"<h1>{html.escape(name)}</h1><p>Lọc bằng tọa độ OCR; chưa phải kiểm duyệt chất lượng.</p>",
    ]
    for row in rows:
        url = html.escape(os.path.relpath(source / row["image_path"], output), quote=True)
        body.append(
            f'<article><a href="{url}"><img loading="lazy" src="{url}"></a>'
            f'<p>{html.escape(row["figure_id"])}</p></article>'
        )
    (output / name).write_text("\n".join(body), encoding="utf-8", newline="\n")


def run(bundle, crops, geometry_roots, output):
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new empty output directory")
    loaded = load_bundle(bundle)
    checksums = {d.checksum_sha256: d.doc_id for d in loaded.documents}
    geometry, inputs = {}, []
    for root in geometry_roots:
        for path in sorted(root.glob("pages/pdf-*/page.json")):
            page = json.loads(path.read_text(encoding="utf-8"))
            doc_id = checksums.get(page.get("source_sha256"))
            if doc_id is None:
                raise ValueError(f"OCR geometry source checksum mismatch: {path}")
            key = (doc_id, page["pdf_page"])
            if key in geometry:
                raise ValueError(f"Duplicate OCR geometry: {key}")
            data = page.get("baseline_geometry", page)
            geometry[key] = [line for part in data.get("parts", []) for line in part["lines"]]
            inputs.append({"path": str(path), "sha256": sha256(path)})
    # Figure.bbox is the unpadded region, whereas the PNG includes the cutter's
    # padding, clipped to page bounds. Use the rendered coordinate frame for masks.
    repo = Path(__file__).resolve().parents[3]
    source_rows = [
        json.loads(x) for x in (bundle / "pages.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    frames, bitmaps, source_paths = {}, {}, {}
    config = FigureConfig()
    for doc in loaded.documents:
        row = next(p for p in source_rows if p["doc_id"] == doc.doc_id)
        source = (repo / row["source_pdf"]).resolve()
        if not source.is_relative_to(repo) or sha256(source) != doc.checksum_sha256:
            raise ValueError("PDF source identity mismatch")
        source_paths[doc.doc_id] = source
        with pymupdf.open(source) as pdf:
            for page in pdf:
                key = (doc.doc_id, page.number + 1)
                frames[key] = page.rect
                bitmaps[key] = [pymupdf.Rect(im["bbox"]) for im in page.get_image_info()]
    figures = [
        json.loads(x) for x in (crops / "figures.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    kept, rejected, decisions = [], [], []
    for figure in figures:
        path = crops / figure["image_path"]
        if (
            not path.resolve().is_relative_to(crops.resolve())
            or sha256(path) != figure["image_sha256"]
        ):
            raise ValueError("Crop identity mismatch")
        key = (figure["doc_id"], figure["pdf_page"])
        if key not in geometry:
            raise ValueError(f"Missing OCR geometry: {key}")
        with Image.open(path) as image:
            region = pymupdf.Rect(figure["bbox"])
            pad = config.bbox_padding_pt
            area = (region + (-pad, -pad, pad, pad)) & frames[key]
            # Pixmaps round outward to device pixels.
            device = (area * (config.render_dpi / 72)).irect
            render_bbox = [v * 72 / config.render_dpi for v in device]
            if max(abs(image.width - device.width), abs(image.height - device.height)) > 2:
                raise ValueError("Crop render dimensions differ from cutter defaults")
            inline = [list(r) for r in bitmaps[key] if r.width <= 30 and r.height <= 20]
            result = classify(image, render_bbox, geometry[key], inline_icons=inline)
        anchors = embedded_regions(region, bitmaps[key])
        protected = bool(anchors)
        result["embedded_visual_protected"] = bool(protected)
        if protected:
            result["decision"] = "keep"
        decisions.append({"figure_id": figure["figure_id"], **result})
        (rejected if result["decision"] == "text_panel" else kept).append(figure)
    output.mkdir(parents=True, exist_ok=True)
    recrops, accepted = [], []
    by_decision = {row["figure_id"]: row for row in decisions}
    for doc_id in sorted({f["doc_id"] for f in kept}):
        with pymupdf.open(source_paths[doc_id]) as pdf:
            for figure in (f for f in kept if f["doc_id"] == doc_id):
                key = (doc_id, figure["pdf_page"])
                region = pymupdf.Rect(figure["bbox"])
                anchors = embedded_regions(region, bitmaps[key])
                page = pdf[figure["pdf_page"] - 1]
                if anchors:
                    # The bitmap may be only one component of a vector/bitmap
                    # composition (e.g. cover photos and overlaid arrows).
                    # Inspect the complete old region plus recovered bitmap extents.
                    composition = pymupdf.Rect(region)
                    for anchor in anchors:
                        composition |= anchor
                    focused = [visual_core(page, r, geometry[key]) for r in anchors]
                    anchors = [visual_core(page, composition & frames[key], geometry[key], focused)]
                area = tight_region(region, frames[key], geometry[key], anchors)
                pix = page.get_pixmap(dpi=200, clip=area, alpha=False)
                actual_bbox = [
                    pix.x * 72 / 200,
                    pix.y * 72 / 200,
                    (pix.x + pix.width) * 72 / 200,
                    (pix.y + pix.height) * 72 / 200,
                ]
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                final = check_final_crop(image, actual_bbox, geometry[key], bitmaps[key])
                decision = by_decision[figure["figure_id"]]
                decision["initial_decision"] = decision["decision"]
                decision["final_check"] = final
                decision["decision"] = final["decision"]
                recrops.append(
                    {
                        "figure_id": figure["figure_id"],
                        "original_bbox": figure["bbox"],
                        "original_image_sha256": figure["image_sha256"],
                        "render_bbox": list(area),
                        "method": "source_bitmap" if anchors else "region_low_padding",
                        "final_decision": final["decision"],
                    }
                )
                if final["decision"] == "text_panel":
                    rejected.append(figure)
                    continue
                target = output / figure["image_path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(pix.tobytes("png"))
                figure["bbox"] = actual_bbox
                figure["image_sha256"] = sha256(target)
                accepted.append(figure)
    kept = accepted
    for name, rows in [
        ("figures.jsonl", kept),
        ("rejected-text-panels.jsonl", rejected),
        ("decisions.jsonl", decisions),
        ("geometry-inputs.jsonl", inputs),
        ("recrops.jsonl", recrops),
    ]:
        (output / name).write_text(
            "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows),
            encoding="utf-8",
            newline="\n",
        )
    report = {
        "input_regions": len(figures),
        "kept": len(kept),
        "text_panels": len(rejected),
        "rejected_after_recrop": sum(
            row.get("final_check", {}).get("decision") == "text_panel" for row in decisions
        ),
        "no_vlm": True,
        "new_ocr_calls": 0,
        "production_changed": False,
        "output_images_self_contained": True,
        "output_render_dpi": 200,
        "output_max_padding_pt": 2,
        "source_figures_sha256": sha256(crops / "figures.jsonl"),
        "code_sha256": sha256(Path(__file__)),
        "figure_config": config.model_dump(mode="json"),
        "documents": {},
    }
    for doc_id in sorted({f["doc_id"] for f in figures}):
        report["documents"][doc_id] = {
            "kept": sum(f["doc_id"] == doc_id for f in kept),
            "text_panels": sum(f["doc_id"] == doc_id for f in rejected),
        }
    (output / "summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    registered = crop_plan(
        [(doc, sum(p["doc_id"] == doc.doc_id for p in source_rows)) for doc in loaded.documents],
        kept,
        {row["figure_id"]: row["render_bbox"] for row in recrops},
    )
    (output / "crop-plan.json").write_text(
        json.dumps(registered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    gallery(output, "REVIEW.html", kept, output)
    gallery(output, "REJECTED.html", rejected, crops)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "crops", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--geometry-root", type=Path, action="append", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.bundle, args.crops, args.geometry_root, args.output), indent=2))


if __name__ == "__main__":
    main()
