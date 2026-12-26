import sys
import tempfile
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features/pdf-xlsx'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features'))
sys.path.insert(0,str(Path(__file__).resolve().parent/'pdf_quality_benchmark'))
from corpus import build
from smart import convert_smart
from structure import cover,native_grid
from openpyxl import load_workbook


def fixture(path):
    from reportlab.pdfgen.canvas import Canvas
    c=Canvas(str(path),pagesize=(600,800),invariant=1)
    xs=[50,170,290,410,550];ys=[100,150,200,250,300,350,400]
    # 6 x 4 primitive grid; A1:A2 vertical, B1:D1 horizontal and B3:C4 2x2.
    spans=[(0,0,2,1),(0,1,1,4),(2,1,4,3)]
    def inside_h(r,col):return any(r1<r<r2 and c1<=col<c2 for r1,c1,r2,c2 in spans)
    def inside_v(r,col):return any(r1<=r<r2 and c1<col<c2 for r1,c1,r2,c2 in spans)
    for r,y in enumerate(ys):
        for col in range(4):
            if not inside_h(r,col):c.line(xs[col],800-y,xs[col+1],800-y)
    for col,x in enumerate(xs):
        for r in range(6):
            if not inside_v(r,col):c.line(x,800-ys[r],x,800-ys[r+1])
    rows=[['Code','Quarter report','',''],['','First','Second','Third'],['0012','First line\nSecond line','','=1+1'],['','','','0901234567'],['','','',''],['0013','10','','20']]
    c.setFont('Helvetica',12)
    for r,row in enumerate(rows):
        for col,value in enumerate(row):
            for line,text in enumerate(value.splitlines()):c.drawString(xs[col]+9,800-ys[r]-20-line*18,text)
    c.showPage();c.save()
    return rows,['A1:A2','B1:D1','B3:C4']


def raster(source,target,scale=3.2,size=(600,800)):
    from contextlib import closing
    import pypdfium2 as pdfium
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.utils import ImageReader
    with pdfium.PdfDocument(source) as pdf,closing(pdf[0]) as page,closing(page.render(scale=scale)) as bitmap:
        image=bitmap.to_pil().convert('RGB')
    c=Canvas(str(target),pagesize=size,invariant=1)
    c.drawImage(ImageReader(image),0,0,*size);c.showPage();c.save();image.close()


