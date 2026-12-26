# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import hashlib
import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps

from loamgrid_core.scouting.validation import mime_to_extension, sniff_image_mime_type

MAX_IMAGE_PIXELS = 40_000_000
DEFAULT_MAX_DIMENSION_PX = 2400
DEFAULT_THUMB_MAX_PX = 480


class ExifSanitizationError(ValueError):
    """Raised when an uploaded image fails validation, decoding, or EXIF stripping checks."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


@dataclass(frozen=True, slots=True)
class SanitizedImageBundle:
    """EXIF-stripped clean image and WebP thumbnail generated exclusively in the worker."""

    clean_bytes: bytes
    thumbnail_bytes: bytes
    width_px: int
    height_px: int
    verified_mime_type: str
    file_ext: str
    sha256_checksum: str


def _reconstruct_clean_image(img: Image.Image, *, allow_alpha: bool) -> Image.Image:
    """Copy pixel data onto a fresh Image canvas to guarantee zero EXIF/XMP/ICC/text metadata."""
    has_alpha = allow_alpha and (
        img.mode in {"RGBA", "LA", "PA"}
        or (img.mode == "P" and "transparency" in img.info)
    )
    target_mode = "RGBA" if has_alpha else "RGB"
    converted = img.convert(target_mode)
    clean_img = Image.new(target_mode, converted.size)
    clean_img.paste(converted)
    return clean_img


def sanitize_image_bytes(
    raw_bytes: bytes,
    *,
    max_dimension_px: int = DEFAULT_MAX_DIMENSION_PX,
    thumb_max_px: int = DEFAULT_THUMB_MAX_PX,
) -> SanitizedImageBundle:
    """Validate, transpose, downscale, strip all EXIF/metadata, and generate a WebP thumbnail."""
    if not raw_bytes:
        raise ExifSanitizationError("empty_file", "Uploaded attachment payload is empty.")

    sniffed_mime = sniff_image_mime_type(raw_bytes[:32])
    if sniffed_mime is None:
        raise ExifSanitizationError(
            "invalid_image_magic_bytes",
            "Uploaded attachment bytes do not match JPEG, PNG, or WebP headers.",
        )

    previous_max_pixels = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                with Image.open(io.BytesIO(raw_bytes)) as opened:
                    detected_format = (opened.format or "").upper()
                    if detected_format not in {"JPEG", "PNG", "WEBP"}:
                        raise ExifSanitizationError(
                            "unsupported_image_format",
                            f"Unsupported image format: {detected_format or 'unknown'}.",
                        )
                    if getattr(opened, "is_animated", False) or getattr(opened, "n_frames", 1) > 1:
                        raise ExifSanitizationError(
                            "animated_images_not_supported",
                            "Animated multi-frame images are not supported.",
                        )
                    opened.load()
                    transposed = ImageOps.exif_transpose(opened)
            except ExifSanitizationError:
                raise
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                raise ExifSanitizationError(
                    "decompression_bomb_rejected",
                    "Image dimensions exceed the 40 megapixel safety ceiling.",
                ) from exc
            except Exception as exc:
                raise ExifSanitizationError(
                    "corrupted_image",
                    f"Image payload could not be decoded safely ({type(exc).__name__}).",
                ) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_max_pixels

    if max(transposed.width, transposed.height) > max_dimension_px:
        transposed.thumbnail(
            (max_dimension_px, max_dimension_px),
            Image.Resampling.LANCZOS,
        )

    allow_alpha = detected_format in {"PNG", "WEBP"}
    clean_img = _reconstruct_clean_image(transposed, allow_alpha=allow_alpha)
    width_px, height_px = clean_img.size

    clean_buf = io.BytesIO()
    if detected_format == "JPEG":
        clean_img.save(clean_buf, format="JPEG", quality=86, optimize=True)
        verified_mime = "image/jpeg"
    elif detected_format == "PNG":
        clean_img.save(clean_buf, format="PNG", optimize=True)
        verified_mime = "image/png"
    else:
        clean_img.save(clean_buf, format="WEBP", quality=84)
        verified_mime = "image/webp"

    clean_bytes = clean_buf.getvalue()

    # Post-check: verify zero EXIF, XMP, ICC, or PNG text metadata survives on output bytes.
    with Image.open(io.BytesIO(clean_bytes)) as verify_img:
        verify_img.load()
        has_exif = len(verify_img.getexif()) != 0 or bool(verify_img.info.get("exif"))
        has_meta_info = any(
            isinstance(k, str)
            and (
                k.lower() in {"exif", "xmp", "icc_profile", "photoshop", "iptc", "comment"}
                or k.lower().startswith(("raw profile", "xml:", "xmp", "exif"))
            )
            for k in verify_img.info
        )
        has_png_text = bool(getattr(verify_img, "text", None))
        if has_exif or has_meta_info or has_png_text:
            raise ExifSanitizationError(
                "exif_verification_failed",
                "Sanitized image unexpectedly retained metadata.",
            )

    thumb_source = clean_img.copy()
    thumb_source.thumbnail((thumb_max_px, thumb_max_px), Image.Resampling.LANCZOS)
    thumb_clean = _reconstruct_clean_image(thumb_source, allow_alpha=True)
    thumb_buf = io.BytesIO()
    thumb_clean.save(thumb_buf, format="WEBP", quality=80)
    thumbnail_bytes = thumb_buf.getvalue()

    return SanitizedImageBundle(
        clean_bytes=clean_bytes,
        thumbnail_bytes=thumbnail_bytes,
        width_px=width_px,
        height_px=height_px,
        verified_mime_type=verified_mime,
        file_ext=mime_to_extension(verified_mime),
        sha256_checksum=hashlib.sha256(clean_bytes).hexdigest(),
    )
