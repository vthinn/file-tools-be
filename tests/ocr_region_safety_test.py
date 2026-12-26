from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src/features'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src/features/ocr'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ocr_region_pipeline_test import pixels, poppler
from page_pipeline import process
from corpus import build


class SafetyTest(unittest.TestCase):
    def test_visible_text_injection_is_detected_and_rolled_back(self):
        from reportlab.pdfgen.canvas import Canvas
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = next(e['path'] for e in build(root/'fixtures') if e['id'] == 'mixed_region')
            out = root/'output'
            out.mkdir()
            original_draw = Canvas.drawText
            def visible(canvas, text):
                text.setTextRenderMode(0)
                original_draw(canvas, text)
                # A painted mark outside the opaque source image cannot be
                # hidden by that image when the overlay stream is prepended.
                canvas.setFillColorRGB(1, 0, 0)
                canvas.rect(2, 2, 10, 10, fill=1, stroke=0)
            with patch.object(Canvas, 'drawText', visible):
                result = process(source, out, 'pdf', 'vie+eng', region_mode=True)
            self.assertEqual(result['regionPages'], [])
            self.assertEqual(result['deferredPages'], [1])
            self.assertEqual(pixels(source), pixels(out/'out.pdf'))
            self.assertFalse((out/'region-text-1.json').exists())

    def test_stamp_keeps_native_text_and_pixels_and_reports_uncertainty(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = next(e['path'] for e in build(root/'fixtures') if e['id'] == 'stamp_overlap')
            out = root/'output'
            out.mkdir()
            result = process(source, out, 'pdf', 'vie+eng', region_mode=True)
            self.assertEqual(pixels(source), pixels(out/'out.pdf'))
            text = (out/'out.txt').read_text()
            self.assertIn('000126', text)
            if result['regionPages']:
                self.assertIn('ĐÃ TIẾP NHẬN', text)
            else:
                self.assertEqual(result['deferredPages'], [1])
    def test_successful_fusion_writes_private_office_handoff(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = next(e['path'] for e in build(root/'fixtures') if e['id'] == 'mixed_region')
            out = root/'output'
            out.mkdir()
            result = process(source, out, 'pdf', 'vie+eng', region_mode=True)
            self.assertEqual(result['regionPages'], [1])
            data = json.loads((out/'region-text-1.json').read_text())
            word = next(w for w in data['ocr_words'] if w['text'] == '0012')
            self.assertTrue(45 <= word['bbox'][0] < word['bbox'][2] <= 555)
            self.assertNotIn('ocr_words', result)

    def test_failed_verification_restores_page_and_source_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = next(e for e in build(root/'fixtures') if e['id'] == 'mixed_region')
            source = Path(entry['path'])
            out = root/'output'
            out.mkdir()
            def failed(source, pdf, index, *args):
                pdf.pages[index].Rotate = 180
                raise ValueError('verification failed')
            with patch('region_pipeline.fuse', side_effect=failed):
                result = process(source, out, 'pdf', 'vie+eng', region_mode=True)
            self.assertEqual(result['regionPages'], [])
            self.assertEqual(result['deferredPages'], [1])
            self.assertEqual(result['reviewPages'], [1])
            self.assertEqual(pixels(source), pixels(out/'out.pdf'))
            self.assertEqual(poppler(source), poppler(out/'out.pdf'))
