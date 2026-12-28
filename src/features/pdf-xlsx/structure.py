"""Exact rectangular tiling shared by native and raster table extraction."""
import math


def cover(rows, columns, rectangles):
    if rows < 2 or columns < 2 or rows * columns > 40000:
        raise ValueError('Invalid table dimensions')
    if not isinstance(rows,int) or not isinstance(columns,int):raise ValueError('Invalid table dimensions')
    occupied=set()
    for r1,c1,r2,c2 in rectangles:
        if not all(isinstance(v,int) for v in (r1,c1,r2,c2)):raise ValueError('Noninteger cell bounds')
        if not (0 <= r1 < r2 <= rows and 0 <= c1 < c2 <= columns):
            raise ValueError('Invalid cell bounds')
        for r in range(r1,r2):
            for c in range(c1,c2):
                if (r,c) in occupied:raise ValueError('Overlapping cells')
                occupied.add((r,c))
    if len(occupied)!=rows*columns:raise ValueError('Missing cells')


def native_grid(page, boxes):
    boxes=list(boxes)
    if not boxes or len(set(boxes))!=len(boxes):raise ValueError('Duplicate cells')
    if any(len(b)!=4 or not all(math.isfinite(v) for v in b) or b[0]>=b[2] or b[1]>=b[3] for b in boxes):
        raise ValueError('Invalid cell geometry')
    # pdfplumber has already snapped line coordinates; do not merge nearby distinct edges.
    xs=sorted({v for b in boxes for v in (b[0],b[2])})
    ys=sorted({v for b in boxes for v in (b[1],b[3])})
    rectangles=[(ys.index(b[1]),xs.index(b[0]),ys.index(b[3]),xs.index(b[2])) for b in boxes]
    cover(len(ys)-1,len(xs)-1,rectangles)
    # Reject text clipped by outer bounds or crossing an internal separator; never silently drop it.
    for char in page.chars:
        if char['x1']<=xs[0] or char['x0']>=xs[-1] or char['bottom']<=ys[0] or char['top']>=ys[-1]:continue
        matching=[b for b in boxes if b[0] <= (char['x0']+char['x1'])/2 < b[2] and b[1] <= (char['top']+char['bottom'])/2 < b[3]]
        if len(matching)!=1:raise ValueError('Unassigned table text')
        b=matching[0]
        if char['x0']<b[0]-.5 or char['x1']>b[2]+.5 or char['top']<b[1]-.5 or char['bottom']>b[3]+.5:raise ValueError('Text crosses a cell boundary')
    values=[['']*(len(xs)-1) for _ in range(len(ys)-1)];spans=[]
    for box,(r1,c1,r2,c2) in zip(boxes,rectangles):
        # Assign each glyph by its centre exactly once, including multi-line text.
        selected=page.filter(lambda obj: obj.get('object_type')=='char' and box[0] <= (obj['x0']+obj['x1'])/2 < box[2] and box[1] <= (obj['top']+obj['bottom'])/2 < box[3])
        values[r1][c1]=selected.extract_text(x_tolerance=3,y_tolerance=3) or ''
        if r2-r1>1 or c2-c1>1:spans.append((r1+1,c1+1,r2,c2))
    return values,spans
