import importlib.util,json,os,subprocess,sys,tempfile,time,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src/features'),str(ROOT/'src/features/pdf-xlsx'),str(ROOT/'tests')]
from pdf_xlsx_data_test import data_fixture
from openpyxl import load_workbook

def policy(kind='xlsx',**changes):
 p=dict(version='resource-v1',kind=kind,maxBytes=30_000_000,maxPages=30,maxCells=40_000,maxRenderPixels=120_000_000,memoryMb=512,maxDiskBytes=256_000_000,timeoutMs=90_000,groupPages=2);p.update(changes);return p

def env(p):return {**os.environ,'PYTHONPATH':str(ROOT/'src/features'),'PDF_RESOURCE_POLICY':json.dumps(p),'PDF_RESOURCE_DEADLINE_MS':str(int(time.time()*1000)+90000)}

def budget():
 spec=importlib.util.spec_from_file_location('isolated_budget',ROOT/'src/features/pdf_resource_budget.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

class ResourceBudgetTests(unittest.TestCase):
 def test_pages_pixels_cells_exact_boundaries_and_selected_source_numbers(self):
  from unittest.mock import patch
  with patch.dict(os.environ,env(policy(maxPages=2,maxCells=2,maxRenderPixels=10))):
   m=budget();m.checkpoint(page=9,pixels=5,cells=1);m.checkpoint(page=10,pixels=5,cells=1)
   with self.assertRaises(ValueError):m.checkpoint(page=11)
   with self.assertRaises(ValueError):m.checkpoint(cells=1)
   with self.assertRaises(ValueError):m.checkpoint(pixels=1)
 def test_revisited_pages_still_trigger_group_gc_without_double_page_count(self):
  from unittest.mock import patch
  with patch.dict(os.environ,env(policy(maxPages=2,groupPages=2))):
   m=budget()
   with patch.object(m.gc,'collect') as collect:
    for page in (1,2,1,2):m.checkpoint(page=page)
    self.assertEqual(collect.call_count,2)
    self.assertEqual(len(m.state()['pages']),2)
 def test_no_policy_noop_and_deadline(self):
  from unittest.mock import patch
  with patch.dict(os.environ,{'PDF_RESOURCE_POLICY':''}):budget().checkpoint(page=999,pixels=float('inf'),cells=999999)
  e=env(policy());e['PDF_RESOURCE_DEADLINE_MS']='1'
  with patch.dict(os.environ,e),self.assertRaises(ValueError):budget().checkpoint()
 def probe(self,source,p,spec=''):
  done=subprocess.run([sys.executable,str(ROOT/'src/features/job-runtime/pdf-resource-probe.py'),str(source),spec,'pdf'],env=env(p),capture_output=True,check=True)
  return json.loads(done.stdout)
 def test_preflight_bytes_page_range_and_pixel_budget(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data_fixture(root,3);source=root/'data.pdf';n=source.stat().st_size
   self.assertTrue(self.probe(source,policy(maxBytes=n,maxPages=2,maxRenderPixels=4_743_704),'2-3').get('ok'))
   self.assertIn('error',self.probe(source,policy(maxBytes=n-1),'2-3'))
   self.assertIn('error',self.probe(source,policy(maxPages=2)))
   self.assertIn('error',self.probe(source,policy(maxPages=2,maxRenderPixels=4_743_703),'2-3'))
 def test_ocr_user_unit_is_included_in_physical_raster_estimate(self):
  import pikepdf
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);c=Canvas(str(root/'plain.pdf'),pagesize=(400,300));c.drawString(20,100,'Native text');c.showPage();c.save()
   with pikepdf.open(root/'plain.pdf') as pdf:pdf.pages[0].obj['/UserUnit']=2;pdf.save(root/'physical.pdf')
   self.assertTrue(self.probe(root/'physical.pdf',policy('ocr',maxBytes=20_000_000,maxPages=15,timeoutMs=240_000,maxRenderPixels=8_335_000)).get('ok'))
   self.assertIn('error',self.probe(root/'physical.pdf',policy('ocr',maxRenderPixels=8_334_999)))
 def test_intrinsic_pdf_images_are_budgeted_before_decode_and_image_cap_stays_16mp(self):
  from PIL import Image
  from reportlab.pdfgen.canvas import Canvas
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   with Image.new('RGB',(4000,5000),'white') as image:image.save(root/'large.png')
   c=Canvas(str(root/'large.pdf'),pagesize=(600,800));c.drawImage(str(root/'large.png'),0,0,600,800);c.showPage();c.save()
   self.assertTrue(self.probe(root/'large.pdf',policy()).get('ok'))
   self.assertIn('error',self.probe(root/'large.pdf',policy(maxRenderPixels=10_000_000)))
   done=subprocess.run([sys.executable,str(ROOT/'src/features/job-runtime/pdf-resource-probe.py'),str(root/'large.png'),'','image'],env=env(policy('ocr')),capture_output=True,check=True)
   self.assertIn('error',json.loads(done.stdout))
 def test_g5c_continuation_survives_one_and_two_page_resource_groups(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);headers,rows=data_fixture(root,6)
   for group in (1,2):
    out=root/f'group-{group}.xlsx'
    done=subprocess.run([sys.executable,str(ROOT/'src/features/pdf-xlsx/convert.py'),str(root/'data.pdf'),str(out),'','data-v1'],env=env(policy(maxPages=6,maxCells=48,groupPages=group)),capture_output=True,check=True)
    result=json.loads(done.stdout);self.assertEqual((result['tables'],result['joinedTables'],result['typedCells']),(1,5,18))
    book=load_workbook(out);self.assertEqual(book['Trang 1 - Bảng 1']['A7'].value,'0017');self.assertEqual(book['Nguồn']['B2'].value,'1, 2, 3, 4, 5, 6')
   fail=root/'failed.xlsx';done=subprocess.run([sys.executable,str(ROOT/'src/features/pdf-xlsx/convert.py'),str(root/'data.pdf'),str(fail),'','data-v1'],env=env(policy(maxCells=47)),capture_output=True,check=True)
   self.assertIn('error',json.loads(done.stdout));self.assertFalse(fail.exists())

if __name__=='__main__':unittest.main()
