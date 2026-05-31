from __future__ import annotations

"""
Tests for the standalone customer portal generator.

Covers:
- Output HTML file is produced at the expected path
- All anomaly IDs are embedded in the page (table rows + JSON data)
- Thumbnails are embedded as base64 data URIs (not file:// URLs that
  would break on a USB stick / when emailed)
- The file is SELF-CONTAINED: no external <script src=> or <link href=>
  pointing at network URLs (CDN-free)
- The embedded ANOMALIES JavaScript constant parses to the correct
  number of anomaly records
"""

import base64
import json
import re
from pathlib import Path

from tnv.customer_portal import _embed_image_as_data_uri, render_portal


REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_SITE = REPO_ROOT / "sites" / "permian-demo-block-a-2026-05-18"


def test_portal_html_produced() -> None:
    out = render_portal(SAMPLE_SITE)
    assert out.exists()
    assert out.suffix == ".html"
    assert out.name.endswith("-customer-portal.html")
    # Sanity check: substantive content (not an empty shell).
    assert out.stat().st_size > 50_000  # at least 50 KB (most weight is base64 images)


def test_portal_contains_all_anomaly_ids() -> None:
    out = render_portal(SAMPLE_SITE)
    html = out.read_text(encoding="utf-8")
    anomalies = json.loads(
        (SAMPLE_SITE / "analysis" / "anomalies.json").read_text(encoding="utf-8")
    )
    assert anomalies, "sample site should have anomalies"
    for a in anomalies:
        assert a["id"] in html, f"anomaly {a['id']} missing from portal HTML"


def test_portal_embeds_thumbnails_as_data_uri_not_file_url() -> None:
    """Portal must be self-contained — base64 data: URIs, not file:// references."""
    out = render_portal(SAMPLE_SITE)
    html = out.read_text(encoding="utf-8")
    # The embedded JSON should have data: URIs.
    assert "data:image/png;base64," in html
    # And NOT file:// references (which would break when emailed / on USB).
    assert "file:///" not in html
    assert "file://" not in html


def test_portal_no_external_cdn_references() -> None:
    """No <script src="https://..."> or <link href="https://..."> deps."""
    out = render_portal(SAMPLE_SITE)
    html = out.read_text(encoding="utf-8")
    # Look for src= or href= pointing at http/https resources.
    external_pattern = re.compile(r'(?:src|href)\s*=\s*["\'](https?://[^"\']+)["\']')
    matches = external_pattern.findall(html)
    assert matches == [], (
        f"portal should be CDN-free; found external refs: {matches}"
    )


def test_portal_embedded_anomalies_json_count() -> None:
    """The embedded ANOMALIES = [...] JS literal must parse + contain all anomalies."""
    out = render_portal(SAMPLE_SITE)
    html = out.read_text(encoding="utf-8")
    # Extract the embedded JSON between `const ANOMALIES = ` and the next semicolon
    # at the end of a line.
    m = re.search(r"const ANOMALIES = (\[.*?\]);", html, re.DOTALL)
    assert m is not None, "ANOMALIES = [...] constant not found in portal HTML"
    embedded = json.loads(m.group(1))
    on_disk = json.loads(
        (SAMPLE_SITE / "analysis" / "anomalies.json").read_text(encoding="utf-8")
    )
    assert len(embedded) == len(on_disk)
    # Round-trip: each embedded entry should have the same id, class_slug, severity, priority.
    by_id_disk = {a["id"]: a for a in on_disk}
    for e in embedded:
        d = by_id_disk[e["id"]]
        assert e["class_slug"] == d["class_slug"]
        assert e["severity"] == d["severity"]
        assert e["priority"] == d["priority"]


def test_portal_priority_pill_styles_present() -> None:
    """All 4 priority-pill colors must be defined in inline CSS."""
    out = render_portal(SAMPLE_SITE)
    html = out.read_text(encoding="utf-8")
    for p in ("P0", "P1", "P2", "P3"):
        assert f".priority-{p}" in html, f"missing CSS class .priority-{p}"


def test_portal_cfo_headline_card_when_recoverable() -> None:
    """If summary.p1_recoverable_annual_usd > 0, the headline card renders."""
    out = render_portal(SAMPLE_SITE)
    html = out.read_text(encoding="utf-8")
    summary = json.loads(
        (SAMPLE_SITE / "analysis" / "summary.json").read_text(encoding="utf-8")
    )
    if summary.get("p1_recoverable_annual_usd", 0) > 0:
        assert "Estimated Annual Loss Recoverable" in html


