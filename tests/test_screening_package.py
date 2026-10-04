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
    ENTRIES_FILENAME,
    OUTBOX_DIRNAME,
    ScreeningClaimError,
    StalePackageError,
    package_screening_pdf,
)

#: A minimal row that passes both claim gates: no forbidden field, and a
#: model_version whose stage is deliverable.
_GOOD_ROW = {
    "detection_id": "d1",
    "module_id": "m1",
    "verdict_class": "multi_cell_hotspot",
    "model_version": "hotspot_unet-prod",
    "delta_t_c": 11.4,
    "lat": 32.1,
    "lon": -102.5,
}


def _bundle(tmp_path, *, md_newer=False, with_pdf=True, with_md=True,
            entries=None, with_entries=True):
    b = tmp_path / "deliverable_unpublishable" / "screening"
    (b / "images").mkdir(parents=True)
    if with_md:
        (b / "screening-report.md").write_text("# report\n", encoding="utf-8")
    (b / "README.txt").write_text("do not deliver the parent\n", encoding="utf-8")
    if with_entries:
        (b / ENTRIES_FILENAME).write_text(
            json.dumps({"entries": entries if entries is not None
                        else [dict(_GOOD_ROW)]}), encoding="utf-8")
    (b / "images" / "a_thermal.png").write_bytes(b"\x89PNG")
    if with_pdf:
        pdf = b / "screening-report.pdf"
        pdf.write_bytes(b"%PDF-1.4 selftest")
        import os
        import time
        now = time.time()
        # The export writes both within a second of each other.
        os.utime(pdf, (now, now))
        if with_md:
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
    assert "unmeasured recall" in m["claim"]
    assert "no loss estimate" in m["claim"]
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


# --------------------------------------------------------------------------
# ADR-0035 Rule 1: packaging RE-ASSERTS, it does not trust
# --------------------------------------------------------------------------
#
# 🔴 THE FIRST VERSION OF THIS FUNCTION DID NOT IMPLEMENT RULE 1 AT ALL. The
# rule says `--package` "must never be 'seal whatever is in this directory'.
# A directory can be hand-built or left over from a superseded run." What
# shipped checked that a PDF existed and was not older than its markdown, and
# sealed it — neither check looks at CONTENT.
#
# ⚠️ It was also unimplementable as literally written: Rule 1 says to read
# `entries.json` back, and `entries.json` was SUBSTATION-ONLY. The solar export
# wrote a markdown, a PDF, a README and crops, and nothing structured. That is
# why the write side now emits one.


def test_a_bundle_carrying_a_money_field_is_refused(tmp_path):
    """🔴 THE POINT OF RULE 1. The export gates ran before any file existed;
    everything done to the directory AFTERWARDS was invisible to them."""
    row = dict(_GOOD_ROW, annual_loss_usd=1806.0)
    site = _bundle(tmp_path, entries=[row])
    with pytest.raises(ScreeningClaimError, match="annual_loss_usd"):
        package_screening_pdf(site)


def test_a_bundle_carrying_an_undeliverable_stage_is_refused(tmp_path):
    """A human verdict does not promote a component. The stage gate has to be
    re-run for the same reason the money gate does."""
    row = dict(_GOOD_ROW, model_version="hotspot_unet-scaffold")
    site = _bundle(tmp_path, entries=[row])
    with pytest.raises(ScreeningClaimError, match="scaffold"):
        package_screening_pdf(site)


def test_a_bundle_with_no_entries_file_is_refused(tmp_path):
    """"Cannot check" must not read as "checked and fine". A bundle with no
    record of what it sealed is exactly the hand-built directory Rule 1 names.
    """
    site = _bundle(tmp_path, with_entries=False)
    with pytest.raises(StalePackageError, match="entries.json"):
        package_screening_pdf(site)


def test_an_empty_entries_list_is_refused(tmp_path):
    """⛔ THE VACUOUS PASS. Zero rows satisfies every `for row in rows` gate,
    so an empty list would sail through BOTH assertions and package a PDF
    whose claims were checked against nothing."""
    site = _bundle(tmp_path, entries=[])
    with pytest.raises(StalePackageError, match="no entries"):
        package_screening_pdf(site)


def test_an_unreadable_entries_file_is_refused(tmp_path):
    site = _bundle(tmp_path)
    (site / "deliverable_unpublishable" / "screening"
     / ENTRIES_FILENAME).write_text("{not json", encoding="utf-8")
    with pytest.raises(StalePackageError, match="unreadable"):
        package_screening_pdf(site)


def test_the_gates_run_before_anything_is_staged(tmp_path):
    """A refusal that leaves a file behind is worse than no refusal."""
    site = _bundle(tmp_path, entries=[dict(_GOOD_ROW, annual_loss_usd=1.0)])
    with pytest.raises(ScreeningClaimError):
        package_screening_pdf(site)
    outbox = site / OUTBOX_DIRNAME
    assert not outbox.exists() or not list(outbox.glob("*.pdf"))


