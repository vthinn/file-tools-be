"""Editable PowerPoint objects, Vietnamese and rendered placement."""
import io
import json
import secrets
import time
from pathlib import Path
import sys

import pymupdf
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from job_session import JobSession
from pdf_to_pptx import complete
from pdf_to_docx import fixture, TITLE, ROWS
from ocr_vi import normalized


def make_source(font):
    with pymupdf.open(stream=fixture(font), filetype="pdf") as original, pymupdf.open() as pdf:
        pdf.insert_pdf(original, from_page=0, to_page=0)
        page = pdf.new_page(width=630, height=350)
        page.insert_font(fontname="VI", fontfile=str(font))
        page.insert_text((70, 80), "Báo cáo tổng kết quý", fontname="VI", fontsize=24)
        picture = Image.new("RGBA", (170, 120))
        ImageDraw.Draw(picture).ellipse((10, 12, 155, 100), fill=(20, 105, 220, 180))
        stream = io.BytesIO()
        picture.save(stream, "PNG")
        page.insert_image(pymupdf.Rect(100, 150, 270, 270), stream=stream.getvalue())
        return pdf.tobytes(deflate=True)


def bounds(page, text):
    hits = page.search_for(text)
    assert len(hits) == 1, (text, hits, page.get_text())
    return hits[0]


def main(base, out, font):
    out.mkdir(parents=True, exist_ok=True)
    source = make_source(font)
    (out / "nguon.pdf").write_bytes(source)
    s, other = JobSession(base), JobSession(base)
    api = "/api/pdf-to-pptx"
    key, status = convert(s, source)
    assert status["slides"] == 2
    assert other.send(api + "/result?mode=editable", key)[0] == 404
    assert s.send(api + "/result", key)[0] == 404
    code, output = s.send(api + "/result?mode=editable", key)
    assert code == 200
    (out / "ho-so-chinh-sua.pptx").write_bytes(output)
    deck = Presentation(io.BytesIO(output))
    assert len(deck.slides) == 2
    first, second = deck.slides
    table_shape, = [shape for shape in first.shapes if shape.has_table]
    table = table_shape.table
    assert [tuple(cell.text for cell in row.cells) for row in table.rows] == ROWS
    title, = [shape for shape in first.shapes if shape.has_text_frame and shape.text == TITLE]
    original_left = title.left
    scale = deck.slide_height / 842
    x_margin = (deck.slide_width - (595 * scale)) / 2
    assert abs(table_shape.left - (x_margin + 50*scale)) < 2*scale
    assert abs(table_shape.top - 125*scale) < 2*scale
    images = [shape for slide in deck.slides for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(images) == 2
    with Image.open(io.BytesIO(images[1].image.blob)) as image:
        assert image.mode == "RGBA" and image.getchannel("A").getextrema()[0] == 0
        assert 0 < image.getchannel("A").getextrema()[1] < 255
    office_key, _ = complete(s, "/api/office", "?format=pptx", output)
    status, rendered = s.send("/api/office/result", office_key)
    assert status == 200
    (out / "impress.pdf").write_bytes(rendered)
    with pymupdf.open(stream=rendered, filetype="pdf") as pdf:
        assert len(pdf) == 2
        for index, page in enumerate(pdf):
            word = (TITLE, "Báo cáo tổng kết quý")[index]
            actual = bounds(page, word)
            with pymupdf.open(stream=source, filetype="pdf") as original:
                native = bounds(original[index], word)
                original_page = original[index].rect
                factor = min(page.rect.width/original_page.width, page.rect.height/original_page.height)
                expected_x = (page.rect.width - original_page.width*factor)/2 + native.x0*factor
                expected_y = (page.rect.height - original_page.height*factor)/2 + native.y0*factor
                assert abs(actual.x0 - expected_x) < 4 and abs(actual.y0 - expected_y) < 8, (actual, expected_x, expected_y)
        assert "Ảnh minh họa" in normalized(pdf[0].get_text())
    title.text = "Tiêu đề đã sửa"
    table.cell(1, 1).text = "9"
    edited = io.BytesIO()
    deck.save(edited)
    reopened = Presentation(edited)
    assert any(s.has_text_frame and s.text == "Tiêu đề đã sửa" and s.left == original_left for s in reopened.slides[0].shapes)
    assert next(s.table for s in reopened.slides[0].shapes if s.has_table).cell(1, 1).text == "9"
    _, scan_status = convert(s, fixture(font, include_native=False), expected="failed")
    assert "không có lớp chữ" in scan_status["error"]
    print("PASS: Vietnamese, 6 editable cells, text objects, separate alpha image, layout after Impress export and scoped result.")


def convert(session, source, expected="ready"):
    key = secrets.token_hex(32)
    endpoint = "/api/pdf-to-pptx?mode=editable"
    code, body = session.send(endpoint + "&layout=wide", key, source, "source.pdf")
    assert code == 202, (code, body)
    for _ in range(120):
        code, body = session.send(endpoint, key)
        assert code == 200
        state = json.loads(body)
        if state["state"] == expected:
            return key, state
        assert state["state"] in ("queued", "running"), state
        time.sleep(.25)
    raise AssertionError("Editable conversion timeout")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
