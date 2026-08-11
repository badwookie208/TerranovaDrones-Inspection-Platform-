"""A delivered report must not reference the operator's own filesystem.

🔴 THE DEFECT. Both logos were rendered as raw absolute paths, so a delivered
HTML report contained::

    <img class="logo" src="C:\\Users\\badwo\\...\\assets\\terranova_logo.png">

Two customer-facing consequences:

* The logos were **broken for the customer** -- Terranova's own mark and, on the
  real `acme-energy-permian-block-7` report, the customer's own logo too. They
  resolve only on the machine that rendered them.
* The operator's local username and directory layout **shipped inside the
  deliverable**.

⚠️ IT HID BEHIND THE PDF. `html_to_pdf` runs Edge over the same HTML on the same
machine, where the path still resolves, so the PDF looked perfect. Only the HTML
deliverable was wrong, and nobody opens the HTML.

⭐ It was found by the demo-bundle freshness guard failing in CI for a reason
nobody predicted: the rendered path contained the runner's checkout directory
instead of the author's. A machine-dependent render is a defect even when both
machines produce a working report -- which is what made it visible at all.

The customer portal had already solved this independently, with data URIs
(`tnv.customer_portal._embed_image_as_data_uri`). The report never did.
"""
from __future__ import annotations

import re
from pathlib import Path

from tnv.report import _localize_logo_paths

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO = REPO_ROOT / "sites" / "permian-demo-block-a-2026-05-18" / "deliverable"

#: Windows drive-letter path or POSIX absolute path inside an img src.
_ABSOLUTE_SRC = re.compile(r'<img[^>]*src="(?:[A-Za-z]:[\\/]|/)[^"]*"')


# --------------------------------------------------------------------------- #
# The committed deliverable                                                    #
# --------------------------------------------------------------------------- #


def test_the_demo_report_references_no_absolute_path():
    """⭐ The invariant. Nothing in a deliverable may point at a path that only
    exists on the machine that built it."""
    html = (DEMO / "permian-demo-block-a-2026-05-18-inspection-report.html").read_text(
        encoding="utf-8")
    offenders = _ABSOLUTE_SRC.findall(html)
    assert not offenders, (
        f"the delivered report references absolute paths: {offenders[:3]}")


def test_the_logo_travels_with_the_bundle():
    """A relative src is only correct if the file is actually beside the HTML."""
    html = (DEMO / "permian-demo-block-a-2026-05-18-inspection-report.html").read_text(
        encoding="utf-8")
    referenced = re.findall(r'<img class="logo" src="([^"]+)"', html)
    assert referenced, "the report no longer references a brand logo at all"
    for name in referenced:
        assert (DEMO / name).is_file(), f"{name} is referenced but not in the bundle"


# --------------------------------------------------------------------------- #
# _localize_logo_paths                                                         #
# --------------------------------------------------------------------------- #


def _png(tmp_path: Path, name: str) -> Path:
    p = tmp_path / name
    p.write_bytes(b"\x89PNG\r\n\x1a\n")
    return p


def test_an_absolute_path_is_rewritten_and_scheduled_for_copy(tmp_path):
    source = _png(tmp_path, "terranova_logo.png")
    branding = {"logo_path": str(source)}
    copies = _localize_logo_paths(branding, {})
    assert branding["logo_path"] == "terranova-logo.png"
    assert copies == [(source, "terranova-logo.png")]


def test_the_two_logos_do_not_collide(tmp_path):
    """Both are called `logo.png` at source. Copied under one name, the customer's
    logo would silently replace Terranova's on the cover."""
    brand = _png(tmp_path, "brand.png")
    cust = _png(tmp_path, "cust.png")
    branding = {"logo_path": str(brand)}
    customer = {"logo_path": str(cust)}
    copies = _localize_logo_paths(branding, customer)
    names = [name for _src, name in copies]
    assert len(set(names)) == 2, f"logo filenames collide: {names}"
    assert branding["logo_path"] != customer["logo_path"]


def test_the_real_extension_is_kept(tmp_path):
    source = _png(tmp_path, "mark.SVG")
    branding = {"logo_path": str(source)}
    _localize_logo_paths(branding, {})
    assert branding["logo_path"].endswith(".svg")


def test_already_portable_values_are_left_alone():
    """A site configuring its logo some other way must not be broken by this."""
    for value in ("", "logo.png", "data:image/png;base64,AAAA",
                  "https://example.com/logo.png"):
        holder = {"logo_path": value}
        assert _localize_logo_paths(holder, {}) == []
        assert holder["logo_path"] == value


def test_a_missing_source_is_left_alone_not_crashed(tmp_path):
    """A brand asset that has moved must not take down a customer deliverable."""
    missing = str(tmp_path / "does-not-exist.png")
    holder = {"logo_path": missing}
    assert _localize_logo_paths(holder, {}) == []
    assert holder["logo_path"] == missing


def test_a_render_is_machine_independent(tmp_path):
    """⭐ THE PROPERTY THE CI FAILURE WAS ABOUT. The same inputs rendered from
    two different directories must produce the same logo reference -- otherwise
    the artifact encodes where it was built."""
    results = []
    for where in ("machine-a", "machine-b"):
        root = tmp_path / where
        root.mkdir()
        branding = {"logo_path": str(_png(root, "terranova_logo.png"))}
        _localize_logo_paths(branding, {})
        results.append(branding["logo_path"])
    assert results[0] == results[1], f"render depends on its build location: {results}"
