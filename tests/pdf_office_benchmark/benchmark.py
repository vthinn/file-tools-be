"""Synthetic, offline PDF → Office benchmark. Source fixtures contain no user data."""

import hashlib
import io
import json
import os
import platform
import subprocess
import sys
import tempfile
import unicodedata
from importlib.metadata import version
from pathlib import Path
from statistics import mean, median
from time import perf_counter

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
os.environ.setdefault("OPENCV_FOR_THREADS_NUM", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import pdfplumber
import pymupdf as fitz
import pypdfium2 as pdfium
from docx import Document
from docx.table import Table
from openpyxl import Workbook, load_workbook
from pdf2docx import Converter
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageStat
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Pt
from rapidfuzz.distance import Levenshtein
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROWS = [
    ["Mã hồ sơ", "Hạng mục", "Số tiền"],
    ["0012", "Phiếu tiếp nhận", "1.250.000"],
    ["0045", "Đối chiếu giấy tờ", "920.000"],
    ["0071", "Bổ sung hồ sơ", "75.000"],
]
TITLE = "Báo cáo tiếp nhận hồ sơ"
BODY = [
    "Nguyễn Thị Hồng gửi tài liệu ở Đà Nẵng.",
    "Đã xác nhận đầy đủ giấy tờ và ảnh đính kèm.",
]
COLUMN_LEFT = ["Kiểm tra bản gốc", "Đối chiếu chữ ký"]
COLUMN_RIGHT = ["Lịch trả kết quả", "Thông báo qua điện thoại"]


def run(args, **kwargs):
    return subprocess.run(args, check=True, timeout=90, **kwargs)


def normalize(value):
    return " ".join(unicodedata.normalize("NFC", str(value if value is not None else "")).split())


def generate_page(path, label, *, columns=False, ruled=True, offset=0):
    width, height = A4
    canvas = Canvas(str(path), pagesize=A4, invariant=1)
    title = TITLE + " " + label
    canvas.setFont("Fixture", 21)
    canvas.drawString(54, height - 64, title)
    canvas.setFillColorRGB(0.08, 0.23, 0.36)
    canvas.rect(54, height - 94, 486, 6, stroke=0, fill=1)
    canvas.setFillColorRGB(0, 0, 0)
    canvas.setFont("Fixture", 12)
    lines = [title]
    if columns:
        for index, pair in enumerate(zip(COLUMN_LEFT, COLUMN_RIGHT)):
            for x, text in zip((54, 320), pair):
                canvas.drawString(x, height - 137 - 22 * index, text)
        lines.extend(COLUMN_LEFT + COLUMN_RIGHT)
    else:
        for index, text in enumerate(BODY):
            canvas.drawString(54, height - 137 - 22 * index, text)
        lines.extend(BODY)
    table = [row.copy() for row in ROWS]
    for row in table[1:]:
        row[0] = f"{int(row[0]) + offset:04d}"
    xs, top = [54, 185, 400, 540], height - 212
    if ruled:
        canvas.setLineWidth(0.6)
        for x in xs:
            canvas.line(x, top, x, top - 4 * 31)
        for index in range(5):
            y = top - index * 31
            canvas.line(xs[0], y, xs[-1], y)
    for index, row in enumerate(table):
        for x, text in zip(xs, row):
            canvas.drawString(x + 8, top - 20 - index * 31, text)
        lines.extend(row)
    canvas.showPage()
    canvas.save()
    return {"text": " ".join(lines), "table": table, "scan": False}


def pdfium_image(page, scale):
    bitmap = page.render(scale=scale)
    try:
        return bitmap.to_pil().convert("RGB")
    finally:
        bitmap.close()


def raster_source(path, target, degraded):
    dpi = 165 if degraded else 270
    with pdfium.PdfDocument(path) as pdf:
        image = pdfium_image(pdf[0], dpi / 72)
    if degraded:
        image = image.rotate(0.8, resample=Image.Resampling.BICUBIC, fillcolor=(245, 245, 245))
        image = ImageEnhance.Contrast(image).enhance(0.58).filter(ImageFilter.GaussianBlur(0.7))
    image.save(target, "PDF", resolution=dpi, quality=75 if degraded else 93)


def fixtures(directory):
    directory.mkdir(exist_ok=True)
    pdfmetrics.registerFont(TTFont("Fixture", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    with tempfile.TemporaryDirectory() as temporary:
        tmp = Path(temporary)
        ruled = generate_page(directory / "native_ruled.pdf", "A", offset=0)
        columns = generate_page(directory / "native_columns.pdf", "B", columns=True, ruled=False, offset=100)
        clean = generate_page(tmp / "clean.pdf", "C", offset=200)
        faint = generate_page(tmp / "faint.pdf", "D", offset=300)
        raster_source(tmp / "clean.pdf", directory / "scan_clean.pdf", False)
        raster_source(tmp / "faint.pdf", tmp / "faint_scan.pdf", True)
        with fitz.open() as combined, fitz.open(directory / "native_columns.pdf") as first, fitz.open(tmp / "faint_scan.pdf") as second:
            combined.insert_pdf(first)
            combined.insert_pdf(second)
            combined.save(directory / "mixed.pdf")
    return {
        "native_ruled": [ruled],
        "native_columns": [columns],
        "scan_clean": [{**clean, "scan": True}],
        "mixed": [columns, {**faint, "scan": True}],
    }


def with_ocr(source, output, language):
    started = perf_counter()
    with fitz.open(source) as original, fitz.open() as doc, tempfile.TemporaryDirectory() as tmp:
        for index, page in enumerate(original):
            if page.get_text().strip():
                doc.insert_pdf(original, from_page=index, to_page=index)
                continue
            pixmap = page.get_pixmap(dpi=270, alpha=False)
            image = Path(tmp) / f"page-{index}.png"
            pixmap.save(image)
            ocr = image.with_suffix("")
            run(["tesseract", str(image), str(ocr), "-l", language, "--dpi", "270", "pdf"],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            with fitz.open(ocr.with_suffix(".pdf")) as recognized:
                doc.insert_pdf(recognized)
        doc.save(output)
    return round(perf_counter() - started, 3)


def useful(rows):
    return sum(sum(bool(normalize(cell)) for cell in row) >= 2 for row in rows) >= 2


def without_blank_rows(rows):
    return [row for row in rows if any(normalize(value) for value in row)]


def plumber_tables(page):
    for strategy in ("lines", "text"):
        candidates = [(table.bbox, without_blank_rows(table.extract())) for table in page.find_tables(
            {"vertical_strategy": strategy, "horizontal_strategy": strategy})]
        present = [(bounds, rows) for bounds, rows in candidates if useful(rows)]
        if present:
            return present
    return []


def mupdf_tables(page):
    for strategy in ("lines", "text"):
        rows = [(table.bbox, without_blank_rows(table.extract())) for table in page.find_tables(strategy=strategy).tables]
        present = [(bounds, data) for bounds, data in rows if useful(data)]
        if present:
            return present
    return []


def word_pdf2docx(source, result):
    converter = Converter(str(source))
    try:
        converter.convert(str(result))
    finally:
        converter.close()


def word_rebuild(source, result):
    doc = Document()
    with pdfplumber.open(source) as pdf:
        for index, page in enumerate(pdf.pages):
            if index:
                doc.add_page_break()
            tables = plumber_tables(page)
            # Emit table and remaining lines in vertical order with the same extraction strategy as XLSX.
            def outside_table(character):
                midpoint = (character["x0"] + character["x1"]) / 2
                return not any(left <= midpoint <= right and top <= character["top"] < bottom
                               for (left, top, right, bottom), _ in tables)
            lines = page.filter(outside_table).extract_text_lines(return_chars=False)
            blocks = [(line["top"], "line", line["text"]) for line in lines]
            blocks.extend((bounds[1], "table", rows) for bounds, rows in tables)
            for _, kind, block in sorted(blocks, key=lambda item: item[0]):
                if kind == "line":
                    doc.add_paragraph(block)
                else:
                    table = doc.add_table(rows=0, cols=max(len(row) for row in block))
                    table.style = "Table Grid"
                    for row in block:
                        cells = table.add_row().cells
                        for cell, value in zip(cells, row):
                            cell.text = normalize(value)
    doc.save(result)


def excel(source, result, engine):
    workbook = Workbook()
    workbook.remove(workbook.active)
    if engine == "plumber":
        with pdfplumber.open(source) as pdf:
            pages = [plumber_tables(page) for page in pdf.pages]
    else:
        with fitz.open(source) as pdf:
            pages = [mupdf_tables(page) for page in pdf]
    for index, tables in enumerate(pages, 1):
        sheet = workbook.create_sheet(f"Trang {index}")
        row_index = 1
        for _, rows in tables:
            for row in rows:
                for column, value in enumerate(row, 1):
                    cell = sheet.cell(row_index, column, normalize(value))
                    cell.data_type = "s"
                row_index += 1
            row_index += 1
    workbook.save(result)


def deck(source, result, engine):
    slides = Presentation()
    with fitz.open(source) as doc, pdfium.PdfDocument(source) as pdf:
        slides.slide_width = Pt(doc[0].rect.width)
        slides.slide_height = Pt(doc[0].rect.height)
        for index, page in enumerate(doc):
            slide = slides.slides.add_slide(slides.slide_layouts[6])
            if engine == "text":
                for block in page.get_text("dict")["blocks"]:
                    if block["type"] != 0:
                        continue
                    for line in block["lines"]:
                        for span in line["spans"]:
                            x, y, _, _ = span["bbox"]
                            box = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(page.rect.width - x), Pt(span["size"] * 1.5))
                            frame = box.text_frame
                            frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
                            part = frame.paragraphs[0].add_run()
                            part.text = span["text"]
                            part.font.name = "DejaVu Sans"
                            part.font.size = Pt(span["size"])
                continue
            if engine == "pdfium":
                image = pdfium_image(pdf[index], 2)
            else:
                pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            encoded = io.BytesIO()
            image.save(encoded, "PNG")
            encoded.seek(0)
            slide.shapes.add_picture(encoded, 0, 0, width=slides.slide_width, height=slides.slide_height)
    slides.save(result)


def libreoffice_import(source, result, application, export_filter):
    with tempfile.TemporaryDirectory(dir=result.parent) as workspace:
        directory = Path(workspace)
        run(["libreoffice", f"-env:UserInstallation={directory.joinpath('lo-profile').as_uri()}",
             "--headless", f"--infilter={application}_pdf_import",
             "--convert-to", f"{result.suffix[1:]}:{export_filter}", "--outdir", str(directory), str(source)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        directory.joinpath(source.stem + result.suffix).replace(result)


def slide_shapes(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from slide_shapes(shape.shapes)
        else:
            yield shape


def render_pdf(path, folder, prefix):
    run(["pdftoppm", "-scale-to", "600", "-png", str(path), str(folder / prefix)])
    return sorted(folder.glob(prefix + "-*.png"), key=lambda image: int(image.stem.rsplit("-", 1)[1]))


def office_pdf(path, folder):
    run(["libreoffice", f"-env:UserInstallation={folder.joinpath('lo-profile').as_uri()}",
         "--headless", "--convert-to", "pdf", "--outdir", str(folder), str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return folder / (path.stem + ".pdf")


def positioned_cells(tables):
    return {(group, r, c): normalize(value) for group, table in enumerate(tables)
            for r, row in enumerate(table) for c, value in enumerate(row) if normalize(value)}


def cell_counts(expected, actual):
    return {
        "correct": sum(value == actual.get(pos) for pos, value in expected.items()),
        "expected": len(expected), "actual": len(actual),
    }


def extract_word(path):
    doc = Document(path)
    blocks = list(doc.iter_inner_content())
    tables = [[[cell.text for cell in row.cells] for row in table.rows] for table in blocks if isinstance(table, Table)]
    parts = []
    for block in blocks:
        if isinstance(block, Table):
            parts.extend(cell.text for row in block.rows for cell in row.cells)
        else:
            parts.append(block.text)
    paragraphs = doc.element.xpath(
        "//w:txbxContent[not(ancestor::*[local-name()='Fallback'])]//w:p"
        " | //w:txbxContent[ancestor::*[local-name()='Fallback'] and "
        "not(ancestor::*[local-name()='AlternateContent']/*[local-name()='Choice']//w:txbxContent)]//w:p"
    )
    body_text = normalize(" ".join(parts))
    textbox_text = normalize(" ".join("".join(node.text or "" for node in paragraph.xpath(".//w:t"))
                                      for paragraph in paragraphs))
    return normalize(body_text + " " + textbox_text), positioned_cells(tables), len(textbox_text)


def extract_excel(path):
    workbook = load_workbook(path, read_only=True)
    try:
        return positioned_cells([list(sheet.values) for sheet in workbook.worksheets])
    finally:
        workbook.close()


def visual_metrics(original, converted):
    with Image.open(original) as reference, Image.open(converted) as actual:
        ratio_delta = abs((actual.width / actual.height) / (reference.width / reference.height) - 1)
        before = reference.convert("RGB")
        after = actual.convert("RGB").resize(reference.size)
        difference = ImageChops.difference(before, after)
        expected_ink = before.convert("L").point(lambda pixel: 255 if pixel < 190 else 0)
        actual_ink = after.convert("L").point(lambda pixel: 255 if pixel < 190 else 0)
        overlap = ImageChops.darker(expected_ink, actual_ink).histogram()[255]
        union = ImageChops.lighter(expected_ink, actual_ink).histogram()[255]
        return mean(ImageStat.Stat(difference).mean) / 255, overlap / union if union else 1, ratio_delta


def serializable_metrics(path, kind, truth, reference, products):
    expected_text = normalize(" ".join(page["text"] for page in truth))
    expected = positioned_cells([page["table"] for page in truth])
    if kind == "docx":
        actual_text, actual, textbox_chars = extract_word(path)
        metrics = {"text_cer": Levenshtein.distance(expected_text, actual_text) / len(expected_text),
                 "textbox_chars": textbox_chars, **cell_counts(expected, actual)}
    elif kind == "xlsx":
        return cell_counts(expected, extract_excel(path))
    else:
        presentation = Presentation(path)
        shapes = [shape for slide in presentation.slides for shape in slide_shapes(slide.shapes)]
        parts = [shape.text for shape in shapes if shape.has_text_frame]
        for shape in shapes:
            if shape.has_table:
                parts.extend(cell.text for cell in shape.table.iter_cells())
        actual_text = normalize(" ".join(parts))
        images = sum(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in shapes)
        metrics = {"slides": len(presentation.slides), "pictures": images,
                   "editable_chars": len(actual_text), "editable_tables": sum(shape.has_table for shape in shapes),
                   "editable_cer": Levenshtein.distance(expected_text, actual_text) / len(expected_text)}
    previews = render_pdf(office_pdf(path, products), products, path.stem)
    metrics["rendered_pages"] = len(previews)
    if len(previews) == len(reference):
        distances, overlaps, ratio_deltas = zip(*(visual_metrics(source, result) for source, result in zip(reference, previews)))
        metrics["visual_mae"] = mean(distances)
        metrics["ink_iou"] = mean(overlaps)
        metrics["max_aspect_delta"] = max(ratio_deltas)
    return metrics


def main(root):
    inputs, products, refs = (root / name for name in ("fixtures", "artifacts", "reference"))
    for child in (products, refs):
        child.mkdir(parents=True, exist_ok=True)
    truth = fixtures(inputs)
    (root / "manifest.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2))
    converters = {
        "docx": {"pdf2docx": word_pdf2docx, "plumber-docx": word_rebuild,
                 "libreoffice-writer": lambda src, dst: libreoffice_import(src, dst, "writer", "Office Open XML Text")},
        "xlsx": {"plumber-xlsx": lambda src, dst: excel(src, dst, "plumber"),
                 "mupdf-xlsx": lambda src, dst: excel(src, dst, "mupdf")},
        "pptx": {"pdfium-picture": lambda src, dst: deck(src, dst, "pdfium"),
                 "mupdf-picture": lambda src, dst: deck(src, dst, "mupdf"),
                 "mupdf-editable-text": lambda src, dst: deck(src, dst, "text"),
                 "libreoffice-impress": lambda src, dst: libreoffice_import(src, dst, "impress", "Impress Office Open XML")},
    }
    results, ocr = [], {}
    for name, pages in truth.items():
        source = inputs / f"{name}.pdf"
        with fitz.open(source) as original:
            assert len(original) == len(pages)
            assert [not bool(page.get_text().strip()) for page in original] == [page["scan"] for page in pages]
        reference = render_pdf(source, refs, name)
        inputs_to_test = [("raw", source)]
        if any(page["scan"] for page in pages):
            for language in ("vie+eng", "eng"):
                overlay = inputs / f"{name}-{language}.pdf"
                elapsed = with_ocr(source, overlay, language)
                with fitz.open(overlay) as layer:
                    chars = [(normalize(page["text"]), normalize(recognized.get_text()))
                             for page, recognized in zip(pages, layer) if page["scan"]]
                ocr[f"{name}-{language}"] = {
                    "seconds": elapsed,
                    "scan_cer": sum(Levenshtein.distance(expected, actual) for expected, actual in chars)
                    / sum(len(expected) for expected, _ in chars),
                }
                if language == "vie+eng":
                    inputs_to_test.append(("ocr", overlay))
        for variant, input_pdf in inputs_to_test:
            for kind, engines in converters.items():
                for engine, convert in engines.items():
                    # Image slides should always preserve the input appearance, including scans as supplied.
                    if variant == "ocr" and kind == "pptx" and engine.endswith("-picture"):
                        continue
                    path = products / f"{name}-{variant}-{engine}.{kind}"
                    samples = []
                    try:
                        for _ in range(3):
                            start = perf_counter()
                            convert(input_pdf, path)
                            samples.append(perf_counter() - start)
                        row = {"fixture": name, "input": variant, "format": kind, "engine": engine,
                               "seconds_p50": round(median(samples), 4), "bytes": path.stat().st_size,
                               **serializable_metrics(path, kind, pages, reference, products)}
                    except Exception as error:
                        row = {"fixture": name, "input": variant, "format": kind, "engine": engine,
                               "error": f"{type(error).__name__}: {error}"}
                    results.append(row)
                    print(json.dumps(row, ensure_ascii=False))
    versions = {name: version(name) for name in (
        "pdf2docx", "pdfplumber", "pymupdf", "pypdfium2", "reportlab",
        "python-docx", "openpyxl", "python-pptx", "Pillow", "rapidfuzz",
    )}
    versions.update({"python": platform.python_version(), "architecture": platform.machine(),
                     "libreoffice": subprocess.check_output(["libreoffice", "--version"], text=True).strip(),
                     "tesseract": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0]})
    checksums = {name: hashlib.sha256((inputs / f"{name}.pdf").read_bytes()).hexdigest() for name in truth}
    (root / "results.json").write_text(json.dumps(
        {"versions": versions, "fixtures_sha256": checksums, "ocr": ocr, "runs": results}, ensure_ascii=False, indent=2))
    if any("error" in row for row in results):
        sys.exit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
