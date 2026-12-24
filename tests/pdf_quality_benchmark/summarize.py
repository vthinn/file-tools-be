"""Combine disjoint experiment directories without hiding rejections."""
import argparse
import json
from pathlib import Path
from statistics import median

from metrics import cells, routing, text_score


def summarize(roots):
    rows = []
    seen = set()
    for root in roots:
        entries = {e['id']: e for e in json.loads((root / 'manifest.json').read_text())}
        for line in (root / 'runs.jsonl').read_text().splitlines():
            row = json.loads(line)
            if row['warmup']:
                continue
            key = (row['fixture'], row['engine'], row['round'])
            if key in seen:
                raise ValueError('Overlapping experiments: ' + repr(key))
            seen.add(key)
            entry = entries[row['fixture']]
            expected_text = ' '.join(p['text'] for p in entry['pages'])
            expected_tables = [t for p in entry['pages'] for t in p['tables']]
            actual_path = root / 'artifacts' / row['fixture'] / row['engine'] / str(row['round']) / 'actual.json'
            actual = json.loads(actual_path.read_text()) if row['status'] == 'produced' else {}
            row['metrics'] = {}
            if row['engine'] not in ('xlsx', 'scan-xlsx', 'pptx-image'):
                row['metrics']['text'] = text_score(expected_text, actual.get('text', ''))
            if row['engine'] not in ('ocr', 'native-firecrawl', 'pptx-image'):
                row['metrics']['cells'] = cells(expected_tables, actual.get('tables', []))
            for key in ('visual',):
                if key in actual:
                    row['metrics'][key] = actual[key]
            if row['engine'] == 'ocr' or row['engine'].startswith('pptx'):
                count = actual.get('pages', actual.get('slides'))
                row['metrics']['page_count_correct'] = count == len(entry['pages'])
            if row['engine'].startswith('native-'):
                row['metrics']['routing'] = routing([i for i, p in enumerate(entry['pages'], 1) if p['ocr']], actual.get('ocr_pages', []))
                row['metrics']['table_detection'] = routing([i for i, p in enumerate(entry['pages'], 1) if p['tables']], actual.get('table_pages', []))
            rows.append(row)
    summary = []
    for engine in sorted({r['engine'] for r in rows}):
        for split in ('dev', 'holdout'):
            rs = [r for r in rows if r['engine'] == engine and r['split'] == split]
            if not rs:
                continue
            content = [r['metrics']['text'] for r in rs if r['metrics'].get('text', {}).get('expected_chars')]
            cs = [r['metrics']['cells'] for r in rs if 'cells' in r['metrics']]
            summary.append({'engine': engine, 'split': split, 'documents': len({r['fixture'] for r in rs}),
                            'measured_attempts': len(rs), 'produced': sum(r['status'] == 'produced' for r in rs),
                            'statuses': {s: sum(r['status'] == s for r in rs) for s in sorted({r['status'] for r in rs})},
                            'text_micro_cer': sum(m['cer'] * m['expected_chars'] for m in content) / sum(m['expected_chars'] for m in content) if content else None,
                            'cell_counts': {k: sum(c[k] for c in cs) for k in ('correct', 'expected', 'actual')} if cs else None,
                            'seconds_median_attempt': median(r['seconds'] for r in rs),
                            'max_process_rss_kib': max((r.get('peak_process_rss_kib') or 0) for r in rs),
                            **{metric: {k: sum(r['metrics'].get(metric, {}).get(k, 0) for r in rs) for k in ('tp', 'fp', 'fn')}
                               for metric in ('routing', 'table_detection')
                               if any(metric in r['metrics'] for r in rs)}})
    return {'schema_version': 1, 'scope': 'synthetic source CLI baseline; produced does not mean correct',
            'summary': summary, 'rows': rows}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('roots', type=Path, nargs='+')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(summarize(args.roots), ensure_ascii=False, indent=2))
