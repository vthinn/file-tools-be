from pdf_resource_budget import checkpoint as resource_checkpoint
"""Conservative region OCR: append invisible Unicode text, never paint pixels."""
from contextlib import closing
import csv
import io
import json
import math
from pathlib import Path
import unicodedata

import pikepdf
from pdf_analysis.layout import intersection, area


def normalized(text):
    return ' '.join(unicodedata.normalize('NFC', text).casefold().split())


def overlap(a, b):
    hit = intersection(a, b)
    return area(hit)/max(1e-9, min(area(a), area(b))) if hit else 0


def matrix(page, width, height, canonical=False):
    media = tuple(map(float, page.mediabox))
    crop = intersection(tuple(map(float, page.cropbox)), media)
    if crop is None or float(page.obj.get('/UserUnit', 1)) != 1:
        raise ValueError('Unsupported region frame')
    l, b, r, t = crop
    rotation = 0 if canonical else int(page.obj.get('/Rotate', 0)) % 360
    if rotation == 0:
        return (1, 0, 0, 1, l, t-height)
    if rotation == 90:
        return (0, 1, -1, 0, l+height, b)
    if rotation == 180:
        return (-1, 0, 0, -1, r, b+height)
    if rotation == 270:
        return (0, -1, 1, 0, r-height, t)
    raise ValueError('Unsupported region rotation')


def reading_text(native, additions, width):
    # Keep image regions atomic so table rows cannot become newspaper columns.
    groups = {}
    for word in native+additions:
        key = word.get('region', 'native')
        groups.setdefault(key, []).append(word)
    blocks = []
    gutters = []
    for key, words in groups.items():
        lines = []
        for word in sorted(words, key=lambda w: (w['bbox'][1], w['bbox'][0])):
            box = word['bbox']
            line = next((line for line in reversed(lines) if abs(line[0]-box[1]) <= 4), None)
            if line is None:
                line = [box[1], []]
                lines.append(line)
            line[1].append(word)
        for top, items in lines:
            items.sort(key=lambda w: w['bbox'][0])
            chunks = [[]]
            for word in items:
                if key == 'native' and chunks[-1] and word['bbox'][0]-chunks[-1][-1]['bbox'][2] > width*.15:
                    gutters.append((chunks[-1][-1]['bbox'][2], word['bbox'][0], top))
                    chunks.append([])
                chunks[-1].append(word)
            for chunk in chunks:
                blocks.append((top, chunk[0]['bbox'][0], max(w['bbox'][2] for w in chunk),
                               max(w['bbox'][3] for w in chunk), ' '.join(w['text'] for w in chunk), key))
    if len(gutters) >= 2:
        from statistics import median
        pivot = median((l+r)/2 for l, r, _ in gutters)
        consistent = [g for g in gutters if g[0] < pivot < g[1]]
        if len(consistent) >= 2:
            start = min(g[2] for g in consistent)
            end = max(b[3] for b in blocks if b[0] in {g[2] for g in consistent})
            end = max([end]+[b[3] for b in blocks if b[5] != 'native' and (b[2] <= pivot or b[1] >= pivot)])
            header = sorted(b for b in blocks if b[0] < start)
            body = [b for b in blocks if start <= b[0] <= end]
            footer = sorted(b for b in blocks if b[0] > end)
            # A region crossing the gutter is an atomic table or figure, not
            # two newspaper columns. Avoid guessing a cut through its rows.
            if not any(b[1] < pivot < b[2] for b in body):
                ordered = header+sorted(b for b in body if b[2] <= pivot)+sorted(b for b in body if b[1] >= pivot)+footer
                return '\n'.join(b[4] for b in ordered)
    return '\n'.join(b[4] for b in sorted(blocks))


