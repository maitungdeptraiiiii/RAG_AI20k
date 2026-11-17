"""Re-render the source crops referenced by sweep_decisions.json for audit."""
import json
from pathlib import Path

from PIL import Image, ImageDraw
import pymupdf

from auto_tables import SOURCE
from run import PILOT


def main():
    decisions=json.loads(Path(__file__).with_name('sweep_decisions.json').read_text())
    output=PILOT/'review-ready/sweep-proofs'
    output.mkdir(exist_ok=True)
    document=pymupdf.open(SOURCE)
    items=decisions['decisions']
    for start in range(0,len(items),18):
        batch=items[start:start+18]
        canvas=Image.new('RGB',(1600,len(batch)*110),'#eeeeee')
        draw=ImageDraw.Draw(canvas)
        for index,item in enumerate(batch):
            page=document[item['pdf_page']-1]
            clip=(pymupdf.Rect(item['bbox_pdf_points'])+(-5,-4,5,4))&page.rect
            pix=page.get_pixmap(dpi=240,clip=clip)
            image=Image.frombytes('RGB',[pix.width,pix.height],pix.samples)
            scale=min(1450/image.width,85/image.height,1)
            image=image.resize((int(image.width*scale),int(image.height*scale)))
            canvas.paste(image,(140,index*110+18))
            draw.text((5,index*110+20),f"ID {item['id']}\nPDF {item['pdf_page']}",fill='black')
        canvas.save(output/f'sheet-{start//18+1}.png')
    (output/'decisions.json').write_text(json.dumps(decisions,ensure_ascii=False,indent=2))
    print(f'{len(items)} source crops; no inferred corrections')


if __name__=='__main__':
    main()
