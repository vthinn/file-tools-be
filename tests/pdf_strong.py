"""Compare both compression presets on a reproducible 300 dpi Vietnamese scan."""

import io
import math
import secrets
import subprocess
import sys
import unicodedata
from pathlib import Path

import pymupdf
import zxingcpp
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

from pdf_security import convert, send
from job_session import JobSession

LINES = ["Hồ sơ đăng ký sử dụng dịch vụ", "Địa chỉ thường trú và số điện thoại", "Người nộp hồ sơ chịu trách nhiệm"]
CODES = {"HOSO-VN-2026": zxingcpp.QRCode, "123456789012": zxingcpp.Code128}


def scan(font_path):
    font = pymupdf.Font(fontfile=str(font_path))
    with pymupdf.open() as pdf:
        for index in range(2):
            image = Image.new("RGB", (2480, 3508), "#f9f7f0")
            draw = ImageDraw.Draw(image)
            for row, line in enumerate(LINES):
                draw.text((150, 140 + row * 95), line, font=ImageFont.truetype(font_path, 33), fill="#282828")
            photo = Image.effect_noise((1370, 1000), 22).convert("RGB")
            sky = Image.new("RGB", photo.size)
            shapes = ImageDraw.Draw(sky)
            shapes.rectangle((0, 0, 1370, 999), fill="#4a97cc")
            shapes.ellipse((870, 90, 1090, 310), fill="#ffe17a")
            shapes.polygon([(0, 800), (530, 180), (920, 820), (1369, 420), (1369, 999), (0, 999)], fill="#368354")
            image.paste(Image.blend(sky, photo, 0.28), (150, 490))
            for offset, (value, kind) in enumerate(CODES.items()):
                code = zxingcpp.create_barcode(value, kind)
                symbol = Image.fromarray(zxingcpp.write_barcode_to_image(code, scale=9))
                image.paste(symbol, (150, 1630 + offset * 450))
            data = io.BytesIO()
            image.save(data, format="JPEG", quality=97)
            page = pdf.new_page(width=595, height=842)
            page.insert_image(page.rect, stream=data.getvalue())
            if index:
                page.insert_font(fontname="ScanText", fontbuffer=font.buffer)
                page.insert_text((36, 45), LINES[0], fontname="ScanText", fontsize=8, render_mode=3)
        pdf.subset_fonts()
        return pdf.tobytes(garbage=4, deflate=True)


def read_scan(path, out, name):
    with pymupdf.open(path) as pdf:
        assert len(pdf) == 2 and all(tuple(p.rect) == (0, 0, 595, 842) for p in pdf)
        assert not pdf[0].get_text().strip()
        assert pdf[1].get_text().strip() == LINES[0]
        page = pdf[0]
        rendered = page.get_pixmap(dpi=300)
        image = Image.frombytes("RGB", (rendered.width, rendered.height), rendered.samples)
        assert set(CODES) <= {code.text for code in zxingcpp.read_barcodes(image)}
        crop = image.crop((125, 115, 1200, 410))
        crop_path = out / f"{name}-chu.png"
        crop.save(crop_path)
        ocr = subprocess.check_output(["tesseract", str(crop_path), "stdout", "-l", "vie", "--psm", "6"], text=True)
        assert unicodedata.normalize("NFC", " ".join(ocr.split())) == " ".join(LINES), (name, ocr)
        image.crop((650, 650, 1390, 1150)).save(out / f"{name}-anh.png")
        image_width = max(entry[2] for entry in page.get_images())
        return image, image_width


def main(base, out, font):
    out.mkdir(parents=True, exist_ok=True)
    session = JobSession(base)
    source = scan(font)
    keep = convert(session, "compress&preset=quality", source)
    strong = convert(session, "compress&preset=strong", source)
    assert len(strong) < len(keep) * 0.6, (len(keep), len(strong))
    assert convert(session, "compress&preset=strong", strong) == strong
    key = secrets.token_hex(32)
    assert send(session, "compress&preset=quality", source, key)[0] == 202
    assert send(session, "compress&preset=strong", source, key)[0] == 409
    for preset in ("unknown", "strong&preset=quality"):
        assert send(session, f"compress&preset={preset}", source, secrets.token_hex(32))[0] == 400
    results = {}
    for name, data in (("goc", source), ("giu-chat-luong", keep), ("nen-manh", strong)):
        path = out / f"{name}.pdf"
        path.write_bytes(data)
        results[name] = read_scan(path, out, name)
    assert results["goc"][0].tobytes() == results["giu-chat-luong"][0].tobytes()
    assert results["nen-manh"][1] < results["giu-chat-luong"][1]
    print(f"PDF bytes: original={len(source):,}, quality={len(keep):,}, strong={len(strong):,}")
    print(f"Scan widths: quality={results['giu-chat-luong'][1]}, strong={results['nen-manh'][1]} px")
    with Image.open(out / "giu-chat-luong-anh.png") as before, Image.open(out / "nen-manh-anh.png") as after:
        difference = ImageChops.difference(before, after)
        mse = sum(value ** 2 for value in ImageStat.Stat(difference).rms) / 3
        psnr = math.inf if mse == 0 else 10 * math.log10(255 ** 2 / mse)
        assert psnr >= 28, psnr
        print(f"Illustration crop PSNR: {psnr:.1f} dB")
        comparison = Image.new("RGB", (before.width * 2, before.height + 34), "white")
        comparison.paste(before, (0, 34))
        comparison.paste(after, (before.width, 34))
        draw = ImageDraw.Draw(comparison)
        label_font = ImageFont.truetype(font, 21)
        draw.text((10, 3), "Giữ chất lượng", font=label_font, fill="black")
        draw.text((before.width + 10, 3), "Nén mạnh", font=label_font, fill="black")
        comparison.save(out / "so-sanh-anh.png")
    print("PASS: geometry, searchable Vietnamese, exact OCR, QR and Code128")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