def test_the_gates_are_the_same_functions_not_a_second_copy():
    """🔴 A parallel implementation of a gate is how the two drift, silently.
    `assert_deliverable_stage` reads `model_version` off an OBJECT, so the
    rows are wrapped rather than the gate reimplemented for dicts."""
    import inspect

    from tnv import screening

    src = inspect.getsource(screening._assert_bundle_still_passes_its_gates)
    assert "assert_no_money_or_count(rows)" in src
    assert "assert_deliverable_stage(" in src
    assert "SimpleNamespace" in src


def test_the_export_writes_the_record_the_packager_reads(tmp_path):
    """⛔ THE TWO HALVES MUST AGREE. If the export stops writing this file,
    every package refuses — loudly, which is the right direction, but this
    pins that the writer and the reader name the same thing."""
    import inspect

    from tnv import screening

    src = inspect.getsource(screening.write_screening_export)
    assert "ENTRIES_FILENAME" in src
    assert '"entries": rows' in src, (
        "entries.json must be written from the SAME rows the gates ran on, or "
        "it can describe a different set of findings than the one that passed")


# --------------------------------------------------------------------------
# Absence is not proof of freshness
# --------------------------------------------------------------------------

def test_a_missing_markdown_refuses(tmp_path):
    """🔴 THE SIGNATURE FAILURE, IN MY OWN GUARD. The staleness check read
    `if md.is_file() and md.stat().st_mtime > ...`, so **deleting the markdown
    made it pass**. Every export writes one; a bundle without it has been
    edited by hand — the state this function exists to refuse, arriving
    through the check meant to catch it."""
    site = _bundle(tmp_path, with_md=False)
    with pytest.raises(StalePackageError, match="missing"):
        package_screening_pdf(site)


def test_the_source_bundle_is_left_untouched(tmp_path):
    """Packaging copies. The build directory is still the record of what was
    produced, and a later re-package must find it intact."""
    site = _bundle(tmp_path)
    bundle = site / "deliverable_unpublishable" / "screening"
    before = sorted(p.name for p in bundle.rglob("*"))
    package_screening_pdf(site, flight_date="d", site_slug="s")
    assert sorted(p.name for p in bundle.rglob("*")) == before


# --------------------------------------------------------------------------
# The issue is in the name, and the tenant slug never loses a letter
# --------------------------------------------------------------------------

def test_the_issue_number_is_in_the_filename_and_the_manifest(tmp_path):
    """Issue 2 of block 087 staged under Issue 1's name and replaced it."""
    site = _bundle(tmp_path)
    out = package_screening_pdf(site, flight_date="2026-08-11", site_slug="block087",
                                issue=2, supersedes="2026-09-07")
    assert out.name == "block087-thermal-screening-2026-08-11-issue2.pdf"
    m = json.loads((site / OUTBOX_DIRNAME / "manifest.json").read_text(encoding="utf-8"))
    assert m["issue"] == 2 and m["supersedes"] == "2026-09-07"
    # a first issue carries no suffix and null fields, as before
    out1 = package_screening_pdf(site, flight_date="2026-08-11", site_slug="block087")
    assert out1.name == "block087-thermal-screening-2026-08-11.pdf"
    m = json.loads((site / OUTBOX_DIRNAME / "manifest.json").read_text(encoding="utf-8"))
    assert m["issue"] is None and m["supersedes"] is None


from pathlib import Path  # noqa: E402  (slug tests below)


def test_the_tenant_slug_prefers_the_configured_slug():
    from tnv.screening import _resolve_tenant_id
    cfg = {"customer": {"name": "\u00d8rsted", "slug": "permian"}}
    assert _resolve_tenant_id(cfg, Path("sites/permian-block087-2026-08-11")) == "permian"


def test_a_name_whose_letters_survive_is_slugged_with_a_warning(caplog):
    import logging
    from tnv.screening import _resolve_tenant_id, slugify_name
    assert slugify_name("\u00d8rsted") == "orsted"             # O-slash transliterates
    assert slugify_name("Acme Energy, LLC") == "acme-energy-llc"
    assert slugify_name("S\u00e3o Jo\u00e3o Solar") == "sao-joao-solar"   # accents fold
    with caplog.at_level(logging.WARNING):
        got = _resolve_tenant_id({"customer": {"name": "\u00d8rsted"}}, Path("x"))
    assert got == "orsted"
    assert "slug is not set" in caplog.text


def test_a_name_that_would_lose_letters_is_refused_not_mangled(caplog):
    """The 2026-10-04 record said tenant "rsted". Never again: a slug that
    drops a letter is not a tenant, and the log says what to set."""
    import logging
    from tnv.screening import _resolve_tenant_id, slugify_name
    assert slugify_name("\u0398\u03b5\u03c3\u03c3\u03b1\u03bb\u03bf\u03bd\u03af\u03ba\u03b7 Solar") is None   # Greek letters
    with caplog.at_level(logging.ERROR):
        got = _resolve_tenant_id({"customer": {"name": "\u5317\u4eac\u5149\u4f0f"}}, Path("x"))
    assert got == "unknown"
    assert "yields no tenant slug" in caplog.text
    # non-ASCII DIGITS are not `isalpha` and would vanish in the regex too
    assert slugify_name("Solar " + chr(0x0663)) is None       # Arabic-Indic three
    assert slugify_name("Solar " + chr(0x096B)) is None       # Devanagari five


