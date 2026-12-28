"""QA-only analyzer evaluation. No converter or production job invokes G1."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src/features'))
from pdf_analysis import analyze_pdf
from pdf_analysis.config import AnalysisConfig
from metrics import routing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('corpus', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--split', choices=['dev', 'holdout'], default='dev')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a new result file')
    manifest = json.loads((args.corpus / 'manifest.json').read_text())
    config = AnalysisConfig()
    rows = []
    for entry in manifest['documents']:
        if entry['split'] != args.split:
            continue
        path = args.corpus / Path(entry['path']).name
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError('Fixture checksum mismatch')
        samples = []
        for iteration in range(4):
            started = perf_counter()
            result = analyze_pdf(path, enabled=True, config=config)
            elapsed = perf_counter()-started
            if iteration:
                samples.append(elapsed)
        predicted = [p.page for p in result.pages if p.needs_ocr]
        expected = [i for i, p in enumerate(entry['pages'], 1) if p['ocr']]
        rows.append({'fixture': entry['id'], 'sha256': entry['sha256'],
                     'expected_ocr': expected, 'predicted_ocr': predicted,
                     'routing': routing(expected, predicted), 'seconds_p50': median(samples),
                     'samples_seconds': samples, 'analysis': asdict(result)})
    payload = {'split': args.split, 'config': asdict(config),
               'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in (ROOT / 'src/features/pdf_analysis').glob('*.py')},
               'rows': rows, 'routing': {k: sum(r['routing'][k] for r in rows) for k in ('tp', 'fp', 'fn')}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({'split': args.split, 'documents': len(rows), 'routing': payload['routing']}))


if __name__ == '__main__':
    main()
