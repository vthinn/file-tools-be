"""Offline paired benchmark of current source entry points, not API latency."""
import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import signal
from statistics import median
import subprocess
import sys
from time import perf_counter

from metrics import cells, routing, text_score

REPO = Path(__file__).resolve().parents[2]
NATIVE = ['native-plumber', 'native-firecrawl']
CONVERTERS = ['ocr', 'docx', 'xlsx', 'scan-xlsx', 'pptx-image', 'pptx-editable']


def command(engine, source, output):
    if engine in NATIVE:
        return [sys.executable, str(Path(__file__).with_name('adapter.py')), engine, source]
    paths = {'ocr': 'ocr/recognize.py', 'docx': 'pdf-docx/convert.py', 'xlsx': 'pdf-xlsx/convert.py',
             'scan-xlsx': 'pdf-xlsx/scan.py', 'pptx-image': 'pdf-pptx/render.py', 'pptx-editable': 'pdf-pptx/editable.py'}
    ext = 'pptx' if engine.startswith('pptx') else 'xlsx' if 'xlsx' in engine else engine
    args = [sys.executable, str(REPO / 'src/features' / paths[engine]), source]
    if engine == 'ocr':
        return args + [str(output), 'pdf', 'vie+eng']
    args += [str(output / ('out.' + ext))]
    if 'xlsx' in engine:
        args += ['']
        if engine == 'scan-xlsx':
            args += ['vie+eng']
    elif engine.startswith('pptx'):
        args += ['standard']
    return args


def read_product(engine, output, result, source=None):
    if engine in NATIVE:
        return result
    if engine == 'ocr':
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(str(output / 'out.pdf')) as pdf:
            count = len(pdf)
        return {'text': (output / 'out.txt').read_text(), 'pages': count}
    if engine == 'docx':
        from docx import Document
        from docx.table import Table
        doc = Document(output / 'out.docx')
        blocks = list(doc.iter_inner_content())
        tables = [[[c.text for c in row.cells] for row in b.rows] for b in blocks if isinstance(b, Table)]
        parts = []
        for b in blocks:
            parts.extend([c.text for row in b.rows for c in row.cells] if isinstance(b, Table) else [b.text])
        return {'text': ' '.join(parts), 'tables': tables, 'images': len(doc.inline_shapes),
                'heading_count': sum(p.style.name.startswith('Heading') for p in doc.paragraphs)}
    if 'xlsx' in engine:
        from openpyxl import load_workbook
        with (output / 'out.xlsx').open('rb') as stream:
            book = load_workbook(stream)
            sheets = [s for s in book if s.title not in ('Nguồn', 'Cần rà soát')]
            tables = [[list(row) for row in s.values] for s in sheets]
            types = [[[c.data_type for c in row] for row in s] for s in sheets]
            merged = [list(map(str, s.merged_cells.ranges)) for s in sheets]
        return {'tables': tables, 'types': types, 'merged': merged}
    from pptx import Presentation
    deck = Presentation(output / 'out.pptx')
    tables = []
    parts = []
    images = 0
    for slide in deck.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text)
            if shape.has_table:
                rows = [[c.text for c in r.cells] for r in shape.table.rows]
                tables.append(rows)
                parts += [value for row in rows for value in row]
            images += shape.shape_type == 13
    product = {'text': ' '.join(parts), 'tables': tables, 'slides': len(deck.slides), 'images': images}
    if engine == 'pptx-image':
        from visual import compare_picture_slides
        product['visual'] = compare_picture_slides(source, deck)
    return product


def execute(engine, entry, output, timeout):
    output.mkdir(parents=True, exist_ok=True)
    timer = output / 'usage.txt'
    args = ['/usr/bin/time', '-f', '%M', '-o', str(timer)] + command(engine, entry['path'], output)
    started = perf_counter()
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return {'status': 'timeout', 'seconds': perf_counter() - started}
    elapsed = perf_counter() - started
    rss = timer.read_text().strip().splitlines()[-1] if timer.exists() else ''
    base = {'seconds': elapsed, 'peak_process_rss_kib': int(rss) if rss.isdigit() else None}
    (output / 'stdout.txt').write_bytes(stdout)
    (output / 'stderr.txt').write_bytes(stderr)
    try:
        if process.returncode != 0:
            return {**base, 'status': 'process_error', 'exit_code': process.returncode}
        result = json.loads(stdout)
        if 'error' in result:
            return {**base, 'status': 'rejected', 'error': result['error']}
        actual = read_product(engine, output, result, entry['path'])
        expected_text = ' '.join(p['text'] for p in entry['pages'])
        expected_tables = [t for p in entry['pages'] for t in p['tables']]
        metrics = {}
        if 'text' in actual:
            metrics['text'] = text_score(expected_text, actual['text'])
        if 'tables' in actual:
            metrics['cells'] = cells(expected_tables, actual['tables'])
        if 'ocr_pages' in actual:
            metrics['routing'] = routing([i for i, p in enumerate(entry['pages'], 1) if p['ocr']], actual['ocr_pages'])
        if 'table_pages' in actual:
            metrics['table_detection'] = routing([i for i, p in enumerate(entry['pages'], 1) if p['tables']], actual['table_pages'])
        if 'slides' in actual:
            metrics['page_count_correct'] = actual['slides'] == len(entry['pages'])
        if 'pages' in actual:
            metrics['page_count_correct'] = actual['pages'] == len(entry['pages'])
        if 'visual' in actual:
            metrics['visual'] = actual['visual']
        (output / 'actual.json').write_text(json.dumps(actual, ensure_ascii=False, indent=2))
        return {**base, 'status': 'produced', 'metrics': metrics, 'result': result}
    except Exception as error:
        return {**base, 'status': 'invalid_output', 'error': f'{type(error).__name__}: {error}'}