# --------------------------------------------------------------------------
# The CLI's --package: the issue it names is the issue the document carries
# --------------------------------------------------------------------------

def _cli_site(tmp_path, *, report_toml='[report]\nissue = 2\nsupersedes = "2026-09-07"\n',
              rendered_issue=2, rendered_supersedes="2026-09-07", site_toml=True):
    site = tmp_path / "block087-site"
    site.mkdir()
    (site / "analysis").mkdir()
    if site_toml:
        (site / "site.toml").write_text(
            '[site]\nname = "Block T"\nshort_id = "block087"\n'
            '[customer]\nname = "\u00d8rsted"\nslug = "permian"\n'
            '[flight]\ndate = "2026-08-11"\n' + report_toml, encoding="utf-8")
    b = site / "deliverable_unpublishable" / "screening"
    (b / "images").mkdir(parents=True)
    (b / "screening-report.md").write_text("# report\n", encoding="utf-8")
    (b / "images" / "a_thermal.png").write_bytes(b"\x89PNG")
    (b / ENTRIES_FILENAME).write_text(json.dumps(
        {"entries": [dict(_GOOD_ROW)], "issue": rendered_issue,
         "supersedes": rendered_supersedes}), encoding="utf-8")
    (b / "screening-report.pdf").write_bytes(b"%PDF-1.4 selftest")
    return site


def _last_audit(site):
    lines = (site / "analysis" / "audit_log.jsonl").read_text(encoding="utf-8").strip().splitlines()
    return json.loads(lines[-1])


def test_cli_package_names_the_issue_and_records_it(tmp_path):
    from tnv.screening import cli
    site = _cli_site(tmp_path)
    assert cli([str(site), "--package"]) == 0
    names = sorted(p.name for p in (site / OUTBOX_DIRNAME).iterdir())
    assert names == ["block087-thermal-screening-2026-08-11-issue2.pdf", "manifest.json"]
    rec = _last_audit(site)
    assert rec["event_type"] == "deliverable.egressed"
    assert rec["tenant_id"] == "permian"
    assert rec["details"]["issue"] == 2 and rec["details"]["supersedes"] == "2026-09-07"
    assert rec["details"]["sha256"] == json.loads(
        (site / OUTBOX_DIRNAME / "manifest.json").read_text(encoding="utf-8"))["sha256"]


def test_cli_package_refuses_when_the_config_issue_differs_from_the_rendered_one(tmp_path, capsys):
    """[report] edited after the render: the cover says Issue 1, the config
    says 2. Refused, not sealed under a name the cover contradicts."""
    from tnv.screening import cli
    site = _cli_site(tmp_path, rendered_issue=1, rendered_supersedes="")
    assert cli([str(site), "--package"]) == 3
    assert "rendered as issue 1" in capsys.readouterr().err
    assert not (site / OUTBOX_DIRNAME).exists() or not list((site / OUTBOX_DIRNAME).glob("*.pdf"))


def test_cli_package_refuses_an_unreadable_site_toml(tmp_path, capsys):
    """`_cfg = {}` used to stage "...-undated.pdf" with the tenant taken from
    the directory name and print "staged"."""
    from tnv.screening import cli
    site = _cli_site(tmp_path, site_toml=False)
    assert cli([str(site), "--package"]) == 2
    assert "cannot read" in capsys.readouterr().err
    assert not (site / OUTBOX_DIRNAME).exists()


@pytest.mark.parametrize("bad", ['issue = true', 'issue = 2.5', 'issue = "two"', 'issue = 0', 'issue = 2026-09-07'])
def test_cli_package_refuses_an_invalid_issue(tmp_path, capsys, bad):
    from tnv.screening import cli
    site = _cli_site(tmp_path, report_toml="[report]\n%s\n" % bad)
    assert cli([str(site), "--package"]) == 3
    assert "positive integer" in capsys.readouterr().err


def test_cli_package_fails_loudly_when_no_egress_record_was_written(tmp_path, capsys, monkeypatch):
    """`emit` never raises; a lost write used to end in "staged" and exit 0."""
    import tnv.audit_log as al
    from tnv.screening import cli
    monkeypatch.setattr(al, "emit", lambda *a, **k: None)
    site = _cli_site(tmp_path)
    assert cli([str(site), "--package"]) == 4
    assert "NO egress record" in capsys.readouterr().err


def test_report_issue_of_validates_once():
    from tnv.screening import ScreeningClaimError, report_issue_of
    assert report_issue_of({}) == (None, "")
    assert report_issue_of({"report": {"issue": "2", "supersedes": "2026-09-07"}}) == (2, "2026-09-07")
    import datetime
    assert report_issue_of({"report": {"issue": 3, "supersedes": datetime.date(2026, 9, 7)}}) == (3, "2026-09-07")
    for bad in (True, 2.5, "two", 0, -1):
        with pytest.raises(ScreeningClaimError):
            report_issue_of({"report": {"issue": bad}})
