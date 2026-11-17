"""Check completeness/provenance and review links, not unmeasured OCR accuracy."""
import csv
import hashlib
import json
from pathlib import Path
import re

import pymupdf

from auto_tables import SOURCE
from run import PILOT


def main():
    root=PILOT/'review-ready'
    manifest=json.loads((root/'manifest.json').read_text())
    assert manifest['pages_completed']==manifest['pages_expected']==108
    assert manifest['source_sha256']==hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    doc=pymupdf.open(SOURCE)
    results=[]
    for n in range(1,len(doc)+1):
        folder=root/'pages'/f'pdf-{n:03}'
        raw=json.loads((folder/'page.json').read_text())
        assert raw['source_sha256']==manifest['source_sha256']
        for name in raw['artifacts']+['reviewed.txt','READY.md','review-log.json']:
            assert (folder/name).is_file(),f'Missing page {n}: {name}'
        # Detect the former TSV quote-parsing corruption in rendered text.
        text=(folder/'reviewed.txt').read_text()
        assert not re.search(r'\b5 1 \d+ \d+ \d+ \d+ \d+ \d+ \d+ \d+\.\d+',text),n
        assert not any(len(word)>300 for word in text.split()),f'Abnormally long token page {n}'
        for part in raw['parts']:
            for line in part['lines']:
                x0,y0,x1,y1=line['bbox_pdf_points']
                assert 0<=x0<x1<=doc[n-1].rect.width+2 and 0<=y0<y1<=doc[n-1].rect.height+2,(n,line)
        for md in [folder/'READY.md',folder/'REVIEW.md']:
            for link in re.findall(r'\]\(([^)]+)\)',md.read_text()):
                assert (md.parent/link).exists(),f'Broken {md}: {link}'
        review=json.loads((folder/'review-log.json').read_text())
        results.append({'pdf_page':n,'words':len(text.split()),'changes':len(review['changes'])})
    for link in re.findall(r'\]\(([^)]+)\)',(root/'READY.md').read_text()):
        assert (root/link).exists(),link
    tsv=0
    v2=PILOT/'layout-v2'
    for n in range(1,109):
        f=v2/'pages'/f'pdf-{n:03}'
        record=json.loads((f/'page.json').read_text())
        assert record['spread']==(doc[n-1].rect.width/doc[n-1].rect.height>2)
        for path in f.glob('*.tsv'):
            with path.open() as handle:
                for word in csv.DictReader(handle,delimiter='\t',quoting=csv.QUOTE_NONE):
                    assert word.get('text') is not None and '\n' not in word['text'],path
            tsv+=1
    checks={55:['“CAO” (=32°C).'],101:['Nút 3 sẽ chuyển thành 97.5.'],
            78:['LL01 5W-30'],35:['6. Nhiệt độ nước làm mát động cơ','Đèn vị trí'],
            72:['2,7 / 270','3,1 / 310','[trống]'],
            84:['1. Kích xe','7. Đầu kéo xe loại móc','8. Tay quay']}
    for number,expected in checks.items():
        text=(root/'pages'/f'pdf-{number:03}'/'reviewed.txt').read_text()
        for phrase in expected:
            assert phrase in text,(number,phrase)
    text=(root/'pages/pdf-003/reviewed.txt').read_text()
    assert 'tính an bạn có thể' not in text,'Two-column prose re-merged on PDF3'
    sweep=json.loads((root/'sweep.json').read_text())
    assert sweep['pages_scanned']==108 and sweep['unreviewed_strong_candidates']==0
    decisions=json.loads(Path(__file__).with_name('sweep_decisions.json').read_text())
    assert len(decisions['decisions'])==64
    assert decisions['source_sha256']==manifest['source_sha256']
    audit={'pages':len(results),'source_checksum_matches':True,'all_review_links_exist':True,
           'all_line_coordinates_inside_source':True,'physical_page_geometry_checked':108,
           'source_checked_numeric_layout_regressions':len(checks)+1,
           'strong_source_crops_dispositioned':64,
           'strong_unreviewed_sweep_indicators':sweep['unreviewed_strong_candidates'],
           'tesseract_tsv_files_checked':tsv,'no_tsv_quote_leakage':True,'page_summary':results,
           'accuracy_scope':'Sample/source overlays only, not a character-level review of all pages'}
    (root/'audit.json').write_text(json.dumps(audit,indent=2))
    print(json.dumps({k:v for k,v in audit.items() if k!='page_summary'},indent=2))


if __name__=='__main__':
    main()
