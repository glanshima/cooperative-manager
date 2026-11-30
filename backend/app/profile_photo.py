"""Server-side preparation of member profile photos (workstream H).

An uploaded photo is decoded and re-encoded before it is ever stored:
that enforces the approved format/size/dimension limits, strips camera
metadata (EXIF, including GPS) the member never agreed to publish, and
rejects polyglot files that pass a magic-byte sniff but are not actually
readable images.
"""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from . import validation

RECODE_QUALITY = 85

_PIL_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}

_UNREADABLE = "The image could not be read. Please choose a different file."


class PhotoRejected(ValueError):
    """The upload is not a usable profile photo; the message is safe to
    show to the member verbatim."""


def prepare_photo(data: bytes, declared_content_type: str) -> tuple[bytes, str, str]:
    """Validate, orient, downscale and re-encode an uploaded photo.

    Returns (encoded_bytes, content_type, extension). The stored bytes are
    always freshly encoded, so nothing from the original file survives
    except the visible pixels.
    """
    detected = validation.detect_image_content_type(data)
    if detected is None or detected != declared_content_type:
        raise PhotoRejected(
            "The photo must be a PNG, JPEG or WebP image whose content matches its declared type."
        )
    if len(data) > validation.MAX_PHOTO_BYTES:
        raise PhotoRejected("The photo is too large (maximum 5 MB).")

    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError):
        raise PhotoRejected(_UNREADABLE)

    pil_format = (image.format or "").upper()
    if _PIL_FORMATS.get(pil_format) != detected:
        raise PhotoRejected(_UNREADABLE)

    # Apply the camera orientation before the metadata is dropped with
    # re-encoding, then cap the longest side at the approved dimension.
    image = ImageOps.exif_transpose(image)
    if max(image.size) > validation.MAX_PHOTO_DIMENSION:
        image.thumbnail(
            (validation.MAX_PHOTO_DIMENSION, validation.MAX_PHOTO_DIMENSION),
            Image.Resampling.LANCZOS,
        )

    if detected == "image/jpeg":
        image = image.convert("RGB")
    elif detected == "image/webp" and image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")
    elif detected == "image/png" and image.mode not in ("1", "L", "P", "RGB", "RGBA", "LA"):
        image = image.convert("RGBA")

    out = io.BytesIO()
    save_kwargs = {"format": pil_format}
    if detected in ("image/jpeg", "image/webp"):
        save_kwargs["quality"] = RECODE_QUALITY
    try:
        image.save(out, **save_kwargs)
    except OSError:
        raise PhotoRejected(_UNREADABLE)

    return out.getvalue(), detected, _EXTENSIONS[detected]
