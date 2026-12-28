from pdf_resource_budget import checkpoint as resource_checkpoint
"""Conservative editable objects with source-image fallback, opt-in smart-v1."""
from contextlib import closing
import importlib.util
import io,math,statistics,ctypes
from pathlib import Path
import pdfplumber
import pypdfium2 as pdfium
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.enum.shapes import MSO_SHAPE,MSO_CONNECTOR
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from editable import text_frame,cell_border
from render import LAYOUTS
from pdf_analysis.text_quality import assess_text
from pdf_analysis.config import AnalysisConfig

_spec=importlib.util.spec_from_file_location('pptx_table_structure',Path(__file__).parents[1]/'pdf-xlsx'/'structure.py')
_structure=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(_structure)


def valid(box):
 return len(box)==4 and all(math.isfinite(v) for v in box) and box[2]>box[0] and box[3]>box[1]
def intersects(a,b):return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]
def bbox(obj):return (obj['x0'],obj['top'],obj['x1'],obj['bottom'])
def strokebox(obj):
 b=bbox(obj);pad=max(.5,float(obj.get('linewidth',1)) / 2)
 return (b[0]-pad,b[1]-pad,b[2]+pad,b[3]+pad)
def styles(chars):
 return {(c.get('fontname'),round(c.get('size',0),2),str(c.get('non_stroking_color'))) for c in chars if c.get('text','').strip()}
def midpoint(box,char):return box[0]<=(char['x0']+char['x1'])/2<box[2] and box[1]<=(char['top']+char['bottom'])/2<box[3]
def rgb(value):
 if isinstance(value,(int,float)):value=(value,)*3
 if isinstance(value,(tuple,list)) and len(value)==1:value=tuple(value)*3
 if isinstance(value,(tuple,list)) and len(value)==4:value=tuple((1-v)*(1-value[3]) for v in value[:3])
 if not isinstance(value,(tuple,list)) or len(value)!=3 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in value):return RGBColor(0,0,0)
 return RGBColor(*(round(max(0,min(1,v))*255) for v in value))


def source_text_frame(frame,value,points,char=None):
 text_frame(frame,value,points,char)
 if char:
  for paragraph in frame.paragraphs:
   for run in paragraph.runs:run.font.color.rgb=rgb(char.get('non_stroking_color'))


def supported_color(value):
 if value is None:return True
 if isinstance(value,(int,float)):return math.isfinite(value)
 return isinstance(value,(tuple,list)) and len(value) in (1,3,4) and all(isinstance(v,(int,float)) and math.isfinite(v) for v in value)

def unsupported_paint(rendered,page):
 for obj in rendered.get_objects(max_depth=1):
  if pdfium.raw.FPDFPageObj_HasTransparency(obj):return True
  if obj.type not in (pdfium.raw.FPDF_PAGEOBJ_TEXT,pdfium.raw.FPDF_PAGEOBJ_PATH,pdfium.raw.FPDF_PAGEOBJ_IMAGE):return True
  clip=pdfium.raw.FPDFPageObj_GetClipPath(obj)
  if clip and pdfium.raw.FPDFClipPath_CountPaths(clip)>0:return True
  if obj.type==pdfium.raw.FPDF_PAGEOBJ_TEXT and pdfium.raw.FPDFTextObj_GetTextRenderMode(obj)!=0:return True
 for obj in page.chars+page.lines+page.rects+page.curves:
  if any(not supported_color(obj.get(key)) for key in ('stroking_color','non_stroking_color')):return True
 return False


def ordered(lines,width):
 # Split gutters before column ordering; keep full-width headings/footers in place.
 parts=[]
 from pdfplumber.utils import extract_text
 for line in lines:
  groups=[[]]
  for c in sorted(line['chars'],key=lambda c:c['x0']):
   if groups[-1] and c['x0']-groups[-1][-1]['x1']>width*.12:groups.append([])
   groups[-1].append(c)
  for chars in groups:
   if chars:parts.append(dict(text=extract_text(chars).strip(),chars=chars,x0=min(c['x0'] for c in chars),x1=max(c['x1'] for c in chars),top=min(c['top'] for c in chars),bottom=max(c['bottom'] for c in chars)))
 pairs=[(a,b) for a in parts for b in parts if abs(a['top']-b['top'])<4 and b['x0']-a['x1']>width*.15]
 if len(pairs)>=2:
  pivot=statistics.median((a['x1']+b['x0'])/2 for a,b in pairs)
  start=min(min(a['top'],b['top']) for a,b in pairs);end=max(max(a['bottom'],b['bottom']) for a,b in pairs)
  top=[p for p in parts if p['bottom']<start];footer=[p for p in parts if p['top']>end]
  body=[p for p in parts if p not in top+footer]
  if all(p['x1']<=pivot or p['x0']>=pivot for p in body):
   key=lambda p:(p['top'],p['x0'])
   return sorted(top,key=key)+sorted([p for p in body if p['x1']<=pivot],key=key)+sorted([p for p in body if p['x0']>=pivot],key=key)+sorted(footer,key=key)
 return sorted(parts,key=lambda p:(p['top'],p['x0']))


