import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src/features/ocr'))
from region_pipeline import reading_text


class OrderTest(unittest.TestCase):
    def test_native_columns_are_not_interleaved_by_a_fused_region(self):
        native = [{'text': name, 'bbox': (x, y, x+50, y+10)} for name, x, y in
                  [('leftfirst', 10, 10), ('leftsecond', 10, 30), ('rightfirst', 310, 10), ('rightsecond', 310, 30)]]
        additions = [{'text': 'rightimage', 'bbox': (310, 50, 360, 60), 'region': 0}]
        self.assertEqual(reading_text(native, additions, 600).split(),
                         ['leftfirst', 'leftsecond', 'rightfirst', 'rightsecond', 'rightimage'])

    def test_native_table_is_row_major_even_with_a_note_below(self):
        native = [{'text': text, 'bbox': (x, y, x+40, y+10), 'region': 'native-table-0'}
                  for text, x, y in [('Code', 10, 10), ('Price', 310, 10), ('0012', 10, 30),
                                     ('100', 310, 30), ('0034', 10, 50), ('200', 310, 50)]]
        additions = [{'text': 'Note', 'bbox': (10, 100, 50, 110), 'region': 0}]
        self.assertEqual(reading_text(native, additions, 600).split(),
                         ['Code', 'Price', '0012', '100', '0034', '200', 'Note'])
