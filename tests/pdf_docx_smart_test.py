import sys
import tempfile
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/features/pdf-docx'))
sys.path.insert(0,str(Path(__file__).resolve().parent/'pdf_quality_benchmark'))
from corpus import build
from smart import convert_smart
from docx import Document


class SmartTest(unittest.TestCase):
    def test_wrapped_body_lines_form_one_editable_paragraph(self):
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            c=Canvas(str(root/'wrapped.pdf'),pagesize=(600,800))
            c.setFont('Helvetica',12)
            c.drawString(50,700,'This is the beginning of one paragraph')
            c.drawString(50,684,'continued on its next physical line.')
            c.showPage();c.save()
            convert_smart(root/'wrapped.pdf',root/'wrapped.docx')
            doc=Document(root/'wrapped.docx')
            self.assertEqual([p.text for p in doc.paragraphs],
                             ['This is the beginning of one paragraph continued on its next physical line.'])
    def test_scan_and_mixed_preserve_editability_and_source_regions(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);entries={e['id']:e for e in build(root/'fixtures')}
            result=convert_smart(entries['scan_clear']['path'],root/'scan.docx')
            self.assertEqual(result['scanPages'],[1])
            self.assertIn('Nguyễn Văn Bình',' '.join(p.text for p in Document(root/'scan.docx').paragraphs))
            result=convert_smart(entries['mixed_region']['path'],root/'mixed.docx')
            doc=Document(root/'mixed.docx')
            self.assertIn('Tổng hợp chứng từ',' '.join(p.text for p in doc.paragraphs))
            self.assertEqual(len(doc.inline_shapes),1)
            self.assertEqual(result['fallbackPages'],[1])

    def test_merged_table_and_headings_lists(self):
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);entries={e['id']:e for e in build(root/'fixtures')}
            result=convert_smart(entries['merged_multiline']['path'],root/'merged.docx')
            self.assertEqual(result['fallbackPages'],[1])
            self.assertGreater(len(Document(root/'merged.docx').inline_shapes),0)
            c=Canvas(str(root/'styles.pdf'),pagesize=(600,800))
            for y,size,text in [(740,24,'Heading A'),(700,19,'Heading B'),(660,15,'Heading C')]:
                c.setFont('Helvetica',size);c.drawString(50,y,text)
            c.setFont('Helvetica',12)
            for i in range(12):c.drawString(50,620-i*22,'Ordinary body paragraph with editable content.')
            c.drawString(50,300,'1. First numbered item')
            c.drawString(50,275,'- Bullet item')
            c.showPage();c.save()
            convert_smart(root/'styles.pdf',root/'styles.docx')
            doc=Document(root/'styles.docx')
            styles={p.text:p.style.name for p in doc.paragraphs}
            self.assertEqual([styles['Heading '+x] for x in 'ABC'],['Heading 1','Heading 2','Heading 3'])
            self.assertEqual(styles['First numbered item'],'List Number')
            self.assertEqual(styles['Bullet item'],'List Bullet')

    def test_columns_and_editable_table(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            entries={e['id']:e for e in build(root/'fixtures')}
            convert_smart(entries['columns_prose']['path'],root/'columns.docx')
            doc=Document(root/'columns.docx')
            text=' '.join(p.text for p in doc.paragraphs)
            self.assertIn('Hướng dẫn nộp hồ sơ',text)
            self.assertLess(text.index('Giữ lại phiếu hẹn.'),text.index('Theo dõi kết quả.'))
            convert_smart(entries['ruled']['path'],root/'table.docx')
            doc=Document(root/'table.docx')
            self.assertEqual([[c.text for c in row.cells] for row in doc.tables[0].rows],entries['ruled']['pages'][0]['tables'][0])
            doc.paragraphs[0].text='Edited title'
            doc.tables[0].cell(1,0).text='edited'
            doc.save(root/'edited.docx')
            self.assertEqual(Document(root/'edited.docx').tables[0].cell(1,0).text,'edited')
            self.assertEqual(Document(root/'edited.docx').paragraphs[0].text,'Edited title')
