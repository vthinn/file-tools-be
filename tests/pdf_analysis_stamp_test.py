"""Independent development samples for short colored image text."""
import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/features'))
from pdf_analysis import analyze_pdf


class StampTests(unittest.TestCase):
    def fixture(self, path, writing=True):
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.utils import ImageReader
        image = Image.new('RGBA', (640, 240), (255, 255, 255, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle((8, 8, 630, 230), outline=(190, 20, 30), width=5)
        if writing:
            font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 46)
            draw.text((85, 70), 'ĐÃ DUYỆT', font=font, fill=(190, 20, 30))
        c = Canvas(str(path), pagesize=(600, 800), invariant=1)
        c.setFont('Helvetica', 12)
        c.drawString(100, 620, 'Received by the local office')
        c.drawString(100, 590, 'Reference 000738')
        c.drawImage(ImageReader(image), 90, 565, 320, 120, mask='auto')
        c.showPage()
        c.save()
        image.close()

    def test_short_stamp_is_not_hidden_by_black_native_text(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'sample.pdf'
            self.fixture(path)
            result = analyze_pdf(path, enabled=True).pages[0]
            self.assertTrue(result.needs_ocr)
            self.assertIn('uncovered_text_image', result.reasons)

    def test_colored_frame_alone_is_not_text(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'frame.pdf'
            self.fixture(path, False)
            self.assertFalse(analyze_pdf(path, enabled=True).pages[0].needs_ocr)


if __name__ == '__main__':
    unittest.main()
