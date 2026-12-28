"""Non-OCR visual probe protects blank and diagram exclusions."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/features'))
from pdf_analysis.image_probe import probe_image
from PIL import Image, ImageDraw, ImageFont


class ImageProbeTests(unittest.TestCase):
    def text_image(self, shadow=False):
        image = Image.new('RGB', (600, 300), 'white')
        if shadow:
            pixels = image.load()
            for x in range(image.width):
                value = round(100 + 150 * x / image.width)
                for y in range(image.height):
                    pixels[x, y] = (value, value, value)
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 16)
        draw = ImageDraw.Draw(image)
        for i, line in enumerate(['Nguyễn Văn Bình nhận tài liệu.',
                                  'Đối chiếu mã hồ sơ 00123456.',
                                  'Kiểm tra chữ ký trên bản gốc.']):
            draw.text((40, 50 + i * 55), line, font=font, fill='black')
        return image

    def test_blank_is_not_routed_to_ocr(self):
        result = probe_image(Image.new('RGB', (800, 1000), 'white'))
        self.assertFalse(result['text_like'])
        self.assertFalse(result['uncertain'])
        self.assertLessEqual(max(result['width'], result['height']), 600)

    def test_solid_illustration_is_not_document_text(self):
        image = Image.new('RGB', (600, 800), 'white')
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 30, 200, 500), fill='blue')
        draw.ellipse((230, 100, 580, 450), fill='orange')
        self.assertFalse(probe_image(image)['text_like'])

    def test_several_text_lines_have_positive_evidence(self):
        result = probe_image(self.text_image())
        self.assertTrue(result['text_like'])
        self.assertGreaterEqual(result['text_rows'], 2)
        self.assertEqual(len(result['text_row_bands']), result['text_rows'])
        for top, bottom in result['text_row_bands']:
            self.assertTrue(0 <= top < bottom <= 1)

    def test_local_contrast_retains_text_under_brightness_gradient(self):
        self.assertTrue(probe_image(self.text_image(shadow=True))['text_like'])

    def test_same_height_columns_keep_separate_horizontal_runs(self):
        image = Image.new('RGB', (600, 300), 'white')
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 16)
        draw = ImageDraw.Draw(image)
        for y in (50, 110, 170):
            draw.text((30, y), 'Chữ gốc bên trái', font=font, fill='black')
            draw.text((350, y), 'Ảnh bên phải', font=font, fill='black')
        result = probe_image(image)
        self.assertTrue(result['text_like'])
        left = [box for box in result['text_runs'] if box[2] < .5]
        right = [box for box in result['text_runs'] if box[0] > .5]
        self.assertGreaterEqual(len(left), 3)
        self.assertGreaterEqual(len(right), 3)
        for x0, y0, x1, y1 in result['text_runs']:
            self.assertTrue(0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1)

    def test_quarter_turned_scan_uses_original_coordinate_frame(self):
        image = self.text_image()
        upright = probe_image(image)
        turned = probe_image(image.transpose(Image.Transpose.ROTATE_90))
        self.assertTrue(turned['text_like'])
        self.assertEqual(turned['probe_rotation'], 90)
        self.assertEqual((turned['width'], turned['height']), (300, 600))
        # A CCW turn maps upright (x,y) to normalized (y,1-x).
        expected = sorted([[y0, 1-x1, y1, 1-x0] for x0, y0, x1, y1 in upright['text_runs']])
        actual = sorted(turned['text_runs'])
        self.assertEqual(len(expected), len(actual))
        for wanted, got in zip(expected, actual):
            for a, b in zip(wanted, got):
                self.assertAlmostEqual(a, b, delta=.04)

    def test_rotated_probe_inverse_bbox(self):
        from pdf_analysis.image_probe import _inverse_quarter_turn
        for actual, expected in zip(_inverse_quarter_turn([.1, .2, .4, .7]), [.3, .1, .8, .4]):
            self.assertAlmostEqual(actual, expected)

    def test_blurred_text_and_grid_do_not_need_ocr_to_probe(self):
        from PIL import ImageFilter
        image = self.text_image().filter(ImageFilter.GaussianBlur(.6))
        draw = ImageDraw.Draw(image)
        for y in (35, 90, 145, 200, 255):
            draw.line((25, y, 550, y), fill='black', width=1)
        for x in (25, 320, 550):
            draw.line((x, 35, x, 255), fill='black', width=1)
        self.assertTrue(probe_image(image)['text_like'])


if __name__ == '__main__':
    unittest.main()
