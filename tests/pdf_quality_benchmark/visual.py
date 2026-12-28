"""Picture-only slide composition against an independently rasterized PDF."""
from contextlib import closing
import io
from statistics import mean

from PIL import Image, ImageChops, ImageStat
import pypdfium2 as pdfium


def compare_picture_slides(source, deck):
    width = 800
    height = round(width * deck.slide_height / deck.slide_width)
    scores = []
    with pdfium.PdfDocument(source) as pdf:
        if len(pdf) != len(deck.slides):
            return {'page_count_correct': False, 'pages': []}
        for index, slide in enumerate(deck.slides):
            with closing(pdf[index]) as page, closing(page.render(scale=1.2)) as bitmap:
                original = bitmap.to_pil().convert('RGB')
            ratio = min(width / original.width, height / original.height)
            original = original.resize((round(original.width * ratio), round(original.height * ratio)))
            expected = Image.new('RGB', (width, height), 'white')
            expected.paste(original, ((width-original.width)//2, (height-original.height)//2))
            actual = Image.new('RGB', (width, height), 'white')
            for shape in slide.shapes:
                if shape.shape_type != 13:
                    continue
                with Image.open(io.BytesIO(shape.image.blob)) as image:
                    size = (max(1, round(shape.width / deck.slide_width * width)),
                            max(1, round(shape.height / deck.slide_height * height)))
                    actual.paste(image.convert('RGB').resize(size),
                                 (round(shape.left / deck.slide_width * width),
                                  round(shape.top / deck.slide_height * height)))
            mae = mean(ImageStat.Stat(ImageChops.difference(expected, actual)).mean) / 255
            a = expected.convert('L').point(lambda p: 255 if p < 190 else 0)
            b = actual.convert('L').point(lambda p: 255 if p < 190 else 0)
            intersection = ImageChops.darker(a, b).histogram()[255]
            union = ImageChops.lighter(a, b).histogram()[255]
            scores.append({'mae': mae, 'ink_iou': intersection / union if union else 1})
    return {'page_count_correct': True, 'pages': scores}
