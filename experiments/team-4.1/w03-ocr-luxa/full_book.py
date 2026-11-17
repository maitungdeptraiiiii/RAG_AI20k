"""Create a complete local Lux A2.0 OCR draft and page-by-page review bundle.

No database/index writes. Two fixed columns are a candidate, not a layout guarantee.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import subprocess
import time

import pymupdf

from auto_tables import SOURCE
from run import PILOT


def recognize(image, base, executable):
    env = os.environ.copy()
    env['OMP_THREAD_LIMIT'] = '1'
    start = time.monotonic()
    result = subprocess.run([executable, str(image), str(base), '-l', 'vie+eng',
                             '--psm', '3', 'txt', 'tsv'], capture_output=True,
                            text=True, env=env)
    if result.returncode:
        raise RuntimeError(f'{base.name}: {result.stderr}')
    return {'name': base.name, 'seconds': round(time.monotonic()-start,3),
            'stderr': result.stderr, 'text': base.with_suffix('.txt').read_text()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tesseract', default='tesseract')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        parser.error('workers must be 1..8')
    output = PILOT / 'full-book'
    output.mkdir(exist_ok=True)
    sha = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    engine = subprocess.check_output([args.tesseract,'--version'],text=True).splitlines()[0]
    config = {'source_sha256':sha,'engine':engine,'dpi':300,'language':'vie+eng',
              'psm':3,'body_y':[.09,.915], 'left_x':[.07,.492,.505,.92],
              'right_x':[.08,.492,.505,.93], 'status':'unreviewed_ocr_draft',
              'warning':'Fixed crops may omit material; compare full PDF image and native text.'}
    config_path = output/'config.json'
    if config_path.exists() and json.loads(config_path.read_text()) != config:
        raise ValueError('Existing output has different configuration; use a separate output directory')
    config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2))
    doc = pymupdf.open(SOURCE)
    records = []
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for number,page in enumerate(doc,1):
            folder = output/'pages'/f'pdf-{number:03}'
            folder.mkdir(parents=True,exist_ok=True)
            checkpoint = folder/'page.json'
            if checkpoint.exists():
                record = json.loads(checkpoint.read_text())
                if all((folder/name).exists() for name in record['artifacts']):
                    records.append(record)
                    print(f'{number}/{len(doc)} resumed',flush=True)
                    continue
            page.get_pixmap(dpi=110).save(folder/'source.png')
            native = page.get_text()
            (folder/'native.txt').write_text(native)
            jobs = []
            regions = []
            for side in ['left','right']:
                half = page.rect.width/2
                offset = 0 if side=='left' else half
                x0,x1 = (.07,.92) if side=='left' else (.08,.93)
                for region,(a,b) in {'body':(x0,x1),'column0':(x0,.492),
                                     'column1':(.505,x1)}.items():
                    clip = pymupdf.Rect(offset+a*half,page.rect.height*.09,
                                        offset+b*half,page.rect.height*.915)
                    name = f'{side}-{region}'
                    image = folder/(name+'.png')
                    page.get_pixmap(dpi=300,clip=clip).save(image)
                    jobs.append(pool.submit(recognize,image,folder/name,args.tesseract))
                    regions.append({'name':name,'bbox_pdf_points':list(clip),
                                    'tsv_scale':72/300})
            runs = [job.result() for job in jobs]
            by_name = {run['name']:run['text'] for run in runs}
            columns = '\n\n'.join(by_name[f'{side}-{col}'] for side in ['left','right']
                                    for col in ['column0','column1'])
            body = '\n\n'.join(by_name[f'{side}-body'] for side in ['left','right'])
            (folder/'columns.txt').write_text(columns)
            (folder/'body.txt').write_text(body)
            flags = ['unreviewed', 'fixed_layout_crop', 'tables_and_numbers_need_review']
            if len(columns.split()) < 30:
                flags.append('low_text')
            # This is an audit flag, never a rule for selecting the "correct" text.
            if abs(len(columns.split())-len(body.split())) > max(30,len(body.split())*.2):
                flags.append('body_columns_length_disagree')
            md = (f'# Lux A2.0 — trang PDF {number}/{len(doc)}\n\n'
                  'Trạng thái: **OCR nháp chưa duyệt**. Số trang sách xem trực tiếp trên ảnh; '
                  'không suy bằng công thức. Đối chiếu số, đơn vị, phủ định và thứ tự đọc.\n\n'
                  '[Về mục lục](../../REVIEW.md) · [Text theo cột](columns.txt) · '
                  '[Text cả vùng](body.txt) · [Text có sẵn trong PDF](native.txt)\n\n'
                  '## Ảnh gốc toàn trang PDF\n\n![Nguồn PDF](source.png)\n\n'
                  '## OCR theo cột — ứng viên\n\n```text\n'+columns+'\n```\n\n'
                  '## OCR cả vùng — để đối chiếu\n\n```text\n'+body+'\n```\n\n'
                  '## Ghi nhận review của bạn\n\n'
                  '- Trạng thái: chưa kiểm\n- Lỗi/sửa đề xuất:\n- Người kiểm/ngày:\n')
            (folder/'REVIEW.md').write_text(md)
            record = {'pdf_page':number,'source_sha256':sha,'review_status':'unreviewed',
                      'regions':regions,'flags':flags,'column_words':len(columns.split()),
                      'body_words':len(body.split()),'runs':runs,
                      'artifacts':['source.png','native.txt','columns.txt','body.txt','REVIEW.md']+
                      [r['name']+ext for r in regions for ext in ['.png','.txt','.tsv']]}
            checkpoint.write_text(json.dumps(record,ensure_ascii=False,indent=2))
            records.append(record)
            print(f'{number}/{len(doc)}: columns={record["column_words"]} body={record["body_words"]}',flush=True)
    index = ['# Lux A2.0 — mục lục kiểm tra OCR', '',
             '**Toàn bộ là bản nháp chưa duyệt, không phải facts đã xác minh.**', '',
             f'Nguồn: `{SOURCE}`; SHA256 `{sha}`.', '',
             'Mở từng trang để xem ảnh PDF gốc và hai bản OCR. Đối chiếu PDF trực tiếp '
             'nếu ảnh preview chưa đủ rõ. PNG crop 300 DPI và TSV nằm cùng thư mục trang.', '',
             '| Trang PDF | Từ theo cột | Từ cả vùng | Cờ kiểm tra |',
             '|---|---:|---:|---|']
    for r in records:
        n = r['pdf_page']
        index.append(f'| [{n:03}](pages/pdf-{n:03}/REVIEW.md) | {r["column_words"]} | '
                     f'{r["body_words"]} | {", ".join(r["flags"])} |')
    (output/'REVIEW.md').write_text('\n'.join(index)+'\n')
    (output/'all-columns.txt').write_text('\n\n'.join(
        f'=== PDF PAGE {r["pdf_page"]} — UNREVIEWED ===\n'+
        (output/'pages'/f'pdf-{r["pdf_page"]:03}'/'columns.txt').read_text() for r in records))
    manifest = {**config,'source':str(SOURCE),'pages_expected':len(doc),
                'pages_completed':len(records),'reviewed_pages':0,
                'seconds_this_invocation':round(time.monotonic()-started,2),
                'column_words':sum(r['column_words'] for r in records),
                'body_words':sum(r['body_words'] for r in records),
                'low_text_pages':[r['pdf_page'] for r in records if 'low_text' in r['flags']],
                'length_disagreement_pages':[r['pdf_page'] for r in records
                                              if 'body_columns_length_disagree' in r['flags']]}
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    print(json.dumps(manifest,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
