from pdf_resource_budget import checkpoint as resource_checkpoint
"""Reusable page observations with opt-in document entry point."""
from contextlib import ExitStack, closing
import math
import os
from time import monotonic

from .classifier import classify
from .config import AnalysisConfig
from .layout import area, intersection, union_area
from .models import Affine, DocumentAnalysis, PageAnalysis, Region
from .ocr_router import route
from .text_quality import assess_text


def analyze_page(page, renderer=None, config=None, deadline=None):
    """Reuse an open pdfplumber page. renderer() returns an owned visible-page PIL image."""
    resource_checkpoint()
    config = config or AnalysisConfig()
    def check_time():
        if deadline is not None and monotonic() >= deadline:
            raise TimeoutError('PDF analysis budget exceeded')
    check_time()
    visible = intersection(page.bbox, page.cropbox or page.bbox)
    if visible is None or not all(math.isfinite(v) for v in visible):
        raise ValueError('Invalid visible page box')
    width, height = visible[2]-visible[0], visible[3]-visible[1]
    if min(width, height) <= 0 or max(width, height) > config.max_page_side:
        raise ValueError('Page exceeds analysis dimensions')
    view = page.crop(visible) if tuple(page.bbox) != tuple(visible) else page
    chars = [c for c in view.chars if c.get('text', '').strip()]
    images = view.images
    if len(chars) > config.max_chars_per_page or len(images) > config.max_images_per_page:
        raise ValueError('Page exceeds analysis complexity')
    quality = assess_text(''.join(c['text'] for c in chars), config)
    transform = Affine(e=-visible[0], f=-visible[1])

    def box(obj):
        values = obj['x0'], obj['top'], obj['x1'], obj['bottom']
        if not all(math.isfinite(v) for v in values):
            raise ValueError('Non-finite PDF geometry')
        return intersection(values, visible)

    image_boxes = [b for im in images if (b := box(im)) and area(b)/(width*height) >= config.min_image_area]
    char_boxes = [(c, b) for c in chars if (b := box(c))]
    text_coverage = min(1, sum(area(b) for _, b in char_boxes)/(width*height))
    regions, warnings, image_reasons = [], [], []
    bitmap = None
    unknown = False
    try:
        for image_box in image_boxes:
            check_time()
            local = (image_box[0]-visible[0], image_box[1]-visible[1],
                     image_box[2]-visible[0], image_box[3]-visible[1])
            inside = [(c, b) for c, b in char_boxes if intersection(b, image_box)]
            covered_quality = assess_text(''.join(c['text'] for c, _ in inside), config)
            covered = covered_quality.characters >= 12 and not covered_quality.suspect
            # Good invisible OCR is valid source content. Coverage is checked
            # against visual bands when a renderer is available.
            evidence = {'native_characters': covered_quality.characters}
            reason = []
            needs_ocr = False
            kind = 'image'
            if renderer is None:
                if not covered:
                    unknown = True
                    warnings.append('image_probe_unavailable')
                kind = 'covered_image' if covered else 'uncertain_image'
            else:
                if bitmap is None:
                    bitmap = renderer()
                    if bitmap.width*bitmap.height > config.max_probe_pixels:
                        raise ValueError('Rendered probe exceeds pixel budget')
                sx, sy = bitmap.width/width, bitmap.height/height
                bounds = (max(0, math.floor(local[0]*sx)), max(0, math.floor(local[1]*sy)),
                          min(bitmap.width, math.ceil(local[2]*sx)), min(bitmap.height, math.ceil(local[3]*sy)))
                evidence['visible_to_crop_pixels'] = {
                    'a': sx, 'b': 0, 'c': 0, 'd': sy, 'e': -bounds[0], 'f': -bounds[1]}
                from .image_probe import probe_image
                with bitmap.crop(bounds) as crop:
                    evidence.update(probe_image(crop))
                if covered:
                    runs = evidence.get('text_runs', [])
                    uncovered = []
                    chromatic_uncovered = False
                    for index, (left, top, right, bottom) in enumerate(runs):
                        check_time()
                        run = (image_box[0]+left*(image_box[2]-image_box[0]),
                               image_box[1]+top*(image_box[3]-image_box[1]),
                               image_box[0]+right*(image_box[2]-image_box[0]),
                               image_box[1]+bottom*(image_box[3]-image_box[1]))
                        rotations = evidence.get('text_run_rotations')
                        rotation = rotations[index] if rotations else evidence.get('probe_rotation')
                        axis = 1 if rotation == 90 else 0
                        cross = 1-axis
                        matches = [b for _, b in inside if intersection(b, run)
                                   and min(b[cross+2], run[cross+2])-max(b[cross], run[cross])
                                   >= .5*min(b[cross+2]-b[cross], run[cross+2]-run[cross])]
                        matched_extent = union_area([(max(b[axis], run[axis]), 0,
                                                      min(b[axis+2], run[axis+2]), 1) for b in matches])
                        if matched_extent < (run[axis+2]-run[axis])*.55:
                            uncovered.append(run)
                            chromatic_uncovered |= index in evidence.get('chromatic_run_indices', [])
                    # Need multiple visual rows to disagree before discarding a
                    # healthy layer. Single stamps/captions stay conservative.
                    if len(uncovered) >= 2 or chromatic_uncovered:
                        covered = False
                        evidence['uncovered_runs'] = len(uncovered)
                if covered:
                    kind = 'covered_image'
                elif evidence['text_like']:
                    needs_ocr = True
                    kind = 'text_image'
                    reason = ['uncovered_text_image' if quality.characters else 'image_only_text']
                    image_reasons.extend(reason)
                elif evidence['uncertain']:
                    unknown = True
                    kind = 'uncertain_image'
                    warnings.append('ambiguous_image')
            regions.append(Region(local, kind, 'image', len(regions), needs_ocr, reason, evidence))
    finally:
        if bitmap is not None:
            bitmap.close()
    check_time()
    kind, reasons = classify(quality, bool(images or view.rects or view.curves or view.lines), image_reasons, unknown)
    return PageAnalysis(page.page_number, width, height, page.rotation, tuple(visible), transform,
                        kind, quality, route(reasons), reasons,
                        union_area(image_boxes)/(width*height), text_coverage,
                        regions, list(dict.fromkeys(warnings)))


