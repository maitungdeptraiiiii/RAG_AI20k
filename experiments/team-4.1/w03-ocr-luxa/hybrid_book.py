"""Local OCR v3: PP-OCR line geometry/numerals + Tesseract Vietnamese text.

Keeps raw readings and every replacement. No gold, VLM, LLM or DB in recognition.
"""
import argparse
import csv
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from PIL import Image
from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

from auto_tables import cells
from run import PILOT


def plain(text):
    text=unicodedata.normalize('NFD',text.lower().replace('đ','d'))
    return ''.join(c for c in text if unicodedata.category(c)!='Mn').strip('.,:;!?"')


def numeric(text):
    # Numeric/code tokens only; no Vietnamese label replacement here.
    return bool(re.search(r'\d',text)) and bool(re.fullmatch(r'[A-Za-z0-9.,:/%x×+*°()\[\]"“”−-]+',text))


def reconcile(best, rapid, right_margin=False):
    changes=[]
    # Index page numbers are detected separately from their labels.
    if re.fullmatch(r'[. ]*\d{1,3}',rapid):
        final=rapid.lstrip('. ')
        if final!=best:
            changes.append({'old':best,'new':final,'reason':'independent_index_number_box'})
        return final,changes
    a,b=best.split(),rapid.split()
    if not a:
        return rapid,[{'old':'','new':rapid,'reason':'no_tesseract_tokens_in_detected_box'}]
    matcher=SequenceMatcher(None,[plain(w) for w in a],[plain(w) for w in b],autojunk=False)
    for tag,i,j,k,end in reversed(matcher.get_opcodes()):
        if tag=='replace' and j-i==end-k:
            for ai,bi in zip(range(i,j),range(k,end)):
                if ((numeric(a[ai]) or '/' in a[ai]) and re.search(r'\d',b[bi])
                        and sum(c.isdigit() for c in b[bi])>=sum(c.isdigit() for c in a[ai])
                        and a[ai]!=b[bi]):
                    changes.append({'old':a[ai],'new':b[bi],'reason':'numeric_or_code_engine_disagreement'})
                    a[ai]=b[bi]
    return ' '.join(a),changes


def read_words(path):
    with path.open() as f:
        return [r for r in csv.DictReader(f,delimiter='\t',quoting=csv.QUOTE_NONE) if r['text'].strip() and r['level']=='5']


def center(box):
    return (box[0]+box[2])/2,(box[1]+box[3])/2


def in_box(point,box):
    return box[0]<=point[0]<=box[2] and box[1]<=point[1]<=box[3]


def ordered_rows(lines):
    rows=[]
    for line in sorted(lines,key=lambda r:(center(r['bbox_pixels'])[1],r['bbox_pixels'][0])):
        y=center(line['bbox_pixels'])[1]
        if rows and abs(y-rows[-1]['y'])<max(10,(line['bbox_pixels'][3]-line['bbox_pixels'][1])*.55):
            rows[-1]['lines'].append(line)
        else:
            rows.append({'y':y,'lines':[line]})
    return ['\t'.join(r['text'] for r in sorted(row['lines'],key=lambda r:r['bbox_pixels'][0])) for row in rows]


