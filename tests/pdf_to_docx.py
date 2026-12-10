"""Check editable Vietnamese paragraphs, ruled cells, pictures and scan OCR."""
import io
import json
from pathlib import Path
import secrets
import sys
import time

import pymupdf
from PIL import Image
from docx import Document
from job_session import JobSession
from ocr_vi import LINES, normalized, sample

TITLE = "Hồ sơ thanh toán tiếng Việt"
BEFORE = "Dưới đây là bảng chi phí của đơn vị."
AFTER = "Kết thúc phần tài liệu điện tử."
ROWS = [("Hạng mục", "Số lượng"), ("Ảnh minh họa", "2"), ("Chi phí dự kiến", "350.000")]


def fixture(font, include_native=True):
    with pymupdf.open() as pdf:
        if include_native:
            page = pdf.new_page()
            page.insert_font(fontname="Vi", fontfile=str(font))
            page.insert_text((50, 62), TITLE, fontname="Vi", fontsize=20)
            page.insert_text((50, 95), BEFORE, fontname="Vi")
            for y in (125, 149, 173, 197):
                page.draw_line((50, y), (340, y))
            for x in (50, 245, 340):
                page.draw_line((x, 125), (x, 197))
            for index, row in enumerate(ROWS):
                for col, text in enumerate(row):
                    page.insert_text((57 if col == 0 else 252, 141 + index * 24), text, fontname="Vi")
            data = io.BytesIO()
            image = Image.new("RGB", (180, 85), "#28844b")
            image.save(data, "PNG")
            page.insert_image(pymupdf.Rect(50, 215, 230, 300), stream=data.getvalue())
            page.insert_text((50, 335), AFTER, fontname="Vi")
        page = pdf.new_page(width=421, height=288)
        page.insert_image(page.rect, stream=sample(font))
        return pdf.tobytes(deflate=True)


def run(session, route, input_bytes, name):
    key = secrets.token_hex(32)
    status, body = session.send(route, key, payload=input_bytes, name=name)
    assert status == 202, (status, body)
    for _ in range(140):
        status, body = session.send(route, key)
        assert status == 200
        result = json.loads(body)
        if result["state"] not in ("queued", "running"):
            return key, result
        time.sleep(.25)
    raise AssertionError("Conversion timed out")


def main(base, out, font):
    out.mkdir(parents=True, exist_ok=True)
    s, other = JobSession(base), JobSession(base)
    route = "/api/pdf-to-docx"
    source = fixture(font)
    (out / "ho-so-co-trang-scan.pdf").write_bytes(source)
    key, status = run(s, route, source, "source.pdf")
    assert status["state"] == "ready" and status["pages"] == 2 and status["scanPages"] == [2], status
    assert not status["emptyPages"]
    assert other.send(route, key)[0] == other.send(route + "/result", key)[0] == 404
    reply, word = s.send(route + "/result", key)
    assert reply == 200
    (out / "ho-so-chinh-sua.docx").write_bytes(word)
    doc = Document(io.BytesIO(word))
    assert doc.paragraphs[0].style.name == "Heading 1"
    display = normalized(" ".join(p.text for p in doc.paragraphs))
    assert display == normalized(" ".join([TITLE, BEFORE, AFTER, *LINES])), display
    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert [tuple(c.text for c in row.cells) for row in table.rows] == ROWS
    assert len(doc.inline_shapes) == 1
    picture = doc.inline_shapes[0]._inline
    relation = picture.graphic.graphicData.pic.blipFill.blip.embed
    with Image.open(io.BytesIO(doc.part.related_parts[relation].blob)) as embedded:
        r, g, b = embedded.convert("RGB").getpixel((embedded.width // 2, embedded.height // 2))
        assert g > 110 and r < 60 and b < 95, (r, g, b)
    doc.paragraphs[0].text = "Tiêu đề đã chỉnh sửa"
    table.cell(1, 1).text = "5"
    edited = io.BytesIO()
    doc.save(edited)
    reopened = Document(edited)
    assert reopened.paragraphs[0].text == "Tiêu đề đã chỉnh sửa" and reopened.tables[0].cell(1, 1).text == "5"
    office_key, status = run(s, "/api/word", edited.getvalue(), "edited.docx")
    assert status["state"] == "ready", status
    code, generated = s.send("/api/word/result", office_key)
    assert code == 200
    with pymupdf.open(stream=generated, filetype="pdf") as pdf:
        assert "Tiêu đề đã chỉnh sửa" in normalized(" ".join(p.get_text() for p in pdf))
    scan_key, status = run(s, route, fixture(font, False), "scan.pdf")
    assert status["state"] == "ready" and status["scanPages"] == [1]
    scan = Document(io.BytesIO(s.send(route + "/result", scan_key)[1]))
    assert normalized(" ".join(p.text for p in scan.paragraphs)) == normalized(" ".join(LINES))
    assert not scan.tables and not scan.inline_shapes
    assert s.send(route, secrets.token_hex(32), payload=b"fake", name="fake.pdf")[0] == 422
    print("PASS: Vietnamese text/OCR exact, editable title and six cells, retained image, read order, LibreOffice export and private downloads.")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