def analyze_pdf(path, *, enabled=None, pages=None, config=None):
    """Disabled by default. Only QA callers opt in in G1; no existing job calls this."""
    if enabled is None:
        enabled = os.environ.get('PDF_ANALYSIS_ENABLED') == '1'
    if not enabled:
        return None
    resource_checkpoint()
    config = config or AnalysisConfig()
    deadline = monotonic()+config.max_seconds
    import pdfplumber
    with ExitStack() as stack:
        document = stack.enter_context(pdfplumber.open(path))
        numbers = list(range(1, len(document.pages)+1)) if pages is None else list(pages)
        if not numbers or len(numbers) > config.max_pages or len(set(numbers)) != len(numbers):
            raise ValueError('Invalid analysis page selection')
        if any(isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(document.pages) for n in numbers):
            raise ValueError('Invalid analysis page selection')
        rendered = None
        results = []
        for number in numbers:
            resource_checkpoint(page=number)
            page = document.pages[number-1]
            def render():
                nonlocal rendered
                if rendered is None:
                    import pypdfium2 as pdfium
                    rendered = stack.enter_context(pdfium.PdfDocument(path))
                raster_page = rendered[number-1]
                try:
                    w, h = raster_page.get_size()
                    scale = min(1.5, config.probe_long_edge/max(w, h), math.sqrt(config.max_probe_pixels/(w*h)))
                    resource_checkpoint(pixels=math.ceil(w*scale)*math.ceil(h*scale))
                    with closing(raster_page.render(scale=scale)) as bitmap:
                        return bitmap.to_pil().convert('RGB')
                finally:
                    raster_page.close()
            try:
                results.append(analyze_page(page, render, config, deadline))
            finally:
                page.close()
        return DocumentAnalysis(results, len(document.pages))
