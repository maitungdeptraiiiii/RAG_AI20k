"""Use token geometry to split OCR boxes which accidentally join two prose columns."""
import re


def split_spanning_line(line,words,width):
    box=line['bbox_pixels']
    if not (box[0]<width*.43 and box[2]>width*.57) or any(c.isdigit() for c in line['text']):
        return [line]
    matched=[w for w in words if box[0]-3<=int(w['left'])+int(w['width'])/2<=box[2]+3
             and box[1]-3<=int(w['top'])+int(w['height'])/2<=box[3]+3]
    left=[w for w in matched if int(w['left'])+int(w['width'])/2<width*.5]
    right=[w for w in matched if w not in left]
    if len(left)<2 or len(right)<2:
        return [line]
    left_edge=max(int(w['left'])+int(w['width']) for w in left)
    right_edge=min(int(w['left']) for w in right)
    if right_edge-left_edge<width*.02:
        return [line]
    scale=72/300
    origin_x=line['bbox_pdf_points'][0]-box[0]*scale
    origin_y=line['bbox_pdf_points'][1]-box[1]*scale
    result=[]
    for group in [left,right]:
        bbox=[min(int(w['left']) for w in group),min(int(w['top']) for w in group),
              max(int(w['left'])+int(w['width']) for w in group),
              max(int(w['top'])+int(w['height']) for w in group)]
        text=' '.join(w['text'] for w in group)
        result.append({**line,'text':text,'bbox_pixels':bbox,
                       'bbox_pdf_points':[bbox[0]*scale+origin_x,bbox[1]*scale+origin_y,
                                          bbox[2]*scale+origin_x,bbox[3]*scale+origin_y],
                       'layout_repair':'split_spanning_prose_box_by_token_gap'})
    return result


def looks_like_index(lines,width):
    right=[line for line in lines if line['bbox_pixels'][0]>width*.75]
    numbers=[line for line in right if re.fullmatch(r'[. ]*\d{1,3}',line.get('ppocr',line['text']))]
    return len(numbers)>=6 and len(numbers)/max(1,len(right))>.65
