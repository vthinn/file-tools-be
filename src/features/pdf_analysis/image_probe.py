"""Bounded non-OCR evidence for text-like raster content.

The probe observes connected strokes and repeated horizontal rows. It cannot
identify words or distinguish all diagrams from writing. Ambiguous texture is
reported separately so callers can preserve the image instead of guessing.
"""
from statistics import median


def _remove_rules(mask, width, height):
    # Remove grid strokes before measuring character-sized components. This
    # avoids joining every letter touching the edge into one enormous object.
    removed = bytearray(width * height)
    for y in range(height):
        start = None
        for x in range(width + 1):
            present = x < width and mask[y * width + x]
            if present and start is None:
                start = x
            elif not present and start is not None:
                if x - start >= max(35, width // 5):
                    for i in range(start, x):
                        removed[y * width + i] = 1
                start = None
    for x in range(width):
        start = None
        for y in range(height + 1):
            present = y < height and mask[y * width + x]
            if present and start is None:
                start = y
            elif not present and start is not None:
                if y - start >= max(35, height // 3):
                    for j in range(start, y):
                        removed[j * width + x] = 1
                start = None
    for index, erase in enumerate(removed):
        if erase:
            mask[index] = 0


def _components(mask, width, height):
    result = []
    for index in range(len(mask)):
        if not mask[index]:
            continue
        mask[index] = 0
        stack = [index]
        left = right = index % width
        top = bottom = index // width
        area = 0
        while stack:
            point = stack.pop()
            x, y = point % width, point // width
            left, right = min(left, x), max(right, x)
            top, bottom = min(top, y), max(bottom, y)
            area += 1
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < width and 0 <= ny < height:
                        neighbor = ny * width + nx
                        if mask[neighbor]:
                            mask[neighbor] = 0
                            stack.append(neighbor)
        result.append((left, top, right + 1, bottom + 1, area))
    return result


def _probe_upright(image, short=False):
    """Return structural evidence only. Input is copied and never modified."""
    from PIL import Image, ImageChops, ImageFilter, ImageStat

    gray = image.convert('L')
    gray.thumbnail((600, 600), Image.Resampling.LANCZOS)
    width, height = gray.size
    pixels = gray.tobytes()
    # Local background subtraction tolerates a gradual brightness gradient.
    background = gray.filter(ImageFilter.GaussianBlur(6))
    darkness = ImageChops.subtract(background, gray).tobytes()
    mask = bytearray(1 if contrast >= 12 and value < 245 else 0
                     for contrast, value in zip(darkness, pixels))
    ink_fraction = sum(mask) / max(1, width * height)
    _remove_rules(mask, width, height)
    components = _components(mask, width, height)
    characters = [box for box in components
                  if 2 <= box[3] - box[1] <= min(45, max(12, height * .18))
                  and 1 <= box[2] - box[0] <= min(45, max(12, width * .075))
                  and 2 <= box[4] <= 800]
    rows = []
    typical_height = median([b[3] - b[1] for b in characters]) if characters else 0
    tolerance = max(3, typical_height * .6)
    for box in sorted(characters, key=lambda b: (b[1] + b[3]) / 2):
        center = (box[1] + box[3]) / 2
        if rows and abs(center - rows[-1][0]) <= tolerance:
            rows[-1][1].append(box)
        else:
            rows.append([center, [box]])
    text_rows = [row for _, row in rows if len(row) >= 4
                 and max(b[2] for b in row) - min(b[0] for b in row) >= width * .08]
    # Keep independent columns on the same baseline separate. A single
    # vertical row band cannot establish that native text covers the raster
    # on both sides of a page.
    text_runs = []
    run_component_count = 0
    for row in text_rows:
        groups = []
        edge = None
        for box in sorted(row, key=lambda b: b[0]):
            if edge is None or box[0] - edge > max(8, typical_height * 2.5):
                groups.append([box])
            else:
                groups[-1].append(box)
            edge = max(edge or 0, box[2])
        for group in groups:
            if len(group) >= 3:
                run_component_count += len(group)
                text_runs.append([min(b[0] for b in group) / width,
                                  min(b[1] for b in group) / height,
                                  max(b[2] for b in group) / width,
                                  max(b[3] for b in group) / height])
    text_like = (len(text_rows) >= 2 or any(len(row) >= (5 if short else 12) for row in text_rows)) and ink_fraction < .32 and bool(text_runs)
    blank = ImageStat.Stat(gray).stddev[0] < 1.5
    # A few small components may be decoration, a chart or a short word.
    # Keep this ambiguity explicit instead of calling it a clean illustration.
    uncertain = not text_like and not blank and len(characters) >= 3
    return {'text_like': bool(text_like), 'uncertain': bool(uncertain),
            'components': len(components), 'text_components': len(characters),
            'text_rows': len(text_rows), 'ink_fraction': round(ink_fraction, 6),
            'text_row_bands': [[min(b[1] for b in row) / height,
                                max(b[3] for b in row) / height] for row in text_rows],
            'text_runs': text_runs,
            'text_run_component_fraction': round(run_component_count / max(1, len(characters)), 3),
            'text_run_aspect_score': round(sum((b[2]-b[0])*width / max(1, (b[3]-b[1])*height)
                                               for b in text_runs), 3),
            'width': width, 'height': height}


def _inverse_quarter_turn(box):
    """Map a box from a CCW90 probe back to input normalized coordinates."""
    x0, y0, x1, y1 = box
    return [1-y1, x0, 1-y0, x1]


def _probe_oriented(image, short=False):
    """Probe at 0/90 degrees, returning runs in the original input frame.

    For a rotated probe, text_rows describes the probe orientation and
    text_row_bands is empty because those rows are vertical in input space.
    Coverage checks should always use text_runs.
    """
    from PIL import Image

    prepared = image.convert('L')
    prepared.thumbnail((600, 600), Image.Resampling.LANCZOS)
    upright = _probe_upright(prepared, short)
    upright['probe_rotation'] = 0
    with prepared.transpose(Image.Transpose.ROTATE_90) as rotated_image:
        rotated = _probe_upright(rotated_image, short)
    # Thin residual grid rules can have enormous aspect ratios while joining
    # only a few components. Require evidence that covers the actual strokes.
    upright_score = upright['text_run_component_fraction'] * min(40, upright['text_run_aspect_score'])
    rotated_score = rotated['text_run_component_fraction'] * min(40, rotated['text_run_aspect_score'])
    if not rotated['text_like'] or (upright['text_like'] and
            rotated_score <= upright_score * 1.5):
        if not upright['text_like']:
            upright['uncertain'] = upright['uncertain'] or rotated['uncertain']
        return upright
    rotated['text_runs'] = [_inverse_quarter_turn(box) for box in rotated['text_runs']]
    rotated['text_row_bands'] = []
    rotated['width'], rotated['height'] = prepared.size
    rotated['probe_rotation'] = 90
    return rotated


def probe_image(image):
    """Separate chromatic ink from overlapping neutral text before probing."""
    from PIL import Image
    result = _probe_oriented(image)
    with image.convert('RGB') as rgb:
        rgb.thumbnail((600, 600), Image.Resampling.LANCZOS)
        pixels = list(rgb.get_flattened_data())
        mask = bytes(0 if max(p)-min(p) >= 60 and min(p) < 200 else 255 for p in pixels)
        if mask.count(0) < 10:
            return result
        with Image.frombytes('L', rgb.size, mask) as chromatic:
            candidate = _probe_oriented(chromatic, short=True)
        if candidate['text_like']:
            count = len(result['text_runs'])
            result['text_run_rotations'] = [result['probe_rotation']]*count + [candidate['probe_rotation']]*len(candidate['text_runs'])
            result['chromatic_run_indices'] = list(range(count, count+len(candidate['text_runs'])))
            result['text_runs'].extend(candidate['text_runs'])
            result['text_like'] = True
            result['uncertain'] = False
    return result
