"""Deterministic synthetic Vietnamese PDF corpus with manually authored answers.

Coordinates are PDF points in the visible page, origin top-left. Each family
belongs to exactly one split. build() writes only generated material beneath root.
"""

import hashlib
import io
import json
import re
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont
import pypdfium2 as pdfium
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


WIDTH, HEIGHT = 600, 800
FONT = "MediaKitCorpus"
DEFAULT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _canvas(path, crop=False):
    canvas = Canvas(str(path), pagesize=(WIDTH, HEIGHT), invariant=1,
                    pageCompression=1)
    canvas.setTitle("MediaKit synthetic PDF quality corpus")
    canvas.setAuthor("MediaKit synthetic fixtures")
    if crop:
        canvas.setCropBox((0, 0, WIDTH, 720))
    return canvas


def _region(text, bbox, kind="text", ocr=False):
    return {"text": text, "bbox": bbox, "kind": kind, "ocr": ocr}


def _text(canvas, value, x, top, size=12, invisible=False):
    obj = canvas.beginText(x, HEIGHT - top - size)
    obj.setFont(FONT, size)
    if invisible:
        obj.setTextRenderMode(3)
    obj.textOut(value)
    canvas.drawText(obj)
    return _region(value, [x, top, x + pdfmetrics.stringWidth(value, FONT, size), top + size * 1.3])


def _table(canvas, rows, top=170, ruled=True, xs=(50, 180, 390, 550), row_height=31):
    bottom = top + row_height * len(rows)
    if ruled:
        canvas.setLineWidth(.6)
        for x in xs:
            canvas.line(x, HEIGHT-top, x, HEIGHT-bottom)
        for row in range(len(rows)+1):
            y = HEIGHT - top - row * row_height
            canvas.line(xs[0], y, xs[-1], y)
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            _text(canvas, value, xs[column]+6, top+row*row_height+7, 10)
    return _region("\n".join(" ".join(row) for row in rows),
                   [xs[0], top, xs[-1], bottom], "table")


def _page(kind, regions, tables=None, ocr=False, **extra):
    for order, region in enumerate(regions):
        region["order"] = order
    return {"kind": kind, "text": "\n".join(region["text"] for region in regions
                                                if region["text"]),
            "ocr": ocr, "regions": regions, "tables": tables or [],
            "width": WIDTH, "height": HEIGHT, **extra}


def _native(path, title, lines, rows=None, ruled=True, crop=False):
    canvas = _canvas(path, crop)
    regions = [_text(canvas, title, 50, 42, 19)]
    for i, line in enumerate(lines):
        regions.append(_text(canvas, line, 50, 86+i*22))
    if rows:
        regions.append(_table(canvas, rows, ruled=ruled))
    canvas.showPage()
    canvas.save()
    page = _page("native_text", regions, [rows] if rows else [])
    if rows:
        page["tables_meta"] = [{"bbox": regions[-1]["bbox"], "rows": rows}]
    if crop:
        # ReportLab writes CropBox [0, 0, 600, 720]. Top-origin visible frame
        # therefore starts 80 points below MediaBox's top edge.
        for region in regions:
            region["bbox"][1] -= 80
            region["bbox"][3] -= 80
        page["height"] = 720
    return page


def _raster(path, scale=3.2):
    with pdfium.PdfDocument(path) as document:
        bitmap = document[0].render(scale=scale)
        try:
            return bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()


def _image_page(path, source, answer, degraded=False, old_layer=False):
    image = _raster(source, 2.3 if degraded else 3.2)
    if degraded:
        image = image.rotate(1.2, resample=Image.Resampling.BICUBIC,
                             fillcolor="white")
        image = ImageEnhance.Contrast(image).enhance(.58).filter(ImageFilter.GaussianBlur(.6))
    canvas = _canvas(path)
    canvas.drawImage(ImageReader(image), 0, 0, WIDTH, HEIGHT)
    if old_layer:
        for region in answer["regions"]:
            _text(canvas, region["text"], region["bbox"][0], region["bbox"][1],
                  12, invisible=True)
    canvas.showPage()
    canvas.save()
    image.close()
    result = json.loads(json.dumps(answer, ensure_ascii=False))
    result["ocr"] = not old_layer
    result["kind"] = "existing_ocr" if old_layer else "scan_degraded" if degraded else "scan"
    for region in result["regions"]:
        region["ocr"] = not old_layer
    if degraded:
        # Rotation is an input challenge. These authored content regions are
        # approximate after raster rotation, not exact OCR localization boxes.
        result["region_geometry"] = "approximate_after_rotation"
    return result


