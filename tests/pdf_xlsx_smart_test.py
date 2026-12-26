import sys
import tempfile
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features/pdf-xlsx'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features'))
sys.path.insert(0,str(Path(__file__).resolve().parent/'pdf_quality_benchmark'))
from corpus import build
from smart import convert_smart
from openpyxl import load_workbook


class SmartTablesTest(unittest.TestCase):
    def test_valid_table_does_not_hide_rejected_ragged_region(self):
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);c=Canvas(str(root/'source.pdf'),pagesize=(600,800),invariant=1)
            c.setFont('Helvetica',12)
            rows=[['Code','Item','Price'],['0012','Receipt','10'],['0013','Postage','20']]
            for x in (50,200,430,550):c.line(x,710,x,620)
            for i in range(4):c.line(50,710-i*30,550,710-i*30)
            for i,row in enumerate(rows):
                for x,text in zip((56,206,436),row):c.drawString(x,690-i*30,text)
            ragged=rows+[['0014','','30']]
            for i,row in enumerate(ragged):
                for x,text in zip((56,206,436),row):c.drawString(x,390-i*30,text)
            c.showPage();c.save()
            result=convert_smart(root/'source.pdf',root/'out.xlsx','')
            self.assertEqual(result['tables'],1)
            self.assertGreaterEqual(result['skipped'],1)
            self.assertEqual([list(row) for row in load_workbook(root/'out.xlsx')['Trang 1 - Bảng 1'].values],rows)

    def table_pdf(self, path, rows, ruled=False):
        from reportlab.pdfgen.canvas import Canvas
        c=Canvas(str(path),pagesize=(600,800),invariant=1)
        c.setFont('Helvetica',12)
        if ruled:
            for x in (50,200,430,550):c.line(x,710,x,710-len(rows)*30)
            for i in range(len(rows)+1):c.line(50,710-i*30,550,710-i*30)
        for i,row in enumerate(rows):
            for x,text in zip((56,206,436),row):c.drawString(x,690-i*30,text)
        c.showPage();c.save()

    def test_ragged_last_row_is_rejected_instead_of_truncated(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            self.table_pdf(root/'ragged.pdf',[['Code','Item','Price'],['0012','Receipt','10'],['0013','Postage','20'],['0014','','30']])
            with self.assertRaises(ValueError):convert_smart(root/'ragged.pdf',root/'out.xlsx','')
            self.assertFalse((root/'out.xlsx').exists())

    def test_formula_strings_range_and_original_page_provenance(self):
        import pikepdf,hashlib
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            rows=[['Code','Description','Value'],['0012','Literal formula','=1+1'],['0013','Phone','0901234567']]
            self.table_pdf(root/'first.pdf',rows,True)
            self.table_pdf(root/'second.pdf',rows)
            with pikepdf.Pdf.new() as out,pikepdf.open(root/'first.pdf') as first,pikepdf.open(root/'second.pdf') as second:
                out.pages.append(first.pages[0]);out.pages.append(second.pages[0]);out.save(root/'source.pdf')
            source=root/'source.pdf';before=hashlib.sha256(source.read_bytes()).hexdigest()
            result=convert_smart(source,root/'out.xlsx','2')
            book=load_workbook(root/'out.xlsx');sheet=book['Trang 2 - Bảng 1']
            self.assertEqual([list(row) for row in sheet.values],rows)
            self.assertEqual(sheet['C2'].data_type,'s')
            self.assertEqual(book['Nguồn']['B2'].value,2)
            self.assertEqual(result['tables'],1)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),before)
            with self.assertRaises(ValueError):convert_smart(source,root/'bad.xlsx','3')

    def test_scan_grid_exact_cells_and_literal_codes(self):
        import scan
        from contextlib import closing
        import pypdfium2 as pdfium
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.utils import ImageReader
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);entries={e['id']:e for e in build(root/'fixtures')}
            with pdfium.PdfDocument(entries['ruled']['path']) as pdf,closing(pdf[0]) as page,closing(page.render(scale=3.2)) as bitmap:
                image=bitmap.to_pil().convert('RGB')
            c=Canvas(str(root/'scan.pdf'),pagesize=(600,800),invariant=1)
            c.drawImage(ImageReader(image),0,0,600,800);c.showPage();c.save();image.close()
            result=scan.convert(root/'scan.pdf',root/'scan.xlsx','','vie+eng')
            book=load_workbook(root/'scan.xlsx')
            self.assertEqual([list(row) for row in book['Trang 1 - Bảng 1'].values],entries['ruled']['pages'][0]['tables'][0])
            self.assertEqual(result['tables'],1)
            self.assertEqual(book['Trang 1 - Bảng 1']['A2'].value,'0012')

    def test_ruled_and_borderless_exact_cells_and_editable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary); entries={e['id']:e for e in build(root/'fixtures')}
            for fixture in ('ruled','borderless'):
                output=root/(fixture+'.xlsx')
                result=convert_smart(entries[fixture]['path'],output,'')
                book=load_workbook(output); sheet=book['Trang 1 - Bảng 1']
                self.assertEqual([list(row) for row in sheet.values],entries[fixture]['pages'][0]['tables'][0])
                self.assertEqual(result['borderlessTables'],int(fixture=='borderless'))
                self.assertTrue(all(cell.data_type=='s' for row in sheet for cell in row))
                sheet['A2']='edited';book.save(output)
                self.assertEqual(load_workbook(output)['Trang 1 - Bảng 1']['A2'].value,'edited')

    def test_prose_scan_and_merged_are_not_guessed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);entries={e['id']:e for e in build(root/'fixtures')}
            for fixture in ('columns_prose','scan_clear','merged_multiline','damaged_tounicode'):
                with self.subTest(fixture=fixture),self.assertRaises(ValueError):
                    convert_smart(entries[fixture]['path'],root/'out.xlsx','')
