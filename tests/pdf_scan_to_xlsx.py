"""Exercise raster-only Vietnamese tables including decimal and identifier strings."""
import io
import json
from pathlib import Path
import secrets
import sys
import time

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from openpyxl import load_workbook
from job_session import JobSession
from ocr_vi import distance, marks

EXPECTED = [
    ("Mã hồ sơ", "Tên tiếng Việt", "Đơn giá"),
    ("000123", "Phí vận chuyển", "12,50"),
    ("0019", "Đỗ Thị Hương", "0,75"),
    ("0007", "Ảnh minh họa", "1.250,00"),
]


def fixture(font, style):
    image = Image.new("RGB", (1900, 1150), "white")
    draw = ImageDraw.Draw(image)
    face = ImageFont.truetype(str(font), 50 if style != "degraded" else 43)
    xs = [130, 575, 1270, 1750]
    ys = [220, 370, 520, 670, 820]
    if style != "borderless":
        for x in xs:
            draw.line((x, ys[0], x, ys[-1]), fill="#161616", width=5)
        for y in ys:
            draw.line((xs[0], y, xs[-1], y), fill="#161616", width=5)
    for row, entries in enumerate(EXPECTED):
        for col, text in enumerate(entries):
            draw.text((xs[col]+28, ys[row]+32), text, font=face, fill="#161616")
    if style == "damaged":
        draw.rectangle((xs[1]+20, ys[2]+20, xs[2]-20, ys[3]-20), fill="white")
        draw.rectangle((xs[1]+180, ys[2]+45, xs[1]+187, ys[2]+52), fill="black")
    if style == "degraded":
        image = image.rotate(1.9, fillcolor="white").filter(ImageFilter.GaussianBlur(2))
    data = io.BytesIO()
    image.save(data, "JPEG" if style == "degraded" else "PNG", quality=68)
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=456, height=276)
        page.insert_image(page.rect, stream=data.getvalue())
        assert not page.get_text().strip()
        return pdf.tobytes(deflate=True)


def convert(session, source):
    key = secrets.token_hex(32)
    code, response = session.send("/api/pdf-to-xlsx?mode=scan", key, source, "scan.pdf")
    assert code == 202, (code, response)
    for _ in range(200):
        code, response = session.send("/api/pdf-to-xlsx?mode=scan", key)
        assert code == 200
        state = json.loads(response)
        if state["state"] not in ("queued", "running"):
            return key, state
        time.sleep(.25)
    raise AssertionError("Scan OCR timed out")


def main(base, out, font):
    out.mkdir(parents=True, exist_ok=True)
    session, stranger = JobSession(base), JobSession(base)
    for style in ("clear", "degraded", "borderless"):
        source = fixture(font, style)
        (out / (style + ".pdf")).write_bytes(source)
        key, state = convert(session, source)
        if style == "borderless":
            assert state["state"] == "failed", state
            assert session.send("/api/pdf-to-xlsx/result?mode=scan", key)[0] == 409
            continue
        assert state["state"] == "ready" and state["tables"] == 1, state
        assert stranger.send("/api/pdf-to-xlsx/result?mode=scan", key)[0] == 404
        assert session.send("/api/pdf-to-xlsx/result", key)[0] == 404
        code, content = session.send("/api/pdf-to-xlsx/result?mode=scan", key)
        assert code == 200
        (out / (style + ".xlsx")).write_bytes(content)
        book = load_workbook(io.BytesIO(content))
        sheet = book["Trang 1 - Bảng 1"]
        assert (sheet.max_row, sheet.max_column) == (4, 3)
        actual = list(sheet.values)
        correct = sum(a == b for line, expected in zip(actual, EXPECTED) for a, b in zip(line, expected))
        actual_marks = marks("".join(value or "" for row in actual for value in row))
        expected_marks = marks("".join(value for row in EXPECTED for value in row))
        mark_errors = distance(expected_marks, actual_marks)
        assert all(sheet.cell(i, 1).data_type == "s" and sheet.cell(i, 1).value == EXPECTED[i-1][0] for i in range(2, 5)), actual
        assert all(sheet.cell(i, 3).data_type == "s" and sheet.cell(i, 3).value == EXPECTED[i-1][2] for i in range(2, 5)), actual
        assert book["Nguồn"]["B2"].value == 1
        assert len(list(book["Cần rà soát"].values)) - 1 == state["review"]
        print(f"{style}: {correct}/12 cells, {mark_errors}/{len(expected_marks)} mark edits, "
              f"3/3 leading-zero identifiers and 3/3 decimals, review={state['review']}", flush=True)
        assert correct >= (12 if style == "clear" else 10), actual
        assert mark_errors <= (0 if style == "clear" else 2), actual
    row_key, state = convert(session, fixture(font, "damaged"))
    assert state["state"] == "ready" and state["review"] >= 1, state
    code, content = session.send("/api/pdf-to-xlsx/result?mode=scan", row_key)
    assert code == 200
    workbook = load_workbook(io.BytesIO(content))
    assert workbook["Trang 1 - Bảng 1"]["B3"].comment is not None
    entries = list(workbook["Cần rà soát"].values)[1:]
    assert any((sheet, cell, page) == ("Trang 1 - Bảng 1", "B3", 1) and 0 <= confidence < 80
               for sheet, cell, page, confidence in entries), entries
    print("PASS: low-confidence B3 is highlighted and traced to source page 1.")
    print("PASS: OCR row/column geometry, preservation as text, review provenance, no borderless workbook, session isolation.")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
