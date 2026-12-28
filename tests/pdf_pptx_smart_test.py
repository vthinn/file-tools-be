import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features/pdf-pptx'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features'))
sys.path.insert(0,str(Path(__file__).resolve().parent/'pdf_quality_benchmark'))
from smart import convert_smart
from corpus import build
from pptx import Presentation

class SmartPptxTests(unittest.TestCase):
 def test_merged_native_table_values_and_editability(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);entries={e['id']:e for e in build(root/'fixtures')}
   r=convert_smart(entries['merged_multiline']['path'],root/'out.pptx','wide')
   deck=Presentation(root/'out.pptx');tables=[s.table for s in deck.slides[0].shapes if s.has_table]
   self.assertEqual(r['editableTables'],1);self.assertEqual(r['fallbackPages'],0)
   self.assertEqual(len(tables),1);table=tables[0]
   self.assertEqual([[c.text for c in row.cells] for row in table.rows],entries['merged_multiline']['pages'][0]['tables'][0])
   self.assertTrue(table.cell(0,1).is_merge_origin);self.assertEqual(table.cell(0,1).span_width,2)
   table.cell(2,1).text='edited';deck.save(root/'out.pptx')
   self.assertEqual(next(s.table for s in Presentation(root/'out.pptx').slides[0].shapes if s.has_table).cell(2,1).text,'edited')
 def test_scan_garbled_and_illustration_preserved_as_images(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);entries={e['id']:e for e in build(root/'fixtures')}
   for key in ('scan_clear','damaged_tounicode','illustration','rotated_text','cropbox'):
    r=convert_smart(entries[key]['path'],root/'out.pptx','portrait');deck=Presentation(root/'out.pptx')
    self.assertEqual(r['slides'],1);self.assertEqual(r['fallbackPages'],1,key)
    self.assertEqual(len(deck.slides[0].shapes),1,key)
    self.assertEqual(deck.slides[0].shapes[0].shape_type,13)
 def test_mixed_region_title_remains_editable_without_duplicate_scan_text(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);entries={e['id']:e for e in build(root/'fixtures')}
   r=convert_smart(entries['mixed_region']['path'],root/'out.pptx','standard')
   deck=Presentation(root/'out.pptx');slide=deck.slides[0]
   self.assertEqual(r['fallbackPages'],0);self.assertGreater(r['fallbackRegions'],0)
   texts=[s.text for s in slide.shapes if s.has_text_frame]
   self.assertEqual(len(texts),len(set(texts)));self.assertTrue(any(texts))