def format_lines(lines,width,table_cells,force_rows=False):
    if table_cells:
        rows=[]
        assigned=set()
        for index,box in enumerate(sorted(table_cells,key=lambda b:(b[1],b[0]))):
            inside=[(i,r) for i,r in enumerate(lines) if in_box(center(r['bbox_pixels']),box)]
            assigned.update(i for i,_ in inside)
            rows.append({'bbox_pixels':box,'text':' '.join(r['text'] for _,r in sorted(inside,key=lambda ir:ir[1]['bbox_pixels'][1])),
                         'cell':index})
        # Preserve cell boundaries with tabs; no inferred model/trim/header semantics.
        free=[r for i,r in enumerate(lines) if i not in assigned]
        top=min(b[1] for b in table_cells)
        bottom=max(b[3] for b in table_cells)
        above=[r for r in free if r['bbox_pixels'][3]<top]
        below=[r for r in free if r['bbox_pixels'][1]>bottom]
        within=[r for r in free if r not in above and r not in below]
        before,_,_=format_lines(above,width,[],force_rows) if above else ('',[], '')
        after,_,_=format_lines(below,width,[],force_rows) if below else ('',[], '')
        return '\n'.join([before,*ordered_rows(within+rows),after]).strip(),rows,'ruled_cells'
    crossing=[r for r in lines if r['bbox_pixels'][0]<width*.43 and r['bbox_pixels'][2]>width*.57]
    if crossing and len(crossing)<=6 and not force_rows:
        lo=min(r['bbox_pixels'][1] for r in lines)
        hi=max(r['bbox_pixels'][3] for r in lines)
        cutoff=max(r['bbox_pixels'][3] for r in crossing)+3
        if cutoff<lo+(hi-lo)*.4:
            above=[r for r in lines if r['bbox_pixels'][1]<cutoff]
            below=[r for r in lines if r not in above]
            if below:
                tail,_,_=format_lines(below,width,[],force_rows)
                return '\n'.join([*ordered_rows(above),tail]),[],'mixed_width_blocks'
    left=[r for r in lines if center(r['bbox_pixels'])[0]<width*.5]
    right=[r for r in lines if center(r['bbox_pixels'])[0]>=width*.5]
    if not force_rows and len(crossing)<=1 and len(left)>3 and len(right)>3:
        return '\n'.join(ordered_rows(left)+['']+ordered_rows(right)),[],'two_columns_detected'
    return '\n'.join(ordered_rows(lines)),[],'natural_rows'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models',type=Path,required=True)
    parser.add_argument('--pages',nargs='+',type=int)
    args=parser.parse_args()
    previous=PILOT/'layout-v2'
    output=PILOT/'review-ready'
    output.mkdir(exist_ok=True)
    model_files=['ch_PP-OCRv5_det_mobile.onnx','latin_PP-OCRv5_rec_mobile.onnx']
    model_hashes={n:hashlib.sha256((args.models/n).read_bytes()).hexdigest() for n in model_files}
    config={'algorithm':'ppocrv5-latin-lines-tesseract-best-v4','models':model_hashes,
            'source_sha256':json.loads((previous/'config.json').read_text())['source_sha256'],
            'source_v2_config':json.loads((previous/'config.json').read_text()),
            'numeric_policy':'prefer independent PP-OCR reading; keep changes for review; not verified facts',
            'dpi':300,'det_max_side':2048,'no_vlm':True}
    cfg=output/'config.json'
    if cfg.exists() and json.loads(cfg.read_text())!=config:
        raise ValueError('Output config changed; use new output version')
    cfg.write_text(json.dumps(config,indent=2))
    engine=RapidOCR(params={'Det.ocr_version':OCRVersion.PPOCRV5,'Det.model_type':ModelType.MOBILE,
        'Rec.ocr_version':OCRVersion.PPOCRV5,'Rec.model_type':ModelType.MOBILE,'Rec.lang_type':LangRec.LATIN,
        'Det.model_path':str(args.models/model_files[0]),'Rec.model_path':str(args.models/model_files[1]),
        'Global.use_cls':False,'Global.model_root_dir':str(args.models),'Global.log_level':'warning',
        'EngineConfig.onnxruntime.intra_op_num_threads':2,'EngineConfig.onnxruntime.inter_op_num_threads':1,
        'Global.max_side_len':3000,'Det.limit_type':'max','Det.limit_side_len':2048})
    records=[]
    pages=args.pages or list(range(1,109))
    for n in pages:
        source=previous/'pages'/f'pdf-{n:03}'
        folder=output/'pages'/f'pdf-{n:03}'
        folder.mkdir(parents=True,exist_ok=True)
        checkpoint=folder/'page.json'
        if checkpoint.exists():
            r=json.loads(checkpoint.read_text())
            if all((folder/name).exists() for name in ['text.txt','REVIEW.md','page.json']):
                records.append(r)
                print(n,'resumed',flush=True)
                continue
        old=json.loads((source/'page.json').read_text())
        parts=[]
        for meta in old['parts']:
            part=meta['part']
            image=Image.open(source/(part+'-original.png'))
            rec=engine(str(source/(part+'-original.png')))
            raw=rec.to_json() or []
            (folder/(part+'-ppocr.json')).write_text(json.dumps(raw,ensure_ascii=False,indent=2))
            words=read_words(source/(part+'-best.tsv'))
            lines=[]
            if rec.txts:
                for box,text,score in zip(rec.boxes,rec.txts,rec.scores):
                    x0,y0=box.min(axis=0)
                    x1,y1=box.max(axis=0)
                    x0,y0,x1,y1=map(float,(x0,y0,x1,y1))
                    bbox=[float(x0),float(y0),float(x1),float(y1)]
                    matched=[w for w in words if in_box((int(w['left'])+int(w['width'])/2,
                              int(w['top'])+int(w['height'])/2),[x0-3,y0-3,x1+3,y1+3])]
                    best=' '.join(w['text'] for w in matched)
                    final,changes=reconcile(best,text,x0>image.width*.85)
                    lines.append({'bbox_pixels':bbox,'bbox_pdf_points':[
                        x0*72/300+meta['bbox_pdf_points'][0],y0*72/300+meta['bbox_pdf_points'][1],
                        x1*72/300+meta['bbox_pdf_points'][0],y1*72/300+meta['bbox_pdf_points'][1]],
                        'tesseract':best,'ppocr':text,'text':final,'ppocr_score':float(score),
                        'changes':changes})
            table_cells=cells(image)
            table_cells=table_cells if len(table_cells)>=8 else []
            text,cells_out,layout=format_lines(lines,image.width,table_cells,meta['removed_leader_dots']>100)
            parts.append({'part':part,'layout':layout,'text':text,'lines':lines,'cells':cells_out})
        text='\n\n'.join(p['text'] for p in parts)
        (folder/'text.txt').write_text(text)
        image_link='../../../layout-v2/pages/'+f'pdf-{n:03}/source.png'
        changes=sum(len(line['changes']) for p in parts for line in p['lines'])
        table_count=sum(len(p['cells']) for p in parts)
        md=(f'# Lux A2.0 — PDF {n}, bản OCR đã đối chứng\n\n'
            '**Chờ bạn review; không phải facts đã duyệt.**\n\n'
            '[Mục lục](../../REVIEW.md) · [Text](text.txt) · [Provenance và thay đổi](page.json)\n\n'
            f'Bố cục: {", ".join(p["part"]+": "+p["layout"] for p in parts)}. '
            f'{changes} mục đối chứng/chỉnh theo engine khác; {table_count} ô bảng.\n\n'
            f'![PDF nguồn]({image_link})\n\n## Text để kiểm\n\n```text\n'+text+'\n```\n\n'
            '## Review của bạn\n\n- Trạng thái: chưa kiểm\n- Lỗi/vị trí:\n- Người/ngày:\n')
        (folder/'REVIEW.md').write_text(md)
        r={'pdf_page':n,'source_sha256':config['source_sha256'],'parts':parts,'engine_changes':changes,
           'table_cells':table_count,'human_review_status':'pending','artifacts':['text.txt','REVIEW.md','page.json']+
           [p['part']+'-ppocr.json' for p in parts]}
        checkpoint.write_text(json.dumps(r,ensure_ascii=False,indent=2))
        records.append(r)
        print(n,'words',len(text.split()),'changes',changes,'cells',table_count,flush=True)
    manifest={**config,'pages_expected':108,'pages_completed':len(records),
              'table_pages':[r['pdf_page'] for r in records if r['table_cells']],
              'total_engine_changes':sum(r['engine_changes'] for r in records)}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2))
    index=['# Lux A2.0 — kiểm OCR v3','','Bản dùng cho review thủ công; raw v1/v2 vẫn được giữ. '
           'Đối chiếu các mục thay đổi trong page.json. Chưa nhập DB/index.','',
           '| Trang PDF | Mục đối chứng/thay đổi | Ô bảng |','|---|---:|---:|']
    for r in records:
        n=r['pdf_page']
        index.append(f'| [{n:03}](pages/pdf-{n:03}/REVIEW.md) | {r["engine_changes"]} | {r["table_cells"]} |')
    (output/'REVIEW.md').write_text('\n'.join(index)+'\n')
    print('COMPLETE',len(records),flush=True)


if __name__=='__main__':
    main()
