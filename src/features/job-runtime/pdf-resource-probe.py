"""Cheap PDF/image metadata admission before costly OCR/rendering. Emits counts/errors only."""
import json,math,os,sys
from contextlib import closing
from pathlib import Path
MESSAGE='Tài liệu vượt ngân sách tài nguyên. Hãy chia nhỏ tài liệu hoặc chọn ít trang hơn.'
try:
 policy=json.loads(os.environ['PDF_RESOURCE_POLICY']);source,spec,kind=sys.argv[1:]
 if Path(source).stat().st_size>policy['maxBytes']:raise ValueError(MESSAGE)
 if kind=='image':
  from PIL import Image
  with Image.open(source) as im:
   pixels=im.width*im.height
   if pixels>min(16_000_000,policy['maxRenderPixels']) or getattr(im,'n_frames',1)!=1:raise ValueError(MESSAGE)
 else:
  import pypdfium2 as pdfium
  units=None
  if policy['kind']=='ocr':
   import pikepdf
   with pikepdf.open(source) as physical:
    units=[float(page.obj.get('/UserUnit',1)) for page in physical.pages]
   if any(not math.isfinite(u) or u<=0 for u in units):raise ValueError(MESSAGE)
  with pdfium.PdfDocument(source) as pdf:
   if spec:
    bounds=spec.split('-');start,end=int(bounds[0]),int(bounds[-1])
   else:start,end=1,len(pdf)
   if not 1<=start<=end<=len(pdf) or end-start+1>policy['maxPages']:raise ValueError(MESSAGE)
   pixels=0;objects=0
   for i in range(start-1,end):
    with closing(pdf[i]) as page:
     w,h=page.get_size()
     if not all(math.isfinite(v) and v>0 for v in (w,h)):raise ValueError(MESSAGE)
     # Use the actual per-route render envelope, before any image is allocated.
     if policy['kind']=='ocr':
      w*=units[i];h*=units[i];scale=300/72
     elif policy['kind']=='scanXlsx':scale=min(300/72,3000/max(w,h))
     elif policy['kind']=='docx':scale=min(4,2400/max(w,h))
     else:scale=min(160/72,2200/max(w,h))
     page_pixels=math.ceil(w*scale)*math.ceil(h*scale);decoded_pixels=0
     # Intrinsic image metadata is read before bitmap decoding. Bound traversal too.
     for obj in page.get_objects(max_depth=8):
      objects+=1
      if objects>10000 or (obj.type==pdfium.raw.FPDF_PAGEOBJ_FORM and obj.level>=7):raise ValueError(MESSAGE)
      if obj.type==pdfium.raw.FPDF_PAGEOBJ_IMAGE:
       iw,ih=obj.get_px_size()
       if iw<=0 or ih<=0:raise ValueError(MESSAGE)
       decoded_pixels+=iw*ih
       if decoded_pixels>policy['maxRenderPixels']:raise ValueError(MESSAGE)
     pixels+=page_pixels+decoded_pixels
     # A conservative two-RGBA-buffer estimate plus parser headroom, not an OS guarantee.
     if (page_pixels+decoded_pixels)*8+32*1024*1024>policy['memoryMb']*1024*1024:raise ValueError(MESSAGE)
     if pixels>policy['maxRenderPixels']:raise ValueError(MESSAGE)
 print(json.dumps({'ok':True}))
except Exception:
 print(json.dumps({'error':MESSAGE}))
