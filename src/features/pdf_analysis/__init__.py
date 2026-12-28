"""Opt-in shared PDF observations. Importing does not load a parser or OCR."""
from .analyzer import analyze_page, analyze_pdf

__all__ = ['analyze_page', 'analyze_pdf']
