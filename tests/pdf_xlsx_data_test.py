import sys,tempfile,unittest
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features/pdf-xlsx'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features'))
from data import Table, export_tables
from openpyxl import load_workbook

class DataTablesTest(unittest.TestCase):
 def table(self,page,rows,title='Register',continued=False,spans=None):
  return Table(page,1,rows,spans or [],[.1,.3,.6,.8,.9],title,continued,True,False)
 def test_join_types_originals_and_exact_last_rows(self):
  with tempfile.TemporaryDirectory() as d:
   headers=['Mã','Số tiền','Tỷ lệ','Ngày']
   a=self.table(1,[headers,['0012','1.250.000,50','12,5%','24/12/2026']])
   b=self.table(2,[headers,['0013','250.000,00','10%','25/12/2026']],continued=True)
   result=export_tables([a,b],Path(d)/'out.xlsx')
   book=load_workbook(Path(d)/'out.xlsx');s=book['Trang 1 - Bảng 1']
   self.assertEqual((s.max_row,s.max_column),(3,4));self.assertEqual(s['A2'].value,'0012')
   self.assertEqual(s['B2'].value,1250000.5);self.assertEqual(s['C3'].value,.1)
   self.assertEqual(s['D3'].value,datetime(2026,12,25));self.assertEqual(book['Nguồn']['B2'].value,'1, 2')
   self.assertEqual(result['joinedTables'],1);self.assertEqual(result['repeatedHeaders'],1);self.assertEqual(result['typedCells'],6)
   self.assertTrue(any(row[4]=='1.250.000,50' for row in book['Dữ liệu gốc'].values))
 def test_independent_changed_geometry_total_and_uncertain_scan_never_join(self):
  headers=['Mã','Số tiền','Tỷ lệ','Ngày'];row=['0012','10,50','12%','24/12/2026']
  for mode in ('title','edges','total','uncertain','gap','no_marker'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as d:
    a=self.table(1,[headers,row]);b=self.table(2,[headers,row],continued=True)
    if mode=='title':b.title='Other register'
    if mode=='edges':b.edges=[.1,.4,.6,.8,.9]
    if mode=='total':a.rows.append(['Tổng','10,50','',''])
    if mode=='uncertain':b.reliable=False
    if mode=='gap':b.page=3
    if mode=='no_marker':b.continued=False
    result=export_tables([a,b],Path(d)/'out.xlsx');self.assertEqual(result['tables'],2)
 def test_types_safety_and_mixed_column(self):
  with tempfile.TemporaryDirectory() as d:
   rows=[['Mã số thuế','Điện thoại','Số tiền','Ngày'],['00123456','0901234567','1.250.000,50','24/12/2026'],['123456789012345678','=1+1','not known','01/02/03']]
   export_tables([self.table(1,rows)],Path(d)/'out.xlsx');s=load_workbook(Path(d)/'out.xlsx')['Trang 1 - Bảng 1']
   self.assertEqual([list(row) for row in s.values],rows)
   self.assertTrue(all(c.data_type=='s' for row in s for c in row))
 def test_multiheader_and_merge_offsets(self):
  with tempfile.TemporaryDirectory() as d:
   h=[['Mã','Chi tiết','',''],['','Nội dung','Số tiền','Ngày']]
   a=self.table(1,h+[['0012','A','10,50','24/12/2026']],spans=[(1,1,2,1),(1,2,1,4)])
   b=self.table(2,h+[['0013','First\nSecond','20,50','25/12/2026'],['0014','','30,50','26/12/2026']],continued=True,spans=[(1,1,2,1),(1,2,1,4),(3,2,4,2)])
   r=export_tables([a,b],Path(d)/'out.xlsx');s=load_workbook(Path(d)/'out.xlsx')['Trang 1 - Bảng 1']
   self.assertEqual(r['repeatedHeaders'],2);self.assertEqual(s.max_row,5)
   self.assertEqual(sorted(map(str,s.merged_cells.ranges)),['A1:A2','B1:D1','B4:B5'])


class ExtractionTests(unittest.TestCase):
 def test_g0_continuation_and_independent_tables(self):
  from data import convert_native
  sys.path.insert(0,str(Path(__file__).resolve().parent/'pdf_quality_benchmark'))
  from corpus import build
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);entries={e['id']:e for e in build(root/'fixtures')}
   r=convert_native(entries['continuation']['path'],root/'joined.xlsx','')
   self.assertEqual((r['tables'],r['joinedTables'],r['repeatedHeaders']),(1,1,1))
   s=load_workbook(root/'joined.xlsx')['Trang 1 - Bảng 1']
   expected=entries['continuation']['pages'][0]['tables'][0]+entries['continuation']['pages'][1]['tables'][0][1:]
   expected=[row[:2]+[value] for row,value in zip(expected,['Số tiền',1250000.5,920000,75000])]
   self.assertEqual([list(row) for row in s.values],expected)
   r=convert_native(entries['independent_tables']['path'],root/'independent.xlsx','')
   self.assertEqual((r['tables'],r['joinedTables']),(2,0))
 def test_covered_nonblank_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   t=Table(1,1,[['Mã','Số tiền'],['0012','10'],['0013','20']],[(2,2,3,2)],[0,.5,1])
   with self.assertRaises(ValueError):export_tables([t],Path(d)/'out.xlsx')


