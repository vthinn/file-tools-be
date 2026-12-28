import sys
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src/features'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src/features/ocr'))
from page_pipeline import image_text


class RetryTest(unittest.TestCase):
    def test_failed_retry_keeps_valid_first_candidate(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'input.png'
            Image.new('RGB', (200, 100), 'white').save(source)
            def candidate(*args):
                prefix = Path(args[2])
                if prefix.name.endswith('1'):
                    raise subprocess.CalledProcessError(1, 'tesseract')
                prefix.with_suffix('.txt').write_text('Mã hồ sơ 0012')
                prefix.with_suffix('.tsv').write_text('level\ttext\tconf\n5\t0012\t60\n')
            with patch('page_pipeline.run', side_effect=candidate):
                text, needs_review = image_text(source, root, 'vie')
            self.assertEqual(text, 'Mã hồ sơ 0012')
            self.assertTrue(needs_review)
