"""Guard the real OCRmyPDF/Tesseract boundary against hash-dependent ordering."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src/features/ocr'), str(ROOT/'tests/pdf_quality_benchmark')]
from engine import run_command
from corpus import build
from metrics import text_score


class LanguageOrderTests(unittest.TestCase):
    def test_wrapper_forwards_arguments_and_requested_language_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root/'engine'
            fake.write_text('#!/usr/bin/env python3\nimport json,sys\nprint(json.dumps(sys.argv[1:]))\n')
            fake.chmod(0o700)
            wrapper = ROOT/'src/features/ocr/bin/tesseract'
            for requested, supplied in [('vie+eng', 'eng+vie'), ('vie', 'vie')]:
                env = {**os.environ, 'MEDIAKIT_TESSERACT_EXECUTABLE': str(fake),
                       'MEDIAKIT_OCR_LANGUAGE': requested}
                args = ['input with spaces.png', 'output', '-l', supplied, '--psm', '6', 'tsv']
                result = subprocess.check_output([str(wrapper), *args], env=env, text=True)
                expected = args[:]; expected[3] = requested
                self.assertEqual(json.loads(result), expected)
            # Version and language-discovery calls must stay untouched.
            self.assertEqual(json.loads(subprocess.check_output([str(wrapper), '--version'], env=env)), ['--version'])
            self.assertEqual(json.loads(subprocess.check_output([str(wrapper), '-l', 'osd', '--psm', '0'], env=env)), ['-l', 'osd', '--psm', '0'])
            rejected = subprocess.run([str(wrapper), '-l', 'eng'], env=env, capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            for executable in ('', 'relative-engine', str(wrapper)):
                invalid = {**env, 'MEDIAKIT_TESSERACT_EXECUTABLE': executable}
                self.assertNotEqual(subprocess.run([str(wrapper), '--version'], env=invalid, capture_output=True).returncode, 0)

    def test_ocrmypdf_environment_is_scoped_and_resolves_real_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root/'tesseract'
            real.write_text('#!/usr/bin/env python3\nimport json,sys\nprint(json.dumps(sys.argv[1:]))\n')
            real.chmod(0o700)
            command = root/'ocrmypdf'
            command.write_text('#!/usr/bin/env python3\nimport subprocess\nsubprocess.run(["tesseract","-l","eng+vie","input file.png","stdout"],check=True)\n')
            command.chmod(0o700)
            with patch.dict(os.environ, {'PATH': str(root)+os.pathsep+os.environ['PATH']}):
                before = dict(os.environ)
                self.assertEqual(json.loads(run_command('ocrmypdf', '-l', 'vie+eng')), ['-l', 'vie+eng', 'input file.png', 'stdout'])
                self.assertEqual(dict(os.environ), before)
                self.assertEqual(json.loads(run_command('tesseract', '-l', 'eng+vie')), ['-l', 'eng+vie'])
                with self.assertRaises(ValueError):
                    run_command('ocrmypdf', '-l', 'unknown')
            with patch.dict(os.environ, {'PATH': str(ROOT/'src/features/ocr/bin')+os.pathsep+os.environ['PATH']}):
                with self.assertRaises(OSError):
                    run_command('ocrmypdf', '-l', 'vie+eng')

    def test_pdf_ocr_is_stable_across_python_hash_seeds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entries = {entry['id']: entry for entry in build(root/'fixtures')}
            source = entries['mixed_pages']['path']
            expected = entries['mixed_pages']['pages'][1]['text']
            cases = [(seed, 'page-v1') for seed in ('0', '1', '2', '3', '7', 'random')]
            cases += [(seed, version) for version in ('region-v1', None) for seed in ('0', '1', 'random')]
            for seed, version in cases:
                output = root/('seed-'+seed+'-'+str(version)); output.mkdir()
                env = {**os.environ, 'PYTHONHASHSEED': seed,
                       'PYTHONPATH': str(ROOT/'src/features'), 'OMP_THREAD_LIMIT': '1', 'TMPDIR': str(output)}
                env.pop('PDF_RESOURCE_POLICY', None)
                done = subprocess.run([sys.executable, str(ROOT/'src/features/ocr/recognize.py'),
                                       str(source), str(output), 'pdf', 'vie+eng', *([version] if version else [])],
                                      env=env, capture_output=True, text=True, timeout=240, check=True)
                self.assertNotIn('error', json.loads(done.stdout), done.stdout)
                actual = subprocess.check_output(['pdftotext', str(output/'out.pdf'), '-'], text=True).split('\f')[1]
                self.assertLessEqual(text_score(expected, actual)['cer'], .02, (seed, version, actual))


if __name__ == '__main__':
    unittest.main()
