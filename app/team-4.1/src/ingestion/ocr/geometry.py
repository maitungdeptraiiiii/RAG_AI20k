"""Reusable OCR geometry and candidate reconciliation, extracted from the Lux experiment.

No source document, page count, output path or book-specific corrections live here.
"""

import csv
import re
import unicodedata
from difflib import SequenceMatcher

import numpy as np
from scipy import ndimage


def groups(values, gap=3):
    result = []
    for value in values:
        if result and value - result[-1][-1] <= gap:
            result[-1].append(int(value))
        else:
            result.append([int(value)])
    return result


def runs(row):
    edges = np.diff(np.r_[False, row, False].astype(int))
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=False))


def cells(image):
    gray = np.asarray(image.convert("L"))
    # Gray grid lines survive threshold; red sidebars are excluded by dark-neutral test.
    rgb = np.asarray(image.convert("RGB")).astype(int)
    neutral = rgb.max(axis=2) - rgb.min(axis=2) < 35
    ink = (gray < 210) & neutral
    horizontal = []
    for y, row in enumerate(ink):
        spans = [(int(a), int(b)) for a, b in runs(row) if b - a > image.width * 0.25]
        if spans:
            a, b = max(spans, key=lambda s: s[1] - s[0])
            horizontal.append((y, a, b))
    bands = groups([v[0] for v in horizontal])
    lines = []
    lookup = {y: (a, b) for y, a, b in horizontal}
    for band in bands:
        y = band[len(band) // 2]
        a, b = lookup[y]
        lines.append((y, a, b))
    found = []
    for (y0, a0, b0), (y1, a1, b1) in zip(lines, lines[1:], strict=False):
        if not 25 <= y1 - y0 <= image.height * 0.35:
            continue
        a, b = max(a0, a1), min(b0, b1)
        if b - a < image.width * 0.25:
            continue
        strength = ink[y0 + 3 : y1 - 2, max(0, a - 3) : min(image.width, b + 4)].mean(axis=0)
        xs = [int(np.median(g)) + max(0, a - 3) for g in groups(np.flatnonzero(strength > 0.7))]
        for x0, x1 in zip(xs, xs[1:], strict=False):
            if x1 - x0 > 35:
                found.append([x0, y0, x1, y1])
    return found


def detect_cells(image):
    gray = np.asarray(image.convert("L")).astype(int)
    rgb = np.asarray(image.convert("RGB")).astype(int)
    neutral = rgb.max(axis=2) - rgb.min(axis=2) < 35
    ink = (gray < 245) & neutral
    # Only locally thin strokes, rather than entire filled gray header rectangles.
    h = ink & (gray < np.minimum(np.roll(gray, 3, axis=0), np.roll(gray, -3, axis=0)) - 8)
    v = ink & (gray < np.minimum(np.roll(gray, 3, axis=1), np.roll(gray, -3, axis=1)) - 8)
    h = ndimage.binary_closing(h, structure=np.ones((1, 5)))
    v = ndimage.binary_closing(v, structure=np.ones((5, 1)))
    horizontal = []
    for y, row in enumerate(h):
        spans = [(a, b) for a, b in runs(row) if b - a > image.width * 0.25]
        if spans:
            a, b = max(spans, key=lambda pair: pair[1] - pair[0])
            horizontal.append((y, int(a), int(b)))
    lookup = {y: (a, b) for y, a, b in horizontal}
    lines = []
    for group in groups([r[0] for r in horizontal]):
        y = group[len(group) // 2]
        a, b = lookup[y]
        lines.append((y, a, b))
    cells = []
    for (y0, a0, b0), (y1, a1, b1) in zip(lines, lines[1:], strict=False):
        if not 25 < y1 - y0 < image.height * 0.35:
            continue
        a, b = max(a0, a1), min(b0, b1)
        if b - a < image.width * 0.25:
            continue
        strength = v[y0 + 4 : y1 - 3, max(0, a - 4) : min(image.width, b + 5)].mean(axis=0)
        xs = [int(np.median(g)) + max(0, a - 4) for g in groups(np.flatnonzero(strength > 0.6))]
        cells.extend([x0, y0, x1, y1] for x0, x1 in zip(xs, xs[1:], strict=False) if x1 - x0 > 35)
    return cells


def isolated_symbol(image, box):
    x0, y0, x1, y1 = map(int, box)
    crop = np.array(image.convert("L"))[y0 + 6 : y1 - 6, x0 + 6 : x1 - 6]
    if crop.size == 0:
        return None
    labels, _ = ndimage.label(crop < 130)
    objects = ndimage.find_objects(labels)
    candidates = []
    total = (crop < 130).sum()
    for index, region in enumerate(objects, 1):
        if region is None:
            continue
        yy, xx = region
        w, h = xx.stop - xx.start, yy.stop - yy.start
        area = (labels[region] == index).sum()
        if (
            8 <= w <= 60
            and 8 <= h <= 60
            and 0.65 < w / h < 1.4
            and area > 20
            and area / max(1, total) > 0.9
        ):
            fill = float(area / (w * h))
            candidates.append(
                {
                    "symbol": "●" if fill > 0.6 else "○",
                    "fill_ratio": fill,
                    "ink_pixels": int(area),
                    "bbox_pixels": [
                        x0 + 6 + xx.start,
                        y0 + 6 + yy.start,
                        x0 + 6 + xx.stop,
                        y0 + 6 + yy.stop,
                    ],
                }
            )
    return candidates[0] if len(candidates) == 1 else None


def plain(text):
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn").strip('.,:;!?"')


def numeric(text):
    # Numeric/code tokens only; no Vietnamese label replacement here.
    return bool(re.search(r"\d", text)) and bool(
        re.fullmatch(r'[A-Za-z0-9.,:/%x×+*°()\[\]"“”−-]+', text)
    )


def reconcile(best, rapid, right_margin=False):
    changes = []
    # Index page numbers are detected separately from their labels.
    if re.fullmatch(r"[. ]*\d{1,3}", rapid):
        final = rapid.lstrip(". ")
        if final != best:
            changes.append({"old": best, "new": final, "reason": "independent_index_number_box"})
        return final, changes
    a, b = best.split(), rapid.split()
    if not a:
        return rapid, [{"old": "", "new": rapid, "reason": "no_tesseract_tokens_in_detected_box"}]
    matcher = SequenceMatcher(None, [plain(w) for w in a], [plain(w) for w in b], autojunk=False)
    for tag, i, j, k, end in reversed(matcher.get_opcodes()):
        if tag == "replace" and j - i == end - k:
            for ai, bi in zip(range(i, j), range(k, end), strict=False):
                if (
                    (numeric(a[ai]) or "/" in a[ai])
                    and re.search(r"\d", b[bi])
                    and sum(c.isdigit() for c in b[bi]) >= sum(c.isdigit() for c in a[ai])
                    and a[ai] != b[bi]
                ):
                    changes.append(
                        {
                            "old": a[ai],
                            "new": b[bi],
                            "reason": "numeric_or_code_engine_disagreement",
                        }
                    )
                    a[ai] = b[bi]
    return " ".join(a), changes


def read_words(path):
    with path.open() as f:
        return [
            r
            for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
            if r["text"].strip() and r["level"] == "5"
        ]


def center(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def in_box(point, box):
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def ordered_rows(lines):
    rows = []
    for line in sorted(lines, key=lambda r: (center(r["bbox_pixels"])[1], r["bbox_pixels"][0])):
        y = center(line["bbox_pixels"])[1]
        if rows and abs(y - rows[-1]["y"]) < max(
            10, (line["bbox_pixels"][3] - line["bbox_pixels"][1]) * 0.55
        ):
            rows[-1]["lines"].append(line)
        else:
            rows.append({"y": y, "lines": [line]})
    return [
        "\t".join(r["text"] for r in sorted(row["lines"], key=lambda r: r["bbox_pixels"][0]))
        for row in rows
    ]


def format_lines(lines, width, table_cells, force_rows=False):
    if table_cells:
        rows = []
        assigned = set()
        for index, box in enumerate(sorted(table_cells, key=lambda b: (b[1], b[0]))):
            inside = [(i, r) for i, r in enumerate(lines) if in_box(center(r["bbox_pixels"]), box)]
            assigned.update(i for i, _ in inside)
            rows.append(
                {
                    "bbox_pixels": box,
                    "text": " ".join(
                        r["text"] for _, r in sorted(inside, key=lambda ir: ir[1]["bbox_pixels"][1])
                    ),
                    "cell": index,
                }
            )
        # Preserve cell boundaries with tabs; no inferred model/trim/header semantics.
        free = [r for i, r in enumerate(lines) if i not in assigned]
        top = min(b[1] for b in table_cells)
        bottom = max(b[3] for b in table_cells)
        above = [r for r in free if r["bbox_pixels"][3] < top]
        below = [r for r in free if r["bbox_pixels"][1] > bottom]
        within = [r for r in free if r not in above and r not in below]
        before, _, _ = format_lines(above, width, [], force_rows) if above else ("", [], "")
        after, _, _ = format_lines(below, width, [], force_rows) if below else ("", [], "")
        return "\n".join([before, *ordered_rows(within + rows), after]).strip(), rows, "ruled_cells"
    crossing = [
        r
        for r in lines
        if r["bbox_pixels"][0] < width * 0.43 and r["bbox_pixels"][2] > width * 0.57
    ]
    if crossing and len(crossing) <= 6 and not force_rows:
        lo = min(r["bbox_pixels"][1] for r in lines)
        hi = max(r["bbox_pixels"][3] for r in lines)
        cutoff = max(r["bbox_pixels"][3] for r in crossing) + 3
        if cutoff < lo + (hi - lo) * 0.4:
            above = [r for r in lines if r["bbox_pixels"][1] < cutoff]
            below = [r for r in lines if r not in above]
            if below:
                tail, _, _ = format_lines(below, width, [], force_rows)
                return "\n".join([*ordered_rows(above), tail]), [], "mixed_width_blocks"
    left = [r for r in lines if center(r["bbox_pixels"])[0] < width * 0.5]
    right = [r for r in lines if center(r["bbox_pixels"])[0] >= width * 0.5]
    if not force_rows and len(crossing) <= 1 and len(left) > 3 and len(right) > 3:
        return (
            "\n".join(ordered_rows(left) + [""] + ordered_rows(right)),
            [],
            "two_columns_detected",
        )
    return "\n".join(ordered_rows(lines)), [], "natural_rows"


def split_spanning_line(line, words, width):
    box = line["bbox_pixels"]
    if not (box[0] < width * 0.43 and box[2] > width * 0.57) or any(
        c.isdigit() for c in line["text"]
    ):
        return [line]
    matched = [
        w
        for w in words
        if box[0] - 3 <= int(w["left"]) + int(w["width"]) / 2 <= box[2] + 3
        and box[1] - 3 <= int(w["top"]) + int(w["height"]) / 2 <= box[3] + 3
    ]
    left = [w for w in matched if int(w["left"]) + int(w["width"]) / 2 < width * 0.5]
    right = [w for w in matched if w not in left]
    if len(left) < 2 or len(right) < 2:
        return [line]
    left_edge = max(int(w["left"]) + int(w["width"]) for w in left)
    right_edge = min(int(w["left"]) for w in right)
    if right_edge - left_edge < width * 0.02:
        return [line]
    scale = 72 / 300
    origin_x = line["bbox_pdf_points"][0] - box[0] * scale
    origin_y = line["bbox_pdf_points"][1] - box[1] * scale
    result = []
    for group in [left, right]:
        bbox = [
            min(int(w["left"]) for w in group),
            min(int(w["top"]) for w in group),
            max(int(w["left"]) + int(w["width"]) for w in group),
            max(int(w["top"]) + int(w["height"]) for w in group),
        ]
        text = " ".join(w["text"] for w in group)
        result.append(
            {
                **line,
                "text": text,
                "bbox_pixels": bbox,
                "bbox_pdf_points": [
                    bbox[0] * scale + origin_x,
                    bbox[1] * scale + origin_y,
                    bbox[2] * scale + origin_x,
                    bbox[3] * scale + origin_y,
                ],
                "layout_repair": "split_spanning_prose_box_by_token_gap",
            }
        )
    return result


def looks_like_index(lines, width):
    right = [line for line in lines if line["bbox_pixels"][0] > width * 0.75]
    numbers = [
        line for line in right if re.fullmatch(r"[. ]*\d{1,3}", line.get("ppocr", line["text"]))
    ]
    return len(numbers) >= 6 and len(numbers) / max(1, len(right)) > 0.65


def ruled_column_boundaries(image):
    """Detect long faint separators, without inferring semantic table structure."""
    gray = np.asarray(image.convert("L"))
    ink = gray[int(image.height * 0.1) : int(image.height * 0.9)] < 245
    strength = ink.mean(axis=0)
    separators = [
        int(np.median(g))
        for g in groups(np.flatnonzero(strength > 0.65), gap=4)
        if g[-1] - g[0] <= max(4, image.width * 0.003)
    ]
    separators = [x for x in separators if image.width * 0.15 < x < image.width * 0.85]
    if len(separators) not in (1, 2):
        return []
    edges = [0, *separators, image.width]
    if all(0.2 < (b - a) / image.width < 0.65 for a, b in zip(edges, edges[1:], strict=False)):
        return edges
    return []


def format_columns(lines, words, edges, origin, dpi):
    """Preserve each ruled column; split joined boxes by actual word coordinates."""
    buckets = [[] for _ in range(len(edges) - 1)]
    audit = []
    scale = 72 / dpi
    for line in lines:
        box = line["bbox_pixels"]
        overlaps = [
            i
            for i, (a, b) in enumerate(zip(edges, edges[1:], strict=False))
            if box[0] < b - 5 and box[2] > a + 5
        ]
        if len(overlaps) <= 1:
            i = min(len(buckets) - 1, max(0, np.searchsorted(edges, center(box)[0]) - 1))
            buckets[i].append(line)
            continue
        matched = [
            word
            for word in words
            if in_box(
                (
                    int(word["left"]) + int(word["width"]) / 2,
                    int(word["top"]) + int(word["height"]) / 2,
                ),
                [box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3],
            )
        ]
        split = []
        for i, (a, b) in enumerate(zip(edges, edges[1:], strict=False)):
            group = [
                word for word in matched if a <= int(word["left"]) + int(word["width"]) / 2 < b
            ]
            if not group:
                continue
            bbox = [
                min(int(w["left"]) for w in group),
                min(int(w["top"]) for w in group),
                max(int(w["left"]) + int(w["width"]) for w in group),
                max(int(w["top"]) + int(w["height"]) for w in group),
            ]
            fragment = {
                **line,
                "text": " ".join(w["text"] for w in group),
                "bbox_pixels": bbox,
                "layout_repair": "ruled_column_token_split",
                "bbox_pdf_points": [
                    bbox[0] * scale + origin[0],
                    bbox[1] * scale + origin[1],
                    bbox[2] * scale + origin[0],
                    bbox[3] * scale + origin[1],
                ],
            }
            buckets[i].append(fragment)
            split.append(fragment["text"])
        if not split:
            i = min(len(buckets) - 1, max(0, np.searchsorted(edges, center(box)[0]) - 1))
            buckets[i].append(line)
        else:
            audit.append({"old": line["text"], "new": split, "bbox_pixels": box})
    return "\n\n".join("\n".join(ordered_rows(bucket)) for bucket in buckets), audit


def recover_word_spacing(primary, reference):
    """Insert spaces only when both readings have exactly the same letter/digit skeleton.

    Keep every primary letter, accent, digit and punctuation mark unchanged.
    """

    def skeleton(text):
        chars = []
        indices = []
        for index, char in enumerate(text):
            normalized = unicodedata.normalize("NFD", char.lower().replace("đ", "d"))
            for token in normalized:
                if token.isalnum() and unicodedata.category(token) != "Mn":
                    chars.append(token)
                    indices.append(index)
        return "".join(chars), indices

    original, indices = skeleton(primary)
    other, reference_indices = skeleton(reference)
    if not original or original != other:
        return primary
    boundaries = set()
    for i in range(1, len(reference_indices)):
        start, end = reference_indices[i - 1], reference_indices[i]
        if any(char.isspace() for char in reference[start + 1 : end]):
            position = indices[i]
            numeric_split = (
                position > 0
                and primary[position - 1] in "0123456789.,"
                and primary[position].isdigit()
            )
            if position and not primary[position - 1].isspace() and not numeric_split:
                boundaries.add(position)
    return "".join((" " if i in boundaries else "") + char for i, char in enumerate(primary))