def fixture(root):
 from reportlab.pdfgen.canvas import Canvas
 from reportlab.pdfbase import pdfmetrics
 from reportlab.pdfbase.ttfonts import TTFont
 pdfmetrics.registerFont(TTFont('SmartFixture','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
 c=Canvas(str(root/'objects.pdf'),pagesize=(600,800),invariant=1)
 c.setFont('SmartFixture',20);c.setFillColorRGB(.2,.3,.8);c.drawString(50,750,'Editable objects')
 c.setFont('SmartFixture',12);c.setFillColorRGB(0,0,0)
 for x,lines in ((50,['Left one','Left two','Left three']),(340,['Right one','Right two','Right three'])):
  for i,line in enumerate(lines):c.drawString(x,690-i*25,line)
 c.setFont('SmartFixture',10);c.drawString(50,50,'Short footer')
 c.setFillColorRGB(.8,.2,.1);c.setStrokeColorRGB(.1,.6,.2);c.rect(60,400,180,80,fill=1,stroke=1)
 c.setStrokeColorRGB(.1,.2,.9);c.setLineWidth(2);c.line(350,400,500,480)
 c.showPage();c.save()
 return ['Editable objects','Left one','Left two','Left three','Right one','Right two','Right three','Short footer']

class ObjectTests(unittest.TestCase):
 def test_vectors_colors_reading_order_and_all_layouts(self):
  from render import LAYOUTS
  from pptx.util import Inches
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);texts=fixture(root)
   for layout,(w,h) in LAYOUTS.items():
    r=convert_smart(root/'objects.pdf',root/'out.pptx',layout);deck=Presentation(root/'out.pptx');slide=deck.slides[0]
    self.assertEqual((deck.slide_width,deck.slide_height),(Inches(w),Inches(h)))
    self.assertEqual([s.text for s in slide.shapes if s.has_text_frame and s.text],texts)
    self.assertEqual((r['editableShapes'],r['editableSlides'],r['fallbackPages']),(2,1,0))
    connector=next(s for s in slide.shapes if s.shape_type==9);self.assertGreater(connector.begin_y,connector.end_y)
    shapes=[s for s in slide.shapes if s.shape_type==1];self.assertEqual(len(shapes),1)
    self.assertEqual(str(shapes[0].fill.fore_color.rgb),'CC331A')
    self.assertEqual(str(next(s for s in slide.shapes if s.has_text_frame and s.text=='Editable objects').text_frame.paragraphs[0].runs[0].font.color.rgb),'334CCC')
    for shape in slide.shapes:
     self.assertGreaterEqual(shape.left,0);self.assertGreaterEqual(shape.top,0)
     self.assertLessEqual(shape.left+shape.width,deck.slide_width);self.assertLessEqual(shape.top+shape.height,deck.slide_height)
 def test_image_mode_all_layouts_is_exact_source_raster_and_legacy_stays_legacy(self):
  from render import convert,LAYOUTS
  import pypdfium2 as pdfium
  from contextlib import closing
  from PIL import Image,ImageChops
  import io
  from editable import convert as legacy
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);fixture(root)
   for layout in LAYOUTS:
    self.assertEqual(convert(root/'objects.pdf',root/'out.pptx',layout),1)
    deck=Presentation(root/'out.pptx');self.assertEqual(len(deck.slides[0].shapes),1)
    with Image.open(io.BytesIO(deck.slides[0].shapes[0].image.blob)) as actual,pdfium.PdfDocument(root/'objects.pdf') as pdf,closing(pdf[0]) as page,closing(page.render(scale=160/72)) as bitmap:
     with bitmap.to_pil() as expected:self.assertIsNone(ImageChops.difference(actual.convert('RGB'),expected.convert('RGB')).getbbox())
   entries={e['id']:e for e in build(root/'fixtures')}
   with self.assertRaises(ValueError):legacy(entries['scan_clear']['path'],root/'old.pptx','wide')
 def test_blank_and_opaque_overpaint_never_expose_hidden_text(self):
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);c=Canvas(str(root/'overpaint.pdf'),pagesize=(600,800),invariant=1)
   c.setFont('Helvetica',15);c.drawString(50,750,'Visible title');c.drawString(50,500,'Hidden secret')
   c.setFillColorRGB(1,1,1);c.rect(45,490,250,40,fill=1,stroke=0);c.showPage();c.showPage();c.save()
   r=convert_smart(root/'overpaint.pdf',root/'out.pptx','wide');deck=Presentation(root/'out.pptx')
   self.assertEqual(r['slides'],2);self.assertEqual(r['fallbackRegions'],1)
   self.assertEqual([s.text for s in deck.slides[0].shapes if s.has_text_frame and s.text],['Visible title'])
   self.assertEqual(len(deck.slides[1].shapes),0)

class PreservationTests(unittest.TestCase):
 def test_closure_outside_page_and_crossing_line_is_bounded(self):
  from smart import regions
  self.assertEqual(regions([(0,0,50,50)],[(-10,-10,100,100)],(0,0,80,80)),[(0,0,80,80)])
 def test_dashed_stroke_mixedstyles_and_crossing_objects_preserved(self):
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);c=Canvas(str(root/'complex.pdf'),pagesize=(600,800),invariant=1)
   c.setFont('Helvetica',15);c.drawString(50,750,'Safe title')
   c.setFont('Helvetica',12);c.drawString(50,650,'Black');c.setFillColorRGB(1,0,0);c.drawString(82,650,'Red')
   c.setFillColorRGB(0,0,0);c.drawString(50,500,'Overlaid line');c.line(20,505,500,505)
   c.setDash(6,3);c.line(40,400,400,400);c.showPage();c.save()
   r=convert_smart(root/'complex.pdf',root/'out.pptx','wide');slide=Presentation(root/'out.pptx').slides[0]
   self.assertEqual([s.text for s in slide.shapes if s.has_text_frame and s.text],['Safe title'])
   self.assertEqual(r['fallbackRegions'],3);self.assertEqual(r['editableShapes'],0)
 def test_mixed_five_page_content_and_source_unchanged(self):
  import pikepdf,hashlib
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);entries={e['id']:e for e in build(root/'fixtures')}
   keys=['columns_prose','scan_clear','mixed_region','damaged_tounicode','illustration']
   with pikepdf.Pdf.new() as out:
    for key in keys:
     with pikepdf.open(entries[key]['path']) as p:out.pages.extend(p.pages)
    out.save(root/'mixed.pdf')
   before=hashlib.sha256((root/'mixed.pdf').read_bytes()).hexdigest()
   for layout in ('wide','standard','portrait'):
    r=convert_smart(root/'mixed.pdf',root/'out.pptx',layout);deck=Presentation(root/'out.pptx')
    self.assertEqual((r['slides'],r['fallbackPages'],r['editableSlides']),(5,3,2))
    self.assertEqual([len(s.shapes) for s in deck.slides][1::2],[1,1])
    self.assertEqual(before,hashlib.sha256((root/'mixed.pdf').read_bytes()).hexdigest())