class StructuredTablesTest(unittest.TestCase):
    def assert_book(self,path,rows,merges):
        book=load_workbook(path);sheet=book['Trang 1 - Bảng 1']
        expected=[[v or None for v in row] for row in rows]
        self.assertEqual([list(row) for row in sheet.values],expected)
        self.assertEqual(sorted(str(r) for r in sheet.merged_cells.ranges),sorted(merges))
        self.assertEqual((sheet.max_row,sheet.max_column),(len(rows),len(rows[0])))
        for row in sheet:
            for cell in row:
                if cell.value is not None:self.assertEqual(cell.data_type,'s')
        sheet['D6']='edited';book.save(path)
        reopened=load_workbook(path)['Trang 1 - Bảng 1']
        self.assertEqual(reopened['D6'].value,'edited')
        self.assertEqual(sorted(str(r) for r in reopened.merged_cells.ranges),sorted(merges))

    def test_native_vertical_horizontal_rectangle_blank_rows_safe_strings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);rows,merges=fixture(root/'native.pdf')
            result=convert_smart(root/'native.pdf',root/'out.xlsx','',True)
            self.assertEqual(result,dict(tables=1,skipped=0,borderlessTables=0,mergedCells=3,multilineCells=1))
            self.assert_book(root/'out.xlsx',rows,merges)
            with self.assertRaises(ValueError):convert_smart(root/'native.pdf',root/'old.xlsx','')

    def test_g0_multilevel_headers_and_multiline(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);entries={e['id']:e for e in build(root/'fixtures')}
            entry=entries['merged_multiline'];result=convert_smart(entry['path'],root/'out.xlsx','',True)
            self.assertEqual((result['mergedCells'],result['multilineCells']),(1,2))
            self.assert_book(root/'out.xlsx',entry['pages'][0]['tables'][0],['B1:C1'])

    def test_scanned_structure_and_legacy_rejection(self):
        import scan
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);rows,merges=fixture(root/'native.pdf');raster(root/'native.pdf',root/'scan.pdf')
            with self.assertRaises(ValueError):scan.convert(root/'scan.pdf',root/'old.xlsx','','eng')
            result=scan.convert(root/'scan.pdf',root/'out.xlsx','','eng','structured-v1')
            self.assertEqual((result['mergedCells'],result['multilineCells']),(3,1))
            self.assert_book(root/'out.xlsx',rows,merges)

    def test_vietnamese_scanned_multilevel_headers_exact_diacritics(self):
        import scan
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);entries={e['id']:e for e in build(root/'fixtures')}
            entry=entries['merged_multiline']
            for scale,size in ((3.2,(600,800)),(3,(595,842))):
                raster(entry['path'],root/'scan.pdf',scale,size)
                for language in ('vie','vie+eng'):
                    result=scan.convert(root/'scan.pdf',root/'out.xlsx','',language,'structured-v1')
                    self.assertEqual((result['mergedCells'],result['multilineCells']),(1,2))
                    self.assert_book(root/'out.xlsx',entry['pages'][0]['tables'][0],['B1:C1'])

    def test_blank_internal_column_page_provenance_and_source_unchanged(self):
        import hashlib,pikepdf
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);rows,merges=fixture(root/'first.pdf')
            c=Canvas(str(root/'second.pdf'),pagesize=(600,800),invariant=1)
            for x in (50,200,350,500):c.line(x,700,x,550)
            for y in (700,650,600,550):c.line(50,y,500,y)
            expected=[['Code','','Value'],['0012','','=1+1'],['0013','','20']]
            for r,row in enumerate(expected):
                for x,text in zip((60,210,360),row):c.drawString(x,675-r*50,text)
            c.showPage();c.save()
            with pikepdf.Pdf.new() as out,pikepdf.open(root/'first.pdf') as first,pikepdf.open(root/'second.pdf') as second:
                out.pages.append(first.pages[0]);out.pages.append(second.pages[0]);out.save(root/'source.pdf')
            before=hashlib.sha256((root/'source.pdf').read_bytes()).hexdigest()
            result=convert_smart(root/'source.pdf',root/'out.xlsx','2',True)
            book=load_workbook(root/'out.xlsx');sheet=book['Trang 2 - Bảng 1']
            self.assertEqual([list(row) for row in sheet.values],[[v or None for v in row] for row in expected])
            self.assertEqual(book['Nguồn']['B2'].value,2)
            self.assertEqual((sheet.max_row,sheet.max_column),(3,3))
            self.assertEqual(sheet['C2'].data_type,'s')
            self.assertEqual(result['tables'],1)
            self.assertEqual(before,hashlib.sha256((root/'source.pdf').read_bytes()).hexdigest())
            with self.assertRaises(ValueError):convert_smart(root/'source.pdf',root/'bad.xlsx','3',True)

    def test_native_text_crossing_separator_rejected(self):
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);c=Canvas(str(root/'source.pdf'),pagesize=(600,800))
            for x in (50,200,350):c.line(x,700,x,600)
            for y in (700,650,600):c.line(50,y,350,y)
            c.drawString(185,680,'crossing boundary')
            c.showPage();c.save()
            with self.assertRaises(ValueError):convert_smart(root/'source.pdf',root/'out.xlsx','',True)

    def test_invalid_cover(self):
        for cells in ([(0,0,2,1)],[(0,0,2,2),(0,0,1,1)],[(0,0,3,2)],[(0,0,0,1)],[(0,0,1.5,2)]):
            with self.subTest(cells=cells),self.assertRaises(ValueError):cover(2,2,cells)
        class Page:pass
        for cells in ([(0,0,1,1),(0,0,1,1)],[(0,0,float('nan'),1)],[(0,0,1,1),(1.1,0,2,1)]):
            with self.subTest(cells=cells),self.assertRaises(ValueError):native_grid(Page(),cells)

    def test_scan_partial_separator_and_nonrectangle_rejected(self):
        import scan,cv2,numpy as np
        for mode in ('partial','lshape','broken_outer'):
            gray=np.full((3000,2000),255,np.uint8)
            for y in (100,200,300):cv2.line(gray,(100,y),(900,y),0,3)
            for x in (100,900):cv2.line(gray,(x,100),(x,300),0,3)
            if mode=='partial':
                cv2.line(gray,(500,200),(500,300),0,3);cv2.line(gray,(500,100),(500,145),0,3)
            elif mode=='lshape':
                cv2.line(gray,(500,200),(500,300),0,3);cv2.line(gray,(100,200),(500,200),255,7)
            else:
                cv2.line(gray,(500,100),(500,300),0,3);cv2.line(gray,(300,100),(400,100),255,7)
            self.assertFalse(any(grid is not None for grid in scan.find_structured_grids(gray)),mode)


if __name__=='__main__':unittest.main()
