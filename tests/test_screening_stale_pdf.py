"""A stale PDF must never survive beside a regenerated markdown.

`write_screening_pdf` deletes the previous export's PDF before rendering the
new one. That `unlink` was unguarded, so when it failed the exception travelled
up into `write_screening_export`'s broad `except Exception`, which logged
*"screening PDF render failed; markdown bundle intact"* and carried on. The CLI
then printed `wrote ...` and exited **0**.

⚠️ Measured 2026-09-07. A viewer held the file open (`WinError 32`):

    screening-report.md    22:50   <- regenerated, 150 distinct findings
    screening-report.pdf   19:50   <- byte-identical to the version already
                                      sent to the customer

The bundle held two artefacts that disagreed, and **the PDF is the one a
recipient opens** — still carrying the duplicate findings the regeneration had
just removed. "Markdown bundle intact" was true of the markdown and irrelevant
to what would have been sent.

⛔ THE DISTINCTION THIS FILE ENFORCES. "No PDF could be rendered" (no browser)
stays a warning returning ``None``: the stale PDF was already deleted, so the
bundle is merely INCOMPLETE, and obviously so. "The stale PDF could not be
replaced" is a refusal: the bundle is SELF-CONTRADICTORY, which is worse than
incomplete because it looks finished.
"""

import logging
from pathlib import Path

import pytest

from tnv.screening_pdf import StalePdfError, write_screening_pdf


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    (tmp_path / "screening-report.md").write_text(
        "# Thermal screening\n\n### 1. multi_cell_hotspot\n\n* Temperature "
        "rise: 8.8 K\n", encoding="utf-8")
    return tmp_path


def _lock_unlink(monkeypatch):
    """Make `unlink` fail the way a file held open by a viewer does.

    ⚠️ Patched rather than actually opening the file: on Linux — which half of
    CI runs on — unlinking an open file SUCCEEDS, so a test built on a real
    handle would pass there without ever reaching the guard.
    """
    real = Path.unlink

    def _fail(self, *a, **kw):
        if self.suffix == ".pdf":
            raise OSError(32, "The process cannot access the file because it "
                              "is being used by another process")
        return real(self, *a, **kw)

    monkeypatch.setattr(Path, "unlink", _fail)


# --------------------------------------------------------------------------
# The refusal
# --------------------------------------------------------------------------

def test_an_unreplaceable_stale_pdf_raises(bundle, monkeypatch):
    (bundle / "screening-report.pdf").write_bytes(b"%PDF stale")
    _lock_unlink(monkeypatch)
    with pytest.raises(StalePdfError):
        write_screening_pdf(bundle, title="t")


def test_the_message_says_what_to_do(bundle, monkeypatch):
    """An operator reads this at 11pm. It has to name the contradiction and
    the next action, not just the errno."""
    (bundle / "screening-report.pdf").write_bytes(b"%PDF stale")
    _lock_unlink(monkeypatch)
    with pytest.raises(StalePdfError) as exc:
        write_screening_pdf(bundle, title="t")
    msg = str(exc.value)
    assert "CONTRADICTS" in msg
    assert "the file a recipient opens" in msg
    assert "re-run" in msg


def test_the_stale_pdf_is_left_untouched_not_half_written(bundle, monkeypatch):
    """The refusal must not corrupt the old PDF on its way out. It is the
    record of what was last produced."""
    (bundle / "screening-report.pdf").write_bytes(b"%PDF stale")
    _lock_unlink(monkeypatch)
    with pytest.raises(StalePdfError):
        write_screening_pdf(bundle, title="t")
    assert (bundle / "screening-report.pdf").read_bytes() == b"%PDF stale"


# --------------------------------------------------------------------------
# The control: the OTHER failure stays a warning
# --------------------------------------------------------------------------

def test_no_previous_pdf_does_not_raise(bundle, monkeypatch):
    """⛔ THE CONTROL. With nothing to replace there is no contradiction, so
    this path must stay quiet. Without it, "always raises" would look like a
    working guard."""
    _lock_unlink(monkeypatch)
    monkeypatch.setattr("tnv.report.html_to_pdf",
                        lambda p: (_ for _ in ()).throw(RuntimeError("no Edge")))
    assert write_screening_pdf(bundle, title="t") is None


def test_a_render_failure_after_a_successful_delete_returns_none(bundle,
                                                                 monkeypatch):
    """The no-browser case: the stale PDF WAS removed, so the bundle is
    incomplete rather than contradictory. Warning is the right response and
    the operator keeps a complete markdown."""
    (bundle / "screening-report.pdf").write_bytes(b"%PDF stale")
    monkeypatch.setattr("tnv.report.html_to_pdf",
                        lambda p: (_ for _ in ()).throw(RuntimeError("no Edge")))
    assert write_screening_pdf(bundle, title="t") is None
    assert not (bundle / "screening-report.pdf").exists(), \
        "the stale PDF survived a render failure"


# --------------------------------------------------------------------------
# It propagates instead of being swallowed
# --------------------------------------------------------------------------

