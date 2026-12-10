"""Validate ordered, centered slide pictures and a LibreOffice round trip."""
import io
import json
from pathlib import Path
import secrets
import sys
import time

import pymupdf
from PIL import Image, ImageChops, ImageDraw, ImageStat
from pptx import Presentation
from job_session import JobSession

TITLE = "Hồ sơ tiếng Việt – Bảng chi phí"


def fixture(font):
    with pymupdf.open() as pdf:
        for index, (width, height, color) in enumerate([(420, 594, "#227641"), (600, 350, "#214acb"), (440, 560, "#bb3030")]):
            page = pdf.new_page(width=width, height=height)
            page.insert_font(fontname="Vietnamese", fontfile=str(font))
            page.insert_text((35, 56), f"{index + 1}. {TITLE}", fontname="Vietnamese", fontsize=14)
            for row, text in enumerate(["Hạng mục  |  Số lượng", "Ảnh minh họa  |  2", "Chi phí dự kiến  |  350.000"]):
                page.draw_rect(pymupdf.Rect(35, 85 + 22 * row, 250, 107 + 22 * row))
                page.insert_text((41, 100 + row * 22), text, fontname="Vietnamese", fontsize=11)
            photo = Image.new("RGB", (240, 120), color)
            ImageDraw.Draw(photo).ellipse((105, 16, 185, 95), fill="#ffd66e")
            data = io.BytesIO()
            photo.save(data, "PNG")
            page.insert_image(pymupdf.Rect(35, 170, 275, 290), stream=data.getvalue())
            if index == 2:
                page.set_rotation(90)
        return pdf.tobytes(deflate=True)


def complete(session, endpoint, query, payload):
    key = secrets.token_hex(32)
    response = session.send(endpoint + query, key, payload, "fixture.pptx" if endpoint == "/api/office" else "fixture.pdf")
    assert response[0] == 202, response
    for _ in range(120):
        status, body = session.send(endpoint, key)
        assert status == 200, body
        result = json.loads(body)
        if result["state"] == "ready":
            return key, result
        assert result["state"] in ("queued", "running"), result
        time.sleep(.25)
    raise AssertionError("Conversion timed out")


def mae(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / (255 * 3)


def main(base, out, font):
    out.mkdir(parents=True, exist_ok=True)
    source = fixture(font)
    (out / "ho-so-tieng-viet.pdf").write_bytes(source)
    session = JobSession(base)
    other = JobSession(base)
    endpoint = "/api/pdf-to-pptx"
    assert session.send(endpoint + "?layout=bad", secrets.token_hex(32), source, "source.pdf")[0] == 400
    assert session.send(endpoint, secrets.token_hex(32), b"not a pdf", "source.pdf")[0] == 422
    for layout, aspect in [("wide", 16 / 9), ("standard", 4 / 3), ("portrait", 3 / 4)]:
        key, result = complete(session, endpoint, "?layout=" + layout, source)
        assert result["slides"] == 3
        assert other.send(endpoint, key)[0] == other.send(endpoint + "/result", key)[0] == 404
        code, pptx = session.send(endpoint + "/result", key)
        assert code == 200
        (out / f"ho-so-{layout}.pptx").write_bytes(pptx)
        deck = Presentation(io.BytesIO(pptx))
        assert abs(deck.slide_width / deck.slide_height - aspect) < .0001
        assert len(deck.slides) == 3
        errors = []
        with pymupdf.open(stream=source, filetype="pdf") as pdf:
            for slide, page in zip(deck.slides, pdf):
                assert len(slide.shapes) == 1
                picture = slide.shapes[0]
                assert abs(2 * picture.left + picture.width - deck.slide_width) <= 1
                assert abs(2 * picture.top + picture.height - deck.slide_height) <= 1
                assert abs(picture.width / picture.height - page.rect.width / page.rect.height) < .002
                image = Image.open(io.BytesIO(picture.image.blob)).convert("RGB")
                original = page.get_pixmap(matrix=pymupdf.Matrix(image.width/page.rect.width, image.height/page.rect.height))
                reference = Image.frombytes("RGB", (original.width, original.height), original.samples).resize(image.size)
                error = mae(reference, image)
                assert error < .035, error
                errors.append(error)
        print(f"{layout}: 3 slides, image MAE {[round(e * 100, 2) for e in errors]} %, {len(pptx):,} bytes", flush=True)
        if layout == "wide":
            office_key, _ = complete(session, "/api/office", "?format=pptx", pptx)
            code, roundtrip = session.send("/api/office/result", office_key)
            assert code == 200
            (out / "impress-export.pdf").write_bytes(roundtrip)
            with pymupdf.open(stream=roundtrip, filetype="pdf") as pdf:
                assert len(pdf) == 3
                for slide, page in zip(deck.slides, pdf):
                    pic = slide.shapes[0]
                    box = pymupdf.Rect(*(float(value) * page.rect.width / deck.slide_width for value in
                                       (pic.left, pic.top, pic.left + pic.width, pic.top + pic.height)))
                    rendered = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=box)
                    actual = Image.frombytes("RGB", (rendered.width, rendered.height), rendered.samples)
                    expected = Image.open(io.BytesIO(pic.image.blob)).convert("RGB").resize(actual.size)
                    assert mae(expected, actual) < .045
    print("PASS: Vietnamese title, table and image, rotated PDF, all layouts, session isolation, LibreOffice Impress")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
