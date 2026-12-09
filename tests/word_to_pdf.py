"""Integration check against a running Xưởng Tệp Docker Compose stack."""

import http.client
import io
import json
import secrets
import sys
import time
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from docx import Document
from docx.shared import Inches
from PIL import Image, ImageDraw
import pymupdf

from job_session import JobSession

TITLE = "Báo cáo thử nghiệm tiếng Việt"
CELLS = (("Hạng mục", "Kết quả"), ("Kiểm tra phông chữ", "Đã hoàn tất"))


def make_fixture():
    doc = Document()
    doc.styles["Normal"].font.name = "DejaVu Sans"
    doc.styles["Title"].font.name = "DejaVu Sans"
    doc.add_paragraph(TITLE, "Title")
    doc.add_paragraph("Chuyển đổi tài liệu có bảng biểu và hình ảnh.")
    table = doc.add_table(rows=2, cols=2)
    table.style = "Table Grid"
    for row, values in zip(table.rows, CELLS):
        for cell, text in zip(row.cells, values):
            cell.text = text
    image = Image.new("RGB", (240, 100), "#124058")
    canvas = ImageDraw.Draw(image)
    canvas.rectangle((16, 16, 76, 84), fill="#ffbe6a")
    canvas.ellipse((112, 16, 180, 84), fill="#8ef0ce")
    picture = io.BytesIO()
    image.save(picture, format="PNG")
    picture.seek(0)
    doc.add_picture(picture, width=Inches(2))
    target = io.BytesIO()
    doc.save(target)
    return target.getvalue()


def request(session, token, payload=None, *, result=False, name="test.docx"):
    return session.send("/api/word/result" if result else "/api/word", token, payload, name)


def verify_pdf(output):
    with pymupdf.open(stream=output, filetype="pdf") as pdf:
        assert len(pdf) == 1, len(pdf)
        page = pdf[0]
        text = unicodedata.normalize("NFC", page.get_text())
        for phrase in (TITLE, "Chuyển đổi tài liệu có bảng biểu và hình ảnh.", *CELLS[0], *CELLS[1]):
            assert phrase in text, text
        assert any(table.row_count == 2 and table.col_count == 2 for table in page.find_tables().tables)
        assert any((image[2], image[3]) == (240, 100) for image in page.get_images())


def main(base, artifact_dir=None):
    session = JobSession(base)
    fixture = make_fixture()
    token = secrets.token_hex(32)
    code, accepted = request(session, token, fixture)
    assert code == 202, accepted
    assert request(session, token, fixture) == (202, accepted), "Duplicate created a new job"
    assert request(session, secrets.token_hex(32), result=True)[0] == 404

    zipped_text = io.BytesIO()
    with zipfile.ZipFile(zipped_text, "w") as archive:
        archive.writestr("dummy.txt", "This is not a Word document.")
    for payload in (b"fake docx", zipped_text.getvalue()):
        code, error = request(session, secrets.token_hex(32), payload)
        assert code == 422, (code, error)
    assert request(session, secrets.token_hex(32), b"")[0] == 400
    assert request(session, secrets.token_hex(32), fixture, name="test.doc")[0] == 400
    parsed = urlsplit(base)
    connection_type = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(parsed.hostname, parsed.port, timeout=10)
    try:
        connection.request("POST", "/api/word", headers={
            "X-Job-Token": secrets.token_hex(32),
            "X-File-Name": "test.docx",
            "Content-Length": "20000001",
            "Connection": "close",
        })
        assert connection.getresponse().status == 413
    finally:
        connection.close()

    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        code, body = request(session, token)
        assert code == 200, body
        state = json.loads(body)["state"]
        if state == "ready":
            break
        assert state in ("queued", "running"), body
        time.sleep(0.5)
    else:
        raise AssertionError("Job did not finish before the test deadline")

    code, output = request(session, token, result=True)
    assert code == 200, output
    verify_pdf(output)
    if artifact_dir:
        path = Path(artifact_dir)
        path.mkdir(parents=True, exist_ok=True)
        (path / "mau-tieng-viet.docx").write_bytes(fixture)
        (path / "mau-tieng-viet.pdf").write_bytes(output)
    print("PASS: Vietnamese text, 2×2 table, embedded image, validation, duplicate upload and download authorization.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3000",
         sys.argv[2] if len(sys.argv) > 2 else None)
