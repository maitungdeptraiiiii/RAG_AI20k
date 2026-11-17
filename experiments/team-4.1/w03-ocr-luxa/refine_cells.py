"""Compare OCR modes after cell cleanup. Never reads gold during recognition."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess

import numpy as np
from PIL import Image, ImageOps

from auto_tables import OUT, SOURCE
from run import distance, normalize


def clean(image):
    """Remove long border remnants; preserve dark glyphs and their coordinates."""
    gray = np.asarray(image.convert('L')).copy()
    # Ignore padding already added by the detector. Lines must span most of the crop.
    body = gray[24:-24, 24:-24].copy()
    ink = body < 210
    rows = ink.mean(axis=1) > .85
    cols = ink.mean(axis=0) > .85
    body[rows, :] = 255
    body[:, cols] = 255
    ys, xs = np.where(body < 170)
    if len(xs) < 12:
        return None, {'blank': True, 'ink_pixels': len(xs)}
    # Tight box plus white padding improves Tesseract's line segmentation.
    box = [int(xs.min()), int(ys.min()), int(xs.max()+1), int(ys.max()+1)]
    img = Image.fromarray(body).crop(box)
    return ImageOps.expand(img, border=24, fill='white'), {
        'blank': False, 'ink_pixels': len(xs), 'tight_bbox_in_body': box,
        'removed_rows': np.flatnonzero(rows).tolist(),
        'removed_columns': np.flatnonzero(cols).tolist()}


def recognize(image, base, executable):
    cleaned, metadata = clean(image)
    if cleaned is None:
        return {'text': '', 'kind': 'blank_candidate', 'review_required': True,
                'cleanup': metadata, 'candidates': []}
    cleaned.save(str(base)+'.png')
    candidates = []
    for psm in (6, 7, 13):
        output = str(base) + f'-psm{psm}'
        subprocess.run([executable, str(base)+'.png', output, '-l', 'vie+eng',
                        '--psm', str(psm), 'txt', 'tsv'], check=True,
                       capture_output=True, env=os.environ)
        text = Path(output+'.txt').read_text().strip()
        words = list(csv.DictReader(io.StringIO(Path(output+'.tsv').read_text()), delimiter='\t'))
        tokens = [w for w in words if w['text'].strip() and float(w['conf']) >= 0]
        weight = sum(len(w['text']) for w in tokens)
        confidence = (sum(float(w['conf'])*len(w['text']) for w in tokens) / weight
                      if weight else -1)
        candidates.append({'psm': psm, 'text': text, 'confidence': confidence})
    chosen = max(candidates, key=lambda c: c['confidence'])
    values = {normalize(c['text']) for c in candidates}
    # Descriptive classification only; no whitelist or replacement of digits/units.
    kind = 'numeric_or_code' if re.search(r'\d', chosen['text']) else 'text'
    return {'text': chosen['text'], 'kind': kind, 'chosen_psm': chosen['psm'],
            'review_required': kind == 'numeric_or_code' or len(values) != 1 or chosen['confidence'] < 85,
            'cleanup': metadata, 'candidates': candidates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tesseract', default='tesseract')
    parser.add_argument('--pages', type=int, nargs='+', default=[95])
    args = parser.parse_args()
    output = OUT / 'refined'
    output.mkdir(exist_ok=True)
    records = json.loads((OUT/'cells.json').read_text())['cells']
    results = []
    for cell in records:
        if cell['pdf_page'] not in args.pages:
            continue
        name = f"pdf-{cell['pdf_page']:03}-{cell['side']}-cell-{cell['cell']:03}"
        image = Image.open(OUT/(name+'.png'))
        result = recognize(image, output/name, args.tesseract)
        results.append({**cell, 'baseline_text': cell['text'], **result})
    report = {'source_sha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
              'engine': subprocess.check_output([args.tesseract, '--version'],text=True).splitlines()[0],
              'selection': 'highest character-weighted token confidence; ties favor PSM 6',
              'cells': results}
    # Gold is read only after recognition, solely for development evaluation.
    gold = json.loads(Path(__file__).with_name('holdout-gold.json').read_text())
    evaluated = [c for c in results if c['pdf_page']==gold['pdf_page'] and c['side']=='left']
    scores = {}
    for field in ('baseline_text', 'text'):
        expected = gold['expected_by_cell_index']
        edits = sum(distance(normalize(expected[c['cell']]),normalize(c[field])) for c in evaluated)
        chars = sum(len(normalize(expected[c['cell']])) for c in evaluated)
        scores[field] = {'exact': sum(normalize(expected[c['cell']])==normalize(c[field])
                                      for c in evaluated), 'total': len(evaluated),
                         'cer': edits/chars if chars else None}
    report['development_scores'] = scores
    (output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(scores,indent=2))


if __name__ == '__main__':
    main()