def test_the_export_does_not_swallow_it(tmp_path, monkeypatch, caplog):
    """🔴 THE HALF THAT MADE IT INVISIBLE.

    `write_screening_export` catches broad `Exception` so a missing browser
    cannot cost the operator a complete bundle. That catch swallowed this too,
    which is why the run looked successful.
    """
    from tnv import screening

    # The export renders through tnv.screening_document since 2026-09-16;
    # the refusal it must not swallow is the same exception, raised there.
    import tnv.screening_document as doc
    monkeypatch.setattr(doc, "render_screening_document",
                        lambda *a, **k: (_ for _ in ()).throw(
                            StalePdfError("boom")))
    entries = [screening.ScreeningEntry(
        rank=1, detection_id="d", model_version="hotspot_unet-0.2.0-prod",
        verdict_class="multi_cell_hotspot", delta_t_c=12.0, lat=32.1, lon=-102.5,
        address=None, recommended_action="Replace", thermal_thumbnail=None,
        rgb_thumbnail=None, module_id=None)]
    with caplog.at_level(logging.WARNING):
        with pytest.raises(StalePdfError):
            screening.write_screening_export(
                tmp_path, entries, site_name="S", flight_date="2026-09-07",
                not_looked_for=["Soiling"], present_but_not_screened=[],
                reviewed_count=1)
    assert "markdown bundle intact" not in caplog.text


def test_an_ordinary_render_failure_is_still_swallowed(tmp_path, monkeypatch,
                                                       caplog):
    """The control for the propagation: a missing browser must NOT abort the
    export, or the guard above would have cost the operator their bundle."""
    from tnv import screening

    import tnv.screening_document as doc
    monkeypatch.setattr(doc, "render_screening_document",
                        lambda *a, **k: (_ for _ in ()).throw(
                            RuntimeError("no Edge")))
    entries = [screening.ScreeningEntry(
        rank=1, detection_id="d", model_version="hotspot_unet-0.2.0-prod",
        verdict_class="multi_cell_hotspot", delta_t_c=12.0, lat=32.1, lon=-102.5,
        address=None, recommended_action="Replace", thermal_thumbnail=None,
        rgb_thumbnail=None, module_id=None)]
    with caplog.at_level(logging.WARNING):
        screening.write_screening_export(
            tmp_path, entries, site_name="S", flight_date="2026-09-07",
            not_looked_for=["Soiling"], present_but_not_screened=[],
            reviewed_count=1)
    assert "markdown bundle intact" in caplog.text


def test_a_census_failure_is_not_disguised_as_a_missing_browser(tmp_path, monkeypatch):
    """A class without customer copy, an unreadable analysis: refusals, not
    render failures. They must not be logged as "markdown bundle intact"."""
    from tnv import screening

    monkeypatch.setattr(screening, "_census_or_confirmed_only",
                        lambda *a, **k: (_ for _ in ()).throw(KeyError("no card for foo")))
    entries = [screening.ScreeningEntry(
        rank=1, detection_id="d", model_version="hotspot_unet-0.2.0-prod",
        verdict_class="multi_cell_hotspot", delta_t_c=12.0, lat=32.1, lon=-102.5,
        address=None, recommended_action="Replace", thermal_thumbnail=None,
        rgb_thumbnail=None, module_id=None)]
    with pytest.raises(KeyError):
        screening.write_screening_export(
            tmp_path, entries, site_name="S", flight_date="d",
            not_looked_for=["Soiling"], present_but_not_screened=[], reviewed_count=1)


def _one_entry():
    from tnv import screening
    return [screening.ScreeningEntry(
        rank=1, detection_id="d", model_version="hotspot_unet-0.2.0-prod",
        verdict_class="multi_cell_hotspot", delta_t_c=12.0, lat=32.1, lon=-102.5,
        address=None, recommended_action="Replace", thermal_thumbnail=None,
        rgb_thumbnail=None, module_id=None)]


def test_a_document_defect_raised_by_the_renderer_is_not_swallowed(tmp_path, monkeypatch):
    """The export's except is NARROW on purpose: only a missing/failing
    browser is a render failure. A KeyError from inside the renderer (a class
    with no card, a context key the template lacks) must propagate — a broad
    `except Exception` here would log it as "markdown bundle intact"."""
    from tnv import screening
    import tnv.screening_document as doc
    monkeypatch.setattr(doc, "render_screening_document",
                        lambda *a, **k: (_ for _ in ()).throw(KeyError("no class card for 'foo'")))
    with pytest.raises(KeyError):
        screening.write_screening_export(
            tmp_path, _one_entry(), site_name="S", flight_date="d",
            not_looked_for=["Soiling"], present_but_not_screened=[], reviewed_count=1)


def test_a_refused_render_propagates_even_though_it_is_a_runtime_error(tmp_path, monkeypatch):
    from tnv import screening
    import tnv.screening_document as doc
    monkeypatch.setattr(doc, "render_screening_document",
                        lambda *a, **k: (_ for _ in ()).throw(doc.RenderRefused("no sections")))
    with pytest.raises(doc.RenderRefused):
        screening.write_screening_export(
            tmp_path, _one_entry(), site_name="S", flight_date="d",
            not_looked_for=["Soiling"], present_but_not_screened=[], reviewed_count=1)
