def classify(quality, has_graphics, image_reasons, has_unknown_images):
    reasons = []
    if quality.suspect:
        reasons.append('suspected_garbled_text')
    reasons.extend(image_reasons)
    if quality.characters:
        kind = 'mixed' if image_reasons or has_unknown_images else 'text'
    elif image_reasons:
        kind = 'scan'
    elif has_unknown_images:
        kind = 'uncertain'
    else:
        kind = 'image' if has_graphics else 'blank'
    return kind, list(dict.fromkeys(reasons))
