"""Behavioral acceptance of G1. Uses the development split only."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/features'))
sys.path.insert(0, str(ROOT / 'tests/pdf_quality_benchmark'))
from pdf_analysis import analyze_pdf, analyze_page
from pdf_analysis.models import Affine


class AnalysisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from corpus import build
        cls.temp = tempfile.TemporaryDirectory()
        cls.entries = {e['id']: e for e in build(Path(cls.temp.name)) if e['split'] == 'dev'}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def analyze(self, name):
        return analyze_pdf(self.entries[name]['path'], enabled=True)

    def test_disabled_never_opens_pdf(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(analyze_pdf('/nonexistent/private.pdf'))

    def test_native_short_text_and_good_ocr_are_kept(self):
        for name in ('ruled', 'existing_ocr', 'cropbox', 'columns_prose', 'types'):
            with self.subTest(name=name):
                result = self.analyze(name)
                self.assertFalse(any(p.needs_ocr for p in result.pages))

    def test_missing_scan_and_broken_font_are_flagged(self):
        for name in ('scan_clear', 'shadow_scan', 'damaged_tounicode'):
            with self.subTest(name=name):
                result = self.analyze(name)
                self.assertTrue(result.pages[0].needs_ocr)
                self.assertTrue(result.pages[0].reasons)

    def test_same_page_scan_is_not_hidden_by_a_native_title(self):
        page = self.analyze('mixed_region').pages[0]
        self.assertEqual(page.kind, 'mixed')
        self.assertTrue(page.needs_ocr)
        self.assertIn('uncovered_text_image', page.reasons)

    def test_illustration_is_not_ocr_text(self):
        page = self.analyze('illustration').pages[0]
        self.assertEqual(page.kind, 'image')
        self.assertFalse(page.needs_ocr)

    def test_summary_contains_no_text_or_filename(self):
        result = self.analyze('ruled')
        summary = json.dumps(result.summary(), ensure_ascii=False)
        self.assertNotIn('Nguyễn', summary)
        self.assertNotIn('ruled.pdf', summary)
        self.assertEqual(result.summary()['schema_version'], 1)

    def test_existing_page_is_reused(self):
        import pdfplumber
        with pdfplumber.open(self.entries['ruled']['path']) as pdf:
            page = pdf.pages[0]
            with patch('pdfplumber.open', side_effect=AssertionError('must reuse page')):
                result = analyze_page(page)
            self.assertFalse(result.needs_ocr)

    def test_affine_roundtrip_including_rotation_and_deskew(self):
        transform = Affine(0.02, 2.1, -2.1, 0.02, 40, -12)
        point = (30, 70)
        restored = transform.inverse().point(*transform.point(*point))
        self.assertAlmostEqual(restored[0], point[0])
        self.assertAlmostEqual(restored[1], point[1])

    def test_rendered_region_alignment_after_crop_and_page_rotation(self):
        import io
        from PIL import Image
        import pypdfium2 as pdfium
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.utils import ImageReader
        from contextlib import closing
        for rotation in (0, 90, 180, 270):
            with self.subTest(rotation=rotation):
                path = Path(self.temp.name) / ('geometry-%s.pdf' % rotation)
                canvas = Canvas(str(path), pagesize=(400, 600), invariant=1)
                canvas.setPageRotation(rotation)
                canvas.setCropBox((20, 30, 580, 370) if rotation in (90, 270) else (20, 30, 380, 550))
                canvas.drawImage(ImageReader(Image.new('RGB', (80, 60), 'blue')), 100, 180, 80, 60)
                canvas.showPage()
                canvas.save()
                page = analyze_pdf(path, enabled=True).pages[0]
                region = page.regions[0]
                x = (region.bbox[0]+region.bbox[2])/2
                y = (region.bbox[1]+region.bbox[3])/2
                with pdfium.PdfDocument(path) as pdf, closing(pdf[0]) as p, closing(p.render(scale=1)) as bitmap:
                    with bitmap.to_pil() as image:
                        px, py = round(x/page.width*image.width), round(y/page.height*image.height)
                        red, green, blue = image.convert('RGB').getpixel((px, py))
                        self.assertGreater(blue, 200)
                        self.assertLess(red+green, 50)

    def test_invalid_selection_and_budget_do_not_return_partial_success(self):
        from pdf_analysis.config import AnalysisConfig
        for pages in ([0], [1, 1], [2], [True]):
            with self.assertRaises(ValueError):
                analyze_pdf(self.entries['ruled']['path'], enabled=True, pages=pages)
        with self.assertRaises(ValueError):
            analyze_pdf(self.entries['ruled']['path'], enabled=True, config=AnalysisConfig(max_chars_per_page=2))

    def test_missing_renderer_keeps_unobserved_image_explicit(self):
        import pdfplumber
        with pdfplumber.open(self.entries['scan_clear']['path']) as pdf:
            result = analyze_page(pdf.pages[0])
            self.assertEqual(result.kind, 'uncertain')
            self.assertFalse(result.needs_ocr)
            self.assertIn('image_probe_unavailable', result.warnings)

    def test_pdfminer_cid_placeholders_are_not_useful_text(self):
        from pdf_analysis.text_quality import assess_text
        from pdf_analysis.config import AnalysisConfig
        config = AnalysisConfig()
        self.assertTrue(assess_text('(cid:123)(cid:456)(cid:789)', config).suspect)
        self.assertFalse(assess_text('Tài liệu mô tả mã (cid:123) trong ví dụ.', config).suspect)

    def test_partial_ocr_layer_does_not_hide_right_column(self):
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.utils import ImageReader
        from contextlib import closing
        import pypdfium2 as pdfium
        native = Path(self.temp.name) / 'two-column-raster-source.pdf'
        target = Path(self.temp.name) / 'partial-native-layer.pdf'
        lines = ['Đối chiếu mã tài liệu.', 'Nguyễn Văn Bình đã nhận.', 'Bảo toàn số liệu gốc.']
        canvas = Canvas(str(native), pagesize=(600, 800), invariant=1)
        canvas.setFont('MediaKitCorpus', 12)
        for i, text in enumerate(lines):
            canvas.drawString(45, 680-i*45, text)
            canvas.drawString(335, 680-i*45, text)
        canvas.showPage()
        canvas.save()
        with pdfium.PdfDocument(native) as pdf, closing(pdf[0]) as page, closing(page.render(scale=2)) as bitmap:
            image = bitmap.to_pil().convert('RGB')
        canvas = Canvas(str(target), pagesize=(600, 800), invariant=1)
        canvas.drawImage(ImageReader(image), 0, 0, 600, 800)
        obj = canvas.beginText()
        obj.setFont('MediaKitCorpus', 12)
        obj.setTextRenderMode(3)
        for i, text in enumerate(lines):
            obj.setTextOrigin(45, 680-i*45)
            obj.textOut(text)
        canvas.drawText(obj)
        canvas.showPage()
        canvas.save()
        image.close()
        result = analyze_pdf(target, enabled=True).pages[0]
        self.assertTrue(result.needs_ocr)
        self.assertIn('uncovered_text_image', result.reasons)

    def test_quarter_turned_scan_still_has_text_evidence(self):
        import pikepdf
        target = Path(self.temp.name) / 'turned-scan.pdf'
        with pikepdf.open(self.entries['scan_clear']['path']) as pdf:
            pdf.pages[0].Rotate = 90
            pdf.save(target)
        self.assertTrue(analyze_pdf(target, enabled=True).pages[0].needs_ocr)


if __name__ == '__main__':
    unittest.main()