def missing_metrics(engine, entry):
    """Failures retain the full expected-content denominator."""
    result = {'text': text_score(' '.join(p['text'] for p in entry['pages']), '')}
    if engine not in ('ocr', 'native-firecrawl'):
        result['cells'] = cells([t for p in entry['pages'] for t in p['tables']], [])
    if engine.startswith('pptx') or engine == 'ocr':
        result['page_count_correct'] = False
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--engines', nargs='+', choices=NATIVE + CONVERTERS, default=NATIVE + CONVERTERS)
    parser.add_argument('--split', choices=['dev', 'holdout', 'all'], default='all')
    parser.add_argument('--timeout', type=int, default=240)
    parser.add_argument('--fixtures', nargs='+', help='Explicit fixture ids, for independently measured additions')
    args = parser.parse_args()
    if args.runs < 1 or args.timeout < 1:
        parser.error('runs and timeout must be positive')
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if (root / 'runs.jsonl').exists():
        parser.error('Use a fresh output directory; measured runs must not be appended to another experiment')
    manifest_path = root / 'manifest.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
    else:
        from corpus import build
        manifest = build(root / 'fixtures')
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    entries = [e for e in manifest if args.split == 'all' or e['split'] == args.split]
    if args.fixtures:
        entries = [e for e in entries if e['id'] in args.fixtures]
        if {e['id'] for e in entries} != set(args.fixtures):
            parser.error('Unknown fixture ids or split excludes requested fixtures')
    for entry in entries:
        if hashlib.sha256(Path(entry['path']).read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError('Fixture checksum mismatch: ' + entry['id'])
    environment = {'python': platform.python_version(), 'architecture': platform.machine(),
                   'versions': {p: version(p) for p in ['pdf-inspector', 'pdfplumber', 'pdfminer.six', 'pypdfium2',
                                                       'python-docx', 'openpyxl', 'python-pptx', 'Pillow', 'reportlab']},
                   'tesseract': subprocess.check_output(['tesseract', '--version'], text=True).splitlines()[0],
                   'ocrmypdf': subprocess.check_output(['ocrmypdf', '--version'], text=True).strip(),
                   'source_sha256': {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest()
                                     for p in (REPO / 'src/features').glob('**/*.py')},
                   'scope': 'source CLI subprocesses; excludes API/queue/upload latency',
                   'firecrawl_ocr': False, 'warmups_per_pair': 1, 'measured_repeats': args.runs}
    environment['cgroups'] = {name: Path('/sys/fs/cgroup', name).read_text().strip()
                              for name in ['memory.max', 'cpu.max'] if Path('/sys/fs/cgroup', name).exists()}
    environment['traineddata_sha256'] = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                                         for p in Path('/usr/share/tesseract-ocr').glob('**/*.traineddata')}
    environment['font_sha256'] = hashlib.sha256(Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf').read_bytes()).hexdigest()
    import pdf_inspector
    environment['firecrawl_binary_sha256'] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in Path(pdf_inspector.__file__).parent.glob('*.so')}
    (root / 'environment.json').write_text(json.dumps(environment, indent=2))
    rows = []
    for entry in entries:
        for round_number in range(args.runs + 1):
            engines = args.engines[round_number % len(args.engines):] + args.engines[:round_number % len(args.engines)]
            for engine in engines:
                output = root / 'artifacts' / entry['id'] / engine / str(round_number)
                row = {'fixture': entry['id'], 'split': entry['split'], 'family': entry['family'],
                       'engine': engine, 'warmup': round_number == 0, 'round': round_number,
                       **execute(engine, entry, output, args.timeout)}
                if row['status'] != 'produced':
                    row['metrics'] = missing_metrics(engine, entry)
                rows.append(row)
                with (root / 'runs.jsonl').open('a') as stream:
                    stream.write(json.dumps(row, ensure_ascii=False) + '\n')
                print(entry['id'], engine, round_number, row['status'], round(row['seconds'], 2), flush=True)
    summary = []
    for entry in entries:
        for engine in args.engines:
            samples = [r for r in rows if r['fixture'] == entry['id'] and r['engine'] == engine and not r['warmup']]
            summary.append({'fixture': entry['id'], 'split': entry['split'], 'engine': engine,
                            'produced': sum(r['status'] == 'produced' for r in samples), 'attempts': len(samples),
                            'seconds_p50': median(r['seconds'] for r in samples),
                            'max_process_rss_kib': max((r.get('peak_process_rss_kib') or 0) for r in samples),
                            'samples': samples})
    (root / 'results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
