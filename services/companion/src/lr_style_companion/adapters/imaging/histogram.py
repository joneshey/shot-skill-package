import io

import numpy as np
from PIL import Image, UnidentifiedImageError

from ...domain.errors import DomainValidationError
from ...domain.models import Histogram, HistogramMetrics, HistogramSpec
from ...ports.histogram import AnalyzedImage

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float64)


def _normalized_histogram(values: np.ndarray, spec: HistogramSpec) -> list[float]:
    low, high = spec.value_range
    counts, _ = np.histogram(values, bins=spec.bins, range=(low, high))
    total = int(counts.sum())
    if total == 0:
        return [0.0] * spec.bins
    return [round(float(count) / total, 6) for count in counts]


class PillowHistogramAnalyzer:
    color_space = "srgb_assumed"

    def analyze(
        self,
        image_bytes: bytes,
        *,
        preview_id: str,
        photo_key: str,
        settings_fingerprint: str,
        spec: HistogramSpec | None = None,
    ) -> AnalyzedImage:
        histogram_spec = spec or HistogramSpec()
        try:
            with Image.open(io.BytesIO(image_bytes)) as image:
                if image.format not in ("JPEG", "MPO"):
                    raise DomainValidationError("preview must be a JPEG image")
                rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
        except UnidentifiedImageError as exc:
            raise DomainValidationError("preview is not a readable image") from exc

        height, width = rgb.shape[:2]
        red = rgb[:, :, 0].astype(np.float64)
        green = rgb[:, :, 1].astype(np.float64)
        blue = rgb[:, :, 2].astype(np.float64)
        luma = red * float(_LUMA_WEIGHTS[0]) + green * float(_LUMA_WEIGHTS[1]) + blue * float(_LUMA_WEIGHTS[2])
        channels = {
            "r": _normalized_histogram(red, histogram_spec),
            "g": _normalized_histogram(green, histogram_spec),
            "b": _normalized_histogram(blue, histogram_spec),
            "luma": _normalized_histogram(luma, histogram_spec),
        }
        metrics = HistogramMetrics(
            luma_mean=round(float(luma.mean()), 4),
            luma_std=round(float(luma.std()), 4),
            highlight_clip_fraction=round(float(np.mean(luma >= 250.0)), 6),
            shadow_clip_fraction=round(float(np.mean(luma <= 5.0)), 6),
        )
        histogram = Histogram(
            preview_id=preview_id,
            photo_key=photo_key,
            settings_fingerprint=settings_fingerprint,
            spec=histogram_spec,
            channels=channels,
            metrics=metrics,
        )
        return AnalyzedImage(
            histogram=histogram,
            width=width,
            height=height,
            mime="image/jpeg",
            color_space=self.color_space,
        )
