"""Metrics preserve identifiers and count missing outputs as missing content."""
import unicodedata


def normalize(value):
    return ' '.join(unicodedata.normalize('NFC', str(value if value is not None else '')).split())


def text_score(expected, actual):
    expected, actual = normalize(expected), normalize(actual)
    # Exact edit distance, accelerated when available in the isolated image.
    try:
        from rapidfuzz.distance import Levenshtein
        distance = Levenshtein.distance(expected, actual)
    except ImportError:
        previous = list(range(len(actual) + 1))
        for i, a in enumerate(expected, 1):
            current = [i]
            for j, b in enumerate(actual, 1):
                current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (a != b)))
            previous = current
        distance = previous[-1]
    return {'cer': distance / len(expected) if expected else None,
            'expected_chars': len(expected), 'actual_chars': len(actual),
            'unexpected_text': not expected and bool(actual)}


def cells(expected, actual):
    def indexed(tables):
        return {(t, r, c): normalize(value) for t, table in enumerate(tables)
                for r, row in enumerate(table) for c, value in enumerate(row)}
    wanted, got = indexed(expected), indexed(actual)
    correct = sum(key in got and value == got[key] for key, value in wanted.items())
    return {'correct': correct, 'expected': len(wanted), 'actual': len(got),
            'precision': correct / len(got) if got else None,
            'recall': correct / len(wanted) if wanted else None}


def routing(expected, actual):
    expected, actual = set(expected), set(actual)
    return {'tp': len(expected & actual), 'fp': len(actual - expected), 'fn': len(expected - actual)}
