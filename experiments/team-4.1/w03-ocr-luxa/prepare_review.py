"""Build review text without destroying OCR; log source-reviewed corrections separately."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from auto_tables import SOURCE
from hybrid_book import format_lines, read_words
from run import PILOT, normalize
from text_pilot import substring_match
from table_grid import detect_cells, isolated_symbol
from layout_repair import split_spanning_line, looks_like_index


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--partial',action='store_true',help='Only for local development; not final delivery')
    args=parser.parse_args()
    root=PILOT/'review-ready'
    pages=sorted((root/'pages').glob('pdf-*/page.json'))
    if not args.partial and len(pages)!=108:
        raise ValueError('Full review bundle requires 108 completed pages')
    edits=json.loads(Path(__file__).with_name('source_corrections.json').read_text())
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest()!=edits['source_sha256']:
        raise ValueError('Source PDF differs from reviewed source')
    records=[]
    document=pymupdf.open(SOURCE)
    figure_candidates=[]
    for path in pages:
        raw=json.loads(path.read_text())
        n=raw['pdf_page']
        folder=path.parent
        changes=[]
        part_text=[]
        grids=[]
        for part in raw['parts']:
            image=Image.open(PILOT/'layout-v2/pages'/f'pdf-{n:03}'/(part['part']+'-original.png'))
            pixels=np.asarray(image.convert('RGB'))
            retained=[]
            figure_lines=[]
            image_rects=[]
            page=document[n-1]
            for item in page.get_images():
                for rect in page.get_image_rects(item[0]):
                    if 500<rect.get_area()<page.rect.get_area()*.5:
                        image_rects.append((item[0],rect))
            words=read_words(PILOT/'layout-v2/pages'/f'pdf-{n:03}'/(part['part']+'-best.tsv'))
            repaired_lines=[]
            supports_columns=(sum(r['bbox_pixels'][2]<image.width*.55 for r in part['lines'])>=5 and
                              sum(r['bbox_pixels'][0]>image.width*.45 for r in part['lines'])>=5)
            for original in part['lines']:
                candidates=split_spanning_line(original,words,image.width) if not part['cells'] and supports_columns else [original]
                if len(candidates)>1:
                    changes.append({'part':part['part'],'old':original['text'],
                                    'new':[r['text'] for r in candidates],
                                    'bbox_pdf_points':original['bbox_pdf_points'],
                                    'reason':'split_spanning_prose_box_by_tsv_geometry'})
                repaired_lines.extend(candidates)
            for original in repaired_lines:
                line=dict(original)
                pdf_box=pymupdf.Rect(line['bbox_pdf_points'])
                enclosing=[(xref,rect) for xref,rect in image_rects
                           if (rect & pdf_box).get_area()/max(1,pdf_box.get_area())>.8]
                if enclosing:
                    xref,rect=enclosing[0]
                    figure_lines.append(line)
                    figure_candidates.append({'pdf_page':n,'part':part['part'],'image_xref':xref,
                        'image_bbox_pdf':list(rect),'raw_ocr':line,'status':'image_text_candidate_not_prose'})
                    continue
                x0,y0,x1,y1=map(int,line['bbox_pixels'])
                crop=pixels[max(0,y0):y1,max(0,x0):x1]
                red=0
                if crop.size:
                    red=((crop[:,:,0].astype(int)>crop[:,:,1].astype(int)*1.4)&
                         (crop[:,:,0].astype(int)>crop[:,:,2].astype(int)*1.4)&(crop[:,:,0]>120)).mean()
                if (line['text'].strip() in {'A','!','▲','△','⚠'} and
                    x1-x0<100 and y1-y0<100 and red>.08):
                    changes.append({'part':part['part'],'bbox_pdf_points':line['bbox_pdf_points'],
                                    'old':line['text'],'new':'','reason':'red_warning_icon_not_prose'})
                    continue
                if part['cells'] and line['ppocr'] in {'O','○','•','●'} and x1-x0<90 and y1-y0<90:
                    symbol='○' if line['ppocr'] in {'O','○'} else '●'
                    if line['text']!=symbol:
                        changes.append({'part':part['part'],'bbox_pdf_points':line['bbox_pdf_points'],
                                        'old':line['text'],'new':symbol,'reason':'table_legend_symbol_candidate'})
                        line['text']=symbol
                retained.append(line)
            boxes=detect_cells(image) if part['cells'] else []
            boxes=boxes if len(boxes)>=8 else [c['bbox_pixels'] for c in part['cells']]
            legend=('Kiểm tra' in part['text'] and 'Thay thế' in part['text']) or (
                bool(boxes) and sum(r['ppocr'] in {'O','○','•','●'} for r in part['lines'])>=6)
            if legend:
                for box in boxes:
                    symbol=isolated_symbol(image,box)
                    if not symbol:
                        continue
                    inside=[r for r in retained if box[0]<=(r['bbox_pixels'][0]+r['bbox_pixels'][2])/2<=box[2]
                            and box[1]<=(r['bbox_pixels'][1]+r['bbox_pixels'][3])/2<=box[3]]
                    if not inside:
                        retained.append({'bbox_pixels':symbol['bbox_pixels'],'text':symbol['symbol']})
                        changes.append({'part':part['part'],'reason':'isolated_table_symbol_from_pixels',**symbol})
            grids.append({'part':part['part'],'cells_pixels':boxes,'legend_detected':legend})
            text,_,_=format_lines(retained,image.width,boxes,
                                 looks_like_index(retained,image.width))
            for correction in edits.get('parts',[]):
                if correction['pdf_page']==n and correction['part']==part['part']:
                    changes.append({**correction,'actor':edits['actor'],
                                    'old_sha256':hashlib.sha256(text.encode()).hexdigest()})
                    text=((Path(__file__).parent/correction['file']).read_text()
                          if 'file' in correction else correction['new'])
            if figure_lines:
                text+='\n[Chữ OCR trong hình được giữ riêng trong figure-candidates.json; xem ảnh nguồn, không coi là văn bản đã xác minh.]'
            part_text.append(text)
        text='\n\n'.join(part_text)
        # Exact source-reviewed overlays are separate from model quality evaluation.
        for item in edits['whole_pages']:
            if item['pdf_page']==n:
                file=Path(__file__).parent/item['file']
                replacement=file.read_text()
                changes.append({**item,'reason':item['reason'],'old_sha256':hashlib.sha256(text.encode()).hexdigest(),
                                'new_sha256':hashlib.sha256(replacement.encode()).hexdigest(),
                                'actor':edits['actor']})
                text=replacement
        for item in edits['replacements']:
            if item['pdf_page']!=n:
                continue
            count=text.count(item['old'])
            if count!=item.get('expected_count',1):
                raise ValueError(f'Correction page {n} occurrence mismatch: {count}: {item["old"]}')
            text=text.replace(item['old'],item['new'])
            changes.append({**item,'occurrences':count,'actor':edits['actor']})
        raw_review=folder/'REVIEW.md'
        raw_banner='> **Đây là OCR trước đối chiếu nguồn. Mở [bản mới READY.md](READY.md) để review.**\n\n'
        if raw_review.exists() and not raw_review.read_text().startswith(raw_banner):
            raw_review.write_text(raw_banner+raw_review.read_text())
        (folder/'reviewed.txt').write_text(text)
        (folder/'review-log.json').write_text(json.dumps({'pdf_page':n,'source_sha256':edits['source_sha256'],
            'actor':'assistant_source_review_and_format_audit','human_review':'pending','grids':grids,'changes':changes},
            ensure_ascii=False,indent=2))
        image_link='../../../layout-v2/pages/'+f'pdf-{n:03}/source.png'
        md=(f'# Lux A2.0 — PDF {n}, bản để bạn kiểm lại\n\n'
            '**Đã qua xử lý và đối chiếu mẫu của trợ lý; chưa có người duyệt độc lập.**\n\n'
            '[Mục lục](../../REVIEW.md) · [Text sau đối chiếu](reviewed.txt) · '
            '[OCR trước đối chiếu](text.txt) · [Nhật ký sửa](review-log.json)\n\n'
            f'![PDF nguồn]({image_link})\n\n## Text sau đối chiếu\n\n```text\n'+text+
            '\n```\n\n## Ghi nhận của bạn\n\n- Trạng thái: chưa kiểm\n- Lỗi/vị trí:\n- Người/ngày kiểm:\n')
        ready=folder/'READY.md'
        # Keep user annotations if the ready page already exists.
        if ready.exists() and '## Ghi nhận của bạn' in ready.read_text():
            notes=ready.read_text().split('## Ghi nhận của bạn',1)[1]
            md=md.split('## Ghi nhận của bạn',1)[0]+'## Ghi nhận của bạn'+notes
        ready.write_text(md)
        records.append({'pdf_page':n,'changes':len(changes),'table_cells':raw['table_cells']})
    score=[]
    for gold_file in ['text_gold.json','review_sample.json']:
        gold=json.loads(Path(__file__).with_name(gold_file).read_text())
        for s in gold['samples']:
            folder=root/'pages'/f"pdf-{s['pdf_page']:03}"
            if not (folder/'reviewed.txt').exists():
                continue
            for name in ['text.txt','reviewed.txt']:
                candidate=normalize((folder/name).read_text())
                ref=normalize(s['text'])
                cost,match=substring_match(ref,candidate)
                score.append({**s,'set':gold_file,'stage':name,'edits':cost,'characters':len(ref),
                              'exact':ref in candidate,'matched_text':match})
    summary={}
    for gold_file in ['text_gold.json','review_sample.json']:
        for name in ['text.txt','reviewed.txt']:
            rows=[r for r in score if r['set']==gold_file and r['stage']==name]
            summary[gold_file+'/'+name]={'exact':sum(r['exact'] for r in rows),'samples':len(rows),
                'substring_cer':sum(r['edits'] for r in rows)/max(1,sum(r['characters'] for r in rows))}
    report={'pages':len(records),'source_sha256':edits['source_sha256'],'metrics':summary,
            'source_reviewed_transcription_pages':[i['pdf_page'] for i in edits['whole_pages']],
            'human_review':'pending','page_checks':records,'samples':score}
    (root/'figure-candidates.json').write_text(json.dumps(figure_candidates,ensure_ascii=False,indent=2))
    (root/'self-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    index=['# Lux A2.0 — bản để bạn review lại','',f'{len(records)} trang đã OCR. **Đã tự kiểm cấu trúc và mẫu; '
           'chưa kiểm từng chữ cả cuốn.** Giữ bản OCR thô và nhật ký mọi sửa đổi. Không dùng làm facts đã duyệt.','',
           'Ưu tiên PDF 1, 2, 16, 50, 80–82, 94–95, 104–107. Các trang có bảng ký hiệu cần nhìn ảnh gốc.','',
           '| PDF | Thay đổi sau đối chiếu | Ô bảng |','|---|---:|---:|']
    for r in records:
        n=r['pdf_page']
        index.append(f'| [{n:03}](pages/pdf-{n:03}/READY.md) | {r["changes"]} | {r["table_cells"]} |')
    (root/'READY.md').write_text('\n'.join(index)+'\n')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    main()