class OffpageTests(unittest.TestCase):
 def test_offpage_image_and_text_do_not_destroy_visible_content(self):
  from reportlab.pdfgen.canvas import Canvas
  from reportlab.lib.utils import ImageReader
  from PIL import Image
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);c=Canvas(str(root/'outside.pdf'),pagesize=(600,800),invariant=1)
   c.setFont('Helvetica',15);c.drawString(50,750,'Visible title');c.drawString(700,500,'Outside')
   c.drawImage(ImageReader(Image.new('RGB',(10,10),'red')),700,300,width=50,height=50);c.showPage();c.save()
   r=convert_smart(root/'outside.pdf',root/'out.pptx','wide');slide=Presentation(root/'out.pptx').slides[0]
   self.assertEqual([s.text for s in slide.shapes if s.has_text_frame and s.text],['Visible title'])
   self.assertEqual((r['fallbackPages'],r['fallbackRegions']),(0,0))



class AnnotationTests(unittest.TestCase):
 def test_annotations_and_transparency_preserve_page_compositing(self):
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   for mode in ('annotation','alpha'):
    c=Canvas(str(root/(mode+'.pdf')),pagesize=(600,800),invariant=1)
    c.setFont('Helvetica',15);c.drawString(50,750,'Visible title')
    if mode=='annotation':c.textAnnotation('Synthetic annotation',(100,100,200,200))
    else:c.setFillAlpha(.5);c.rect(100,100,100,100,fill=1)
    c.showPage();c.save()
    r=convert_smart(root/(mode+'.pdf'),root/'out.pptx','wide')
    self.assertEqual((r['fallbackPages'],r['editableSlides']),(1,0),mode)
    self.assertEqual(len(Presentation(root/'out.pptx').slides[0].shapes),1)



class UnsupportedPaintTests(unittest.TestCase):
 def test_gradient_customclip_and_invisible_text_preserve_source(self):
  from reportlab.pdfgen.canvas import Canvas
  from reportlab.lib.colors import red,blue
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   for mode in ('gradient','clip','invisible','form'):
    c=Canvas(str(root/(mode+'.pdf')),pagesize=(600,800),invariant=1)
    if mode=='gradient':c.linearGradient(0,0,600,800,[red,blue])
    c.setFont('Helvetica',15);c.drawString(50,750,'Visible title')
    if mode=='clip':
     c.saveState();p=c.beginPath();p.rect(50,500,25,30);c.clipPath(p,stroke=0);c.drawString(50,510,'Hidden secret words');c.restoreState()
    elif mode=='invisible':
     t=c.beginText(50,500);t.setTextRenderMode(3);t.textOut('Invisible source');c.drawText(t)
    elif mode=='form':
     c.beginForm('nested');c.rect(100,100,100,100,fill=1);c.endForm();c.doForm('nested')
    c.showPage();c.save();r=convert_smart(root/(mode+'.pdf'),root/'out.pptx','wide')
    self.assertEqual((r['fallbackPages'],r['editableSlides']),(1,0),mode)
    self.assertEqual(len(Presentation(root/'out.pptx').slides[0].shapes),1)



