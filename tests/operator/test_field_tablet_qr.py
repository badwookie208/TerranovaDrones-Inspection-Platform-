from __future__ import annotations

"""Tests for the field-tablet QR-code helper."""

import pytest

pytest.importorskip("qrcode")
pytest.importorskip("PySide6")

from terranova_operator.field_tablet.qr import qr_png_bytes, qr_pixmap


def test_qr_png_bytes_has_png_signature():
    data = qr_png_bytes("http://192.168.1.42:8765/")
    # PNG files always start with 89 50 4E 47 0D 0A 1A 0A
    assert data[:8] == b"\x89PNG\r\n\x1a\n"


def test_qr_png_bytes_changes_with_url():
    a = qr_png_bytes("http://192.168.1.42:8765/")
    b = qr_png_bytes("http://10.0.0.5:8765/")
    assert a != b


def test_qr_png_bytes_rejects_empty():
    with pytest.raises(ValueError):
        qr_png_bytes("")


def test_qr_pixmap_returns_non_null_image(qtbot):
    pixmap = qr_pixmap("http://192.168.1.42:8765/")
    assert not pixmap.isNull()
    # box_size=8 + 2-module quiet zone → at least 50 px even for the
    # smallest version-1 QR (21 modules × 8 = 168 + borders).
    assert pixmap.width() >= 100
    assert pixmap.height() >= 100
    # Square (QR codes are always square).
    assert pixmap.width() == pixmap.height()


def test_qr_pixmap_scales_with_box_size(qtbot):
    small = qr_pixmap("http://192.168.1.42:8765/", box_size=4)
    big = qr_pixmap("http://192.168.1.42:8765/", box_size=12)
    assert big.width() > small.width()


def test_qr_pixmap_repeated_call_same_url_returns_cached_pixmap(qtbot):
    """Per-call QImage / QPixmap allocations on Windows are part of
    the CI-flake hypothesis (PR #60). The cache deduplicates them when
    the URL is unchanged."""
    a = qr_pixmap("http://192.168.1.42:8765/")
    b = qr_pixmap("http://192.168.1.42:8765/")
    assert a is b
