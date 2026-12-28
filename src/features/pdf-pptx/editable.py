from pdf_resource_budget import checkpoint as resource_checkpoint
"""Rebuild simple text-native PDF pages as PowerPoint objects."""

from contextlib import closing
import io
import json
import math
from statistics import median
import sys
import unicodedata

import pdfplumber
import pypdfium2 as pdfium
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from render import LAYOUTS

FONT = "DejaVu Sans"
MAX_IMAGE_BYTES = 30_000_000


def clean(value):
    return unicodedata.normalize("NFC", "".join(c for c in (value or "") if c >= " " or c in "\n\t"))


def contains(box, char):
    return (box[0] <= (char["x0"] + char["x1"]) / 2 <= box[2]
            and box[1] <= (char["top"] + char["bottom"]) / 2 <= box[3])


def font_color(char):
    color = char.get("non_stroking_color")
    if isinstance(color, (tuple, list)) and len(color) == 1:
        color = color * 3
    if isinstance(color, (tuple, list)) and len(color) == 3:
        return RGBColor(*(round(max(0, min(1, component)) * 255) for component in color))
    return RGBColor(0, 0, 0)


def text_frame(frame, value, points, char=None):
    frame.clear()
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.word_wrap = False
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.text = clean(value)
    for paragraph in frame.paragraphs:
        paragraph.space_before = paragraph.space_after = Pt(0)
        paragraph.alignment = PP_ALIGN.LEFT
        for run in paragraph.runs:
            run.font.name = FONT
            run.font.size = Pt(max(1, points))
            if char:
                name = char.get("fontname", "").lower()
                run.font.bold = "bold" in name
                run.font.italic = "italic" in name or "oblique" in name
                run.font.color.rgb = font_color(char)


def cell_border(cell):
    props = cell._tc.get_or_add_tcPr()
    # PowerPoint table-cell borders are not exposed by python-pptx.
    for edge in ("lnL", "lnR", "lnT", "lnB"):
        line = OxmlElement("a:" + edge)
        line.set("w", "9525")
        fill = OxmlElement("a:solidFill")
        color = OxmlElement("a:srgbClr")
        color.set("val", "262626")
        fill.append(color)
        line.append(fill)
        props.insert(("lnL", "lnR", "lnT", "lnB").index(edge), line)


def table_geometry(table):
    grid = [row.cells for row in table.rows]
    if len(grid) < 2 or len(grid[0]) < 2 or any(
        len(row) != len(grid[0]) or any(cell is None for cell in row) for row in grid
    ):
        raise ValueError("Có bảng gộp ô hoặc lưới không đều. Hãy chọn chế độ giữ bố cục bằng ảnh.")
    if len(grid) * len(grid[0]) > 200:
        raise ValueError("Bảng quá lớn cho chế độ chỉnh sửa.")
    xs = [cell[0] for cell in grid[0]] + [grid[0][-1][2]]
    ys = [row[0][1] for row in grid] + [grid[-1][0][3]]
    for r, row in enumerate(grid):
        for c, cell in enumerate(row):
            expected = (xs[c], ys[r], xs[c+1], ys[r+1])
            if any(abs(actual - boundary) > 1 for actual, boundary in zip(cell, expected)):
                raise ValueError("Có bảng gộp ô hoặc lưới không đều. Hãy chọn chế độ giữ bố cục bằng ảnh.")
    return grid, xs, ys


def add_table(slide, table, box, scale, chars):
    grid, xs, ys = table_geometry(table)
    resource_checkpoint(cells=len(grid)*len(grid[0]))
    rows = table.extract()
    result = slide.shapes.add_table(len(grid), len(grid[0]), *box(table.bbox)).table
    result.first_row = result.last_row = result.horz_banding = result.vert_banding = False
    for c, column in enumerate(result.columns):
        column.width = round((xs[c+1] - xs[c]) * scale)
    for r, row in enumerate(result.rows):
        row.height = round((ys[r+1] - ys[r]) * scale)
        for c in range(len(grid[0])):
            cell = result.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(255, 255, 255)
            cell_border(cell)
            cell_chars = [char for char in chars if contains(grid[r][c], char)]
            size = median([char["size"] for char in cell_chars] or [10])
            text_frame(cell.text_frame, rows[r][c], size * scale / 12700, cell_chars[0] if cell_chars else None)
            cell.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text_frame.margin_left = Pt(3)


