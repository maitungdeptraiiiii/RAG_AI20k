"""OCR text development sample; fixed two-column layout, not a general layout parser."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import pymupdf

from auto_tables import SOURCE
from run import PILOT, normalize


def substring_match(reference, hypothesis):
    """Minimum edit distance of reference to any contiguous hypothesis substring.

    Ignores extra text outside the snippet; cannot measure full-page hallucinations.
    """
    previous = [0] * (len(hypothesis) + 1)
    starts = list(range(len(hypothesis) + 1))
    for i, char in enumerate(reference, 1):
        current = [i]
        current_starts = [0]
        for j, other in enumerate(hypothesis, 1):
            choices = [(current[-1]+1, current_starts[-1]),
                       (previous[j]+1, starts[j]),
                       (previous[j-1]+(char != other), starts[j-1])]
            cost, start = min(choices, key=lambda item: item[0])
            current.append(cost)
            current_starts.append(start)
        previous, starts = current, current_starts
    end = min(range(len(previous)), key=lambda j: previous[j])
    return previous[end], hypothesis[starts[end]:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tesseract', default='tesseract')
    args = parser.parse_args()
    gold = json.loads(Path(__file__).with_name('text_gold.json').read_text())
    output = PILOT / 'text'
    output.mkdir(exist_ok=True)
    document = pymupdf.open(SOURCE)
    records = []
    for number in sorted({s['pdf_page'] for s in gold['samples']}):
        page = document[number-1]
        for side in ['left', 'right']:
            half_width = page.rect.width/2
            offset = 0 if side == 'left' else half_width
            x0, x1 = (.07, .92) if side == 'left' else (.08, .93)
            # Body excludes running header, footer and vertical sidebar.
            regions = {'body': (x0, x1), 'column0': (x0, .492), 'column1': (.505, x1)}
            fragments = {}
            for region, (start, end) in regions.items():
                clip = pymupdf.Rect(offset+start*half_width, page.rect.height*.09,
                                    offset+end*half_width, page.rect.height*.915)
                base = output / f'pdf-{number:03}-{side}-{region}'
                page.get_pixmap(dpi=300, clip=clip).save(str(base)+'.png')
                for psm in ([3] if region == 'body' else [3,6]):
                    path = str(base)+f'-psm{psm}'
                    started = time.monotonic()
                    subprocess.run([args.tesseract, str(base)+'.png', path,
                                    '-l', 'vie+eng', '--psm', str(psm), 'txt', 'tsv'],
                                   check=True, capture_output=True, env=os.environ)
                    text = Path(path+'.txt').read_text()
                    fragments[(region,psm)] = text
                    records.append({'pdf_page':number,'side':side,'region':region,
                                    'bbox_pdf_points':list(clip),'psm':psm,'text':text,
                                    'seconds':round(time.monotonic()-started,3),
                                    'tsv_scale':72/300})
            for mode, text in [('body_psm3',fragments[('body',3)]),
                               ('columns_psm3','\n'.join(fragments[(c,3)] for c in ['column0','column1'])),
                               ('columns_psm6','\n'.join(fragments[(c,6)] for c in ['column0','column1']))]:
                (output/f'pdf-{number:03}-{side}-{mode}.txt').write_text(text)
            print(number, side, flush=True)
    evaluations = []
    for sample in gold['samples']:
        ref = normalize(sample['text'])
        for mode in ['body_psm3','columns_psm3','columns_psm6']:
            text = (output/f"pdf-{sample['pdf_page']:03}-{sample['side']}-{mode}.txt").read_text()
            hypothesis = normalize(text)
            edits, matched = substring_match(ref, hypothesis)
            evaluations.append({**sample,'mode':mode,'characters':len(ref),
                                'exact':ref in hypothesis,
                                'edits':edits,'matched_text':matched})
    summary = defaultdict(lambda: {'exact':0,'samples':0,'edits':0,'characters':0})
    for row in evaluations:
        for key in [row['mode'],row['mode']+'/'+row['kind']]:
            score = summary[key]
            score['exact'] += row['exact']
            score['samples'] += 1
            score['edits'] += row['edits']
            score['characters'] += row['characters']
    for score in summary.values():
        score['substring_cer'] = score['edits']/score['characters']
    result = {'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
              'dpi':300,'language':'vie+eng',
              'engine':subprocess.check_output([args.tesseract,'--version'],text=True).splitlines()[0],
              'summary':dict(summary),'evaluations':evaluations,'runs':records}
    (output/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(dict(summary),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
