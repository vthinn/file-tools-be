from pdf_resource_budget import checkpoint as resource_checkpoint
import json
from pathlib import Path
import subprocess
import sys
import unicodedata

if len(sys.argv) == 6 and sys.argv[5] in ('page-v1', 'region-v1'):
    from page_pipeline import main
    main(*sys.argv[1:5], region_mode=sys.argv[5] == 'region-v1')
    sys.exit(0)

import pikepdf
from PIL import Image, ImageOps

source, directory, kind, language = sys.argv[1:]
out = Path(directory)
Image.MAX_IMAGE_PIXELS = 16_000_000


def run(*arguments):
    return subprocess.run(arguments, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout


def pages(path):
    text = run("pdftotext", "-enc", "UTF-8", str(path), "-").decode("utf-8")
    return text.split("\f")[:-1]


try:
    if kind == "image":
        with Image.open(source, formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > Image.MAX_IMAGE_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Ảnh phải có một khung hình và tối đa 16 MP.")
            resource_checkpoint(page=1,pixels=image.width*image.height)
            prepared = ImageOps.exif_transpose(image).convert("RGBA")
            white = Image.new("RGB", prepared.size, "white")
            white.paste(prepared, mask=prepared.getchannel("A"))
            white.save(out / "prepared.png")
        ocr_text = run("tesseract", str(out / "prepared.png"), "stdout", "--dpi", "300", "-l", language, "--psm", "1")
        recognized = [ocr_text.decode("utf-8").replace("\f", "")]
        existing = []
    else:
        with pikepdf.open(source, attempt_recovery=False) as pdf:
            count = len(pdf.pages)
            if not 1 <= count <= 15:
                raise ValueError("Chọn PDF từ 1 đến 15 trang.")
            for page_index,page in enumerate(pdf.pages,1):
                resource_checkpoint(page=page_index)
                x0, y0, x1, y1 = map(float, page.mediabox)
                unit=float(page.obj.get("/UserUnit",1))
                resource_checkpoint(pixels=__import__("math").ceil((x1-x0)*unit*300/72)*__import__("math").ceil((y1-y0)*unit*300/72))
                side = max(x1 - x0, y1 - y0) * unit
                if not 0 < side <= 1000:
                    raise ValueError("Khổ trang PDF vượt giới hạn OCR.")
        original = pages(source)
        existing = [i for i, text in enumerate(original, 1) if text.strip()]
        run("ocrmypdf", "--jobs", "1", "--skip-text", "--output-type", "pdf", "--optimize", "0",
            "--rotate-pages", "--deskew", "--skip-big", "25", "--tesseract-timeout", "45",
            "-l", language, source, str(out / "out.pdf"))
        recognized = pages(out / "out.pdf")
        if len(recognized) != count:
            raise ValueError("Số trang đầu ra không hợp lệ.")

    resource_checkpoint()
    empty = [i for i, text in enumerate(recognized, 1) if not text.strip()]
    if len(empty) == len(recognized):
        raise ValueError("Không tìm thấy chữ rõ. Hãy thử tệp sắc nét hơn.")
    (out / "out.txt").write_text(unicodedata.normalize("NFC", "\n\n".join(text.strip() for text in recognized)) + "\n",
                                encoding="utf-8")
    resource_checkpoint()
    print(json.dumps({"textPages": existing, "emptyPages": empty}))
except Image.DecompressionBombError:
    print(json.dumps({"error": "Ảnh vượt giới hạn 16 MP."}))
except pikepdf.PasswordError:
    print(json.dumps({"error": "Hãy mở khóa PDF trước khi OCR."}))
except ValueError as error:
    print(json.dumps({"error": str(error)}))
except (OSError, pikepdf.PdfError, subprocess.SubprocessError):
    print(json.dumps({"error": "Tệp bị lỗi hoặc không thể OCR. Hãy kiểm tra bản scan."}))
