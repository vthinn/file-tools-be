def route(reasons):
    """Only advise; G1 never invokes OCR or changes a source document."""
    return bool(set(reasons) & {'suspected_garbled_text', 'uncovered_text_image', 'image_only_text'})
