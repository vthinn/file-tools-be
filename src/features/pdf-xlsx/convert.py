from pdf_resource_budget import checkpoint as resource_checkpoint
import json
import sys

import pdfplumber
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError

MAX_PAGES = 30
MAX_TABLES = 60
MAX_CELLS = 40_000


def select_pages(spec, count):
    if not count:
        raise ValueError("PDF không có trang.")
    if not spec:
        start, end = 1, count
    else:
        bounds = spec.split("-")
        start, end = int(bounds[0]), int(bounds[-1])
    if not 1 <= start <= end <= count:
        raise ValueError("Phạm vi vượt số trang của PDF hoặc bị đảo ngược.")
    if end - start + 1 > MAX_PAGES:
        raise ValueError("Chọn tối đa 30 trang mỗi lượt.")
    return range(start, end + 1)


def put_text(sheet, row, column, value):
    text = ILLEGAL_CHARACTERS_RE.sub("", value or "")
    if len(text.encode("utf-16-le")) // 2 > 32_767:
        raise ValueError("Một ô vượt giới hạn độ dài của Excel.")
    cell = sheet.cell(row, column)
    cell.value = text
    # Force strings after assignment: openpyxl otherwise infers formulas and errors.
    cell.data_type = "s"
    cell.number_format = "@"
    if "\n" in text:
        cell.alignment = Alignment(wrap_text=True)


def convert(source, target, page_range):
    book = Workbook()
    index_sheet = book.active
    index_sheet.title = "Nguồn"
    index_sheet.append(["Sheet", "Trang PDF", "Bảng trên trang", "Số hàng", "Số cột"])
    for cell in index_sheet[1]:
        cell.font = Font(bold=True)
    index_sheet.freeze_panes = "A2"
    index_sheet.column_dimensions["A"].width = 24
    for col in "BCDE":
        index_sheet.column_dimensions[col].width = 20

    tables = skipped = cells = characters = 0
    with pdfplumber.open(source, unicode_norm="NFC") as pdf:
        for number in select_pages(page_range, len(pdf.pages)):
            resource_checkpoint(page=number)
            page = pdf.pages[number - 1]
            try:
                candidates = sorted(page.find_tables({
                    "vertical_strategy": "lines",
                    "horizontal_strategy": "lines",
                }), key=lambda table: (table.bbox[1], table.bbox[0]))
                for ordinal, candidate in enumerate(candidates, 1):
                    # The line finder exposes missing grid positions as None.
                    # Leave merged/irregular grids outside automatic export.
                    grid = candidate.rows
                    if len(grid) < 2 or len(grid[0].cells) < 2 or any(
                        len(row.cells) != len(grid[0].cells) or any(cell is None for cell in row.cells)
                        for row in grid
                    ):
                        skipped += 1
                        continue
                    size = len(grid) * len(grid[0].cells)
                    resource_checkpoint(cells=size)
                    if tables >= MAX_TABLES or cells + size > MAX_CELLS:
                        raise ValueError("Quá nhiều bảng hoặc ô. Hãy chọn phạm vi trang nhỏ hơn.")
                    rows = candidate.extract()
                    if not any(str(value or "").strip() for row in rows for value in row):
                        skipped += 1
                        continue
                    characters += sum(len(value or "") for row in rows for value in row)
                    if characters > 3_000_000:
                        raise ValueError("Văn bản trong các bảng quá dài. Hãy chọn ít trang hơn.")
                    name = f"Trang {number} - Bảng {ordinal}"
                    sheet = book.create_sheet(name)
                    for r, row in enumerate(rows, 1):
                        for c, value in enumerate(row, 1):
                            put_text(sheet, r, c, value)
                    index_sheet.append([name, number, ordinal, len(rows), len(rows[0])])
                    cells += size
                    tables += 1
            finally:
                page.close()

    if not tables:
        raise ValueError("Không tìm thấy bảng có đường kẻ và lớp chữ trong phạm vi đã chọn. Bảng scan, không viền hoặc có ô gộp chưa được hỗ trợ.")
    resource_checkpoint()
    book.save(target)
    resource_checkpoint()
    return {"tables": tables, "skipped": skipped}


if __name__ == "__main__":
    try:
        if len(sys.argv) == 5 and sys.argv[4] == 'data-v1':
            from data import convert_native
            print(json.dumps(convert_native(*sys.argv[1:4])))
        elif len(sys.argv) == 5 and sys.argv[4] in ('smart-v1', 'structured-v1'):
            from smart import convert_smart
            print(json.dumps(convert_smart(*sys.argv[1:4], structured=sys.argv[4] == 'structured-v1')))
        else:
            print(json.dumps(convert(*sys.argv[1:])))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
    except (PDFPasswordIncorrect, PDFSyntaxError):
        print(json.dumps({"error": "Không mở được PDF. Hãy kiểm tra tệp hoặc gỡ mật khẩu."}))
