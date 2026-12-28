"""Exercise G2 through the real OCR subprocess and independent PDF readers."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import unittest

import pikepdf
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests/pdf_quality_benchmark'))
from corpus import build
from metrics import text_score


def normalized(value):
    return ' '.join(unicodedata.normalize('NFC', value).split())


def pdf_text(path):
    return subprocess.check_output(['pdftotext', '-enc', 'UTF-8', str(path), '-'], text=True)


def page_pixels(path):
    images = []
    with pdfium.PdfDocument(str(path)) as pdf:
        for number in range(len(pdf)):
            with closing(pdf[number]) as page, closing(page.render(scale=1)) as bitmap:
                image = bitmap.to_pil().convert('RGB')
                images.append((image.size, hashlib.sha256(image.tobytes()).hexdigest()))
                image.close()
    return images


class OcrPagePipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.entries = {entry['id']: entry for entry in build(cls.root / 'fixtures')}
        cls.serial = 0

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def run_ocr(self, source, kind='pdf', version='page-v1', language='vie+eng'):
        self.__class__.serial += 1
        output = self.root / ('attempt-%s' % self.serial)
        output.mkdir()
        source = Path(source)
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        arguments = [sys.executable, str(ROOT / 'src/features/ocr/recognize.py'),
                     str(source), str(output), kind, language]
        if version is not None:
            arguments.append(version)
        env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src/features'),
               'OMP_THREAD_LIMIT': '1', 'TMPDIR': str(output)}
        completed = subprocess.run(arguments, capture_output=True, text=True, env=env, timeout=240)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before, 'source was modified')
        result = json.loads(completed.stdout)
        self.assertLess(len(completed.stdout.encode()), 8000)
        return result, output

    def fixture(self, name):
        return Path(self.entries[name]['path'])

    def test_old_four_argument_invocation_keeps_legacy_contract(self):
        result, output = self.run_ocr(self.fixture('ruled'), version=None)
        self.assertNotIn('error', result)
        self.assertEqual(result, {'textPages': [1], 'emptyPages': []})
        self.assertTrue((output / 'out.txt').exists())

    def test_clear_scan_has_searchable_vietnamese_pdf_and_text(self):
        result, output = self.run_ocr(self.fixture('scan_clear'))
        self.assertNotIn('error', result, result)
        self.assertEqual(result['ocrPages'], [1])
        expected = self.entries['scan_clear']['pages'][0]['text']
        text = (output / 'out.txt').read_text()
        self.assertLessEqual(text_score(expected, text)['cer'], .02)
        self.assertEqual(normalized(pdf_text(output / 'out.pdf')), normalized(text))
        with pikepdf.open(output / 'out.pdf') as pdf:
            self.assertEqual(len(pdf.pages), 1)

    def test_broken_font_repaired_instead_of_kept_as_question_marks(self):
        source = self.fixture('damaged_tounicode')
        self.assertGreater(pdf_text(source).count('?'), 20)
        result, output = self.run_ocr(source)
        self.assertNotIn('error', result, result)
        self.assertEqual(result['ocrPages'], [1])
        expected = self.entries['damaged_tounicode']['pages'][0]['text']
        text = (output / 'out.txt').read_text()
        self.assertLessEqual(text_score(expected, text)['cer'], .05)
        self.assertLess(text.count('?'), 3)

    def test_good_native_and_existing_ocr_keep_text_and_render_pixels(self):
        for name in ('ruled', 'existing_ocr'):
            with self.subTest(name=name):
                source = self.fixture(name)
                result, output = self.run_ocr(source)
                self.assertNotIn('error', result, result)
                self.assertEqual(result['textPages'], [1])
                self.assertEqual(result['ocrPages'], [])
                self.assertEqual(normalized(pdf_text(source)), normalized(pdf_text(output / 'out.pdf')))
                self.assertEqual(page_pixels(source), page_pixels(output / 'out.pdf'))

    def test_mixed_region_is_deferred_with_original_content_preserved(self):
        source = self.fixture('mixed_region')
        result, output = self.run_ocr(source)
        self.assertNotIn('error', result, result)
        self.assertEqual(result['deferredPages'], [1])
        self.assertEqual(result['ocrPages'], [])
        self.assertEqual(normalized(pdf_text(source)), normalized(pdf_text(output / 'out.pdf')))
        self.assertEqual(page_pixels(source), page_pixels(output / 'out.pdf'))

    def test_mixed_document_keeps_order_and_native_page(self):
        source = self.fixture('mixed_pages')
        result, output = self.run_ocr(source)
        self.assertNotIn('error', result, result)
        self.assertEqual(result['textPages'], [1])
        self.assertEqual(result['ocrPages'], [2])
        original_pages = pdf_text(source).split('\f')[:-1]
        actual_pages = pdf_text(output / 'out.pdf').split('\f')[:-1]
        self.assertEqual(len(actual_pages), 2)
        self.assertEqual(normalized(actual_pages[0]), normalized(original_pages[0]))
        expected_scan = self.entries['mixed_pages']['pages'][1]['text']
        self.assertLessEqual(text_score(expected_scan, actual_pages[1])['cer'], .02)
        self.assertEqual(page_pixels(source)[0], page_pixels(output / 'out.pdf')[0])

    def test_blank_page_is_retained_in_nonempty_document(self):
        source = self.root / 'native-and-blank.pdf'
        with pikepdf.Pdf.new() as pdf, pikepdf.open(self.fixture('ruled')) as native, pikepdf.open(self.fixture('blank')) as blank:
            pdf.pages.append(native.pages[0])
            pdf.pages.append(blank.pages[0])
            pdf.save(source)
        result, output = self.run_ocr(source)
        self.assertNotIn('error', result, result)
        self.assertEqual(result['emptyPages'], [2])
        self.assertEqual(result['ocrPages'], [])
        self.assertEqual(page_pixels(source), page_pixels(output / 'out.pdf'))

    def test_blank_and_illustration_do_not_invent_text(self):
        for name in ('blank', 'illustration'):
            with self.subTest(name=name):
                result, output = self.run_ocr(self.fixture(name))
                if 'error' not in result:
                    self.assertEqual(result['ocrPages'], [])
                    self.assertEqual(normalized((output / 'out.txt').read_text()), '')
                    self.assertEqual(normalized(pdf_text(output / 'out.pdf')), '')

    def test_password_and_page_limit_are_rejected(self):
        locked = self.root / 'locked.pdf'
        with pikepdf.open(self.fixture('ruled')) as pdf:
            pdf.save(locked, encryption=pikepdf.Encryption(owner='owner', user='secret', R=6))
        self.assertIn('error', self.run_ocr(locked)[0])
        large = self.root / 'sixteen.pdf'
        with pikepdf.Pdf.new() as pdf, pikepdf.open(self.fixture('ruled')) as one:
            for _ in range(16):
                pdf.pages.append(one.pages[0])
            pdf.save(large)
        self.assertIn('error', self.run_ocr(large)[0])

    def test_invalid_size_and_corrupt_pdf_are_rejected(self):
        huge = self.root / 'huge-page.pdf'
        with pikepdf.open(self.fixture('ruled')) as pdf:
            pdf.pages[0].MediaBox = [0, 0, 2000, 3000]
            pdf.save(huge)
        self.assertIn('error', self.run_ocr(huge)[0])
        corrupt = self.root / 'corrupt.pdf'
        corrupt.write_bytes(b'%PDF-1.7\ninvalid')
        self.assertIn('error', self.run_ocr(corrupt)[0])

    def test_png_and_degraded_jpg_are_readable(self):
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 44)
        expected = 'Nguyễn Văn Bình nhận hồ sơ ở Đà Nẵng.'
        for suffix, language in [('png', 'vie'), ('jpg', 'vie+eng')]:
            with self.subTest(suffix=suffix):
                image = Image.new('RGB', (1500, 450), 'white')
                draw = ImageDraw.Draw(image)
                draw.text((60, 100), expected, font=font, fill='black')
                draw.text((60, 210), 'Giữ nguyên mã hồ sơ 00123456.', font=font, fill='black')
                if suffix == 'jpg':
                    image = image.rotate(.7, fillcolor='white').filter(ImageFilter.GaussianBlur(.4))
                source = self.root / ('input.' + suffix)
                image.save(source)
                image.close()
                result, output = self.run_ocr(source, kind='image', language=language)
                self.assertNotIn('error', result, result)
                text = normalized((output / 'out.txt').read_text())
                self.assertIn('Đà Nẵng', text)
                self.assertIn('00123456', text)

    def test_image_larger_than_sixteen_megapixels_is_rejected(self):
        source = self.root / 'oversized.png'
        with Image.new('RGB', (4001, 4000), 'white') as image:
            image.save(source)
        self.assertIn('error', self.run_ocr(source, kind='image')[0])


if __name__ == '__main__':
    unittest.main()
