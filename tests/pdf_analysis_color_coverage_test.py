"""Regression for covered colored headings hiding uncovered neutral content."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/features'))
from pdf_analysis import analyze_pdf


class ColorCoverageTests(unittest.TestCase):
    def test_native_colored_heading_does_not_cover_black_raster_body(self):
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen.canvas import Canvas

        font_path = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
        pdfmetrics.registerFont(TTFont('ColorCoverage', font_path))
        heading = 'DOCUMENT ALREADY REGISTERED'
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'partial-heading.pdf'
            with Image.new('RGB', (600, 800), 'white') as image:
                draw = ImageDraw.Draw(image)
                font = ImageFont.truetype(font_path, 16)
                draw.text((40, 60), heading, font=font, fill=(190, 20, 30))
                for index, line in enumerate(['Missing body content one.',
                                              'Missing body content two.',
                                              'Missing body content three.']):
                    draw.text((40, 200 + index * 50), line, font=font, fill='black')
                canvas = Canvas(str(path), pagesize=(600, 800), invariant=1)
                canvas.drawImage(ImageReader(image), 0, 0, 600, 800)
                layer = canvas.beginText(40, 725)
                layer.setFont('ColorCoverage', 16)
                layer.setTextRenderMode(3)
                layer.textOut(heading)
                canvas.drawText(layer)
                canvas.showPage()
                canvas.save()
            result = analyze_pdf(path, enabled=True).pages[0]
            self.assertTrue(result.needs_ocr)
            self.assertIn('uncovered_text_image', result.reasons)


if __name__ == '__main__':
    unittest.main()
