from pdf_resource_budget import checkpoint as resource_checkpoint
from contextlib import closing
import io
import json
import math
import sys

import pypdfium2 as pdfium
from pptx import Presentation
from pptx.util import Inches

LAYOUTS = {"wide": (13.333333, 7.5), "standard": (10, 7.5), "portrait": (7.5, 10)}


def convert(source, target, layout):
    deck = Presentation()
    width, height = map(Inches, LAYOUTS[layout])
    deck.slide_width, deck.slide_height = width, height
    remaining = 40_000_000
    with pdfium.PdfDocument(source) as document:
        count = len(document)
        if not 1 <= count <= 30:
            raise ValueError("Chọn PDF từ 1 đến 30 trang.")
        for index in range(count):
            resource_checkpoint(page=index+1)
            with closing(document[index]) as page:
                page_width, page_height = page.get_size()
                if not all(math.isfinite(side) and side > 0 for side in (page_width, page_height)):
                    raise ValueError("Kích thước trang PDF không hợp lệ.")
                scale = min(160 / 72, 2200 / max(page_width, page_height))
                resource_checkpoint(pixels=math.ceil(page_width*scale)*math.ceil(page_height*scale))
                with closing(page.render(scale=scale)) as bitmap:
                    with bitmap.to_pil() as image, io.BytesIO() as data:
                        image.convert("RGB").save(data, format="PNG")
                        remaining -= data.tell()
                        if remaining < 0:
                            raise ValueError("Ảnh trong bản trình chiếu vượt 40 MB. Hãy chia nhỏ PDF.")
                        ratio = min(width / page_width, height / page_height)
                        w, h = round(page_width * ratio), round(page_height * ratio)
                        if not w or not h:
                            raise ValueError("Tỷ lệ trang PDF không được hỗ trợ.")
                        slide = deck.slides.add_slide(deck.slide_layouts[6])
                        data.seek(0)
                        slide.shapes.add_picture(data, (width-w)//2, (height-h)//2, width=w, height=h)
        resource_checkpoint()
        deck.save(target)
        resource_checkpoint()
        return count


if __name__ == "__main__":
    try:
        print(json.dumps({"slides": convert(*sys.argv[1:])}))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
    except pdfium.PdfiumError:
        print(json.dumps({"error": "Không mở được PDF. Hãy kiểm tra tệp hoặc gỡ mật khẩu."}))
