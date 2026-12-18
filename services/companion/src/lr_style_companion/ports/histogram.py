from dataclasses import dataclass
from typing import Protocol

from ..domain.models import Histogram, HistogramSpec


@dataclass(frozen=True)
class AnalyzedImage:
    histogram: Histogram
    width: int
    height: int
    mime: str
    color_space: str


class HistogramAnalyzer(Protocol):
    def analyze(
        self,
        image_bytes: bytes,
        *,
        preview_id: str,
        photo_key: str,
        settings_fingerprint: str,
        spec: HistogramSpec | None = None,
    ) -> AnalyzedImage: ...
