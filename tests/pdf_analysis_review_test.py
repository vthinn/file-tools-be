"""Coverage regressions authored independently during the G1 review."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/features'))
from pdf_analysis import analyze_pdf


class PartialLayerRotationTests(unittest.TestCase):
    def test_truncated_native_rows_do_not_cover_rotated_raster_rows(self):
        import pikepdf
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen.canvas import Canvas

        font_path = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
        pdfmetrics.registerFont(TTFont('ReviewPartialLayer', font_path))
        lines = ['Nguyễn Văn Bình nhận tài liệu.',
                 'Đối chiếu mã hồ sơ 00123456.',
                 'Kiểm tra chữ ký trên bản gốc.']
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'partial-layer.pdf'
            with Image.new('RGB', (600, 800), 'white') as image:
                draw = ImageDraw.Draw(image)
                font = ImageFont.truetype(font_path, 16)
                for index, text in enumerate(lines):
                    draw.text((30, 100 + index * 60), text, font=font, fill='black')
                canvas = Canvas(str(source), pagesize=(600, 800), invariant=1)
                canvas.drawImage(ImageReader(image), 0, 0, 600, 800)
                layer = canvas.beginText()
                layer.setFont('ReviewPartialLayer', 16)
                layer.setTextRenderMode(3)
                for index, text in enumerate(lines):
                    layer.setTextOrigin(30, 800 - (100 + index * 60) - 15)
                    layer.textOut(text[:6])
                canvas.drawText(layer)
                canvas.showPage()
                canvas.save()
            for rotation in (0, 90, 180, 270):
                with self.subTest(rotation=rotation):
                    target = root / ('partial-layer-%s.pdf' % rotation)
                    with pikepdf.open(source) as document:
                        document.pages[0].Rotate = rotation
                        document.save(target)
                    result = analyze_pdf(target, enabled=True).pages[0]
                    self.assertTrue(result.needs_ocr)
                    self.assertIn('uncovered_text_image', result.reasons)


if __name__ == '__main__':
    unittest.main()
