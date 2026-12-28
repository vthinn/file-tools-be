import unittest
from metrics import cells, routing, text_score


class QualityMetricsTest(unittest.TestCase):
    def test_zero_padded_identifier_is_not_numeric_equivalent(self):
        self.assertEqual(cells([[['0012', '9']]], [[['12', '9']]])['correct'], 1)

    def test_swapped_columns_and_extra_rows_are_penalized(self):
        score = cells([[['A', 'B']]], [[['B', 'A'], ['extra', 'row']]])
        self.assertEqual(score, {'correct': 0, 'expected': 2, 'actual': 4, 'precision': 0, 'recall': 0})

    def test_nfc_preserved_but_missing_or_reordered_text_penalized(self):
        self.assertEqual(text_score('Đà Nẵng', 'Đà Nẵng')['cer'], 0)
        self.assertGreater(text_score('A B', 'B A')['cer'], 0)
        self.assertEqual(text_score('A', '')['cer'], 1)
        self.assertIsNone(text_score('', 'hallucinated')['cer'])

    def test_routing_does_not_reward_ocr_on_illustrations(self):
        self.assertEqual(routing([2], [1, 2, 3]), {'tp': 1, 'fp': 2, 'fn': 0})

    def test_rejected_output_keeps_expected_cell_denominator(self):
        from run import missing_metrics
        result = missing_metrics('xlsx', {'pages': [{'text': 'Mã 0012', 'tables': [[['0012']]]}]})
        self.assertEqual(result['cells']['expected'], 1)
        self.assertEqual(result['cells']['correct'], 0)
        self.assertEqual(result['text']['cer'], 1)


if __name__ == '__main__':
    unittest.main()
