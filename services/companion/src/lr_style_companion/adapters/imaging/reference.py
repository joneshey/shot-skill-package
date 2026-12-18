import io

from PIL import Image, ImageOps, UnidentifiedImageError

from ...domain.errors import DomainValidationError
from ...ports.images import PreparedReferenceImage

_MAX_SIDE = 1024


class PillowReferenceImageProcessor:
    def prepare(self, image_bytes: bytes) -> PreparedReferenceImage:
        if not image_bytes:
            raise DomainValidationError("reference image is empty")
        try:
            with Image.open(io.BytesIO(image_bytes)) as source:
                image = ImageOps.exif_transpose(source)
                if image.mode in ("RGBA", "LA") or (
                    image.mode == "P" and "transparency" in image.info
                ):
                    rgba = image.convert("RGBA")
                    background = Image.new("RGB", rgba.size, (255, 255, 255))
                    background.paste(rgba, mask=rgba.getchannel("A"))
                    rgb = background
                else:
                    rgb = image.convert("RGB")
                rgb.thumbnail((_MAX_SIDE, _MAX_SIDE))
                width, height = rgb.size
                output = io.BytesIO()
                rgb.save(output, format="JPEG", quality=90)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
            raise DomainValidationError("reference image is not a readable image") from exc
        return PreparedReferenceImage(
            preview_bytes=output.getvalue(),
            width=width,
            height=height,
            mime="image/jpeg",
        )
