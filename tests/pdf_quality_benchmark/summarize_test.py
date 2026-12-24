import json
from pathlib import Path
import tempfile
import unittest

from summarize import summarize


class SummaryTest(unittest.TestCase):
    def experiment(self, root):
        (root / 'manifest.json').write_text(json.dumps([{'id': 'table', 'pages': [
            {'text': 'A B', 'tables': [[['A', 'B']]]}]}]))
        folder = root / 'artifacts/table/xlsx/1'
        folder.mkdir(parents=True)
        (folder / 'actual.json').write_text(json.dumps({'tables': [[['A', 'B']]]}))
        rows = [{'fixture': 'table', 'split': 'dev', 'engine': 'xlsx', 'round': i,
                 'warmup': False, 'status': 'produced' if i == 1 else 'rejected', 'seconds': .1}
                for i in [1, 2]]
        (root / 'runs.jsonl').write_text('\n'.join(json.dumps(r) for r in rows))

    def test_failures_are_counted_and_excel_has_no_document_cer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.experiment(root)
            result = summarize([root])
            summary = result['summary'][0]
            self.assertEqual(summary['measured_attempts'], 2)
            self.assertEqual(summary['cell_counts'], {'correct': 2, 'expected': 4, 'actual': 2})
            self.assertIsNone(summary['text_micro_cer'])

    def test_overlapping_runs_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.experiment(root)
            with self.assertRaisesRegex(ValueError, 'Overlapping experiments'):
                summarize([root, root])

    def test_native_failure_retains_routing_denominators(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.experiment(root)
            manifest = json.loads((root / 'manifest.json').read_text())
            manifest[0]['pages'][0]['ocr'] = True
            (root / 'manifest.json').write_text(json.dumps(manifest))
            row = {'fixture': 'table', 'split': 'dev', 'engine': 'native-firecrawl',
                   'round': 1, 'warmup': False, 'status': 'timeout', 'seconds': .1}
            (root / 'runs.jsonl').write_text(json.dumps(row))
            result = summarize([root])['rows'][0]['metrics']
            self.assertEqual(result['routing']['fn'], 1)
            self.assertEqual(result['table_detection']['fn'], 1)


if __name__ == '__main__':
    unittest.main()
