"""Image normalization helpers.

Phones (iPhone in particular) upload HEIC by default. Browsers + the PDF
renderer + most CDN image services can't display HEIC, so we convert at
upload time to JPEG. This module centralizes the Pillow + pillow-heif wiring.

Lazy imports — Pillow isn't required to import this module; the actual
conversion paths import it on demand and surface a clear warning if the
optional dep isn't installed.
"""
from __future__ import annotations

import io
from pathlib import Path

from app.core.logging import get_logger

log = get_logger(__name__)

_HEIC_SUFFIXES = {".heic", ".heif"}


def _register_heif_opener() -> bool:
    """Idempotent: register the pillow-heif Pillow plugin. Returns False on
    missing dep (caller should fall back to passing the file through)."""
    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        return True
    except ImportError:
        log.warning("pillow_heif_not_installed_heic_uploads_will_pass_through")
        return False


def normalize_image_for_web(
    local_path: Path, suffix: str
) -> tuple[Path, str]:
    """If the file is HEIC, re-encode as JPEG in place; return (path, suffix).

    Non-HEIC files pass through unchanged. The output path may differ from the
    input (we write the JPEG next to the temp file and unlink the original
    HEIC). The caller is responsible for deleting the returned path when done.
    """
    sfx = suffix.lower()
    if sfx not in _HEIC_SUFFIXES:
        return local_path, suffix

    if not _register_heif_opener():
        # Pillow-heif missing: hand the HEIC through, but warn loudly so the
        # operator wires the dep in.
        return local_path, suffix

    try:
        from PIL import Image
    except ImportError:
        log.warning("pillow_not_installed_heic_uploads_will_pass_through")
        return local_path, suffix

    try:
        with Image.open(local_path) as im:
            im = im.convert("RGB")
            jpeg_path = local_path.with_suffix(".jpg")
            im.save(jpeg_path, format="JPEG", quality=85, optimize=True)
    except Exception as e:
        log.warning(
            "heic_to_jpeg_conversion_failed_passthrough",
            error=str(e),
            path=str(local_path),
        )
        return local_path, suffix

    # Drop the original HEIC. If unlink fails we still return the JPEG path.
    try:
        local_path.unlink(missing_ok=True)
    except Exception:
        pass

    log.info("heic_converted_to_jpeg", original=str(local_path), output=str(jpeg_path))
    return jpeg_path, ".jpg"


def fetch_image_bytes(url: str) -> bytes | None:
    """Pull image bytes for a backend storage URI.

    Handles:
      - `s3://bucket/key` → boto3 GetObject (uses the configured S3 endpoint)
      - `http(s)://...` → httpx
      - `file://path` or bare path → filesystem
    Returns None on any failure (caller falls back to whatever they had).
    """
    if not url:
        return None
    try:
        if url.startswith("s3://"):
            return _fetch_s3(url)
        if url.startswith("http://") or url.startswith("https://"):
            import httpx

            with httpx.Client(timeout=10.0) as client:
                r = client.get(url)
                r.raise_for_status()
                return r.content
        # file:// or bare path
        cleaned = url.replace("file://", "", 1)
        return Path(cleaned).read_bytes()
    except Exception as e:
        log.warning("image_fetch_failed", url=url, error=str(e))
        return None


def _fetch_s3(s3_uri: str) -> bytes | None:
    from app.core.config import get_settings

    settings = get_settings()
    if not settings.s3_bucket:
        log.warning("s3_uri_fetch_no_bucket_configured", uri=s3_uri)
        return None
    try:
        import boto3
        from botocore.client import Config as BotoConfig
    except ImportError:
        log.warning("boto3_not_installed_cannot_fetch_s3")
        return None

    # s3://bucket/key
    rest = s3_uri[len("s3://") :]
    bucket, _, key = rest.partition("/")
    if not key:
        return None

    kwargs: dict = {
        "region_name": settings.s3_region,
        "config": BotoConfig(signature_version="s3v4"),
    }
    if settings.s3_endpoint:
        kwargs["endpoint_url"] = settings.s3_endpoint
    if settings.s3_access_key:
        kwargs["aws_access_key_id"] = settings.s3_access_key
    if settings.s3_secret_key:
        kwargs["aws_secret_access_key"] = settings.s3_secret_key

    client = boto3.client("s3", **kwargs)
    obj = client.get_object(Bucket=bucket, Key=key)
    return obj["Body"].read()


def url_to_compressed_data_uri(
    url: str | None, max_dim: int = 1200, quality: int = 80
) -> str | None:
    """Fetch a storage URL, downsample, return a `data:image/jpeg;base64,…` URI.

    Used by the PDF renderer to keep report file size bounded — a 200-defect
    inspection report can otherwise balloon past 15 MB once each thermal +
    RGB pair embeds at full resolution. Returns None on any failure; the
    template falls back to the original URL (or "no image" placeholder).
    """
    if not url:
        return None
    raw = fetch_image_bytes(url)
    if raw is None:
        return None
    compressed = resize_to_max_dimension(raw, max_dim=max_dim, quality=quality)
    import base64

    return f"data:image/jpeg;base64,{base64.b64encode(compressed).decode('ascii')}"


def resize_to_max_dimension(
    image_bytes: bytes, max_dim: int = 1600, quality: int = 82
) -> bytes:
    """Downsample an image so neither dimension exceeds max_dim. Returns the
    re-encoded JPEG bytes. Used by the PDF report renderer to keep PDF
    file-size bounded for inspections with many high-res thermal images.

    Returns the input unchanged if Pillow isn't available or the image is
    already smaller than the target.
    """
    try:
        from PIL import Image
    except ImportError:
        log.warning("pillow_not_installed_image_resize_skipped")
        return image_bytes

    try:
        with Image.open(io.BytesIO(image_bytes)) as im:
            im = im.convert("RGB")
            w, h = im.size
            if max(w, h) <= max_dim:
                # Already small enough — but still re-encode at the requested
                # quality so wildly oversized JPEGs from cameras shrink.
                buf = io.BytesIO()
                im.save(buf, format="JPEG", quality=quality, optimize=True)
                return buf.getvalue()
            scale = max_dim / max(w, h)
            new_size = (int(w * scale), int(h * scale))
            im = im.resize(new_size, Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue()
    except Exception as e:
        log.warning("image_resize_failed_passthrough", error=str(e))
        return image_bytes
