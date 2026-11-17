"""Scan all review pages for unresolved OCR indicators; candidates are not errors."""
from collections import Counter
import json
from pathlib import Path
import re

from run import PILOT, normalize


NUMBERS=re.compile(r'\d[\d.,:/%]*')
ENGLISH={'bluetooth','information','startstop','stopguidance','engine','category','favorites','contacts','settings','navigation','address','recents','comfort','access','milofix','cabriofix','gabarit','isofix','kidfix','inspection','maintenance','warning'}


def scan_page(folder):
    text=(folder/'reviewed.txt').read_text()
    compact=normalize(text)
    actual_lines={normalize(row) for row in text.splitlines()}
    disposition_file=Path(__file__).with_name('sweep_decisions.json')
    known={}
    if disposition_file.exists():
        known={(r['pdf_page'],tuple(r['bbox_pdf_points']),r['old']):r['status']
               for r in json.loads(disposition_file.read_text())['decisions']}
    raw=json.loads((folder/'page.json').read_text())
    issues=[]
    for part in raw['parts']:
        for line in part['lines']:
            selected=normalize(line['text'])
            if len(selected)<5 or selected not in compact:
                continue
            reasons=[]
            severity=0
            original_numbers=NUMBERS.findall(selected)
            other_numbers=NUMBERS.findall(line['ppocr'])
            if original_numbers and other_numbers and original_numbers!=other_numbers:
                reasons.append('number_readings_disagree')
                severity+=4
            if re.search(r'\d[OIil]\d|\d[OIl][ ,./%]|\b[OIl]\d',selected):
                reasons.append('digit_letter_ambiguity')
                severity+=5
            if len(selected)>15 and sum(c.isalnum() for c in selected)<len(selected)*.5:
                reasons.append('many_nonword_characters')
                severity+=4
            if re.search(r'^\.\s+[A-ZĐ]',selected) and selected in actual_lines:
                reasons.append('possible_step_marker_damage')
                severity+=3
            latin=re.findall(r'\b[A-Za-z]{7,}\b',selected)
            unexpected=[w for w in latin if w.lower() not in ENGLISH]
            if unexpected:
                reasons.append('unusual_latin_token')
                severity+=1
            if line['ppocr_score']<.7 and severity:
                severity+=1
            if reasons:
                issues.append({'part':part['part'],'severity':severity,'reasons':reasons,
                               'text':selected,'alternative':line['ppocr'],
                               'bbox_pdf_points':line['bbox_pdf_points'],
                               'source_review_status':known.get((raw['pdf_page'],tuple(line['bbox_pdf_points']),selected),'not_dispositioned')})
    for number,line in enumerate(text.splitlines(),1):
        if line.startswith('[') or 'trong hình' in line:
            continue
        if re.match(r'^\.\s+[A-ZĐ]',line):
            issues.append({'severity':5,'reasons':['missing_step_number'],
                           'line':number,'text':line})
    return {'pdf_page':raw['pdf_page'],'candidate_count':len(issues),'issues':issues}


def main():
    root=PILOT/'review-ready'
    pages=[scan_page(folder) for folder in sorted((root/'pages').glob('pdf-*'))]
    assert len(pages)==108
    counts=Counter(reason for page in pages for issue in page['issues'] for reason in issue['reasons'])
    result={'pages_scanned':108,'status':'triage_only_not_a_quality_approval',
            'candidate_counts':dict(counts),
            'unreviewed_strong_candidates':sum(i['severity']>=4 and i.get('source_review_status')=='not_dispositioned'
                                               for p in pages for i in p['issues']),
            'pages':pages}
    (root/'sweep.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    rows=['# Quét chỉ báo OCR toàn cuốn','',
          'Chỉ báo để đối chiếu nguồn, không tự kết luận là lỗi và không tự sửa số theo engine khác.','',
          '| PDF | Chỉ báo |','|---|---:|']
    for page in pages:
        if page['issues']:
            n=page['pdf_page']
            rows.append(f'| [{n:03}](pages/pdf-{n:03}/READY.md) | {page["candidate_count"]} |')
    (root/'SWEEP.md').write_text('\n'.join(rows)+'\n')
    print(json.dumps({'pages':108,'candidates':sum(p['candidate_count'] for p in pages),
                      'counts':dict(counts)},ensure_ascii=False))
    for page in pages:
        strong=[r for r in page['issues'] if r['severity']>=4]
        if strong:
            print(page['pdf_page'],[(i['text'][:120],i.get('alternative','')[:100]) for i in strong[:4]])


if __name__=='__main__':
    main()
