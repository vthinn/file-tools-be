"""Verify ruled Vietnamese tables, provenance, and literal Excel strings."""
from io import BytesIO
import json
from pathlib import Path
import secrets
import sys
import time

import pymupdf
from openpyxl import load_workbook
from job_session import JobSession

HEADER = ("Mã hồ sơ", "Tên tiếng Việt", "Ghi chú")
FIRST = [HEADER, ("000123", "Phí vận chuyển", "=2+3"), ("0019", "Ảnh minh họa", "01/02/2026")]
SECOND = [HEADER, ("0000", "Địa chỉ thường trú", "+1+2"), ("07", "Đỗ Thị Hương", "")]
THIRD = [HEADER, ("002", "Điện thoại liên hệ", "@SUM(1,2)"), ("08", "Nguyễn Hoàng", "−4")]


def table(page, rows, top, ruled):
    left = 50
    widths = [110, 210, 125]
    right = left + sum(widths)
    if ruled:
        for i in range(len(rows) + 1):
            y = top + 24 * i
            page.draw_line((left, y), (right, y))
        for i in range(len(widths) + 1):
            x = left + sum(widths[:i])
            page.draw_line((x, top), (x, top + 24 * len(rows)))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            page.insert_text((left + sum(widths[:j]) + 6, top + i * 24 + 16),
                             value, fontname="VI", fontsize=11)


def fixture(font):
    with pymupdf.open() as pdf:
        for number, data in enumerate(((FIRST, SECOND), (THIRD,), (SECOND,))):
            page = pdf.new_page()
            page.insert_font(fontname="VI", fontfile=str(font))
            for index, rows in enumerate(data):
                table(page, rows, 60 + 130 * index, ruled=number != 2)
        return pdf.tobytes(deflate=True)


def complete(session, data, pages):
    key = secrets.token_hex(32)
    code, body = session.send("/api/pdf-to-xlsx?pages=" + pages, key, data, "mau.pdf")
    assert code == 202, (code, body)
    for _ in range(120):
        status, result = session.send("/api/pdf-to-xlsx", key)
        assert status == 200
        value = json.loads(result)
        if value["state"] not in ("queued", "running"):
            return key, value
        time.sleep(.25)
    raise AssertionError("XLSX job timeout")


def values(sheet):
    return [tuple(value if value is not None else "" for value in row) for row in sheet.values]


def main(base, out, font):
    out.mkdir(parents=True, exist_ok=True)
    source = fixture(font)
    (out / "bang-tieng-viet.pdf").write_bytes(source)
    session = JobSession(base)
    key, result = complete(session, source, "1-2")
    assert result["state"] == "ready" and result["tables"] == 3, result
    other = JobSession(base)
    assert other.send("/api/pdf-to-xlsx", key)[0] == other.send("/api/pdf-to-xlsx/result", key)[0] == 404
    code, xlsx = session.send("/api/pdf-to-xlsx/result", key)
    assert code == 200
    (out / "bang-tieng-viet.xlsx").write_bytes(xlsx)
    book = load_workbook(BytesIO(xlsx))
    assert book.sheetnames == ["Nguồn", "Trang 1 - Bảng 1", "Trang 1 - Bảng 2", "Trang 2 - Bảng 1"]
    for name, expected in zip(book.sheetnames[1:], [FIRST, SECOND, THIRD]):
        sheet = book[name]
        assert sheet.max_row == 3 and sheet.max_column == 3
        assert values(sheet) == expected, (name, values(sheet))
        assert sheet["A2"].data_type == "s" and sheet["A2"].number_format == "@"
        assert sheet["C2"].data_type == "s"
    assert [row[1:] for row in list(book["Nguồn"].values)[1:]] == [(1, 1, 3, 3), (1, 2, 3, 3), (2, 1, 3, 3)]
    book[book.sheetnames[1]]["B2"] = "Đã chỉnh sửa"
    buffer = BytesIO()
    book.save(buffer)
    assert load_workbook(buffer)[book.sheetnames[1]]["B2"].value == "Đã chỉnh sửa"
    key, result = complete(session, source, "2")
    assert result["tables"] == 1 and load_workbook(BytesIO(session.send("/api/pdf-to-xlsx/result", key)[1])).sheetnames == [
        "Nguồn", "Trang 2 - Bảng 1"
    ]
    key, result = complete(session, source, "3")
    assert result["state"] == "failed" and "không viền" in result["error"], result
    assert session.send("/api/pdf-to-xlsx/result", key)[0] == 409
    _, result = complete(session, source, "4")
    assert result["state"] == "failed" and "Phạm vi" in result["error"], result
    assert session.send("/api/pdf-to-xlsx", secrets.token_hex(32), b"not pdf", "mau.pdf")[0] == 422
    print("PASS: 27/27 cells, three 3×3 tables, Vietnamese, leading zeros, literal formula text, page provenance, editable saved cells, borderless handling and session isolation.")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
