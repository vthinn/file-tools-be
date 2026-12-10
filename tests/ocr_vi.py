"""Measure Vietnamese OCR on synthetic clean and degraded scans."""
import io
import json
from pathlib import Path
import secrets
import sys
import time
import unicodedata

import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from job_session import JobSession

LINES = [
    "Cộng hòa xã hội chủ nghĩa Việt Nam",
    "Độc lập, Tự do, Hạnh phúc",
    "Người nộp hồ sơ chịu trách nhiệm.",
    "Địa chỉ thường trú và số điện thoại.",
]
DIGITAL = "Bản điện tử có dấu tiếng Việt."


def sample(font, blurred=False, jpg=False):
    image = Image.new("RGB", (1754, 1200), "white")
    draw = ImageDraw.Draw(image)
    face = ImageFont.truetype(str(font), 54 if not blurred else 38)
    for i, line in enumerate(LINES):
        draw.text((100, 140 + i * 120), line, fill="#202020", font=face)
    if blurred:
        image = image.rotate(2.7, fillcolor="white").filter(ImageFilter.GaussianBlur(1.65))
    stream = io.BytesIO()
    image.save(stream, "JPEG" if jpg else "PNG")
    return stream.getvalue()


def pdf_sample(image, font):
    with pymupdf.open() as doc:
        page = doc.new_page(width=421, height=288)
        page.insert_image(page.rect, stream=image)
        page = doc.new_page()
        page.insert_font(fontname="Vi", fontfile=str(font))
        page.insert_text((70, 75), DIGITAL, fontname="Vi")
        return doc.tobytes(deflate=True)


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def distance(left, right):
    row = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        next_row = [i]
        for j, b in enumerate(right, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (a != b)))
        row = next_row
    return row[-1]


def marks(text):
    return "".join(char for char in unicodedata.normalize("NFD", text)
                   if unicodedata.combining(char) or char in "đĐ")


def metrics(label, expected, actual, elapsed):
    expected, actual = normalized(expected), normalized(actual)
    cer = distance(expected, actual) / len(expected)
    accent = distance(marks(expected), marks(actual)) / len(marks(expected))
    print(f"{label}: CER {cer:.2%}, Vietnamese marks {accent:.2%}, {elapsed:.2f}s", flush=True)
    return cer, accent


def recognize(session, payload, kind, language="vie"):
    token = secrets.token_hex(32)
    began = time.monotonic()
    code, reply = session.send(f"/api/ocr?kind={kind}&language={language.replace('+', '%2B')}", token, payload, "test")
    assert code == 202, (code, reply)
    other = JobSession(session.base)
    assert other.send("/api/ocr", token)[0] == 404
    assert other.send("/api/ocr/result", token)[0] == 404
    for _ in range(200):
        code, reply = session.send("/api/ocr", token)
        assert code == 200
        result = json.loads(reply)
        if result["state"] not in ("queued", "running"):
            assert result["state"] == "ready", result
            break
        time.sleep(.25)
    else:
        raise AssertionError("OCR timeout")
    code, text = session.send("/api/ocr/result?format=txt", token)
    assert code == 200
    return token, result, text.decode(), time.monotonic() - began


def main(base, out, font):
    out.mkdir(parents=True, exist_ok=True)
    session = JobSession(base)
    clean = sample(font)
    blurred = sample(font, blurred=True, jpg=True)
    (out / "scan.png").write_bytes(clean)
    (out / "scan-mo.jpg").write_bytes(blurred)
    reference = " ".join(LINES)
    for label, image, language in [("PNG clear", clean, "vie"), ("JPG blur/skew", blurred, "vie+eng")]:
        _, _, text, elapsed = recognize(session, image, "image", language)
        errors = metrics(label, reference, text, elapsed)
        if label == "PNG clear":
            assert errors == (0, 0), text
    original = pdf_sample(clean, font)
    (out / "scan-hon-hop.pdf").write_bytes(original)
    token, result, text, elapsed = recognize(session, original, "pdf")
    assert result["textPages"] == [2] and not result["emptyPages"], result
    assert metrics("PDF mixed pages", reference + " " + DIGITAL, text, elapsed) == (0, 0), text
    code, pdf = session.send("/api/ocr/result?format=pdf", token)
    assert code == 200
    (out / "scan-tim-kiem.pdf").write_bytes(pdf)
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert len(doc) == 2
        assert normalized(doc[0].get_text()) == normalized(reference)
        assert normalized(doc[1].get_text()) == DIGITAL
    assert session.send("/api/ocr?kind=image", secrets.token_hex(32), b"bad", "test.png")[0] == 422
    code, _ = session.send("/api/ocr?kind=pdf", token := secrets.token_hex(32), original, "test.pdf")
    assert code == 202 and session.send("/api/ocr", token, method="DELETE")[0] == 200
    assert session.send("/api/ocr/result", token)[0] == 409
    print("PASS: searchable PDF, text page preservation, invalid file, session ownership and cancellation")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
