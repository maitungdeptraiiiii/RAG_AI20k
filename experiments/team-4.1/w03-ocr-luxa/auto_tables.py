"""Raster ruled-cell spike. Frozen settings before OCR of PDF page 95.

Detects ruled rectangles, not semantic tables. No manual crop or gold in detection.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf'
OUT = ROOT / 'data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f/auto'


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
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))


def cells(image):
    gray = np.asarray(image.convert('L'))
    # Gray grid lines survive threshold; red sidebars are excluded by dark-neutral test.
    rgb = np.asarray(image.convert('RGB')).astype(int)
    neutral = rgb.max(axis=2) - rgb.min(axis=2) < 35
    ink = (gray < 210) & neutral
    horizontal = []
    for y, row in enumerate(ink):
        spans = [(int(a), int(b)) for a, b in runs(row) if b-a > image.width * .25]
        if spans:
            a, b = max(spans, key=lambda s: s[1]-s[0])
            horizontal.append((y, a, b))
    bands = groups([v[0] for v in horizontal])
    lines = []
    lookup = {y: (a, b) for y, a, b in horizontal}
    for band in bands:
        y = band[len(band)//2]
        a, b = lookup[y]
        lines.append((y, a, b))
    found = []
    for (y0, a0, b0), (y1, a1, b1) in zip(lines, lines[1:]):
        if not 25 <= y1-y0 <= image.height * .35:
            continue
        a, b = max(a0,a1), min(b0,b1)
        if b-a < image.width * .25:
            continue
        strength = ink[y0+3:y1-2, max(0,a-3):min(image.width,b+4)].mean(axis=0)
        xs = [int(np.median(g)) + max(0,a-3) for g in groups(np.flatnonzero(strength > .7))]
        for x0, x1 in zip(xs,xs[1:]):
            if x1-x0 > 35:
                found.append([x0,y0,x1,y1])
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages', type=int, nargs='+', default=[94,95])
    parser.add_argument('--tesseract', default='tesseract')
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    doc = pymupdf.open(SOURCE)
    records = []
    for page_number in args.pages:
        page = doc[page_number-1]
        for side in ['left','right']:
            clip = pymupdf.Rect(page.rect)
            if side == 'left':
                clip.x1 = page.rect.width / 2
            else:
                clip.x0 = page.rect.width / 2
            pix = page.get_pixmap(dpi=300, clip=clip)
            image = Image.frombytes('RGB', [pix.width,pix.height], pix.samples)
            boxes = cells(image)
            annotated = image.copy()
            draw = ImageDraw.Draw(annotated)
            for index, box in enumerate(boxes):
                name = f'pdf-{page_number:03}-{side}-cell-{index:03}'
                draw.rectangle(box, outline='blue', width=3)
                draw.text((box[0]+3,box[1]+3),str(index), fill='blue')
                crop = image.crop((box[0]+4,box[1]+4,box[2]-4,box[3]-4))
                crop = ImageOps.expand(crop,border=24,fill='white')
                path = OUT / name
                crop.save(str(path)+'.png')
                subprocess.run([args.tesseract,str(path)+'.png',str(path),'-l','vie+eng',
                                '--psm','13','txt','tsv'],check=True,capture_output=True,env=os.environ)
                records.append({'pdf_page':page_number,'side':side,'cell':index,
                                'bbox_half_page_pixels':box,
                                'bbox_pdf_points':[box[0]*72/300+clip.x0,box[1]*72/300,
                                                   box[2]*72/300+clip.x0,box[3]*72/300],
                                'text':path.with_suffix('.txt').read_text().strip()})
            annotated.save(OUT / f'pdf-{page_number:03}-{side}-detected.png')
            print(page_number,side,len(boxes),flush=True)
    (OUT/'cells.json').write_text(json.dumps({'dpi':300,'psm':13,'source':str(SOURCE),
        'settings':{'threshold':210,'neutral_range':35,'line_fraction':.25,'vertical_fraction':.7},
        'cells':records},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
