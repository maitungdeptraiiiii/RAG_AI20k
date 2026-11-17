"""Draft OCR v2: physical page geometry, natural layout, conservative leader cleanup.

Retains both engines' raw text; never substitutes a value from a reference answer.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess

import numpy as np
import pymupdf
from PIL import Image
from scipy import ndimage

from auto_tables import SOURCE
from run import PILOT, normalize
from text_pilot import substring_match


def remove_leaders(image):
    """Erase only long groups of tiny dot components aligned on one row."""
    pixels = np.array(image.convert('L'))
    labeled, _ = ndimage.label(pixels < 150)
    objects = ndimage.find_objects(labeled)
    dots = []
    for index, slices in enumerate(objects, 1):
        if slices is None:
            continue
        yy, xx = slices
        w,h = xx.stop-xx.start, yy.stop-yy.start
        if w<=6 and h<=6:
            dots.append((index,(yy.start+yy.stop)//2,xx.start,xx.stop,slices))
    erased = 0
    for y in sorted({d[1]//4 for d in dots}):
        group = [d for d in dots if d[1]//4==y]
        if len(group)<12 or max(d[3] for d in group)-min(d[2] for d in group)<image.width*.25:
            continue
        for index,_,_,_,slices in group:
            region = pixels[slices]
            region[labeled[slices]==index] = 255
            erased += 1
    return Image.fromarray(pixels), erased


def recognize(image, base, executable, data, psm):
    env = os.environ.copy()
    env['TESSDATA_PREFIX'] = str(data)
    env['OMP_THREAD_LIMIT'] = '1'
    subprocess.run([executable,str(image),str(base),'-l','vie+eng','--psm',str(psm),
                    'txt','tsv'],check=True,capture_output=True,env=env)
    rows=list(csv.DictReader(io.StringIO(base.with_suffix('.tsv').read_text()),delimiter='\t'))
    words=[r for r in rows if r['text'].strip() and float(r['conf'])>=0]
    return {'text':base.with_suffix('.txt').read_text(),
            'low_confidence_tokens':sum(float(r['conf'])<60 for r in words),
            'tokens':len(words)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tesseract',required=True)
    parser.add_argument('--best-data',type=Path,required=True)
    parser.add_argument('--fast-data',type=Path,required=True)
    parser.add_argument('--pages',nargs='+',type=int)
    args=parser.parse_args()
    output=PILOT/'layout-v2'
    output.mkdir(exist_ok=True)
    models={name:{lang:hashlib.sha256((path/(lang+'.traineddata')).read_bytes()).hexdigest()
                  for lang in ['vie','eng']} for name,path in [('best',args.best_data),('fast',args.fast_data)]}
    config={'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            'models':models,'dpi':300,'engine':subprocess.check_output([args.tesseract,'--version'],text=True).splitlines()[0],
            'algorithm':'v2-geometry-natural-layout-leaders','spread_ratio':2.0,
            'status':'draft_for_manual_review'}
    cfg=output/'config.json'
    if cfg.exists() and json.loads(cfg.read_text())!=config:
        raise ValueError('Output configuration changed; choose a new version directory')
    cfg.write_text(json.dumps(config,indent=2))
    doc=pymupdf.open(SOURCE)
    records=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for n in args.pages or list(range(1,len(doc)+1)):
            page=doc[n-1]
            folder=output/'pages'/f'pdf-{n:03}'
            folder.mkdir(parents=True,exist_ok=True)
            checkpoint=folder/'page.json'
            if checkpoint.exists():
                r=json.loads(checkpoint.read_text())
                if all((folder/f).is_file() for f in r['artifacts']):
                    records.append(r)
                    print(n,'resumed',flush=True)
                    continue
            page.get_pixmap(dpi=110).save(folder/'source.png')
            spread=page.rect.width/page.rect.height>2.0
            parts=['left','right'] if spread else ['single']
            jobs=[]
            metadata=[]
            for part in parts:
                width=page.rect.width/(2 if spread else 1)
                offset=width if part=='right' else 0
                clip=pymupdf.Rect(offset+width*.055,page.rect.height*.085,
                                 offset+width*.945,page.rect.height*.925)
                pix=page.get_pixmap(dpi=300,clip=clip)
                image=Image.frombytes('RGB',[pix.width,pix.height],pix.samples)
                image.save(folder/(part+'-original.png'))
                cleaned,dots=remove_leaders(image)
                cleaned.save(folder/(part+'-clean.png'))
                psm=6 if dots>100 else 3
                metadata.append({'part':part,'bbox_pdf_points':list(clip),'removed_leader_dots':dots,'psm':psm})
                for engine,data in [('best',args.best_data),('fast',args.fast_data)]:
                    jobs.append((part,engine,pool.submit(recognize,folder/(part+'-clean.png'),
                        folder/(part+'-'+engine),args.tesseract,data,psm)))
            outputs={}
            for part,engine,job in jobs:
                outputs[part+'-'+engine]=job.result()
            best='\n\n'.join(outputs[p+'-best']['text'] for p in parts)
            fast='\n\n'.join(outputs[p+'-fast']['text'] for p in parts)
            (folder/'text.txt').write_text(best)
            (folder/'alternative.txt').write_text(fast)
            flags=['unreviewed']
            if any(m['removed_leader_dots']>100 for m in metadata):
                flags.append('navigation_index')
            if len(best.split())<30:
                flags.append('low_text')
            disagreement=normalize(best)!=normalize(fast)
            if disagreement:
                flags.append('engine_disagreement')
            md=(f'# Lux A2.0 — PDF {n}, OCR v2\n\n'
                '**Bản nháp để đối chiếu; chưa duyệt nhập corpus.**\n\n'
                '[Mục lục](../../REVIEW.md) · [Text chính](text.txt) · '
                '[Text đối chứng](alternative.txt)\n\n'
                f'Bố cục vật lý: {"trang đôi" if spread else "trang đơn"}; '
                'không ép mọi vùng thành hai cột.\n\n'
                '## Ảnh nguồn toàn trang\n\n![PDF](source.png)\n\n'
                '## OCR chính — tessdata_best\n\n```text\n'+best+'\n```\n\n'
                '## OCR đối chứng — model cũ\n\n```text\n'+fast+'\n```\n\n'
                '## Review\n\n- Trạng thái: chưa kiểm\n- Lỗi và vị trí:\n- Người/ngày kiểm:\n')
            (folder/'REVIEW.md').write_text(md)
            artifacts=['source.png','text.txt','alternative.txt','REVIEW.md']
            for part in parts:
                artifacts += [part+'-'+tag+ext for tag in ['best','fast'] for ext in ['.txt','.tsv']]
                artifacts += [part+'-'+tag+'.png' for tag in ['original','clean']]
            r={'pdf_page':n,'spread':spread,'parts':metadata,'flags':flags,'runs':outputs,
               'artifacts':artifacts,'review_status':'unreviewed'}
            checkpoint.write_text(json.dumps(r,ensure_ascii=False,indent=2))
            records.append(r)
            print(n,'spread' if spread else 'single',len(best.split()),flags,flush=True)
    # Evaluate only gold snippets after OCR; never use them to choose engine output.
    gold=json.loads(Path(__file__).with_name('text_gold.json').read_text())
    checks=[]
    available={r['pdf_page']:r for r in records}
    for sample in gold['samples']:
        if sample['pdf_page'] not in available:
            continue
        text=available[sample['pdf_page']]['runs'][sample['side']+'-best']['text']
        edits,matched=substring_match(normalize(sample['text']),normalize(text))
        checks.append({**sample,'edits':edits,'characters':len(normalize(sample['text'])),
                       'exact':normalize(sample['text']) in normalize(text),'matched_text':matched})
    manifest={**config,'pages_expected':len(doc),'pages_completed':len(records),
              'pages':[{'pdf_page':r['pdf_page'],'spread':r['spread'],'flags':r['flags']} for r in records],
              'development_samples':checks}
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    index=['# Lux A2.0 — review OCR v2','','**Draft chưa duyệt.** Đã sửa trang đơn/trang đôi, '
           'để OCR nhận bố cục tự nhiên và loại nhóm dấu chấm mục lục. Bản v1 được giữ riêng.','',
           '| PDF | Vật lý | Cờ |','|---|---|---|']
    for r in records:
        n=r['pdf_page']
        index.append(f'| [{n:03}](pages/pdf-{n:03}/REVIEW.md) | {"đôi" if r["spread"] else "đơn"} | {", ".join(r["flags"])} |')
    (output/'REVIEW.md').write_text('\n'.join(index)+'\n')
    print('COMPLETE',len(records),flush=True)


if __name__=='__main__':
    main()
