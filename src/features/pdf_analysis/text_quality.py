import unicodedata
import re
from .models import TextQuality


def assess_text(text, config):
    characters = [c for c in unicodedata.normalize('NFC', text) if not c.isspace()]
    count = len(characters)
    useful = sum(c.isalnum() for c in characters) / count if count else 0
    replacements = sum(c == '\ufffd' or c == '\x00' for c in characters) / count if count else 0
    cid_count = len(re.findall(r'\(cid:\d+\)', text))
    cid_fraction = sum(len(m.group()) for m in re.finditer(r'\(cid:\d+\)', text)) / max(1, len(text))
    suspect = (replacements > config.max_replacement_ratio
               or (count >= 8 and useful < config.min_useful_ratio)
               or (cid_count >= 3 and cid_fraction > .5))
    return TextQuality(count, useful, replacements, suspect)
