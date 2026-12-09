"""Validate actual qpdf output and ownership through an isolated local beta stack."""

import io
import json
import secrets
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pymupdf
from PIL import Image
from job_session import JobSession

PASSWORD = "Mật khẩu thử nghiệm 2026"


def fixture():
    image = Image.new("RGB", (600, 400), "#21826d")
    data = io.BytesIO()
    image.save(data, format="PNG")
    with pymupdf.open() as pdf:
        for i in range(2):
            page = pdf.new_page()
            page.insert_text((36, 40), f"Ho so ABC - Trang {i + 1}", fontsize=14)
            page.insert_image(pymupdf.Rect(36, 80, 420, 340), stream=data.getvalue())
        return pdf.tobytes(deflate=False, garbage=0)


def send(session, operation, pdf, key, password=None):
    headers = {"Cookie": session.cookie, "X-Job-Token": key, "X-File-Name": "ho-so.pdf"}
    if password is None:
        headers["Content-Type"] = "application/pdf"
        body = pdf
    else:
        marker = "test-" + secrets.token_hex(12)
        headers["Content-Type"] = f"multipart/form-data; boundary={marker}"
        body = (f"--{marker}\r\nContent-Disposition: form-data; name=\"password\"\r\n\r\n{password}\r\n"
                f"--{marker}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"ho-so.pdf\"\r\n"
                "Content-Type: application/pdf\r\n\r\n").encode() + pdf + f"\r\n--{marker}--\r\n".encode()
    request = Request(session.base + "/api/pdf?operation=" + operation, body, headers)
    try:
        with urlopen(request, timeout=20) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def convert(session, operation, pdf, password=None, expected="ready"):
    key = secrets.token_hex(32)
    code, body = send(session, operation, pdf, key, password)
    assert code == 202, (code, body[:300])
    stranger = JobSession(session.base)
    assert stranger.send("/api/pdf", key)[0] == 404
    assert stranger.send("/api/pdf/result", key)[0] == 404
    for _ in range(100):
        code, body = session.send("/api/pdf", key)
        assert code == 200, (code, body[:300])
        status = json.loads(body)
        if status["state"] not in ("queued", "running"):
            assert status["state"] == expected, status
            if expected != "ready":
                assert session.send("/api/pdf/result", key)[0] == 409
                return status
            code, output = session.send("/api/pdf/result", key)
            assert code == 200, (code, output[:300])
            assert status["result"]["inputBytes"] == len(pdf)
            assert status["result"]["outputBytes"] == len(output)
            return output
        time.sleep(0.25)
    raise AssertionError("PDF worker timed out")


def assert_same(source, converted):
    with pymupdf.open(stream=source, filetype="pdf") as before, pymupdf.open(stream=converted, filetype="pdf") as after:
        assert len(before) == len(after) == 2
        for old, new in zip(before, after):
            assert old.rect == new.rect
            assert old.get_text() == new.get_text()
            assert old.get_pixmap().samples == new.get_pixmap().samples


def main(base, out, compress_only):
    out.mkdir(parents=True, exist_ok=True)
    session = JobSession(base)
    source = fixture()
    compressed = convert(session, "compress", source)
    assert len(compressed) < len(source) // 2, (len(compressed), len(source))
    assert_same(source, compressed)
    already = convert(session, "compress", compressed)
    assert len(already) <= len(compressed)
    assert_same(compressed, already)
    print(f"PASS compress: {len(source):,} → {len(compressed):,} bytes, identical rendered pixels and text, reapplied compression does not grow file.")
    (out / "ho-so-goc.pdf").write_bytes(source)
    (out / "ho-so-da-nen.pdf").write_bytes(compressed)
    if compress_only:
        return
    protected = convert(session, "protect", source, PASSWORD)
    with pymupdf.open(stream=protected, filetype="pdf") as pdf:
        assert pdf.needs_pass and not pdf.authenticate("sai-mat-khau")
        assert pdf.authenticate(PASSWORD) and len(pdf) == 2
        assert "AES" in str(pdf.metadata.get("encryption"))
    failed = convert(session, "unlock", protected, "sai-mat-khau", "failed")
    assert failed["error"] and "mật khẩu" in failed["error"].lower()
    unlocked = convert(session, "unlock", protected, PASSWORD)
    assert_same(source, unlocked)
    with pymupdf.open(stream=unlocked, filetype="pdf") as pdf:
        assert not pdf.needs_pass and not pdf.is_encrypted
    assert send(session, "protect", source, secrets.token_hex(32), "dòng 1\ndòng 2")[0] == 400
    assert send(session, "compress", b"fake PDF", secrets.token_hex(32))[0] == 422
    status = convert(session, "unlock", source, PASSWORD, "failed")
    assert "mã hóa" in status["error"]
    (out / "ho-so-da-go-mat-khau.pdf").write_bytes(unlocked)
    print("PASS Protect/Unlock: AES-256, password with Vietnamese accents, wrong password, password removed, invalid PDF and cross-session access denied.")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), "--compress-only" in sys.argv)
