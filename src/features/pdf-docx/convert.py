from pdf_resource_budget import checkpoint as resource_checkpoint
import io
import json
import math
import statistics
import subprocess
import sys
import unicodedata
from contextlib import closing

import pdfplumber
import pypdfium2 as pdfium
from docx import Document
from docx.shared import Inches
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError


def clean(text):
    return unicodedata.normalize("NFC", "".join(c for c in (text or "") if c >= " " or c in "\n\t"))


def intersects_midpoint(char, boxes):
    x = (char["x0"] + char["x1"]) / 2
    y = (char["top"] + char["bottom"]) / 2
    return any(a <= x <= c and b <= y <= d for a, b, c, d in boxes)


def render(page, long_edge):
    w, h = page.get_size()
    if not all(math.isfinite(side) and 1 <= side <= 2400 for side in (w, h)):
        raise ValueError("Khổ trang PDF vượt giới hạn chuyển đổi.")
    resource_checkpoint(pixels=math.ceil(w*min(4,long_edge/max(w,h)))*math.ceil(h*min(4,long_edge/max(w,h))))
    with closing(page.render(scale=min(4, long_edge / max(w, h)))) as bitmap:
        with bitmap.to_pil() as image:
            return image.convert("RGB")


def scan_text(page, document):
    with render(page, 2400) as image, io.BytesIO() as data:
        image.save(data, format="PNG")
        output = subprocess.run(
            ["tesseract", "stdin", "stdout", "--dpi", "270", "-l", "vie+eng", "--psm", "1"],
            input=data.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=25,
        ).stdout.decode("utf-8").replace("\f", "")
    for paragraph in output.strip().split("\n\n"):
        text = clean(" ".join(paragraph.split())).strip()
        if text:
            document.add_paragraph(text)
    return bool(output.strip())


def native_blocks(page):
    tables = []
    for table in page.find_tables():
        rows = table.extract()
        if len(rows) >= 2 and sum(sum(bool((cell or "").strip()) for cell in row) >= 2 for row in rows) >= 2:
            tables.append((table.bbox, rows))
    if len(tables) > 30 or any(len(rows) * max(map(len, rows)) > 800 for _, rows in tables):
        raise ValueError("Trang có quá nhiều ô bảng để chuyển đổi.")
    boxes = [box for box, _ in tables]
    lines = page.filter(lambda obj: obj["object_type"] != "char" or not intersects_midpoint(obj, boxes)).extract_text_lines()
    blocks = [(box[1], box[0], "table", rows) for box, rows in tables]
    blocks.extend((line["top"], line["x0"], "line", line) for line in lines)
    images = {}
    for image in page.images:
        box = (image["x0"], image["top"], image["x1"], image["bottom"])
        if box[2] - box[0] >= 16 and box[3] - box[1] >= 16:
            images[box] = None
    if len(images) > 30:
        raise ValueError("Trang có quá nhiều ảnh để chuyển đổi.")
    blocks.extend((box[1], box[0], "image", box) for box in images)
    return sorted(blocks, key=lambda block: (block[0], block[1])), bool(images)


def add_native(document, page, rendered, pixels_left):
    blocks, has_images = native_blocks(page)
    sizes = [char["size"] for char in page.chars if char["size"] > 0]
    median = statistics.median(sizes) if sizes else 12
    image = render(rendered, 1800) if has_images else None
    paragraph = []
    last_bottom = None

    def flush():
        if paragraph:
            document.add_paragraph(clean(" ".join(paragraph)))
            paragraph.clear()

    try:
        for top, _, kind, value in blocks:
            if kind == "line":
                text = value["text"].strip()
                if not text:
                    continue
                is_heading = statistics.median([c["size"] for c in value["chars"]] or [0]) >= median * 1.25
                if is_heading or (last_bottom is not None and top - last_bottom > median * .8):
                    flush()
                if is_heading:
                    document.add_heading(clean(text), level=1)
                else:
                    paragraph.append(text)
                last_bottom = value["bottom"]
                continue
            flush()
            last_bottom = None
            if kind == "table":
                resource_checkpoint(cells=len(value)*max(map(len,value)))
                table = document.add_table(rows=len(value), cols=max(map(len, value)), style="Table Grid")
                for r, row in enumerate(value):
                    for c, cell in enumerate(row):
                        table.cell(r, c).text = clean(cell)
            elif image is not None:
                # Clip to the visible box before mapping PDF coordinates into the raster.
                crop = page.cropbox or page.bbox
                x0, y0, x1, y1 = crop
                sx, sy = image.width / (x1 - x0), image.height / (y1 - y0)
                x, y, right, bottom = value
                bounds = (max(0, round((x-x0)*sx)), max(0, round((y-y0)*sy)),
                          min(image.width, round((right-x0)*sx)), min(image.height, round((bottom-y0)*sy)))
                if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
                    continue
                with image.crop(bounds) as crop_image, io.BytesIO() as data:
                    crop_image.save(data, format="PNG")
                    pixels_left -= data.tell()
                    if pixels_left < 0:
                        raise ValueError("Tổng ảnh trong Word vượt 25 MB.")
                    data.seek(0)
                    document.add_picture(data, width=Inches(min(6, (bounds[2]-bounds[0])/sx/72)))
        flush()
    finally:
        if image is not None:
            image.close()
    return pixels_left


def convert(source, target):
    document = Document()
    scan_pages = []
    empty_pages = []
    budget = 25_000_000
    with pdfium.PdfDocument(source) as rendered, pdfplumber.open(source) as original:
        count = len(rendered)
        if not 1 <= count <= 15:
            raise ValueError("Chọn PDF từ 1 đến 15 trang.")
        for index, page in enumerate(original.pages):
            resource_checkpoint(page=index+1)
            if index:
                document.add_page_break()
            with closing(rendered[index]) as bitmap_page:
                if not any(char["text"].strip() for char in page.chars):
                    scan_pages.append(index + 1)
                    if not scan_text(bitmap_page, document):
                        empty_pages.append(index + 1)
                else:
                    budget = add_native(document, page, bitmap_page, budget)
            page.close()
    if len(empty_pages) == count:
        raise ValueError("Không tìm thấy chữ rõ trên bản scan.")
    resource_checkpoint()
    document.save(target)
    resource_checkpoint()
    return {"pages": count, "scanPages": scan_pages, "emptyPages": empty_pages}


if __name__ == "__main__":
    try:
        if len(sys.argv) == 4 and sys.argv[3] == 'smart-v1':
            from smart import convert_smart
            print(json.dumps(convert_smart(*sys.argv[1:3])))
        else:
            print(json.dumps(convert(*sys.argv[1:])))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
    except (PDFPasswordIncorrect, PDFSyntaxError, pdfium.PdfiumError):
        print(json.dumps({"error": "Không mở được PDF. Hãy kiểm tra tệp hoặc gỡ mật khẩu."}))
    except subprocess.TimeoutExpired:
        print(json.dumps({"error": "Trang scan mất quá nhiều thời gian để nhận dạng."}))
