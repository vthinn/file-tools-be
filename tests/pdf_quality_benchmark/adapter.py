"""One isolated process per measurement. No Firecrawl OCR is called."""
import json
import sys


def main(engine, source):
    import pdfplumber
    if engine == 'native-plumber':
        with pdfplumber.open(source) as pdf:
            pages = list(pdf.pages)
            tables = [p.find_tables() for p in pages]
            return {'text': '\n'.join(p.extract_text() or '' for p in pages),
                    'ocr_pages': [i for i, p in enumerate(pages, 1) if not any(c['text'].strip() for c in p.chars)],
                    'table_pages': [i for i, ts in enumerate(tables, 1) if ts],
                    'tables': [t.extract() for ts in tables for t in ts]}
    if engine == 'native-firecrawl':
        import pdf_inspector
        result = pdf_inspector.process_pdf(source)
        return {'markdown': result.markdown, 'text': pdf_inspector.extract_text(source),
                'ocr_pages': result.pages_needing_ocr, 'pdf_type': result.pdf_type,
                'table_pages': result.pages_with_tables, 'column_pages': result.pages_with_columns,
                'encoding_issues': result.has_encoding_issues}
    raise ValueError(engine)


if __name__ == '__main__':
    print(json.dumps(main(*sys.argv[1:]), ensure_ascii=False))
