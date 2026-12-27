from pdf_resource_budget import checkpoint as resource_checkpoint
"""Versioned, page-level OCR. Source files are never written in place."""
from contextlib import closing
import csv
import io
import json
import math
from pathlib import Path
import subprocess
import unicodedata

import pikepdf
from PIL import Image, ImageFilter, ImageOps
from pdf_analysis import analyze_pdf
from pdf_analysis.config import AnalysisConfig
from pdf_analysis.text_quality import assess_text


def run(*arguments):
    # Children remain in the worker's process group. Its deadline/TTL kills
    # the entire tree, unlike subprocess.run(timeout) which kills one PID.
    return subprocess.run(arguments, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL).stdout


def pages(path):
    return run('pdftotext', '-enc', 'UTF-8', str(path), '-').decode('utf-8').split('\f')[:-1]


def useful(text):
    quality = assess_text(text, AnalysisConfig())
    return quality.characters > 0 and quality.useful_ratio >= .25 and not quality.suspect


def validate(pdf):
    if not 1 <= len(pdf.pages) <= 15:
        raise ValueError('Chọn PDF từ 1 đến 15 trang.')
    for page_index,page in enumerate(pdf.pages,1):
        resource_checkpoint(page=page_index)
        bounds = list(map(float, page.mediabox))
        unit = float(page.obj.get('/UserUnit', 1))
        sides = [bounds[2]-bounds[0], bounds[3]-bounds[1]]
        if not all(math.isfinite(v) for v in bounds+[unit]) or unit <= 0 or not all(0 < s*unit <= 1000 for s in sides):
            raise ValueError('Khổ trang PDF vượt giới hạn OCR.')


def ocr_candidate(source, output, language, psm):
    with pikepdf.open(source) as cost_pdf:
        for cost_page in cost_pdf.pages:
            box=list(map(float,cost_page.mediabox));unit=float(cost_page.obj.get('/UserUnit',1));resource_checkpoint(pixels=math.ceil((box[2]-box[0])*unit*300/72)*math.ceil((box[3]-box[1])*unit*300/72))
    run('ocrmypdf', '--jobs', '1', '--force-ocr', '--output-type', 'pdf', '--optimize', '0',
        '--rotate-pages', '--deskew', '--oversample', '300', '--skip-big', '25',
        '--tesseract-timeout', '45', '--tesseract-pagesegmode', str(psm),
        '-l', language, str(source), str(output))
    recognized = pages(output)
    return recognized[0] if len(recognized) == 1 else ''


def image_text(source, out, language):
    Image.MAX_IMAGE_PIXELS = 16_000_000
    with Image.open(source, formats=['JPEG', 'PNG']) as raw:
        if raw.width*raw.height > Image.MAX_IMAGE_PIXELS or getattr(raw, 'n_frames', 1) != 1:
            raise ValueError('Ảnh phải có một khung hình và tối đa 16 MP.')
        resource_checkpoint(page=1,pixels=raw.width*raw.height)
        prepared = ImageOps.exif_transpose(raw).convert('RGBA')
        white = Image.new('RGB', prepared.size, 'white')
        white.paste(prepared, mask=prepared.getchannel('A'))
        prepared.close()
    choices = []
    try:
        for i in range(2):
            path = out / ('image-%s.png' % i)
            if i:
                with ImageOps.autocontrast(white.convert('L')) as normalized:
                    with normalized.filter(ImageFilter.MedianFilter(3)) as filtered:
                        filtered.save(path)
            else:
                white.save(path)
            prefix = out / ('image-%s' % i)
            try:
                run('tesseract', str(path), str(prefix), '--dpi', '300', '-l', language,
                    '--psm', '1' if i == 0 else '6', 'txt', 'tsv')
            except subprocess.SubprocessError:
                continue
            text = prefix.with_suffix('.txt').read_text().replace('\f', '')
            tsv = prefix.with_suffix('.tsv').read_text()
            words = [r for r in csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE)
                     if r.get('level') == '5' and r.get('text', '').strip()]
            confidence = sum(max(0, float(r['conf'])) for r in words)/max(1, len(words))
            if useful(text):
                choices.append((confidence, text))
            if choices and confidence >= 85:
                break
    finally:
        white.close()
    if not choices:
        raise ValueError('Không tìm thấy chữ rõ. Hãy thử tệp sắc nét hơn.')
    confidence, text = max(choices, key=lambda item: item[0])
    return text, confidence < 70