def data_fixture(root,pages=3):
 from reportlab.pdfgen.canvas import Canvas
 from reportlab.pdfbase import pdfmetrics
 from reportlab.pdfbase.ttfonts import TTFont
 from reportlab.lib.utils import ImageReader
 import pypdfium2 as pdfium
 from contextlib import closing
 pdfmetrics.registerFont(TTFont('DataFixture','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
 c=Canvas(str(root/'data.pdf'),pagesize=(600,800),invariant=1)
 headers=['Mã','Số tiền','Tỷ lệ','Ngày'];data=[]
 for page in range(pages):
  row=[f'{page+12:04d}',f'{page+1}.250.000,50',f'{page+12},5%',f'{page+20:02d}/12/2026'];data.append(row)
  c.setFont('DataFixture',17);c.drawString(50,750,'Sổ doanh thu'+(' - tiếp' if page else ''))
  xs=[50,150,320,410,570]
  for x in xs:c.line(x,650,x,550)
  for y in (650,600,550):c.line(50,y,570,y)
  c.setFont('DataFixture',12)
  for r,values in enumerate([headers,row]):
   for x,value in zip(xs,values):c.drawString(x+7,620-r*50,value)
  c.showPage()
 c.save()
 c=Canvas(str(root/'data_scan.pdf'),pagesize=(600,800),invariant=1)
 with pdfium.PdfDocument(root/'data.pdf') as pdf:
  for p in pdf:
   with closing(p),closing(p.render(scale=3.2)) as bitmap:
    image=bitmap.to_pil().convert('RGB');c.drawImage(ImageReader(image),0,0,600,800);c.showPage();image.close()
 c.save()
 return headers,data


class PipelineTests(unittest.TestCase):
 def test_six_page_native_and_scan_continuation_types(self):
  from data import convert_native,convert_scan
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);headers,rows=data_fixture(root,6)
   for mode in ('native','scan'):
    result=convert_native(root/'data.pdf',root/'native.xlsx','') if mode=='native' else convert_scan(root/'data_scan.pdf',root/'scan.xlsx','','vie+eng')
    self.assertEqual((result['tables'],result['joinedTables'],result['repeatedHeaders'],result['typedCells']),(1,5,5,18),mode)
    book=load_workbook(root/(mode+'.xlsx'));s=book['Trang 1 - Bảng 1']
    self.assertEqual((s.max_row,s.max_column),(7,4));self.assertEqual(s['A7'].value,'0017')
    self.assertEqual(s['B7'].value,6250000.5);self.assertEqual(s['C7'].value,.175);self.assertEqual(s['D7'].value,datetime(2026,12,25))
    self.assertEqual(book['Nguồn']['B2'].value,'1, 2, 3, 4, 5, 6')
    originals=list(book['Dữ liệu gốc'].values);self.assertEqual(len(originals),19)
    self.assertTrue(any(row[1]=='B7' and row[2]=='6' and row[3]=='2' and row[4]=='6.250.000,50' for row in originals))
 def test_empty_table_and_unsupported_dates(self):
  from data import parse_value,context
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):export_tables([Table(1,1,[['',''],['','']],[],[0,.5,1])],Path(d)/'out.xlsx')
  for value in ('01/01/1899','31/02/2026','01/02/03'):
   self.assertIsNone(parse_value(value,'date'))
  self.assertNotEqual(context('Sổ bán hàng')[0],context('Sổ bàn hàng')[0])