def build(root, font=DEFAULT_FONT):
    """Write fixtures and answers. Return JSON-serializable document entries."""
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(TTFont(FONT, str(font)))
    documents = []

    def record(name, split, family, pages):
        path = root / (name + ".pdf")
        documents.append({"id": name, "split": split, "family": family,
                          "path": str(path),
                          "provenance": "synthetic", "pages": pages})

    rows = [["Mã hồ sơ", "Hạng mục", "Số tiền"],
            ["0012", "Tiếp nhận hồ sơ", "1.250.000,50"],
            ["0045", "Đối chiếu giấy tờ", "920.000"],
            ["0071", "Bổ sung bản sao", "75.000"]]
    page = _native(root/"ruled.pdf", "Bảng kê tiếp nhận", ["Nguyễn Thị Hồng - Đà Nẵng"], rows)
    record("ruled", "dev", "administrative_grid", [page])

    page = _native(root/"borderless.pdf", "Báo cáo chi phí", ["Kỳ báo cáo tháng mười hai"], rows, False)
    record("borderless", "dev", "financial_alignment", [page])

    canvas = _canvas(root/"columns_prose.pdf")
    regions = [_text(canvas, "Hướng dẫn nộp hồ sơ", 50, 42, 19)]
    for x, lines in [(50, ["Chuẩn bị bản gốc.", "Kiểm tra chữ ký.", "Giữ lại phiếu hẹn."]),
                     (320, ["Theo dõi kết quả.", "Nhận thông báo mới.", "Liên hệ khi cần thiết."])]:
        for i, line in enumerate(lines):
            regions.append(_text(canvas, line, x, 105+i*29))
    canvas.showPage(); canvas.save()
    record("columns_prose", "dev", "two_column_prose", [_page("multi_column", regions)])

    with tempfile.TemporaryDirectory() as temporary:
        tmp = Path(temporary)
        clear = _native(tmp/"clear.pdf", "Thông báo trả kết quả", [
            "Nguyễn Văn Bình nhận giấy tờ ở Huế.", "Ngày hẹn là 24/12/2026."])
        page = _image_page(root/"scan_clear.pdf", tmp/"clear.pdf", clear)
        record("scan_clear", "dev", "notice_scan", [page])

        degraded = _native(tmp/"degraded.pdf", "Phiếu chuyển tài liệu", [
            "Trần Thị Thu đã kiểm tra bản sao.", "Gửi tài liệu đến thành phố Đà Nẵng."])
        page = _image_page(root/"scan_degraded.pdf", tmp/"degraded.pdf", degraded, True)
        record("scan_degraded", "holdout", "transfer_scan", [page])

        archived = _native(tmp/"archive.pdf", "Biên nhận lưu trữ", [
            "Tài liệu đã có lớp chữ tìm kiếm.", "Bảo toàn tiếng Việt và mã 000718."])
        page = _image_page(root/"existing_ocr.pdf", tmp/"archive.pdf", archived, old_layer=True)
        record("existing_ocr", "dev", "archival_search_layer", [page])

        # Only the table area is rasterized. The title and footer stay native.
        _native(tmp/"table.pdf", "", [], rows)
        image = _raster(tmp/"table.pdf")
        bbox = [50, 170, 550, 294]
        scale = image.width / WIDTH
        cropped = image.crop(tuple(round(value*scale) for value in bbox))
        canvas = _canvas(root/"mixed_region.pdf")
        regions = [_text(canvas, "Tổng hợp chứng từ", 50, 42, 19)]
        canvas.drawImage(ImageReader(cropped), 50, HEIGHT-294, 500, 124)
        regions.append(_region("\n".join(" ".join(row) for row in rows), bbox, "table", True))
        regions.append(_text(canvas, "Kết thúc bảng kê.", 50, 340))
        canvas.showPage(); canvas.save(); cropped.close(); image.close()
        record("mixed_region", "dev", "native_scan_attachment", [
            _page("mixed", regions, [rows], True, tables_meta=[{"bbox": bbox, "rows": rows}])])

        canvas = _canvas(root/"mixed_pages.pdf")
        first = [_text(canvas, "Hợp đồng cung cấp dịch vụ", 50, 55, 18),
                 _text(canvas, "Điều một: phạm vi công việc.", 50, 110)]
        canvas.showPage()
        appendix_canvas = _canvas(tmp/"contract-appendix.pdf")
        appendix_regions = [
            _text(appendix_canvas, "Phụ lục bàn giao", 64, 90, 17),
            _text(appendix_canvas, "Bên nhận: Nguyễn Thị Mai.", 64, 147),
            _text(appendix_canvas, "Địa điểm bàn giao: Quảng Ngãi.", 64, 180),
            _text(appendix_canvas, "Mã phụ lục 004218. Tổng số kiện: 07.", 64, 213),
            _text(appendix_canvas, "Ký nhận sau khi kiểm đếm.", 64, 266),
            _text(appendix_canvas, "Trang phụ lục", 380, 730, 10),
        ]
        appendix_canvas.showPage(); appendix_canvas.save()
        image = _raster(tmp/"contract-appendix.pdf")
        canvas.drawImage(ImageReader(image), 0, 0, WIDTH, HEIGHT)
        canvas.showPage(); canvas.save(); image.close()
        second = _page("scan", appendix_regions, ocr=True)
        for region in second["regions"]: region["ocr"] = True
        record("mixed_pages", "holdout", "contract_attachment", [_page("native_text", first), second])

    canvas = _canvas(root/"illustration.pdf")
    canvas.setFillColorRGB(.1, .5, .8); canvas.circle(300, 400, 130, stroke=0, fill=1)
    canvas.setFillColorRGB(.9, .5, .2); canvas.rect(70, 150, 100, 200, stroke=0, fill=1)
    canvas.showPage(); canvas.save()
    record("illustration", "dev", "geometric_illustration", [
        _page("illustration", [_region("", [70, 270, 430, 650], "image")])])

    canvas = _canvas(root/"blank.pdf"); canvas.showPage(); canvas.save()
    record("blank", "holdout", "blank_separator", [_page("blank", [])])

    type_rows = [["Mã", "Diễn giải", "Giá trị"],
                 ["00123456", "Số tiền", "1.250.000,50"],
                 ["0901234567", "Ngày", "24/12/2026"],
                 ["123456789012345678", "Tỷ lệ", "12,5%"],
                 ["=1+1", "Ngày chưa rõ", "01/02/03"]]
    page = _native(root/"types.pdf", "Bảng dữ liệu cần bảo toàn", [], type_rows)
    page["expected_types"] = {"A2": "text", "A3": "text", "A4": "text", "A5": "text",
                              "C2": "number", "C3": "date", "C4": "percent", "C5": "text"}
    record("types", "dev", "ambiguous_typed_values", [page])

    canvas = _canvas(root/"continuation.pdf")
    pages = []
    for i, data in enumerate([rows[:2], [rows[0]]+rows[2:]]):
        regions = [_text(canvas, "Danh sách tổng hợp"+ (" - tiếp" if i else ""), 50, 42, 18),
                   _table(canvas, data)]
        pages.append(_page("native_table", regions, [data], tables_meta=[
            {"bbox": regions[-1]["bbox"], "rows": data, "continuation_id": "receipts",
             "repeated_header": i > 0}]))
        canvas.showPage()
    canvas.save()
    record("continuation", "holdout", "continued_register", pages)

    canvas = _canvas(root/"rotated_text.pdf")
    canvas.saveState(); canvas.translate(100, 200); canvas.rotate(90)
    canvas.setFont(FONT, 15); canvas.drawString(0, 0, "Văn bản xoay chín mươi độ")
    canvas.restoreState(); canvas.showPage(); canvas.save()
    length = pdfmetrics.stringWidth("Văn bản xoay chín mươi độ", FONT, 15)
    record("rotated_text", "holdout", "rotated_annotation", [_page("rotated_text", [
        _region("Văn bản xoay chín mươi độ", [85, 600-length, 105, 600])])])

    # CropBox hides the top 80 points. Draw all content below that edge.
    page = _native(root/"cropbox.pdf", "", ["Nội dung trong vùng cắt.",
                  "Mã lưu trữ 000932."], crop=True)
    page["regions"] = [r for r in page["regions"] if r["text"]]
    for i, region in enumerate(page["regions"]): region["order"] = i
    record("cropbox", "dev", "visible_crop_frame", [page])

    page = _native(root/"headings_list.pdf", "Quy trình nhận hồ sơ", [
        "1. Chuẩn bị giấy tờ.", "2. Kiểm tra thông tin.", "3. Nộp hồ sơ đúng hạn."])
    page["regions"][0]["kind"] = "heading"
    for region in page["regions"][1:]: region["kind"] = "list_item"
    record("headings_list", "holdout", "numbered_workflow", [page])

    # Additional independent families. Keep the first fifteen fixture definitions
    # above stable so previous baseline snapshots retain their input checksums.
    canvas = _canvas(root/"independent_tables.pdf")
    pages = []
    for heading, values, identity in [
        ("Kho văn phòng phẩm", [["Mã", "Tên hàng", "Số lượng"],
                               ["010", "Giấy in", "15"], ["020", "Bút bi", "40"]], "office-stock"),
        ("Kho vật tư xây dựng", [["Mã", "Tên hàng", "Số lượng"],
                                 ["010", "Gạch lát", "200"], ["020", "Cát xây", "8"]], "building-stock")]:
        regions = [_text(canvas, heading, 50, 42, 18), _table(canvas, values)]
        pages.append(_page("native_table", regions, [values], tables_meta=[{
            "bbox": regions[-1]["bbox"], "rows": values,
            "continuation_id": identity, "repeated_header": False}]))
        canvas.showPage()
    canvas.save()
    record("independent_tables", "dev", "separate_inventory_registers", pages)

    canvas = _canvas(root/"merged_multiline.pdf")
    regions = [_text(canvas, "Biểu thống kê nhiều cấp", 50, 42, 18)]
    xs, ys = [50, 180, 390, 550], [170, 205, 240, 292, 344]
    # Top header merges columns B and C. All subsequent cells remain distinct.
    for x in (xs[0], xs[1], xs[-1]):
        canvas.line(x, HEIGHT-ys[0], x, HEIGHT-ys[-1])
    canvas.line(xs[2], HEIGHT-ys[1], xs[2], HEIGHT-ys[-1])
    for top in ys:
        canvas.line(xs[0], HEIGHT-top, xs[-1], HEIGHT-top)
    values = [["Mã hồ sơ", "Chi tiết", ""],
              ["", "Công việc", "Số tiền"],
              ["00031", "Đối chiếu\nbản chính", "150.000"],
              ["00032", "Bổ sung\nbản dịch", "250.000"]]
    for row, cells in enumerate(values):
        for column, value in enumerate(cells):
            for line, part in enumerate(value.splitlines()):
                _text(canvas, part, xs[column]+6, ys[row]+7+line*15, 10)
    regions.append(_region("\n".join(" ".join(row) for row in values),
                           [50, 170, 550, 344], "table"))
    canvas.showPage(); canvas.save()
    record("merged_multiline", "holdout", "hierarchical_service_table", [
        _page("merged_table", regions, [values], tables_meta=[{
            "bbox": regions[-1]["bbox"], "rows": values,
            "merged_ranges": ["B1:C1"], "header_rows": [0, 1]}])])

    canvas = _canvas(root/"stamp_overlap.pdf")
    regions = [_text(canvas, "Phiếu xác nhận tiếp nhận", 50, 42, 18),
               _text(canvas, "Hồ sơ đã được kiểm tra và đối chiếu.", 50, 118),
               _text(canvas, "Ngày nhận 24/12/2026. Mã 000126.", 50, 153)]
    stamp = Image.new("RGBA", (810, 420), (255, 255, 255, 0))
    draw = ImageDraw.Draw(stamp)
    draw.ellipse((9, 9, 801, 411), outline=(170, 15, 20, 220), width=9)
    draw.text((405, 210), "ĐÃ TIẾP NHẬN", anchor="mm",
              font=ImageFont.truetype(str(font), 58), fill=(170, 15, 20, 220))
    canvas.drawImage(ImageReader(stamp), 220, HEIGHT-240, 270, 140, mask="auto")
    stamp.close()
    regions.append(_region("ĐÃ TIẾP NHẬN", [220, 100, 490, 240], "stamp", True))
    canvas.showPage(); canvas.save()
    record("stamp_overlap", "holdout", "stamped_acknowledgment", [
        _page("mixed", regions, ocr=True, preservation_regions=[3])])

    with tempfile.TemporaryDirectory() as temporary:
        tmp = Path(temporary)
        shadow_answer = _native(tmp/"shadow-source.pdf", "Giấy đề nghị thanh toán", [
            "Người đề nghị: Lê Thị Ánh.", "Số chứng từ 000480.",
            "Chi phí đi lại: 850.000 đồng.", "Đề nghị kiểm tra và phê duyệt."])
        image = _raster(tmp/"shadow-source.pdf", 2.7)
        gradient = Image.new("L", (image.width, 1))
        gradient.putdata([int(90 + 165*x/(image.width-1)) for x in range(image.width)])
        shadow = gradient.resize(image.size).convert("RGB")
        shaded = ImageChops.multiply(image, shadow)
        canvas = _canvas(root/"shadow_scan.pdf")
        canvas.drawImage(ImageReader(shaded), 0, 0, WIDTH, HEIGHT)
        canvas.showPage(); canvas.save()
        image.close(); gradient.close(); shadow.close(); shaded.close()
        shadow_answer["kind"] = "scan_shadow"; shadow_answer["ocr"] = True
        for region in shadow_answer["regions"]: region["ocr"] = True
        record("shadow_scan", "dev", "shaded_payment_request", [shadow_answer])

        import pikepdf
        damaged_answer = _native(tmp/"font-source.pdf", "Giấy xác nhận thông tin", [
            "Trần Văn Đạt đã nhận đủ giấy tờ.", "Số hồ sơ 000509. Số tiền 3.500.000 đồng."])
        reference = _raster(tmp/"font-source.pdf", 1)
        reference_hash = hashlib.sha256(reference.tobytes()).hexdigest()
        reference.close()
        changed = 0
        with pikepdf.open(tmp/"font-source.pdf") as pdf:
            for _, font_object in pdf.pages[0].Resources.Font.items():
                cmap = font_object.get("/ToUnicode")
                if cmap is None:
                    continue
                original = cmap.read_bytes()
                def damage(match):
                    body = re.sub(rb"(<[0-9A-Fa-f]+>\s*)<[0-9A-Fa-f]+>",
                                  rb"\g<1><003F>", match.group(2))
                    return match.group(1) + body + match.group(3)
                broken = re.sub(rb"(\d+\s+beginbfchar\s*)(.*?)(endbfchar)",
                                damage, original, flags=re.DOTALL)
                if broken != original:
                    font_object.ToUnicode = pikepdf.Stream(pdf, broken)
                    changed += 1
            if not changed:
                raise ValueError("The font corruption fixture did not alter a ToUnicode CMap")
            pdf.save(root/"damaged_tounicode.pdf", static_id=True)
        damaged_answer["kind"] = "damaged_encoding"; damaged_answer["ocr"] = True
        for region in damaged_answer["regions"]: region["ocr"] = True
        damaged_answer["reference_render_sha256"] = reference_hash
        record("damaged_tounicode", "dev", "broken_character_mapping", [damaged_answer])

    # Compute after every PDF has been saved, and reject incomplete files.
    for document in documents:
        data = Path(document["path"]).read_bytes()
        if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
            raise ValueError("Incomplete fixture: " + document["id"])
        document["sha256"] = hashlib.sha256(data).hexdigest()

    # Portable manifest paths are relative. Returned entries are absolute so
    # runners can use a separate working directory without path ambiguity.
    manifest = [{**document, "path": Path(document["path"]).name} for document in documents]
    (root/"manifest.json").write_text(json.dumps({"schema_version": 1,
        "coordinate_frame": "visible-page-top-left-pdf-points",
        "font_sha256": hashlib.sha256(Path(font).read_bytes()).hexdigest(),
        "documents": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    return documents


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", default=DEFAULT_FONT)
    args = parser.parse_args()
    print(json.dumps({"documents": len(build(args.output, args.font))}))