def process(source, directory, kind, language, region_mode=False):
    out = Path(directory)
    if language not in ('vie', 'vie+eng') or kind not in ('pdf', 'image'):
        raise ValueError('Tệp hoặc tùy chọn OCR không hợp lệ.')
    existing, routed, deferred, review = [], [], [], []
    region_pages = []
    if kind == 'image':
        text, low_confidence = image_text(source, out, language)
        recognized = [text]
        routed = [1]
        review = [1] if low_confidence else []
    else:
        with pikepdf.open(source, attempt_recovery=False) as pdf:
            validate(pdf)
            original = pages(source)
            if len(original) != len(pdf.pages):
                raise ValueError('Số trang đầu vào không hợp lệ.')
            analysis = analyze_pdf(source, enabled=True, config=AnalysisConfig(max_pages=15, max_page_side=1000))
            recognized = list(original)
            for index, observation in enumerate(analysis.pages):
                resource_checkpoint(page=index+1)
                number = index+1
                if not observation.needs_ocr:
                    if useful(original[index]):
                        existing.append(number)
                    continue
                # G3 owns fusion of good native text with image regions. Tiny
                # numeric page labels do not suppress whole-page scan OCR.
                native = ''.join(c for c in original[index] if not c.isspace())
                tiny_label = bool(native) and len(native) <= 4 and native.isdecimal()
                if observation.kind == 'mixed' and not observation.quality.suspect and native and not tiny_label:
                    if region_mode:
                        from region_pipeline import fuse
                        with pikepdf.Pdf.new() as backup:
                            backup.pages.append(pdf.pages[index])
                            try:
                                text, added, unresolved = fuse(source, pdf, index, observation, out, language, run)
                            except (ValueError, OSError, subprocess.SubprocessError, pikepdf.PdfError):
                                pdf.pages[index] = backup.pages[0]
                                text, added, unresolved = '', False, True
                        if added:
                            recognized[index] = text
                            region_pages.append(number)
                        if unresolved:
                            review.append(number)
                            deferred.append(number)
                        existing.append(number)
                        continue
                    deferred.append(number)
                    existing.append(number)
                    continue
                single = out / ('page-%s.pdf' % number)
                with pikepdf.Pdf.new() as page_pdf:
                    page_pdf.pages.append(pdf.pages[index])
                    page_pdf.save(single)
                accepted = False
                for attempt, psm in enumerate((1, 6)):
                    candidate = out / ('candidate-%s-%s.pdf' % (number, attempt))
                    try:
                        text = ocr_candidate(single, candidate, language, psm)
                    except subprocess.SubprocessError:
                        continue
                    if not useful(text):
                        continue
                    with pikepdf.open(candidate) as result:
                        if len(result.pages) != 1:
                            continue
                        pdf.pages[index] = result.pages[0]
                    recognized[index] = text
                    routed.append(number)
                    accepted = True
                    break
                if not accepted:
                    review.append(number)
                    if observation.quality.suspect:
                        recognized[index] = ''
            resource_checkpoint()
            pdf.save(out / 'out.pdf')
            resource_checkpoint()
        if len(pages(out / 'out.pdf')) != len(recognized):
            raise ValueError('Số trang đầu ra không hợp lệ.')
    resource_checkpoint()
    empty = [i for i, text in enumerate(recognized, 1) if not text.strip()]
    if len(empty) == len(recognized):
        raise ValueError('Không tìm thấy chữ rõ. Hãy thử tệp sắc nét hơn.')
    (out / 'out.txt').write_text(unicodedata.normalize('NFC', '\n\n'.join(t.strip() for t in recognized))+'\n')
    result = {'textPages': existing, 'emptyPages': empty, 'ocrPages': routed,
              'deferredPages': deferred, 'reviewPages': review}
    if region_mode:
        result['regionPages'] = region_pages
    return result


def main(*args, region_mode=False):
    try:
        print(json.dumps(process(*args, region_mode=region_mode)))
    except pikepdf.PasswordError:
        print(json.dumps({'error': 'Hãy mở khóa PDF trước khi OCR.'}))
    except ValueError as error:
        print(json.dumps({'error': str(error)}))
    except (OSError, pikepdf.PdfError, subprocess.SubprocessError, TimeoutError, Image.DecompressionBombError):
        print(json.dumps({'error': 'Tệp bị lỗi hoặc không thể OCR. Hãy kiểm tra bản scan.'}))
