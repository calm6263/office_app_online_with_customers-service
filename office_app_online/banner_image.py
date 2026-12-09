"""Validate and normalize a manager-provided public banner image."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError


MAX_BANNER_BYTES = 5 * 1024 * 1024


def normalize_banner_image(upload):
    payload = upload.read(MAX_BANNER_BYTES + 1)
    if not payload or len(payload) > MAX_BANNER_BYTES:
        raise ValueError("Invalid banner size")

    try:
        with Image.open(BytesIO(payload), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > 16_000_000 or getattr(source, "n_frames", 1) != 1:
                raise ValueError("Invalid banner dimensions")
            transposed = ImageOps.exif_transpose(source)
            image = transposed.convert("RGB")
            image.thumbnail((1440, 900))
            output = BytesIO()
            image.save(output, "WEBP", quality=84)
            return output.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("Invalid banner image") from exc
