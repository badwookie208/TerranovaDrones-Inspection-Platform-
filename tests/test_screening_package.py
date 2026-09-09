"""The screening deliverable ships as one named file, not a folder.

⛔ ADR-0035 D1. Until now the bundle was sent by **right-clicking a folder in
Windows Explorer** — a folder that sits inside `deliverable_unpublishable/`,
next to a README saying its contents must not be delivered. One wrong
right-click sends the barred siblings.

`tnv screening --package` makes the unit of transfer a single named PDF in
`outbox/`, a directory containing nothing barred. There is no parent folder to
right-click.

⭐ THE PDF IS THE WHOLE DELIVERABLE. It embeds every crop, so it is
self-contained; `screening-report.md`, `README.txt` and `images/` stay behind as
build inputs. A zip would ship the build directory and invite a recipient to
open the markdown instead — which renders raw `![...](images/...)` syntax and no
evidence at all.
"""

import json

import pytest

from tnv.screening import (
    OUTBOX_DIRNAME,
    ScreeningClaimError,
    StalePackageError,
    package_screening_pdf,
)


def _bundle(tmp_path, *, md_newer=False, with_pdf=True):
    b = tmp_path / "deliverable_unpublishable" / "screening"
    (b / "images").mkdir(parents=True)
    (b / "screening-report.md").write_text("# report\n", encoding="utf-8")
    (b / "README.txt").write_text("do not deliver the parent\n", encoding="utf-8")
    (b / "images" / "a_thermal.png").write_bytes(b"\x89PNG")
    if with_pdf:
        pdf = b / "screening-report.pdf"
        pdf.write_bytes(b"%PDF-1.4 selftest")
        import os
        import time
        now = time.time()
        # The export writes both within a second of each other.
        os.utime(pdf, (now, now))
        os.utime(b / "screening-report.md",
                 (now + 60, now + 60) if md_newer else (now - 5, now - 5))
    return tmp_path


# --------------------------------------------------------------------------
# One file, named, hashed
# --------------------------------------------------------------------------

def test_it_stages_exactly_one_pdf(tmp_path):
    site = _bundle(tmp_path)
    out = package_screening_pdf(site, flight_date="2026-08-11",
                                site_slug="block087")
    assert out.name == "block087-thermal-screening-2026-08-11.pdf"
    staged = sorted(p.name for p in (site / OUTBOX_DIRNAME).iterdir())
    assert staged == ["block087-thermal-screening-2026-08-11.pdf",
                      "manifest.json"]


def test_the_build_inputs_are_not_shipped(tmp_path):
    """⛔ THE POINT OF D1. The markdown, the README and 300 crops stay where
    they are — the outbox holds nothing a recipient could open instead of the
    document."""
    site = _bundle(tmp_path)
    package_screening_pdf(site, flight_date="2026-08-11", site_slug="b")
    names = {p.name for p in (site / OUTBOX_DIRNAME).iterdir()}
    assert not any(n.endswith(".md") for n in names)
    assert "README.txt" not in names
    assert not any((site / OUTBOX_DIRNAME / n).is_dir() for n in names)


def test_the_manifest_hash_matches_the_staged_file(tmp_path):
    """A manifest whose hash does not match the file beside it is worse than
    no manifest — it certifies the wrong bytes."""
    import hashlib

    site = _bundle(tmp_path)
    out = package_screening_pdf(site, flight_date="d", site_slug="s")
    m = json.loads((site / OUTBOX_DIRNAME / "manifest.json")
                   .read_text(encoding="utf-8"))
    assert m["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert m["size_bytes"] == out.stat().st_size
    assert m["file"] == out.name


def test_the_manifest_states_what_the_file_does_not_claim(tmp_path):
    """The artefact leaves the directory whose README explained its limits, so
    the limits travel with it."""
    site = _bundle(tmp_path)
    package_screening_pdf(site, flight_date="d", site_slug="s")
    m = json.loads((site / OUTBOX_DIRNAME / "manifest.json")
                   .read_text(encoding="utf-8"))
    assert "no total" in m["claim"]
    assert "Not a complete list" in m["claim"]


# --------------------------------------------------------------------------
# It refuses rather than staging something wrong
# --------------------------------------------------------------------------

def test_a_missing_pdf_refuses(tmp_path):
    """A markdown-only bundle must not be staged: the crops do not render for
    a recipient, so the evidence for every finding is absent."""
    site = _bundle(tmp_path, with_pdf=False)
    with pytest.raises(ScreeningClaimError, match="no screening PDF"):
        package_screening_pdf(site)


def test_a_stale_pdf_refuses(tmp_path):
    """🔴 THE ONE WORTH HAVING. A markdown newer than the PDF means a
    regeneration that did not reach the renderer — and the PDF is the file a
    customer opens. #813 guards this at render time; this is the moment the
    file is committed to."""
    site = _bundle(tmp_path, md_newer=True)
    with pytest.raises(StalePackageError, match="newer than"):
        package_screening_pdf(site)


def test_a_refusal_stages_nothing(tmp_path):
    """⛔ A refusal that leaves a file behind is worse than no refusal: the
    operator sees an outbox with a PDF in it."""
    site = _bundle(tmp_path, md_newer=True)
    with pytest.raises(StalePackageError):
        package_screening_pdf(site)
    outbox = site / OUTBOX_DIRNAME
    assert not outbox.exists() or not list(outbox.glob("*.pdf"))


# --------------------------------------------------------------------------
# The outbox is swept
# --------------------------------------------------------------------------

def test_a_superseded_package_is_removed(tmp_path):
    """🔴 AN OUTBOX NOBODY CLEARS accumulates deliverables that all look
    current — and every file in this directory is one somebody may send. Same
    stale-artefact class the export already guards one level up."""
    site = _bundle(tmp_path)
    outbox = site / OUTBOX_DIRNAME
    outbox.mkdir()
    (outbox / "block087-thermal-screening-2026-07-01.pdf").write_bytes(b"old")
    package_screening_pdf(site, flight_date="2026-08-11", site_slug="block087")
    names = {p.name for p in outbox.iterdir()}
    assert "block087-thermal-screening-2026-07-01.pdf" not in names
    assert "block087-thermal-screening-2026-08-11.pdf" in names


def test_repackaging_the_same_file_is_idempotent(tmp_path):
    """Running it twice must leave one PDF, not delete the one just written."""
    site = _bundle(tmp_path)
    for _ in range(2):
        package_screening_pdf(site, flight_date="d", site_slug="s")
    pdfs = list((site / OUTBOX_DIRNAME).glob("*.pdf"))
    assert len(pdfs) == 1


# --------------------------------------------------------------------------
# Where it lives
# --------------------------------------------------------------------------

def test_the_outbox_is_a_sibling_not_a_child(tmp_path):
    """ADR-0035 D3: `deliverable/` and `deliverable_unpublishable/` name CLAIM
    STRENGTH; `outbox/` names STATE. Nesting it under either would assert a
    claim strength this artefact does not have."""
    site = _bundle(tmp_path)
    out = package_screening_pdf(site, flight_date="d", site_slug="s")
    assert out.parent == site / "outbox"
    assert "deliverable" not in str(out.parent.relative_to(site))


def test_the_source_bundle_is_left_untouched(tmp_path):
    """Packaging copies. The build directory is still the record of what was
    produced, and a later re-package must find it intact."""
    site = _bundle(tmp_path)
    bundle = site / "deliverable_unpublishable" / "screening"
    before = sorted(p.name for p in bundle.rglob("*"))
    package_screening_pdf(site, flight_date="d", site_slug="s")
    assert sorted(p.name for p in bundle.rglob("*")) == before
