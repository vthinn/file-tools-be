"""PPTX and XLSX → PDF integration against a running Xưởng Tệp stack."""

import io
import json
import secrets
import sys
import time
from pathlib import Path

import pymupdf
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as SheetImage
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from job_session import JobSession


def image():
    data = io.BytesIO()
    Image.new("RGB", (160, 64), "#19a586").save(data, "PNG")
    data.seek(0)
    return data


def slides_fixture(tall=False):
    deck = Presentation()
    deck.slide_width, deck.slide_height = (Inches(6), Inches(10)) if tall else (Inches(13.3333), Inches(7.5))
    blank = deck.slide_layouts[6]
    for title, hidden in [("Báo cáo tiếng Việt", False), ("NỘI DUNG ẨN", True), ("Kết quả đối chiếu", False)]:
        slide = deck.slides.add_slide(blank)
        if hidden:
            slide._element.set("show", "0")
        slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(5), Inches(0.8)).text = title
        slide.shapes.add_picture(image(), Inches(0.5), Inches(2), width=Inches(2))
        data = CategoryChartData()
        data.categories = ["Hà Nội", "Đà Nẵng"]
        data.add_series("Số hồ sơ", (6, 10))
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(2.6), Inches(2), Inches(3), Inches(2), data)
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


def workbook_fixture():
    book = Workbook()
    first = book.active
    first.title = "Báo cáo"
    first.merge_cells("A1:C1")
    first["A1"] = "Báo cáo tiếng Việt"
    first["A2"] = "Số tiền"
    first["C2"] = 1234
    first["C2"].number_format = "0.00"
    first["Z70"] = "NGOÀI VÙNG IN"
    first.add_image(SheetImage(image()), "A3")
    first.print_area = "A1:H17"
    chart = BarChart()
    chart.add_data(Reference(first, min_col=3, min_row=2, max_row=2))
    chart.width, chart.height = 8, 5
    first.add_chart(chart, "D4")
    second = book.create_sheet("Bảng rộng")
    for column in range(1, 21):
        second.column_dimensions[second.cell(1, column).column_letter].width = 16
        for row in (1, 75, 150, 225, 300):
            second.cell(row, column, f"Hồ sơ {column:02d}" if row == 1 else f"Đối chiếu {column:02d}")
    second.print_area = "A1:T300"
    hidden = book.create_sheet("Nội bộ")
    hidden["A1"] = "BẢNG TÍNH ẨN"
    hidden.print_area = "A1:A5"
    hidden.sheet_state = "hidden"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def convert(session, extension, content, query=""):
    token = secrets.token_hex(32)
    code, body = session.send("/api/office?format=" + extension + query, token, content, "mau." + extension)
    assert code == 202, (code, body[:800])
    for _ in range(120):
        code, body = session.send("/api/office", token)
        assert code == 200, (code, body)
        status = json.loads(body)["state"]
        if status == "ready":
            assert JobSession(session.base).send("/api/office/result", token)[0] == 404
            code, output = session.send("/api/office/result", token)
            assert code == 200, (code, output[:150])
            return output
        assert status in ("queued", "running"), body
        time.sleep(0.4)
    raise AssertionError("Office conversion timed out")


def text(pdf):
    return " ".join(" ".join(page.get_text().split()) for page in pdf)


def main(base, out):
    out.mkdir(parents=True, exist_ok=True)
    session = JobSession(base)
    for tall in (False, True):
        source = slides_fixture(tall)
        output = convert(session, "pptx", source)
        with pymupdf.open(stream=output, filetype="pdf") as pdf:
            assert len(pdf) == 2
            assert "Báo cáo tiếng Việt" in pdf[0].get_text() and "Kết quả đối chiếu" in pdf[1].get_text()
            assert "NỘI DUNG ẨN" not in text(pdf)
            assert any(item for item in pdf[0].get_images()) and "Đà Nẵng" in pdf[0].get_text()
            for page in pdf:
                assert abs(page.rect.width / page.rect.height - (0.6 if tall else 16 / 9)) < 0.01
        label = "slides-tall" if tall else "slides-wide"
        (out / f"{label}.pptx").write_bytes(source)
        (out / f"{label}.pdf").write_bytes(output)

    session = JobSession(base)
    source = workbook_fixture()
    output = convert(session, "xlsx", source)
    with pymupdf.open(stream=output, filetype="pdf") as pdf:
        assert "Báo cáo tiếng Việt" in pdf[0].get_text()
        assert "NGOÀI VÙNG IN" not in text(pdf) and "BẢNG TÍNH ẨN" not in text(pdf)
        assert "1234.00" in pdf[0].get_text() and "Hồ sơ 20" in text(pdf)
        default_pages = len(pdf)
    selected = convert(session, "xlsx", source, "&sheets=2&fit-width=1")
    with pymupdf.open(stream=selected, filetype="pdf") as pdf:
        assert 1 < len(pdf) < default_pages, (len(pdf), default_pages)
        assert "Hồ sơ 01" in pdf[0].get_text() and "Hồ sơ 20" in pdf[0].get_text()
        assert "Đối chiếu 20" in text(pdf) and "Báo cáo tiếng Việt" not in text(pdf)
    combined = convert(session, "xlsx", source, "&sheets=1%2C2&fit-width=1")
    with pymupdf.open(stream=combined, filetype="pdf") as pdf:
        assert "Báo cáo tiếng Việt" in pdf[0].get_text() and "Đối chiếu 20" in text(pdf)
        assert "BẢNG TÍNH ẨN" not in text(pdf)
    assert session.send("/api/office?format=xlsx&sheets=3", secrets.token_hex(32), source, "mau.xlsx")[0] == 422
    assert session.send("/api/office?format=pptx", secrets.token_hex(32), source, "mau.pptx")[0] == 422
    (out / "workbook.xlsx").write_bytes(source)
    (out / "workbook-default.pdf").write_bytes(output)
    (out / "workbook-fit.pdf").write_bytes(selected)
    (out / "workbook-combined.pdf").write_bytes(combined)
    print("PASS PPTX: Vietnamese, visible slide order, hidden slide, 16:9, portrait, charts and images.")
    print("PASS XLSX: print area, hidden sheets, one/multiple sheets, formatting, fit width with vertical pagination, authorization and validation.")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