class PlacementTests(unittest.TestCase):
 def test_source_text_top_and_table_anchor_offsets(self):
  import pdfplumber
  from render import LAYOUTS
  from pptx.util import Inches
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);fixture(root);entries={e['id']:e for e in build(root/'fixtures')}
   for layout,(w,h) in LAYOUTS.items():
    convert_smart(root/'objects.pdf',root/'out.pptx',layout);deck=Presentation(root/'out.pptx')
    with pdfplumber.open(root/'objects.pdf') as pdf:
     source=next(l for l in pdf.pages[0].extract_text_lines() if l['text']=='Editable objects')
     scale=min(Inches(w)/600,Inches(h)/800);offset=(Inches(h)-800*scale)/2
     title=next(s for s in deck.slides[0].shapes if s.has_text_frame and s.text=='Editable objects')
     self.assertLessEqual(abs(title.top-(offset+source['top']*scale)),1)
    convert_smart(entries['merged_multiline']['path'],root/'out.pptx',layout);table=next(s.table for s in Presentation(root/'out.pptx').slides[0].shapes if s.has_table)
    with pdfplumber.open(entries['merged_multiline']['path']) as pdf:
     t=pdf.pages[0].find_tables()[0];chars=[c for c in pdf.pages[0].chars if t.bbox[0]<c['x0']<180 and t.bbox[1]<c['top']<205]
     self.assertLessEqual(abs(table.cell(0,0).margin_top-(min(c['top'] for c in chars)-t.bbox[1])*scale),1)
 def test_page_limits_remain_unchanged(self):
  from reportlab.pdfgen.canvas import Canvas
  from render import convert as images
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);c=Canvas(str(root/'too-many.pdf'),pagesize=(600,800))
   for _ in range(31):c.showPage()
   c.save()
   with self.assertRaises(ValueError):convert_smart(root/'too-many.pdf',root/'out.pptx','wide')
   with self.assertRaises(ValueError):images(root/'too-many.pdf',root/'out.pptx','wide')



class LayerTests(unittest.TestCase):
 def test_overlapping_vectors_preserve_source_stacking(self):
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);c=Canvas(str(root/'layers.pdf'),pagesize=(600,800),invariant=1)
   c.setFont('Helvetica',15);c.drawString(50,750,'Visible title')
   c.setStrokeColorRGB(1,0,0);c.setLineWidth(8);c.line(100,300,300,300)
   c.setFillColorRGB(0,0,1);c.rect(170,270,50,60,fill=1,stroke=0);c.showPage();c.save()
   r=convert_smart(root/'layers.pdf',root/'out.pptx','wide')
   self.assertEqual((r['fallbackRegions'],r['editableShapes'],r['editableSlides']),(1,0,1))



class TablePaintTests(unittest.TestCase):
 def test_colored_blank_cell_and_colored_grid_are_preserved_as_source(self):
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   for mode in ('cell','grid','extended'):
    c=Canvas(str(root/(mode+'.pdf')),pagesize=(600,800),invariant=1)
    c.setFont('Helvetica',15);c.drawString(50,750,'Visible title')
    if mode=='cell':c.setFillColorRGB(0,0,1);c.rect(200,500,150,50,fill=1,stroke=0);c.setFillColorRGB(0,0,0)
    if mode=='grid':c.setStrokeColorRGB(1,0,0)
    for x in (50,200,350):c.line(x,500,x,600)
    for y in (500,550,600):c.line(50,y,350,y)
    if mode=='extended':c.line(350,550,500,550)
    c.setFont('Helvetica',12);c.drawString(60,575,'Code');c.drawString(210,575,'Value');c.drawString(60,525,'0012')
    c.showPage();c.save();r=convert_smart(root/(mode+'.pdf'),root/'out.pptx','wide')
    self.assertEqual((r['editableTables'],r['fallbackRegions'],r['editableSlides']),(0,1,1),mode)



class TextColorTests(unittest.TestCase):
 def test_gray_and_cmyk_text_colors_in_textboxes_and_tables(self):
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   for mode,expected in (('gray','666666'),('cmyk','00FFFF')):
    c=Canvas(str(root/(mode+'.pdf')),pagesize=(600,800),invariant=1)
    c.setFont('Helvetica',15)
    if mode=='gray':c.setFillGray(.4)
    else:c.setFillColorCMYK(1,0,0,0)
    c.drawString(50,750,'Editable color')
    for x in (50,200,350):c.line(x,500,x,600)
    for y in (500,550,600):c.line(50,y,350,y)
    c.setFont('Helvetica',12);c.drawString(60,575,'Code');c.drawString(210,575,'Value');c.drawString(60,525,'0012');c.drawString(210,525,'20')
    c.showPage();c.save();r=convert_smart(root/(mode+'.pdf'),root/'out.pptx','wide')
    self.assertEqual((r['editableTables'],r['fallbackRegions']),(1,0))
    slide=Presentation(root/'out.pptx').slides[0]
    frames=[s.text_frame for s in slide.shapes if s.has_text_frame and s.text]+[cell.text_frame for s in slide.shapes if s.has_table for row in s.table.rows for cell in row.cells]
    runs=[run for frame in frames for paragraph in frame.paragraphs for run in paragraph.runs if run.text]
    self.assertTrue(runs)
    self.assertTrue(all(str(run.font.color.rgb)==expected for run in runs),(mode,[str(run.font.color.rgb) for run in runs]))

if __name__=='__main__':unittest.main()
