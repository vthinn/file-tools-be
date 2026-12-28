"""Corpus integrity checks independent of parser quality scores."""

import os
import hashlib
import tempfile
import unittest
from pathlib import Path

import pypdfium2 as pdfium

from corpus import DEFAULT_FONT, _raster, build


class CorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.output = tempfile.TemporaryDirectory()
        cls.font = os.environ.get("CORPUS_FONT", DEFAULT_FONT)
        cls.documents = build(Path(cls.output.name)/"first", cls.font)

    @classmethod
    def tearDownClass(cls):
        cls.output.cleanup()

    def test_rebuilding_has_identical_pdf_checksums(self):
        other = build(Path(self.output.name)/"second", self.font)
        self.assertEqual({d["id"]: d["sha256"] for d in self.documents},
                         {d["id"]: d["sha256"] for d in other})

    def test_all_families_are_unique_to_a_split(self):
        dev = {d["family"] for d in self.documents if d["split"] == "dev"}
        held = {d["family"] for d in self.documents if d["split"] == "holdout"}
        self.assertGreaterEqual(len(dev), 6)
        self.assertGreaterEqual(len(held), 4)
        self.assertFalse(dev & held)
        self.assertEqual(len(self.documents), len({d["id"] for d in self.documents}))

    def test_holdout_has_no_complete_nonblank_development_page_text(self):
        dev_texts = {" ".join(page["text"].split())
                     for document in self.documents if document["split"] == "dev"
                     for page in document["pages"] if page["text"].strip()}
        for document in self.documents:
            if document["split"] != "holdout":
                continue
            for page in document["pages"]:
                text = " ".join(page["text"].split())
                if text:
                    self.assertNotIn(text, dev_texts, document["id"])

    def test_page_counts_frames_and_required_answers(self):
        for document in self.documents:
            with self.subTest(fixture=document["id"]), pdfium.PdfDocument(document["path"]) as pdf:
                data = Path(document["path"]).read_bytes()
                self.assertTrue(data.startswith(b"%PDF-"))
                self.assertEqual(hashlib.sha256(data).hexdigest(), document["sha256"])
                self.assertEqual(len(pdf), len(document["pages"]))
                for index, answer in enumerate(document["pages"]):
                    page = pdf[index]
                    try:
                        self.assertAlmostEqual(page.get_width(), answer["width"], places=1)
                        self.assertAlmostEqual(page.get_height(), answer["height"], places=1)
                        for region in answer["regions"]:
                            x0, y0, x1, y1 = region["bbox"]
                            self.assertTrue(0 <= x0 <= x1 <= answer["width"])
                            self.assertTrue(0 <= y0 <= y1 <= answer["height"])
                        self.assertEqual(answer["text"], "\n".join(
                            region["text"] for region in answer["regions"] if region["text"]))
                    finally:
                        page.close()

    def test_raster_pages_have_no_native_text_but_existing_ocr_does(self):
        for document in self.documents:
            with pdfium.PdfDocument(document["path"]) as pdf:
                for index, answer in enumerate(document["pages"]):
                    page = pdf[index]
                    textpage = page.get_textpage()
                    text = textpage.get_text_range().strip()
                    textpage.close(); page.close()
                    if answer["kind"] in {"scan", "scan_degraded", "scan_shadow", "illustration", "blank"}:
                        self.assertEqual(text, "", document["id"])
                    if answer["kind"] == "existing_ocr":
                        self.assertIn("000718", text)
                        self.assertFalse(answer["ocr"])
                    if document["id"] == "mixed_region":
                        self.assertIn("Tổng hợp chứng từ", text)
                        self.assertNotIn("0012", text)
                        self.assertTrue(answer["ocr"])

    def test_column_answer_preserves_column_reading_order(self):
        answer = next(d for d in self.documents if d["id"] == "columns_prose")["pages"][0]
        self.assertLess(answer["text"].index("Giữ lại phiếu hẹn."),
                        answer["text"].index("Theo dõi kết quả."))
        self.assertEqual(answer["tables"], [])

    def test_broken_mapping_changes_extracted_text_but_preserves_pixels(self):
        document = next(d for d in self.documents if d["id"] == "damaged_tounicode")
        image = _raster(document["path"], 1)
        try:
            self.assertEqual(hashlib.sha256(image.tobytes()).hexdigest(),
                             document["pages"][0]["reference_render_sha256"])
        finally:
            image.close()
        with pdfium.PdfDocument(document["path"]) as pdf:
            page = pdf[0]
            textpage = page.get_textpage()
            text = textpage.get_text_range()
            textpage.close(); page.close()
        self.assertNotIn("000509", text)
        self.assertGreater(text.count("?"), 20)

    def test_identical_headers_can_belong_to_independent_tables(self):
        document = next(d for d in self.documents if d["id"] == "independent_tables")
        tables = [page["tables_meta"][0] for page in document["pages"]]
        self.assertEqual(tables[0]["rows"][0], tables[1]["rows"][0])
        self.assertNotEqual(tables[0]["continuation_id"], tables[1]["continuation_id"])

    def test_merged_answer_keeps_covered_cells_empty_and_multiline_content(self):
        document = next(d for d in self.documents if d["id"] == "merged_multiline")
        table = document["pages"][0]["tables_meta"][0]
        self.assertEqual(table["merged_ranges"], ["B1:C1"])
        self.assertEqual(table["rows"][0][2], "")
        self.assertIn("\n", table["rows"][2][1])


if __name__ == "__main__":
    unittest.main()
