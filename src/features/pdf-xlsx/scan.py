import csv
import io
import json
import math
import subprocess
import sys
import unicodedata
from contextlib import closing

import cv2
import numpy as np
import pypdfium2 as pdfium
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

from convert import put_text, select_pages

MAX_PAGES = 6
MAX_CELLS = 120
LOW_CONFIDENCE = 80


def render(page):
    width, height = page.get_size()
    if not all(math.isfinite(value) and 1 <= value <= 2400 for value in (width, height)):
        raise ValueError("Khổ trang không phù hợp cho OCR bảng.")
    with closing(page.render(scale=min(300 / 72, 3000 / max(width, height)))) as bitmap:
        with bitmap.to_pil() as image:
            gray = np.array(image.convert("L"))
    return deskew(gray)


def mask(gray):
    return cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]


def deskew(gray):
    lines = cv2.HoughLinesP(mask(gray), 1, np.pi / 1800, 85, minLineLength=gray.shape[1] // 5, maxLineGap=20)
    if lines is None:
        return gray
    angles = [math.degrees(math.atan2(y2-y1, x2-x1)) for x1, y1, x2, y2 in lines[:, 0]
              if x2 - x1 >= gray.shape[1] // 5 and abs(y2-y1) <= (x2-x1) * .085]
    if not angles:
        return gray
    angle = float(np.median(angles))
    if abs(angle) < .15:
        return gray
    height, width = gray.shape
    return cv2.warpAffine(gray, cv2.getRotationMatrix2D((width/2, height/2), angle, 1),
                          (width, height), borderValue=255)


def centers(projection, threshold):
    indices = np.flatnonzero(projection >= threshold)
    if not indices.size:
        return []
    return [int(np.mean(group)) for group in np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)]


def find_grids(gray):
    ink = mask(gray)
    h, w = ink.shape
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, w//30), 1)))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(24, h//45))))
    combined = cv2.dilate(cv2.bitwise_or(horizontal, vertical), np.ones((3, 3), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(combined, connectivity=8)
    candidates = sorted(((int(x), int(y), int(width), int(height)) for x, y, width, height, _ in stats[1:]
                         if width >= w * .12 and height >= h * .035), key=lambda box: (box[1], box[0]))
    for x, y, width, height in candidates:
        ys = [y + point for point in centers(np.count_nonzero(horizontal[y:y+height, x:x+width], axis=1), width * .72)]
        xs = [x + point for point in centers(np.count_nonzero(vertical[y:y+height, x:x+width], axis=0), height * .72)]
        if len(xs) < 3 or len(ys) < 3 or min(np.diff(xs)) < 30 or min(np.diff(ys)) < 20:
            yield None
            continue
        # Require every edge of every row/column interval. A missing span can change cell assignments.
        has_horizontal = all(np.count_nonzero(horizontal[row-3:row+4, left+3:right-3].any(axis=0))
                             >= (right-left-6) * .85 for row in ys for left, right in zip(xs, xs[1:]))
        has_vertical = all(np.count_nonzero(vertical[top+3:bottom-3, col-3:col+4].any(axis=1))
                           >= (bottom-top-6) * .85 for col in xs for top, bottom in zip(ys, ys[1:]))
        yield (xs, ys) if has_horizontal and has_vertical else None


def recognize_cell(gray, language):
    ink = mask(gray)
    ink_count = int(np.count_nonzero(ink))
    if ink_count < 7:
        return "", None
    # Crop whitespace, then add a clean border so residual grid edges are excluded.
    x, y, width, height = cv2.boundingRect(ink)
    cropped = cv2.copyMakeBorder(gray[y:y+height, x:x+width], 12, 12, 14, 14, cv2.BORDER_CONSTANT, value=255)
    ok, encoded = cv2.imencode(".png", cropped)
    if not ok:
        raise ValueError("Không thể chuẩn bị ảnh ô bảng.")
    result = subprocess.run(["tesseract", "stdin", "stdout", "--dpi", "300", "-l", language, "--psm", "7", "tsv"],
                            input=encoded.tobytes(), capture_output=True, check=True, timeout=3)
    words = []
    for word in csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if word.get("level") == "5" and (word.get("text") or "").strip():
            words.append((int(word["left"]), word["text"].strip(), float(word["conf"])))
    if not words:
        return "", 0
    text = " ".join(word[1] for word in sorted(words))
    return unicodedata.normalize("NFC", text), round(min(word[2] for word in words))


def convert(source, target, page_range, language="vie"):
    book = Workbook()
    index = book.active
    index.title = "Nguồn"
    index.append(["Sheet", "Trang PDF", "Bảng trên trang", "Số hàng", "Số cột"])
    review = book.create_sheet("Cần rà soát")
    review.append(["Sheet", "Ô", "Trang PDF", "Độ tin cậy OCR (%)"])
    index.column_dimensions["A"].width = review.column_dimensions["A"].width = 24
    review.column_dimensions["D"].width = 26
    tables = skipped = checked = cell_count = 0
    with pdfium.PdfDocument(source) as pdf:
        selected = select_pages(page_range, len(pdf))
        if len(selected) > MAX_PAGES:
            raise ValueError("Chọn tối đa 6 trang scan mỗi lượt.")
        for number in selected:
            with closing(pdf[number-1]) as page:
                gray = render(page)
            for ordinal, grid in enumerate(find_grids(gray), 1):
                if grid is None:
                    skipped += 1
                    continue
                xs, ys = grid
                count = (len(xs)-1) * (len(ys)-1)
                cell_count += count
                if cell_count > MAX_CELLS:
                    raise ValueError("Tối đa 120 ô mỗi lượt OCR. Hãy chọn ít trang hơn.")
                readings = []
                for row, (top, bottom) in enumerate(zip(ys, ys[1:]), 1):
                    for col, (left, right) in enumerate(zip(xs, xs[1:]), 1):
                        margin = min(7, max(4, min(bottom-top, right-left)//12))
                        text, confidence = recognize_cell(gray[top+margin:bottom-margin, left+margin:right-margin], language)
                        readings.append((row, col, text, confidence))
                if not any(reading[2] for reading in readings):
                    skipped += 1
                    continue
                name = f"Trang {number} - Bảng {ordinal}"
                sheet = book.create_sheet(name)
                for row, col, text, confidence in readings:
                    put_text(sheet, row, col, text)
                    sheet.column_dimensions[get_column_letter(col)].width = 22
                    if confidence is not None and confidence < LOW_CONFIDENCE:
                        cell = sheet.cell(row, col)
                        cell.fill = PatternFill("solid", fgColor="FFF2CC")
                        cell.comment = Comment(f"Trang PDF {number}. Độ tin cậy OCR: {confidence}%.", "Xưởng Tệp")
                        review.append([name, cell.coordinate, number, confidence])
                        checked += 1
                index.append([name, number, ordinal, len(ys)-1, len(xs)-1])
                tables += 1
    if not tables:
        raise ValueError("Không nhận dạng được bảng có đường kẻ rõ. Hãy thử bản scan rõ hơn hoặc dùng OCR sang TXT.")
    book.save(target)
    return {"tables": tables, "skipped": skipped, "review": checked}


if __name__ == "__main__":
    cv2.setNumThreads(1)
    try:
        print(json.dumps(convert(*sys.argv[1:])))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
    except pdfium.PdfiumError:
        print(json.dumps({"error": "Không mở được PDF. Hãy kiểm tra tệp hoặc gỡ mật khẩu."}))
    except subprocess.TimeoutExpired:
        print(json.dumps({"error": "OCR một ô vượt thời gian cho phép. Hãy thử bản scan rõ hơn."}))
