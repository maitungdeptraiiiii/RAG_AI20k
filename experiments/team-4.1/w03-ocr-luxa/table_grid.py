"""Recover faint ruled cells and isolated circle/bullet symbols from raster evidence."""
import numpy as np
from scipy import ndimage

from auto_tables import groups, runs


def detect_cells(image):
    gray=np.asarray(image.convert('L')).astype(int)
    rgb=np.asarray(image.convert('RGB')).astype(int)
    neutral=rgb.max(axis=2)-rgb.min(axis=2)<35
    ink=(gray<245)&neutral
    # Only locally thin strokes, rather than entire filled gray header rectangles.
    h=ink&(gray<np.minimum(np.roll(gray,3,axis=0),np.roll(gray,-3,axis=0))-8)
    v=ink&(gray<np.minimum(np.roll(gray,3,axis=1),np.roll(gray,-3,axis=1))-8)
    h=ndimage.binary_closing(h,structure=np.ones((1,5)))
    v=ndimage.binary_closing(v,structure=np.ones((5,1)))
    horizontal=[]
    for y,row in enumerate(h):
        spans=[(a,b) for a,b in runs(row) if b-a>image.width*.25]
        if spans:
            a,b=max(spans,key=lambda pair:pair[1]-pair[0])
            horizontal.append((y,int(a),int(b)))
    lookup={y:(a,b) for y,a,b in horizontal}
    lines=[]
    for group in groups([r[0] for r in horizontal]):
        y=group[len(group)//2]
        a,b=lookup[y]
        lines.append((y,a,b))
    cells=[]
    for (y0,a0,b0),(y1,a1,b1) in zip(lines,lines[1:]):
        if not 25<y1-y0<image.height*.35:
            continue
        a,b=max(a0,a1),min(b0,b1)
        if b-a<image.width*.25:
            continue
        strength=v[y0+4:y1-3,max(0,a-4):min(image.width,b+5)].mean(axis=0)
        xs=[int(np.median(g))+max(0,a-4) for g in groups(np.flatnonzero(strength>.6))]
        cells.extend([x0,y0,x1,y1] for x0,x1 in zip(xs,xs[1:]) if x1-x0>35)
    return cells


def isolated_symbol(image,box):
    x0,y0,x1,y1=map(int,box)
    crop=np.array(image.convert('L'))[y0+6:y1-6,x0+6:x1-6]
    if crop.size==0:
        return None
    labels,_=ndimage.label(crop<130)
    objects=ndimage.find_objects(labels)
    candidates=[]
    total=(crop<130).sum()
    for index,region in enumerate(objects,1):
        if region is None:
            continue
        yy,xx=region
        w,h=xx.stop-xx.start,yy.stop-yy.start
        area=(labels[region]==index).sum()
        if (8<=w<=60 and 8<=h<=60 and .65<w/h<1.4 and area>20 and
            area/max(1,total)>.9):
            fill=float(area/(w*h))
            candidates.append({'symbol':'●' if fill>.6 else '○','fill_ratio':fill,
                               'ink_pixels':int(area),'bbox_pixels':[x0+6+xx.start,y0+6+yy.start,
                                                                      x0+6+xx.stop,y0+6+yy.stop]})
    return candidates[0] if len(candidates)==1 else None