def fuse(source, pdf, index, observation, out, language, run, _canonical=False, _visual_source=None):
    """Return merged text, added flag, unresolved flag. Failure leaves page intact."""
    import pdfplumber
    import pypdfium2 as pdfium
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    page = pdf.pages[index]
    if not _canonical and int(page.obj.get('/Rotate', 0)) % 360:
        from pdf_analysis import analyze_pdf
        normalized_source = Path(out)/('unrotated-%s.pdf' % index)
        with pikepdf.open(source) as working:
            working.pages[index].Rotate = 0
            working.save(normalized_source)
        canonical_observation = analyze_pdf(normalized_source, enabled=True, pages=[index+1]).pages[0]
        return fuse(normalized_source, pdf, index, canonical_observation, out, language, run,
                    _canonical=True, _visual_source=source)
    ctm = matrix(page, observation.width, observation.height, canonical=_canonical)
    with pdfplumber.open(source) as original:
        original_page = original.pages[index]
        visible = observation.visible_box
        cropped = original_page.crop(visible)
        table_boxes = [(table.bbox[0]-visible[0], table.bbox[1]-visible[1],
                        table.bbox[2]-visible[0], table.bbox[3]-visible[1])
                       for table in cropped.find_tables()]
        native = [{'text': w['text'], 'bbox': (w['x0']-visible[0], w['top']-visible[1],
                                             w['x1']-visible[0], w['bottom']-visible[1])}
                  for w in cropped.extract_words()]
        for word in native:
            for ordinal, table_box in enumerate(table_boxes):
                if overlap(word['bbox'], table_box) >= .5:
                    word['region'] = 'native-table-%s' % ordinal
                    break
    candidates = [r for r in observation.regions if r.needs_ocr]
    if not candidates:
        return '', False, True
    additions = []
    unresolved = False
    with pdfium.PdfDocument(source) as rendered, closing(rendered[index]) as render_page:
        scale = min(300/72, 4200/max(observation.width, observation.height))
        resource_checkpoint(pixels=math.ceil(observation.width*scale)*math.ceil(observation.height*scale))
        with closing(render_page.render(scale=scale)) as bitmap:
            image = bitmap.to_pil().convert('RGB')
        try:
            sx, sy = image.width/observation.width, image.height/observation.height
            for ordinal, region in enumerate(candidates):
                resource_checkpoint(cells=1)
                x0, y0, x1, y1 = region.bbox
                bounds = (max(0, math.floor(x0*sx)), max(0, math.floor(y0*sy)),
                          min(image.width, math.ceil(x1*sx)), min(image.height, math.ceil(y1*sy)))
                if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
                    unresolved = True
                    continue
                prefix = Path(out)/('region-%s-%s' % (index, ordinal))
                from PIL import Image, ImageOps
                from pdf_analysis.image_probe import _remove_rules
                with image.crop(bounds) as crop, ImageOps.autocontrast(crop.convert('L')) as gray:
                    values = gray.tobytes()
                    mask = bytearray(v < 160 for v in values)
                    before = bytes(mask)
                    _remove_rules(mask, gray.width, gray.height)
                    cleaned = bytes(255 if a and not b else v for a, b, v in zip(before, mask, values))
                    with Image.frombytes('L', gray.size, cleaned) as prepared, ImageOps.expand(prepared, border=12, fill=255) as padded:
                        padded.save(prefix.with_suffix('.png'))
                run('tesseract', str(prefix.with_suffix('.png')), str(prefix),
                    '--dpi', str(round(72*scale)), '-l', language, '--psm', '6', 'tsv')
                words = list(csv.DictReader(io.StringIO(prefix.with_suffix('.tsv').read_text()),
                                            delimiter='\t', quoting=csv.QUOTE_NONE))
                found = False
                for word in words:
                    text = word.get('text', '').strip()
                    if word.get('level') != '5' or not text:
                        continue
                    l, t, w, h = [float(word[k]) for k in ('left', 'top', 'width', 'height')]
                    box = ((bounds[0]+l-12)/sx, (bounds[1]+t-12)/sy,
                           (bounds[0]+l+w-12)/sx, (bounds[1]+t+h-12)/sy)
                    if not all(math.isfinite(v) for v in box) or w <= 0 or h <= 0:
                        unresolved = True
                        continue
                    hits = [other for other in native+additions if overlap(box, other['bbox']) >= .4]
                    if hits:
                        if not any(normalized(text) == normalized(other['text']) for other in hits):
                            unresolved = True
                        continue
                    confidence = float(word['conf'])
                    if not math.isfinite(confidence) or not 70 <= confidence <= 100 or not any(c.isalnum() for c in text):
                        unresolved = True
                        continue
                    additions.append({'text': text, 'bbox': box, 'region': ordinal, 'confidence': confidence})
                    found = True
                if not found:
                    unresolved = True
        finally:
            image.close()
    if not additions:
        return '', False, unresolved
    merged_text = reading_text(native, additions, observation.width)
    pdfmetrics.registerFont(TTFont('MediaKitRegion', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(observation.width, observation.height), invariant=1)
    for word in additions:
        l, t, r, b = word['bbox']
        size = max(1, (b-t)*.9)
        text = canvas.beginText(l, observation.height-b+(b-t)*.15)
        text.setFont('MediaKitRegion', size)
        text.setTextRenderMode(3)
        advance = pdfmetrics.stringWidth(word['text'], 'MediaKitRegion', size)
        text.setHorizScale(100*(r-l)/max(advance, .01))
        text.textOut(word['text'])
        canvas.drawText(text)
    canvas.showPage()
    canvas.save()
    with pikepdf.open(io.BytesIO(buffer.getvalue())) as layer:
        form = pdf.copy_foreign(layer.pages[0].as_form_xobject())
    resources = pikepdf.Dictionary(page.Resources)
    xobjects = pikepdf.Dictionary(resources.get('/XObject', {}))
    name = '/MediaKitRegionText'
    while name in xobjects:
        name += 'X'
    xobjects[name] = form
    resources['/XObject'] = xobjects
    page.obj['/Resources'] = resources
    current = page.obj.get('/Contents')
    streams = list(current) if isinstance(current, pikepdf.Array) else [current] if current is not None else []
    # Start in the page's initial graphics state rather than inheriting the
    # producer's final CTM or unbalanced saves. The form paints no pixels.
    command = 'q '+' '.join(format(v, '.9f') for v in ctm)+' cm '+name+' Do\nQ\n'
    page.obj['/Contents'] = pikepdf.Array([pdf.make_stream(command.encode('ascii'))]+streams)
    check_path = Path(out)/('region-check-%s.pdf' % index)
    with pikepdf.Pdf.new() as check_pdf:
        check_pdf.pages.append(page)
        check_pdf.save(check_path)
    with pdfium.PdfDocument(_visual_source or source) as before, pdfium.PdfDocument(check_path) as after:
        with closing(before[index]) as a, closing(after[0]) as b:
            aw,ah=a.get_size();bw,bh=b.get_size()
            resource_checkpoint(pixels=math.ceil(aw)*math.ceil(ah)+math.ceil(bw)*math.ceil(bh))
            with closing(a.render(scale=1)) as aa, closing(b.render(scale=1)) as bb:
                with aa.to_pil() as im_a, bb.to_pil() as im_b:
                    if im_a.size != im_b.size or im_a.convert('RGB').tobytes() != im_b.convert('RGB').tobytes():
                        raise ValueError('Region overlay changed page appearance')
            with closing(b.get_textpage()) as text_page:
                actual = normalized(text_page.get_text_bounded())
                if any(normalized(word['text']) not in actual for word in additions):
                    raise ValueError('Region Unicode text did not round trip')
    # Private attempt-local handoff for later Office exporters, never stdout
    # or Redis. It follows the same cancellation/TTL cleanup as PDF and TXT.
    sidecar = Path(out)/('region-text-%s.json' % (index+1))
    temporary = sidecar.with_suffix('.tmp')
    temporary.write_text(json.dumps({'schema_version': 1, 'page': index+1,
        'coordinate_frame': 'visible-canonical-top-left-points',
        'width': observation.width, 'height': observation.height,
        'word_to_overlay_matrix': [1, 0, 0, -1, 0, observation.height],
        'overlay_to_pdf_matrix': ctm, 'page_rotation': int(page.obj.get('/Rotate', 0)) % 360,
        'native_words': native, 'ocr_words': additions, 'text': merged_text}, ensure_ascii=False))
    temporary.replace(sidecar)
    return merged_text, True, unresolved