# --------------------------------------------------------------------------- #
# Helper unit tests
# --------------------------------------------------------------------------- #


def test_embed_image_returns_none_for_missing_path(tmp_path: Path) -> None:
    assert _embed_image_as_data_uri(None) is None
    assert _embed_image_as_data_uri("") is None
    assert _embed_image_as_data_uri(str(tmp_path / "does_not_exist.png")) is None


def test_embed_image_round_trips_png_bytes(tmp_path: Path) -> None:
    """Encoding then decoding the data URI returns the original PNG bytes."""
    # Minimal valid PNG (8-byte signature + bare IHDR/IDAT/IEND is overkill;
    # for the encoder we only need the bytes to be readable).
    test_bytes = b"\x89PNG\r\n\x1a\n" + b"PAYLOAD" * 50
    png_path = tmp_path / "sample.png"
    png_path.write_bytes(test_bytes)
    uri = _embed_image_as_data_uri(str(png_path))
    assert uri is not None
    assert uri.startswith("data:image/png;base64,")
    decoded = base64.b64decode(uri.split(",", 1)[1])
    assert decoded == test_bytes


def test_embed_image_strips_file_url_prefix(tmp_path: Path) -> None:
    """anomalies.json stores file:/// URLs; the embedder must resolve them."""
    test_bytes = b"\x89PNG\r\n\x1a\nXYZ"
    png_path = tmp_path / "sample.png"
    png_path.write_bytes(test_bytes)
    file_url = f"file:///{png_path.as_posix()}"
    uri = _embed_image_as_data_uri(file_url)
    assert uri is not None
    assert uri.startswith("data:image/png;base64,")


# --------------------------------------------------------------------------- #
# Determinism                                                                  #
# --------------------------------------------------------------------------- #


def test_render_portal_with_explicit_timestamp_is_byte_deterministic() -> None:
    """Two calls with the same generated_at against the same site_dir
    must produce byte-identical HTML. Closes the demo-bundle drift
    where re-running the generator rewrote permian-demo-block-a-…
    -customer-portal.html with only a timestamp change."""
    first = render_portal(SAMPLE_SITE, generated_at="2026-05-31 17:04")
    bytes_first = first.read_bytes()
    second = render_portal(SAMPLE_SITE, generated_at="2026-05-31 17:04")
    bytes_second = second.read_bytes()
    assert bytes_first == bytes_second


def test_render_portal_embeds_the_passed_timestamp() -> None:
    out = render_portal(SAMPLE_SITE, generated_at="2026-12-31 23:59")
    body = out.read_text(encoding="utf-8")
    assert "2026-12-31 23:59" in body


def test_render_portal_default_timestamp_uses_now() -> None:
    """When generated_at is omitted the wall-clock fallback fires —
    preserves the CLI / wizard behaviour. We don't assert the exact
    timestamp (it's `now()`); the previous test covers the explicit
    path."""
    out = render_portal(SAMPLE_SITE)
    body = out.read_text(encoding="utf-8")
    # Should contain a YYYY-MM-DD HH:MM looking string in the header.
    assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", body)


def test_render_portal_inline_json_uses_sort_keys() -> None:
    """The ANOMALIES const should serialise with stable key order so
    even mismatched insertion orders in the input list produce
    identical output."""
    out = render_portal(SAMPLE_SITE, generated_at="2026-05-31 17:04")
    html = out.read_text(encoding="utf-8")
    # Pull the inline JSON out of the script block. Cheap test: confirm
    # within each anomaly object 'id' comes before 'lat' (alphabetical),
    # i.e. the object {"id":"A-001","lat":...} would NOT appear as
    # {"lat":...,"id":"A-001",...} with sort_keys=True.
    m = re.search(r'const ANOMALIES = (\[.*?\]);', html, flags=re.DOTALL)
    assert m, "ANOMALIES const not found in inline script"
    arr = json.loads(m.group(1))
    assert arr, "expected at least one anomaly in the inline JSON"
    first = arr[0]
    keys = list(first.keys())
    # sort_keys=True forces alphabetical key order; a few sanity points
    # along that alphabet:
    assert keys == sorted(keys)
