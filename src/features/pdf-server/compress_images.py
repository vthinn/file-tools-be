"""Downsample eligible scan images without interpreting or rewriting page content."""

import io
import math
import shutil
import sys

import pikepdf
from PIL import Image

TARGET_DPI = 180
Image.MAX_IMAGE_PIXELS = 24_000_000


def supported_colorspace(space):
    if isinstance(space, pikepdf.Array):
        return (len(space) == 2 and space[0] == pikepdf.Name.ICCBased
                and isinstance(space[1], pikepdf.Stream) and space[1].get("/N") in (1, 3))
    return space in (pikepdf.Name.DeviceRGB, pikepdf.Name.DeviceGray)


def compress(source, output):
    with pikepdf.open(source, attempt_recovery=False) as pdf:
        # Use the largest page side so shared or rotated images keep enough pixels.
        page_side = max(
            max(float(box[2]) - float(box[0]), float(box[3]) - float(box[1]))
            * float(page.obj.get("/UserUnit", 1))
            for page in pdf.pages for box in (page.mediabox,)
        )
        limit = max(1, math.ceil(page_side * TARGET_DPI / 72))
        changed = False
        for image in pdf.objects:
            if not isinstance(image, pikepdf.Stream) or image.get("/Subtype") != "/Image":
                continue
            if (not supported_colorspace(image.get("/ColorSpace"))
                    or image.get("/BitsPerComponent") != 8
                    or any(key in image for key in ("/Mask", "/SMask", "/Decode", "/DecodeParms", "/Matte"))
                    or image.get("/SMaskInData", 0) != 0
                    or image.get("/Filter") not in (None, pikepdf.Name.DCTDecode, pikepdf.Name.FlateDecode)):
                continue
            width, height = int(image.Width), int(image.Height)
            if max(width, height) <= limit * 1.2 or width * height > Image.MAX_IMAGE_PIXELS:
                continue
            with pikepdf.PdfImage(image).as_pil_image() as pixels, io.BytesIO() as jpeg:
                if pixels.mode not in ("RGB", "L"):
                    continue
                pixels.thumbnail((limit, limit), Image.Resampling.LANCZOS)
                pixels.save(jpeg, format="JPEG", quality=86, subsampling=0, optimize=True)
                if jpeg.tell() >= image.Length:
                    continue
                image.write(jpeg.getvalue(), filter=pikepdf.Name.DCTDecode)
                image.Width, image.Height = pixels.size
                changed = True
        if changed:
            pdf.save(output, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        else:
            shutil.copyfile(source, output)


if __name__ == "__main__":
    compress(*sys.argv[1:])
