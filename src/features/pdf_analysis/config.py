from dataclasses import dataclass
import math


@dataclass(frozen=True)
class AnalysisConfig:
    # G1 QA limits, independent of production upload limits.
    max_pages: int = 100
    max_images_per_page: int = 40
    max_chars_per_page: int = 100_000
    max_page_side: float = 2400
    probe_long_edge: int = 900
    max_probe_pixels: int = 1_000_000
    max_seconds: float = 30
    min_useful_ratio: float = .25
    max_replacement_ratio: float = .02
    min_image_area: float = .005

    def __post_init__(self):
        for name in ('max_pages', 'max_images_per_page', 'max_chars_per_page',
                     'probe_long_edge', 'max_probe_pixels'):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError('Invalid analysis configuration')
        if not all(math.isfinite(v) and v > 0 for v in (self.max_seconds, self.max_page_side)):
            raise ValueError('Invalid analysis budget')
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in (
                self.min_useful_ratio, self.max_replacement_ratio, self.min_image_area)):
            raise ValueError('Invalid analysis ratio')
