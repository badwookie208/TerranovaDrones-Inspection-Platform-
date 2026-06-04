from __future__ import annotations

"""QR-code rendering for the Field tablet panel.

Turns the auto-detected LAN URL into a pixmap the pilot can scan with
their tablet's camera instead of typing the IP. Kept behind a small
helper so the panel module stays focused on Qt wiring, and the QR
output is unit-testable without a Qt event loop.

A small URL-keyed pixmap cache wraps :func:`qr_pixmap` — the URL stays
constant for the lifetime of a server start, and the panel tests
re-build the panel many times against the same URL. The cache mirrors
the value-type Qt-resource discipline established in PR #50 (nav-rail
logo pixmap caching): per-test fresh QImage allocations accumulate on
Windows under offscreen Qt and contribute to the suite abort pattern
documented in the CI flake memory entry.
"""

import io
from collections import OrderedDict

import qrcode
from PySide6.QtGui import QImage, QPixmap

_PIXMAP_CACHE: OrderedDict[tuple[str, int, int], QPixmap] = OrderedDict()
_PIXMAP_CACHE_MAX = 16


def qr_png_bytes(url: str, *, box_size: int = 8, border: int = 2) -> bytes:
    """Render ``url`` as PNG bytes.

    ``box_size`` is the per-module pixel size (default 8 → roughly a
    200-pixel image for a typical 25-module LAN URL, plenty for the
    on-screen + smartphone-camera distance the operator panel sits
    at). ``border`` is the quiet zone in module-widths (QR spec
    minimum is 4; 2 is fine for a clean white plaque background).
    """
    if not url:
        raise ValueError("qr_png_bytes: url is required")
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="#1B2A4A", back_color="#FFFFFF")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def qr_pixmap(url: str, *, box_size: int = 8, border: int = 2) -> QPixmap:
    """Render ``url`` as a :class:`QPixmap` ready to drop into a QLabel.

    Cached by ``(url, box_size, border)`` — QPixmap is a value-type
    Qt resource and per-call ``QImage.loadFromData`` allocations
    accumulate on the Windows runner. The cache is an LRU with cap
    :data:`_PIXMAP_CACHE_MAX` (16 entries) so a long-running operator
    session doesn't grow unbounded if the URL changes per server
    start.
    """
    key = (url, box_size, border)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        _PIXMAP_CACHE.move_to_end(key)
        return cached
    png = qr_png_bytes(url, box_size=box_size, border=border)
    image = QImage()
    image.loadFromData(png, "PNG")
    pixmap = QPixmap.fromImage(image)
    _PIXMAP_CACHE[key] = pixmap
    if len(_PIXMAP_CACHE) > _PIXMAP_CACHE_MAX:
        _PIXMAP_CACHE.popitem(last=False)
    return pixmap
