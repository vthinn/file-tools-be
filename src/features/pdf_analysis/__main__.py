"""QA CLI emits a bounded summary without document content or paths."""
import argparse
import json
from .analyzer import analyze_pdf


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('--enabled', action='store_true', default=None)
    args = parser.parse_args()
    try:
        result = analyze_pdf(args.source, enabled=args.enabled)
        print(json.dumps(result.summary() if result else {'schema_version': 1, 'enabled': False}))
        return 0
    except Exception:
        # Detailed document/parser exceptions may contain content or file paths.
        print(json.dumps({'error': 'PDF_ANALYSIS_FAILED'}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