class SafetyTests(unittest.TestCase):
 def test_numeric_precision_sign_and_formats(self):
  from data import parse_value
  for value in ('0012','0901234567','123456789012345678','=1+1','+123','@SUM(A1)','1.234,12345678901234',' 1,5','01,50','NaN','1e30'):
   self.assertIsNone(parse_value(value,'number'),value)
  self.assertEqual(parse_value('-1.250.000,50','number'),(-1250000.5,'#,##0.00'))
  self.assertEqual(parse_value('0,00','number'),(0,'#,##0.00'))
  self.assertEqual(parse_value('12,50%','percent'),(.125,'0.00%'))
 def test_total_nonfirst_column_blank_tail_header_topology_and_accent_context(self):
  from data import context
  for mode in ('total','topology','accent','ambiguous_header'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as d:
    h=[['Mã','Chi tiết','',''],['','Nội dung','Số tiền','Ngày']]
    a=Table(1,1,h+[['0012','A','10,50','24/12/2026']],[(1,1,2,1),(1,2,1,4)],[.1,.3,.6,.8,.9],'sổ bán hàng')
    b=Table(2,1,h+[['0013','B','20,50','25/12/2026']],[(1,1,2,1),(1,2,1,4)],[.1,.3,.6,.8,.9],'sổ bán hàng',True)
    if mode=='total':a.rows.extend([['','Tổng','10,50',''],['','','','']])
    if mode=='topology':b.spans=[(1,2,1,4)]
    if mode=='accent':b.title=context('Sổ bàn hàng - tiếp')[0]
    if mode=='ambiguous_header':
     a.rows=[['Item','Amount'],['Description','Value'],['Receipt','10']];b.rows=[['Item','Amount'],['Description','Value'],['Receipt','20']];a.spans=[];b.spans=[];a.edges=[0,.5,1];b.edges=[0,.5,1]
    r=export_tables([a,b],Path(d)/'out.xlsx');self.assertEqual(r['joinedTables'],0)
 def test_page_selection_gap_and_source_checksum(self):
  import hashlib,pikepdf
  from data import convert_native
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data_fixture(root,6);source=root/'data.pdf';before=hashlib.sha256(source.read_bytes()).hexdigest()
   r=convert_native(source,root/'subset.xlsx','2-4');self.assertEqual(r['joinedTables'],2)
   book=load_workbook(root/'subset.xlsx');self.assertEqual(book['Nguồn']['B2'].value,'2, 3, 4')
   self.assertEqual(book['Trang 2 - Bảng 1']['A2'].value,'0013');self.assertEqual(book['Trang 2 - Bảng 1']['A4'].value,'0015')
   self.assertEqual(before,hashlib.sha256(source.read_bytes()).hexdigest())
   with pikepdf.Pdf.new() as out,pikepdf.open(source) as pdf:
    out.pages.append(pdf.pages[0]);out.add_blank_page(page_size=(600,800));out.pages.append(pdf.pages[1]);out.save(root/'gap.pdf')
   r=convert_native(root/'gap.pdf',root/'gap.xlsx','');self.assertEqual((r['tables'],r['joinedTables']),(2,0))


def multi_fixture(root):
 from reportlab.pdfgen.canvas import Canvas
 from reportlab.pdfbase import pdfmetrics
 from reportlab.pdfbase.ttfonts import TTFont
 from reportlab.lib.utils import ImageReader
 import pypdfium2 as pdfium
 from contextlib import closing
 pdfmetrics.registerFont(TTFont('DataFixture','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
 h=[['Mã','Chi tiết','',''],['','Nội dung','Số tiền','Ngày']];all_rows=[]
 c=Canvas(str(root/'multi.pdf'),pagesize=(600,800),invariant=1)
 for page in range(2):
  rows=h+[[f'{page*2+12:04d}','First line\nSecond line',f'{page+1}.250.000,50',f'{page+20:02d}/12/2026'],[f'{page*2+13:04d}','','250.000,00',f'{page+21:02d}/12/2026']];all_rows.append(rows)
  spans=[(0,0,2,1),(0,1,1,4),(2,1,4,2)];xs=[50,150,300,430,570];ys=[150,200,250,300,350]
  c.setFont('DataFixture',17);c.drawString(50,750,'Register report'+(' - continued' if page else ''))
  for r,y in enumerate(ys):
   for col in range(4):
    if not any(r1<r<r2 and c1<=col<c2 for r1,c1,r2,c2 in spans):c.line(xs[col],800-y,xs[col+1],800-y)
  for col,x in enumerate(xs):
   for r in range(4):
    if not any(r1<=r<r2 and c1<col<c2 for r1,c1,r2,c2 in spans):c.line(x,800-ys[r],x,800-ys[r+1])
  c.setFont('DataFixture',11)
  for r,row in enumerate(rows):
   for col,value in enumerate(row):
    for n,line in enumerate(value.splitlines()):c.drawString(xs[col]+7,800-ys[r]-22-n*18,line)
  c.showPage()
 c.save()
 c=Canvas(str(root/'multi_scan.pdf'),pagesize=(600,800),invariant=1)
 with pdfium.PdfDocument(root/'multi.pdf') as pdf:
  for p in pdf:
   with closing(p),closing(p.render(scale=3.2)) as bitmap:
    image=bitmap.to_pil().convert('RGB');c.drawImage(ImageReader(image),0,0,600,800);c.showPage();image.close()
 c.save();return all_rows


class ContinuedStructureTests(unittest.TestCase):
 def test_actual_multiheader_continuation_native_and_scan(self):
  from data import convert_native,convert_scan
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);rows=multi_fixture(root)
   for mode in ('native','scan'):
    r=convert_native(root/'multi.pdf',root/'multi.xlsx','') if mode=='native' else convert_scan(root/'multi_scan.pdf',root/'multi_scan.xlsx','','vie+eng')
    self.assertEqual((r['tables'],r['joinedTables'],r['repeatedHeaders'],r['typedCells']),(1,1,2,8),mode)
    s=load_workbook(root/('multi.xlsx' if mode=='native' else 'multi_scan.xlsx'))['Trang 1 - Bảng 1']
    self.assertEqual((s.max_row,s.max_column),(6,4));self.assertEqual(s['A6'].value,'0015');self.assertEqual(s['B5'].value,'First line\nSecond line')
    self.assertEqual(sorted(map(str,s.merged_cells.ranges)),['A1:A2','B1:D1','B3:B4','B5:B6'])
    self.assertEqual(s['C6'].value,250000);self.assertEqual(s['D6'].value,datetime(2026,12,22))
 def test_chunks_confidence_and_header_crossing(self):
  from itertools import chain
  with tempfile.TemporaryDirectory() as d:
   h=['Mã','Số tiền'];a=Table(1,1,[h,['0012','10,50']],[],[0,.5,1],'sổ',False)
   b=Table(2,1,[h,['0013','20,50']],[],[0,.5,1],'sổ',True)
   r=export_tables(chain([a],[b]),Path(d)/'out.xlsx');self.assertEqual(r['joinedTables'],1)
   uncertain=Table(1,1,[h,['0012','10,50']],[],[0,.5,1],reliable=False,confidence={(2,2):50})
   r=export_tables([uncertain],Path(d)/'scan.xlsx',scan=True)
   self.assertEqual((r['typedCells'],r['review']),(0,1));self.assertEqual(load_workbook(Path(d)/'scan.xlsx')['Trang 1 - Bảng 1']['B2'].value,'10,50')
   crossing=Table(1,1,[['Mã','Số tiền'],['','10,50']],[ (1,1,2,1) ],[0,.5,1],'sổ')
   following=Table(2,1,[['Mã','Số tiền'],['','20,50']],[ (1,1,2,1) ],[0,.5,1],'sổ',True)
   r=export_tables([crossing,following],Path(d)/'crossing.xlsx');self.assertEqual(r['joinedTables'],0)

class ContextTests(unittest.TestCase):
 def test_context_markers_are_explicit_and_title_timeout_keeps_separate_tables(self):
  import scan,subprocess
  from unittest.mock import patch
  from data import context,convert_scan
  self.assertEqual(context('Giao tiếp'),('giao tiếp',False))
  self.assertEqual(context('Danh sách - tiếp'),('danh sách',True))
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data_fixture(root,2);original=scan.recognize_cell
   def recognize(gray,language,structured=False):
    if gray.shape[1]>2000:raise subprocess.TimeoutExpired('tesseract',3)
    return original(gray,language,structured)
   with patch.object(scan,'recognize_cell',side_effect=recognize):r=convert_scan(root/'data_scan.pdf',root/'out.xlsx','','vie+eng')
   self.assertEqual((r['tables'],r['joinedTables'],r['typedCells']),(2,0,6))

class BorderlessGeometryTests(unittest.TestCase):
 def test_multiword_header_column_starts_not_word_starts(self):
  from data import convert_native
  from reportlab.pdfgen.canvas import Canvas
  from reportlab.pdfbase import pdfmetrics
  from reportlab.pdfbase.ttfonts import TTFont
  pdfmetrics.registerFont(TTFont('DataFixture','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
  for shift in (0,20):
   with self.subTest(shift=shift),tempfile.TemporaryDirectory() as d:
    root=Path(d);c=Canvas(str(root/'in.pdf'),pagesize=(600,800),invariant=1)
    for page in range(2):
     c.setFont('DataFixture',17);c.drawString(50,750,'Register'+(' - continued' if page else ''))
     c.setFont('DataFixture',12)
     for r,row in enumerate([['Mã hồ sơ','Nội dung','Số tiền'],['0012','Receipt','10'],['0013','Postage','20']]):
      for x,value in zip([50,220+(shift if page else 0),450],row):c.drawString(x,640-r*28,value)
     c.showPage()
    c.save();r=convert_native(root/'in.pdf',root/'out.xlsx','')
    self.assertEqual((r['tables'],r['joinedTables']),(1,1) if shift==0 else (2,0))


class EdgeValidationTests(unittest.TestCase):
 def test_missing_nonfinite_and_nonincreasing_edges_never_join(self):
  for edges in ([],[0,float('nan'),1],[0,float('inf'),1],[0,.5,.5],[1,.5,0]):
   with self.subTest(edges=edges),tempfile.TemporaryDirectory() as d:
    h=['Mã','Số tiền'];a=Table(1,1,[h,['0012','10,50']],[],edges,'sổ')
    b=Table(2,1,[h,['0013','20,50']],[],edges,'sổ',True)
    r=export_tables([a,b],Path(d)/'out.xlsx');self.assertEqual(r['joinedTables'],0)

if __name__=='__main__':unittest.main()