def add_images(slide, page, page_height, box, budget):
    images = list(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=1))
    if len(images) > 40:
        raise ValueError("Trang có quá nhiều ảnh cho chế độ chỉnh sửa.")
    for item in images:
        left, bottom, right, top = item.get_bounds()
        if right <= left or top <= bottom:
            continue
        pixel_width, pixel_height = item.get_px_size()
        if pixel_width * pixel_height > 16_000_000:
            raise ValueError("Một ảnh nhúng vượt 16 MP trong chế độ chỉnh sửa.")
        resource_checkpoint(pixels=pixel_width*pixel_height)
        with closing(item.get_bitmap(render=True)) as bitmap, io.BytesIO() as data:
            with bitmap.to_pil() as image:
                image.save(data, format="PNG")
            budget -= data.tell()
            if budget < 0:
                raise ValueError("Ảnh trong bản trình chiếu vượt 30 MB. Hãy chia nhỏ PDF.")
            data.seek(0)
            slide.shapes.add_picture(data, *box((left, page_height-top, right, page_height-bottom)))
    return budget


def convert(source, target, layout):
    deck = Presentation()
    width, height = map(Inches, LAYOUTS[layout])
    deck.slide_width, deck.slide_height = width, height
    budget = MAX_IMAGE_BYTES
    with pdfium.PdfDocument(source) as rendered, pdfplumber.open(source, unicode_norm="NFC") as parsed:
        count = len(rendered)
        if not 1 <= count <= 15:
            raise ValueError("Chọn PDF từ 1 đến 15 trang cho chế độ chỉnh sửa.")
        for index, page in enumerate(parsed.pages, 1):
            resource_checkpoint(page=index)
            if page.rotation or page.cropbox != page.mediabox or any(abs(n) > .1 for n in page.mediabox[:2]):
                raise ValueError(f"Trang {index} có góc xoay hoặc vùng cắt đặc biệt. Hãy chọn chế độ giữ bố cục bằng ảnh.")
            if not 1 <= page.width <= 2400 or not 1 <= page.height <= 2400:
                raise ValueError("Khổ trang PDF không phù hợp.")
            chars = page.chars
            if not any(char["text"].strip() for char in chars):
                raise ValueError(f"Trang {index} không có lớp chữ. Hãy chọn chế độ giữ bố cục bằng ảnh.")
            if any(not char["upright"] or abs(char["matrix"][1]) > .01 or abs(char["matrix"][2]) > .01 for char in chars):
                raise ValueError(f"Trang {index} có chữ xoay. Hãy chọn chế độ giữ bố cục bằng ảnh.")
            scale = min(width/page.width, height/page.height)
            offset_x, offset_y = (width-page.width*scale)/2, (height-page.height*scale)/2

            def box(bounds):
                x, y, right, bottom = bounds
                if not all(math.isfinite(value) for value in bounds):
                    raise ValueError("Tọa độ đối tượng PDF không hợp lệ.")
                return (round(offset_x+x*scale), round(offset_y+y*scale),
                        max(1, round((right-x)*scale)), max(1, round((bottom-y)*scale)))

            slide = deck.slides.add_slide(deck.slide_layouts[6])
            tables = page.find_tables()
            if len(tables) > 12:
                raise ValueError("Trang có quá nhiều bảng.")
            boundaries = [table.bbox for table in tables]
            filtered = page.filter(lambda obj: obj["object_type"] != "char"
                                   or not any(contains(bounds, obj) for bounds in boundaries))
            lines = filtered.extract_text_lines()
            if len(lines) > 200:
                raise ValueError("Trang có quá nhiều dòng chữ.")
            with closing(rendered[index - 1]) as image_page:
                budget = add_images(slide, image_page, page.height, box, budget)
            for line in lines:
                line_chars = line["chars"]
                if not line_chars or not line["text"].strip():
                    continue
                size = median([char["size"] for char in line_chars])
                left = line["x0"]
                # PDF glyph bounds and a PowerPoint text frame use different top references.
                # Offset the box for the fixed replacement font's line metrics.
                top = max(0, line["top"] - size * .36)
                shape = slide.shapes.add_textbox(*box((left, top, line["x1"] + size, top + size * 1.5)))
                text_frame(shape.text_frame, line["text"], size * scale / 12700, line_chars[0])
            for table in tables:
                add_table(slide, table, box, scale, chars)
            page.close()
    resource_checkpoint()
    deck.save(target)
    resource_checkpoint()
    return count


if __name__ == "__main__":
    try:
        if len(sys.argv) == 5 and sys.argv[4] == 'smart-v1':
            from smart import convert_smart
            print(json.dumps(convert_smart(*sys.argv[1:4])))
        else:
            print(json.dumps({"slides": convert(*sys.argv[1:])}))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
    except (PDFPasswordIncorrect, PDFSyntaxError, pdfium.PdfiumError):
        print(json.dumps({"error": "Không mở được PDF. Hãy kiểm tra tệp hoặc gỡ mật khẩu."}))
