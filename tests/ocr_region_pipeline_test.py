"""Independent G3 acceptance through Tesseract and two PDF text readers."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unicodedata
import xml.etree.ElementTree as ET

import pikepdf
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tests/pdf_quality_benchmark'))
from corpus import build


def normalize(value):
    return ' '.join(unicodedata.normalize('NFC', value).split())


def poppler(path):
    return subprocess.check_output(['pdftotext', '-enc', 'UTF-8', str(path), '-'], text=True)


def pdfium_text(path):
    parts = []
    with pdfium.PdfDocument(str(path)) as pdf:
        for index in range(len(pdf)):
            with closing(pdf[index]) as page, closing(page.get_textpage()) as text:
                parts.append(text.get_text_bounded())
    return '\n'.join(parts)


def pixels(path):
    hashes = []
    with pdfium.PdfDocument(str(path)) as pdf:
        for index in range(len(pdf)):
            with closing(pdf[index]) as page, closing(page.render(scale=1.5)) as bitmap:
                with bitmap.to_pil() as image:
                    hashes.append((image.size, hashlib.sha256(image.convert('RGB').tobytes()).hexdigest()))
    return hashes


class RegionPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.entries = {e['id']: e for e in build(cls.root/'fixtures')}
        cls.serial = 0
        cls.font = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
        pdfmetrics.registerFont(TTFont('RegionAcceptance', cls.font))

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def run_ocr(self, source, version='region-v1'):
        source = Path(source)
        self.__class__.serial += 1
        out = self.root/('attempt-%s' % self.serial)
        out.mkdir()
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        completed = subprocess.run([sys.executable, str(ROOT/'src/features/ocr/recognize.py'),
                                    str(source), str(out), 'pdf', 'vie+eng', version],
                                   env={**os.environ, 'PYTHONPATH': str(ROOT/'src/features'),
                                        'OMP_THREAD_LIMIT': '1', 'TMPDIR': str(out)},
                                   capture_output=True, text=True, timeout=240)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)
        self.assertLess(len(completed.stdout.encode()), 8000)
        result = json.loads(completed.stdout)
        self.assertNotIn('error', result, result)
        return result, out

    def fixture(self, name):
        return Path(self.entries[name]['path'])

    def assert_fused(self, source, output):
        text = normalize((output/'out.txt').read_text())
        self.assertEqual(text.count('Tổng hợp chứng từ'), 1)
        self.assertEqual(text.count('Kết thúc bảng kê.'), 1)
        self.assertEqual(text.count('0012'), 1)
        self.assertLess(text.index('Tổng hợp chứng từ'), text.index('0012'))
        self.assertLess(text.index('0012'), text.index('Kết thúc bảng kê.'))
        self.assertEqual(pixels(source), pixels(output/'out.pdf'), 'invisible text changed page appearance')
        for extract in (poppler, pdfium_text):
            extracted = normalize(extract(output/'out.pdf'))
            self.assertEqual(extracted.count('Tổng hợp chứng từ'), 1)
            self.assertEqual(extracted.count('0012'), 1)
            self.assertIn('Kết thúc bảng kê.', extracted)

    def test_mixed_native_and_scan_are_merged_in_reading_order(self):
        source = self.fixture('mixed_region')
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [1])
        self.assertEqual(result['deferredPages'], [])
        self.assert_fused(source, output)
        self.assertEqual(normalize((output/'out.txt').read_text()),
                         normalize(self.entries['mixed_region']['pages'][0]['text']))

    def test_poppler_ocr_word_box_lies_inside_source_region(self):
        _, output = self.run_ocr(self.fixture('mixed_region'))
        xml = subprocess.check_output(['pdftotext', '-bbox', '-enc', 'UTF-8', str(output/'out.pdf'), '-'])
        words = [w for w in ET.fromstring(xml).iter() if w.tag.rsplit('}', 1)[-1] == 'word' and w.text == '0012']
        self.assertEqual(len(words), 1)
        word = words[0]
        self.assertTrue(45 <= float(word.attrib['xMin']) <= float(word.attrib['xMax']) <= 555)
        self.assertTrue(165 <= float(word.attrib['yMin']) <= float(word.attrib['yMax']) <= 300)

    def test_page_rotation_does_not_move_invisible_text_or_drop_native(self):
        for rotation in (90, 180, 270):
            with self.subTest(rotation=rotation):
                source = self.root/('rotate-%s.pdf' % rotation)
                with pikepdf.open(self.fixture('mixed_region')) as pdf:
                    pdf.pages[0].Rotate = rotation
                    pdf.save(source)
                result, output = self.run_ocr(source)
                self.assertEqual(result['regionPages'], [1])
                self.assert_fused(source, output)

    def test_cropbox_and_nonzero_mediabox_preserve_coordinates(self):
        source = self.root/'offset-crop.pdf'
        with pikepdf.open(self.fixture('mixed_region')) as pdf:
            page = pdf.pages[0]
            page.contents_add(b'q 1 0 0 1 40 25 cm', prepend=True)
            page.contents_add(b'Q')
            page.MediaBox = [40, 25, 640, 825]
            page.CropBox = [60, 125, 620, 805]
            pdf.save(source)
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [1])
        self.assert_fused(source, output)

    def test_existing_ocr_has_no_duplicate_or_new_region(self):
        source = self.fixture('existing_ocr')
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [])
        self.assertEqual(normalize(poppler(source)), normalize(poppler(output/'out.pdf')))
        self.assertEqual(pixels(source), pixels(output/'out.pdf'))

    def test_merged_output_is_idempotent_when_submitted_again(self):
        _, first = self.run_ocr(self.fixture('mixed_region'))
        result, second = self.run_ocr(first/'out.pdf')
        self.assertEqual(result['regionPages'], [])
        self.assertEqual(normalize((first/'out.txt').read_text()), normalize((second/'out.txt').read_text()))
        self.assertEqual(normalize(poppler(first/'out.pdf')), normalize(poppler(second/'out.pdf')))
        self.assertEqual(pixels(first/'out.pdf'), pixels(second/'out.pdf'))

    def test_identical_lines_at_different_positions_are_not_removed(self):
        source = self.root/'repeated-phrase.pdf'
        phrase = 'Đối chiếu hồ sơ 0012'
        image = Image.new('RGB', (980, 240), 'white')
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(self.font, 32)
        for index, line in enumerate([phrase, 'Bảo toàn nội dung gốc.', 'Nguyễn Văn Bình đã nhận.']):
            draw.text((25, 20+index*65), line, fill='black', font=font)
        canvas = Canvas(str(source), pagesize=(600, 800), invariant=1)
        canvas.setFont('RegionAcceptance', 14)
        canvas.drawString(50, 750, phrase)
        for bottom in (420, 180):
            canvas.drawImage(ImageReader(image), 50, bottom, 490, 120)
        canvas.showPage()
        canvas.save()
        image.close()
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [1])
        self.assertEqual(normalize((output/'out.txt').read_text()).count(phrase), 3)
        self.assertEqual(normalize(poppler(output/'out.pdf')).count(phrase), 3)
        self.assertEqual(pixels(source), pixels(output/'out.pdf'))

    def test_page_version_still_defers_mixed_regions(self):
        result, _ = self.run_ocr(self.fixture('mixed_region'), version='page-v1')
        self.assertEqual(result['deferredPages'], [1])
        self.assertNotIn('regionPages', result)

    def raster_lines(self, lines, width=980, height=240, font_size=32):
        image = Image.new('RGB', (width, height), 'white')
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype(self.font, font_size)
        for index, line in enumerate(lines):
            draw.text((20, 15+index*(font_size+22)), line, fill='black', font=font)
        return image

    def test_two_image_regions_keep_intervening_native_paragraph(self):
        source = self.root/'separated-regions.pdf'
        canvas = Canvas(str(source), pagesize=(600, 800), invariant=1)
        canvas.setFont('RegionAcceptance', 14)
        canvas.drawString(45, 750, 'Document heading')
        for top, lines in [(140, ['First image block contains text.', 'Preserve every original line.', 'Reference number 00718.']),
                           (400, ['Second image block contains text.', 'Keep the native paragraph.', 'Reference number 00932.'])]:
            with self.raster_lines(lines) as image:
                canvas.drawImage(ImageReader(image), 45, 800-top-120, 490, 120)
        canvas.drawString(45, 480, 'Native paragraph between both images.')
        canvas.drawString(45, 120, 'Document footer')
        canvas.showPage()
        canvas.save()
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [1])
        text = normalize((output/'out.txt').read_text())
        self.assertLess(text.index('First image block'), text.index('Native paragraph'))
        self.assertLess(text.index('Native paragraph'), text.index('Second image block'))
        self.assertEqual(text.count('Native paragraph between both images.'), 1)
        self.assertEqual(pixels(source), pixels(output/'out.pdf'))

    def test_partial_native_layer_retains_left_column_and_adds_right_column_once(self):
        native_source = self.root/'columns-raster-source.pdf'
        source = self.root/'partially-covered-columns.pdf'
        left = ['Left native content stays.', 'Do not duplicate this line.', 'Original reference 0012.']
        right = ['Right image content appears.', 'Recover every missing line.', 'Second reference 0093.']
        canvas = Canvas(str(native_source), pagesize=(600, 800), invariant=1)
        canvas.setFont('RegionAcceptance', 13)
        for index, (a, b) in enumerate(zip(left, right)):
            canvas.drawString(40, 680-index*45, a)
            canvas.drawString(335, 680-index*45, b)
        canvas.showPage()
        canvas.save()
        with pdfium.PdfDocument(native_source) as pdf, closing(pdf[0]) as page, closing(page.render(scale=2)) as bitmap:
            image = bitmap.to_pil().convert('RGB')
        canvas = Canvas(str(source), pagesize=(600, 800), invariant=1)
        canvas.drawImage(ImageReader(image), 0, 0, 600, 800)
        text = canvas.beginText()
        text.setFont('RegionAcceptance', 13)
        text.setTextRenderMode(3)
        for index, line in enumerate(left):
            text.setTextOrigin(40, 680-index*45)
            text.textOut(line)
        canvas.drawText(text)
        canvas.showPage()
        canvas.save()
        image.close()
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [1])
        for extract in (lambda p: (output/'out.txt').read_text(), poppler, pdfium_text):
            actual = normalize(extract(output/'out.pdf'))
            for line in left+right:
                self.assertEqual(actual.count(line), 1, actual)
        self.assertEqual(pixels(source), pixels(output/'out.pdf'))

    def test_native_two_columns_keep_left_ocr_region_before_right_column(self):
        source = self.root/'native-columns-with-image.pdf'
        canvas = Canvas(str(source), pagesize=(600, 800), invariant=1)
        canvas.setFont('RegionAcceptance', 12)
        for index in range(3):
            canvas.drawString(40, 690-index*45, 'Left column paragraph %s.' % (index+1))
            canvas.drawString(360, 690-index*45, 'Right column paragraph %s.' % (index+1))
        with self.raster_lines(['Left image paragraph.', 'Preserve this text.', 'Reference 00718.'],
                               width=500, height=180, font_size=24) as image:
            canvas.drawImage(ImageReader(image), 40, 800-245-100, 220, 100)
        canvas.setFont('RegionAcceptance', 14)
        canvas.drawString(45, 120, 'Spanning footer below both columns.')
        canvas.showPage()
        canvas.save()
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [1])
        text = normalize((output/'out.txt').read_text())
        self.assertLess(text.index('Left column paragraph 3.'), text.index('Left image paragraph.'))
        self.assertLess(text.index('Left image paragraph.'), text.index('Right column paragraph 1.'))
        self.assertLess(text.index('Right column paragraph 3.'), text.index('Spanning footer'))
        self.assertEqual(pixels(source), pixels(output/'out.pdf'))

    def test_unsupported_user_unit_defers_without_changing_source_pixels(self):
        source = self.root/'user-unit-two.pdf'
        with pikepdf.open(self.fixture('mixed_region')) as pdf:
            page = pdf.pages[0]
            page.contents_add(b'q .5 0 0 .5 0 0 cm', prepend=True)
            page.contents_add(b'Q')
            page.MediaBox = [0, 0, 300, 400]
            page.CropBox = [0, 0, 300, 400]
            page.UserUnit = 2
            pdf.save(source)
        result, output = self.run_ocr(source)
        self.assertEqual(result['regionPages'], [])
        self.assertEqual(result['deferredPages'], [1])
        self.assertEqual(pixels(source), pixels(output/'out.pdf'))
        self.assertEqual(normalize(poppler(source)), normalize(poppler(output/'out.pdf')))


if __name__ == '__main__':
    unittest.main()
