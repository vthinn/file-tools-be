from pdf_resource_budget import checkpoint as resource_checkpoint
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
    resource_checkpoint(pixels=math.ceil(width*min(300/72,3000/max(width,height)))*math.ceil(height*min(300/72,3000/max(width,height))))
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


def find_structured_grids(gray):
    """Merge only wholly absent internal segments inside a closed rectangular grid."""
    from structure import cover
    ink=mask(gray);h,w=ink.shape
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(max(30,w//30),1)))
    vertical=cv2.morphologyEx(ink,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(1,max(24,h//45))))
    combined=cv2.dilate(cv2.bitwise_or(horizontal,vertical),np.ones((3,3),np.uint8))
    _,_,stats,_=cv2.connectedComponentsWithStats(combined,connectivity=8)
    candidates=sorted(((int(x),int(y),int(width),int(height)) for x,y,width,height,_ in stats[1:] if width>=w*.12 and height>=h*.035),key=lambda b:(b[1],b[0]))
    for x,y,width,height in candidates:
        # A separator may be present in just one row or column because adjacent cells merge.
        xs=[x+p for p in centers(np.count_nonzero(vertical[y:y+height,x:x+width],axis=0),20)]
        ys=[y+p for p in centers(np.count_nonzero(horizontal[y:y+height,x:x+width],axis=1),30)]
        if len(xs)<3 or len(ys)<3 or min(np.diff(xs))<30 or min(np.diff(ys))<20:
            yield None;continue
        rows,cols=len(ys)-1,len(xs)-1
        if rows*cols>MAX_CELLS:raise ValueError('Tối đa 120 ô mỗi lượt OCR. Hãy chọn ít trang hơn.')
        def edge(image,fixed,start,end,horizontal_edge):
            strip=image[fixed-3:fixed+4,start+6:end-6] if horizontal_edge else image[start+6:end-6,fixed-3:fixed+4]
            coverage=np.count_nonzero(strip.any(axis=0 if horizontal_edge else 1))/max(1,end-start-12)
            raw=ink[fixed-2:fixed+3,start+6:end-6] if horizontal_edge else ink[start+6:end-6,fixed-2:fixed+3]
            raw_coverage=np.count_nonzero(raw.any(axis=0 if horizontal_edge else 1))/max(1,end-start-12)
            return 1 if coverage>=.90 else 0 if raw_coverage<=.05 else -1
        hs=[[edge(horizontal,yy,left,right,True) for left,right in zip(xs,xs[1:])] for yy in ys]
        vs=[[edge(vertical,xx,top,bottom,False) for xx in xs] for top,bottom in zip(ys,ys[1:])]
        if any(v<0 for line in hs+vs for v in line) or not all(hs[0]+hs[-1]+[v for line in vs for v in (line[0],line[-1])]):
            yield None;continue
        remaining={(r,c) for r in range(rows) for c in range(cols)};rectangles=[];valid=True
        while remaining:
            seed=min(remaining);group={seed};pending=[seed]
            while pending:
                r,c=pending.pop()
                adjacent=[]
                if r>0 and not hs[r][c]:adjacent.append((r-1,c))
                if r+1<rows and not hs[r+1][c]:adjacent.append((r+1,c))
                if c>0 and not vs[r][c]:adjacent.append((r,c-1))
                if c+1<cols and not vs[r][c+1]:adjacent.append((r,c+1))
                for cell in adjacent:
                    if cell not in group:group.add(cell);pending.append(cell)
            r1=min(r for r,c in group);r2=max(r for r,c in group)+1
            c1=min(c for r,c in group);c2=max(c for r,c in group)+1
            # Rectangular component alone is insufficient: every internal segment must be absent.
            if len(group)!=(r2-r1)*(c2-c1) or any(hs[r][c] for r in range(r1+1,r2) for c in range(c1,c2)) or any(vs[r][c] for r in range(r1,r2) for c in range(c1+1,c2)):
                valid=False;break
            rectangles.append((r1,c1,r2,c2));remaining-=group
        if valid:
            cover(rows,cols,rectangles)
            yield xs,ys,rectangles
        else:yield None


def recognize_cell(gray, language, structured=False):
    ink = mask(gray)
    ink_count = int(np.count_nonzero(ink))
    if ink_count < 7:
        return "", None
    # Crop whitespace, then add a clean border so residual grid edges are excluded.
    x, y, width, height = cv2.boundingRect(ink)
    cropped = cv2.copyMakeBorder(gray[y:y+height, x:x+width], 12, 12, 14, 14, cv2.BORDER_CONSTANT, value=255)
    if structured:
        # Small diacritics benefit from extra sampling; cap dimensions and keep one OCR call per cell.
        scale = min(2, 3000 / max(cropped.shape))
        if scale > 1:cropped = cv2.resize(cropped, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    ok, encoded = cv2.imencode(".png", cropped)
    if not ok:
        raise ValueError("Không thể chuẩn bị ảnh ô bảng.")
    result = subprocess.run(["tesseract", "stdin", "stdout", "--dpi", "300", "-l", language, "--psm", "6" if structured else "7", "tsv"],
                            input=encoded.tobytes(), capture_output=True, check=True, timeout=3)
    words = []
    for word in csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if word.get("level") == "5" and (word.get("text") or "").strip():
            words.append(((int(word["block_num"]),int(word["par_num"]),int(word["line_num"])), int(word["left"]), word["text"].strip(), float(word["conf"])))
    if not words:
        return "", 0
    lines = {}
    for line,left,text,_ in sorted(words):lines.setdefault(line,[]).append(text)
    text = "\n".join(" ".join(parts) for parts in lines.values()) if structured else " ".join(word[2] for word in sorted(words,key=lambda word:(word[1],word[2],word[3])))
    return unicodedata.normalize("NFC", text), round(min(word[3] for word in words))


def convert(source, target, page_range, language="vie", version=None):
    if version == "data-v1":
        from data import convert_scan
        return convert_scan(source,target,page_range,language)
    if version not in (None,"structured-v1"):raise ValueError("Unsupported XLSX processing version")
    structured=version=="structured-v1"
    book = Workbook()
    index = book.active
    index.title = "Nguồn"
    index.append(["Sheet", "Trang PDF", "Bảng trên trang", "Số hàng", "Số cột"])
    review = book.create_sheet("Cần rà soát")
    review.append(["Sheet", "Ô", "Trang PDF", "Độ tin cậy OCR (%)"])
    index.column_dimensions["A"].width = review.column_dimensions["A"].width = 24
    review.column_dimensions["D"].width = 26
    tables = skipped = checked = cell_count = merged = multiline = 0
    with pdfium.PdfDocument(source) as pdf:
        selected = select_pages(page_range, len(pdf))
        if len(selected) > MAX_PAGES:
            raise ValueError("Chọn tối đa 6 trang scan mỗi lượt.")
        for number in selected:
            resource_checkpoint(page=number)
            with closing(pdf[number-1]) as page:
                gray = render(page)
            for ordinal, grid in enumerate(find_structured_grids(gray) if structured else find_grids(gray), 1):
                if grid is None:
                    skipped += 1
                    continue
                xs, ys, rectangles = grid if structured else (*grid, [(r,c,r+1,c+1) for r in range(len(grid[1])-1) for c in range(len(grid[0])-1)])
                count = (len(xs)-1) * (len(ys)-1)
                resource_checkpoint(cells=count)
                cell_count += count
                if cell_count > MAX_CELLS:
                    raise ValueError("Tối đa 120 ô mỗi lượt OCR. Hãy chọn ít trang hơn.")
                readings = []
                for r1,c1,r2,c2 in rectangles:
                    top,bottom,left,right=ys[r1],ys[r2],xs[c1],xs[c2]
                    margin = min(7, max(4, min(bottom-top, right-left)//12))
                    text, confidence = recognize_cell(gray[top+margin:bottom-margin, left+margin:right-margin], language, structured)
                    readings.append((r1+1,c1+1,text,confidence))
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
                if structured:
                    # Materialize blank grid positions before merging; they carry structural meaning.
                    for r in range(1,len(ys)):
                        for c in range(1,len(xs)):
                            if sheet.cell(r,c).value is None:put_text(sheet,r,c,'')
                    for r1,c1,r2,c2 in rectangles:
                        if r2-r1>1 or c2-c1>1:
                            sheet.merge_cells(start_row=r1+1,start_column=c1+1,end_row=r2,end_column=c2)
                            merged+=1
                    multiline+=sum('\n' in text for _,_,text,_ in readings)
                index.append([name, number, ordinal, len(ys)-1, len(xs)-1])
                tables += 1
    if not tables:
        raise ValueError("Không nhận dạng được bảng có đường kẻ rõ. Hãy thử bản scan rõ hơn hoặc dùng OCR sang TXT.")
    resource_checkpoint()
    book.save(target)
    resource_checkpoint()
    return {"tables": tables, "skipped": skipped, "review": checked, **({"borderlessTables":0,"mergedCells":merged,"multilineCells":multiline} if structured else {})}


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
