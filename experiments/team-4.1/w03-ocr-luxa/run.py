"""Page-specific OCR experiment, not a production table extractor.

Run with app/team-4.1/.venv/bin/python; requires Tesseract with vie+eng.
Coordinates are manually reviewed pixels in the existing 300-DPI half-page renders.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unicodedata

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[3]
PILOT = ROOT / 'data/team-4.1/processed/ocr-pilot/lux-a2-0-2019-f7c8429f'


def normalize(s):
    # Preserve punctuation, digits, case and diacritics; normalize whitespace only.
    return ' '.join(unicodedata.normalize('NFC', s).split())


def distance(a, b):
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j-1] + (ca != cb)))
        previous = current
    return previous[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tesseract', default='tesseract')
    args = parser.parse_args()
    output = PILOT / 'refined'
    output.mkdir(exist_ok=True)
    gold = json.loads(Path(__file__).with_name('gold.json').read_text())
    results = []

    def ocr(img, name, psm):
        image = output / (name + '.png')
        img.save(image)
        base = output / name
        subprocess.run([args.tesseract, str(image), str(base), '-l', 'vie+eng',
                        '--psm', str(psm), 'txt', 'tsv'], check=True,
                       capture_output=True, env=os.environ)
        return base.with_suffix('.txt').read_text()

    for side, bbox in [('left', (150, 135, 1970, 1385)),
                       ('right', (175, 145, 1995, 1400))]:
        img = Image.open(PILOT / f'pdf-094-{side}.png')
        for psm in (3, 6):
            ocr(img.crop(bbox), f'body-{side}-psm{psm}', psm)
    for cell in gold:
        img = Image.open(PILOT / f"pdf-094-{cell['side']}.png")
        crop = ImageOps.expand(img.crop(cell['bbox']), border=24, fill='white')
        expected = normalize(cell['expected'])
        for psm in (6, 7, 13):
            actual = normalize(ocr(crop, f"{cell['id']}-psm{psm}", psm))
            results.append({**cell, 'psm': psm, 'actual': actual,
                            'exact': actual == expected,
                            'edits': distance(expected, actual),
                            'characters': len(expected)})
    summary = {}
    for psm in (6, 7, 13):
        subset = [r for r in results if r['psm'] == psm]
        summary[str(psm)] = {'exact': sum(r['exact'] for r in subset),
                            'total': len(subset),
                            'cer': sum(r['edits'] for r in subset) /
                                   sum(r['characters'] for r in subset)}
    source = ROOT / 'data/team-4.1/raw/manuals/pdf/lux-a2-0-2019-f7c8429f.pdf'
    (output / 'results.json').write_text(json.dumps({
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'pdf_page': 94, 'dpi': 300, 'language': 'vie+eng',
        'engine': subprocess.check_output([args.tesseract, '--version'], text=True).splitlines()[0],
        'coordinate_system': '300-DPI half-page pixels; TSV offsets add crop origin minus 24px padding',
        'summary': summary, 'results': results}, ensure_ascii=False, indent=2))
    with (output / 'comparison.csv').open('w') as f:
        writer = csv.writer(f)
        writer.writerow(['id', 'expected', 'psm', 'actual', 'exact'])
        writer.writerows((r['id'], r['expected'], r['psm'], r['actual'], r['exact']) for r in results)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