def regions(boxes,objects,pagebox):
 # Whole overlapping source objects stay together so a crop never truncates a glyph or drawing.
 boxes=[tuple(max(pagebox[i],b[i]) if i<2 else min(pagebox[i],b[i]) for i in range(4)) for b in boxes if valid(b)]
 boxes=[b for b in boxes if valid(b)]
 changed=True
 while changed:
  changed=False
  for i,a in enumerate(boxes):
   for b in objects+boxes[:i]+boxes[i+1:]:
    if valid(b) and intersects(a,b) and not (a[0]<=b[0] and a[1]<=b[1] and a[2]>=b[2] and a[3]>=b[3]):
     expanded=(max(pagebox[0],min(a[0],b[0])),max(pagebox[1],min(a[1],b[1])),min(pagebox[2],max(a[2],b[2])),min(pagebox[3],max(a[3],b[3])))
     if expanded!=a:boxes[i]=a=expanded;changed=True
 out=[]
 for a in boxes:
  if not any(a!=b and b[0]<=a[0] and b[1]<=a[1] and b[2]>=a[2] and b[3]>=a[3] for b in boxes) and a not in out:out.append(a)
 return out


def convert_smart(source,target,layout):
 deck=Presentation();width,height=map(Inches,LAYOUTS[layout]);deck.slide_width=width;deck.slide_height=height
 budget=30_000_000;counts=dict(editableSlides=0,fallbackPages=0,fallbackRegions=0,editableTables=0,editableShapes=0)
 with pdfplumber.open(source,unicode_norm='NFC') as parsed,pdfium.PdfDocument(source) as raster:
  if not 1<=len(parsed.pages)<=15:raise ValueError('Chọn PDF từ 1 đến 15 trang cho chế độ chỉnh sửa.')
  if len(parsed.pages)!=len(raster):raise ValueError('Số trang PDF không nhất quán.')
  for index,page in enumerate(parsed.pages):
   resource_checkpoint(page=index+1)
   with closing(raster[index]) as rendered:
    pw,ph=rendered.get_size()
    if not all(math.isfinite(v) and 1<=v<=2400 for v in (pw,ph)):raise ValueError('Khổ trang PDF không phù hợp.')
    scale=min(width/pw,height/ph);ox=(width-pw*scale)/2;oy=(height-ph*scale)/2
    def box(b):
     if not valid(b):raise ValueError('Tọa độ đối tượng PDF không hợp lệ.')
     return round(ox+b[0]*scale),round(oy+b[1]*scale),max(1,round((b[2]-b[0])*scale)),max(1,round((b[3]-b[1])*scale))
    slide=deck.slides.add_slide(deck.slide_layouts[6]);pagebox=(0,0,pw,ph)
    def picture(bounds):
     nonlocal budget
     factor=min(160/72,2200/max(pw,ph))
     resource_checkpoint(pixels=math.ceil(pw*factor)*math.ceil(ph*factor))
     with closing(rendered.render(scale=factor)) as bitmap:
      with bitmap.to_pil() as image,io.BytesIO() as data:
       crop=image.crop((max(0,math.floor(bounds[0]*factor)),max(0,math.floor(bounds[1]*factor)),min(image.width,math.ceil(bounds[2]*factor)),min(image.height,math.ceil(bounds[3]*factor))))
       crop.convert('RGB').save(data,format='PNG');crop.close();budget-=data.tell()
       if budget<0:raise ValueError('Ảnh trong bản trình chiếu vượt 30 MB. Hãy chia nhỏ PDF.')
       data.seek(0);slide.shapes.add_picture(data,*box(bounds))
    chars=[c for c in page.chars if intersects(bbox(c),pagebox)]
    unsupported=page.rotation or page.cropbox!=page.mediabox or any(abs(v)>.1 for v in page.mediabox[:2]) or assess_text(''.join(c.get('text','') for c in chars),AnalysisConfig()).suspect or any(not c.get('upright',True) or abs(c['matrix'][1])>.01 or abs(c['matrix'][2])>.01 for c in chars)
    unsupported=unsupported or bool(pdfium.raw.FPDFPage_HasTransparency(rendered)) or pdfium.raw.FPDFPage_GetAnnotCount(rendered)>0 or unsupported_paint(rendered,page)
    if unsupported:
     picture(pagebox);counts['fallbackPages']+=1;page.close();continue
    if len(chars)>50000 or len(page.images)>40 or len(page.lines)+len(page.rects)+len(page.curves)>1000:raise ValueError('Trang quá phức tạp cho chế độ chỉnh sửa. Hãy chọn chế độ ảnh.')
    tables=[];table_widths={};fallback=[bbox(im) for im in page.images]+[strokebox(c) for c in page.curves]
    for t in page.find_tables():
     try:
      values,spans=_structure.native_grid(page,t.cells)
      resource_checkpoint(cells=len(values)*len(values[0]))
      strokes=[o for o in page.lines+page.rects if o.get('stroke',True) and t.bbox[0]<=o['x0'] and t.bbox[1]<=o['top'] and t.bbox[2]>=o['x1'] and t.bbox[3]>=o['bottom']]
      widths={o.get('linewidth',1) for o in strokes}
      if widths=={0}:
       # pdfplumber reports 0 before any PDF w operator; PDFium resolves the real default.
       actual=set()
       for obj in rendered.get_objects(max_depth=1):
        if obj.type==pdfium.raw.FPDF_PAGEOBJ_PATH:
         value=ctypes.c_float()
         if pdfium.raw.FPDFPageObj_GetStrokeWidth(obj,ctypes.byref(value)):actual.add(round(value.value,5))
       widths=actual
      if len(widths)!=1 or any(v<=0 for v in widths) or any(str(rgb(o.get('stroking_color')))!='000000' for o in strokes):raise ValueError('Styled table grid')
      table_widths[tuple(t.bbox)]=next(iter(widths))
      if len(values)*len(values[0])>200:raise ValueError('Table too large')
      xs=sorted({v for b in t.cells for v in (b[0],b[2])});ys=sorted({v for b in t.cells for v in (b[1],b[3])})
      if any(len(styles([ch for ch in chars if midpoint(cell,ch)]))>1 for cell in t.cells):raise ValueError('Mixed cell styles')
      tables.append((t.bbox,values,spans,xs,ys))
     except ValueError:fallback.append(t.bbox)
    if len(tables)>12:raise ValueError('Trang có quá nhiều bảng.')
    # Filled rectangles can hide underlying PDF text; preserve their source compositing.
    fallback.extend(bbox(r) for r in page.rects if r.get('fill') and (any(intersects(bbox(r),bbox(c)) for c in chars) or any(intersects(bbox(r),t[0]) for t in tables)))
    vectorsources=page.rects+page.lines+page.curves
    fallback.extend(bbox(c) for c in chars if not (0<=c['x0']<c['x1']<=pw and 0<=c['top']<c['bottom']<=ph))
    fallback.extend(strokebox(o) for o in vectorsources if intersects(strokebox(o),pagebox) and not (0<=strokebox(o)[0]<strokebox(o)[2]<=pw and 0<=strokebox(o)[1]<strokebox(o)[3]<=ph))
    fallback.extend(strokebox(o) for o in vectorsources if any(intersects(strokebox(o),t[0]) and not (t[0][0]<=o['x0'] and t[0][1]<=o['top'] and t[0][2]>=o['x1'] and t[0][3]>=o['bottom']) for t in tables))
    independent=[o for o in vectorsources if not any(t[0][0]<=o['x0'] and t[0][1]<=o['top'] and t[0][2]>=o['x1'] and t[0][3]>=o['bottom'] for t in tables)]
    for i,a in enumerate(independent):
     for b in independent[i+1:]:
      if intersects(strokebox(a),strokebox(b)):fallback.extend([strokebox(a),strokebox(b)])
    fallback.extend(strokebox(o) for o in vectorsources if o.get('dash') and o['dash'][0])
    fallback.extend(strokebox(o) for o in vectorsources if any(intersects(strokebox(o),bbox(c)) for c in chars))
    for line in page.extract_text_lines():
     if len(styles(line['chars']))>1:fallback.append((line['x0'],line['top'],line['x1'],line['bottom']))
    objects=[bbox(c) for c in chars]+[t[0] for t in tables]+[strokebox(o) for o in vectorsources]+[bbox(o) for o in page.images]
    clips=regions(fallback,objects,pagebox)
    if not chars and (page.images or page.curves):clips=[pagebox]
    if len(clips)>40 or any((b[2]-b[0])*(b[3]-b[1])>=pw*ph*.85 for b in clips):
     picture(pagebox);counts['fallbackPages']+=1;page.close();continue
    boundaries=clips+[t[0] for t in tables]
    vectors=0
    for rect in page.rects:
     b=bbox(rect)
     if not valid(b) or not intersects(b,pagebox) or any(intersects(b,c) for c in boundaries):continue
     shape=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,*box(b));shape.text=''
     if rect.get('fill'):shape.fill.solid();shape.fill.fore_color.rgb=rgb(rect.get('non_stroking_color'))
     else:shape.fill.background()
     if not rect.get('stroke',True):shape.line.fill.background()
     else:shape.line.color.rgb=rgb(rect.get('stroking_color'))
     shape.line.width=Pt(max(.1,rect.get('linewidth',1))*scale/12700);vectors+=1
    for line in page.lines:
     b=(line['x0'],line['top'],line['x1'],line['bottom'])
     # Permit horizontal/vertical zero-area lines, but never redraw table grid lines.
     padded=(b[0]-.2,b[1]-.2,b[2]+.2,b[3]+.2)
     if not intersects(padded,pagebox) or any(intersects(padded,c) for c in boundaries):continue
     if not all(math.isfinite(v) for v in b):raise ValueError('Tọa độ đường không hợp lệ.')
     points=line.get('pts',[(b[0],b[1]),(b[2],b[3])]);start,end=points[0],points[-1]
     shape=slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,round(ox+start[0]*scale),round(oy+start[1]*scale),round(ox+end[0]*scale),round(oy+end[1]*scale))
     shape.line.color.rgb=rgb(line.get('stroking_color'));shape.line.width=Pt(max(.1,line.get('linewidth',1))*scale/12700);vectors+=1
    for clip in clips:picture(clip);counts['fallbackRegions']+=1
    filtered=page.filter(lambda o:o.get('object_type')!='char' or (intersects(bbox(o),pagebox) and not any(midpoint(b,o) for b in boundaries)))
    lines=ordered(filtered.extract_text_lines(),pw)
    if len(lines)>200:raise ValueError('Trang có quá nhiều dòng chữ.')
    editable=bool(vectors)
    for line in lines:
     cs=line['chars'];size=statistics.median(c['size'] for c in cs);top=max(0,line['top'])
     shape=slide.shapes.add_textbox(*box((line['x0'],top,min(pw,line['x1']+size),min(ph,top+size*1.5))))
     source_text_frame(shape.text_frame,line['text'],size*scale/12700,cs[0]);editable=True
    for bounds,values,spans,xs,ys in tables:
     if any(intersects(bounds,c) for c in clips):continue
     table=slide.shapes.add_table(len(values),len(values[0]),*box(bounds)).table
     table.first_row=table.last_row=table.horz_banding=table.vert_banding=False
     for c,col in enumerate(table.columns):col.width=round((xs[c+1]-xs[c])*scale)
     for r,row in enumerate(table.rows):row.height=round((ys[r+1]-ys[r])*scale)
     for r1,c1,r2,c2 in spans:table.cell(r1-1,c1-1).merge(table.cell(r2-1,c2-1))
     for r,row in enumerate(values):
      for c,value in enumerate(row):
       cell=table.cell(r,c)
       if cell.is_spanned:continue
       cell.fill.solid();cell.fill.fore_color.rgb=RGBColor(255,255,255);cell_border(cell)
       for edge in ('lnL','lnR','lnT','lnB'):
        border=cell._tc.get_or_add_tcPr().find(qn('a:'+edge));border.set('w',str(round(table_widths[tuple(bounds)]*scale)))
        border.find('.//'+qn('a:srgbClr')).set('val','000000')
       span=next((sp for sp in spans if sp[0]==r+1 and sp[1]==c+1),(r+1,c+1,r+1,c+1))
       cb=(xs[c],ys[r],xs[span[3]],ys[span[2]])
       cs=[ch for ch in chars if midpoint(cb,ch)]
       size=statistics.median(ch['size'] for ch in cs) if cs else 10
       source_text_frame(cell.text_frame,value,size*scale/12700,cs[0] if cs else None);cell.text_frame.word_wrap=True
       cell.margin_left=Pt(max(0,min((ch['x0'] for ch in cs),default=cb[0])-cb[0])*scale/12700)
       cell.margin_top=Pt(max(0,min((ch['top'] for ch in cs),default=cb[1])-cb[1])*scale/12700)
       cell.margin_right=cell.margin_bottom=0
     counts['editableTables']+=1;editable=True
    counts['editableShapes']+=vectors
    counts['editableSlides']+=int(editable)
    page.close()
 resource_checkpoint()
 deck.save(target)
 resource_checkpoint()
 return dict(slides=len(deck.slides),**counts)
