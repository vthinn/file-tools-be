"""Content-free analysis contracts. Coordinates use visible-page top-left points."""
from dataclasses import dataclass, field
import math


@dataclass(frozen=True)
class Affine:
    a: float = 1
    b: float = 0
    c: float = 0
    d: float = 1
    e: float = 0
    f: float = 0

    def point(self, x, y):
        return self.a*x+self.c*y+self.e, self.b*x+self.d*y+self.f

    def inverse(self):
        determinant = self.a*self.d-self.b*self.c
        if not math.isfinite(determinant) or abs(determinant) < 1e-12:
            raise ValueError('Non-invertible coordinate transform')
        return Affine(self.d/determinant, -self.b/determinant,
                      -self.c/determinant, self.a/determinant,
                      (self.c*self.f-self.d*self.e)/determinant,
                      (self.b*self.e-self.a*self.f)/determinant)


@dataclass(frozen=True)
class TextQuality:
    characters: int
    useful_ratio: float
    replacement_ratio: float
    suspect: bool


@dataclass
class Region:
    bbox: tuple
    kind: str
    source: str
    order: int
    needs_ocr: bool = False
    reasons: list = field(default_factory=list)
    evidence: dict = field(default_factory=dict)


@dataclass
class PageAnalysis:
    page: int
    width: float
    height: float
    rotation: int
    visible_box: tuple
    source_to_visible: Affine
    kind: str
    quality: TextQuality
    needs_ocr: bool
    reasons: list
    image_coverage: float
    text_coverage: float
    regions: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def summary(self):
        # Only bounded counts/reasons go to a worker. Region evidence stays local.
        return {'page': self.page, 'kind': self.kind, 'needs_ocr': self.needs_ocr,
                'reasons': self.reasons, 'warnings': self.warnings,
                'text_characters': self.quality.characters,
                'image_coverage': self.image_coverage, 'text_coverage': self.text_coverage,
                'regions': len(self.regions)}


@dataclass
class DocumentAnalysis:
    pages: list
    total_pages: int
    schema_version: int = 1

    def summary(self):
        return {'schema_version': self.schema_version,
                'page_count': self.total_pages, 'selected_pages': len(self.pages),
                'pages': [p.summary() for p in self.pages]}
