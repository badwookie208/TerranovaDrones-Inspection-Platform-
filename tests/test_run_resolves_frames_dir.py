from __future__ import annotations

r"""`tnv run <site>` must apply the same ingest audit the GUI button applies.

⛔ It did not. `--frames-dir` defaulted to None and None meant "skip the
audit", so the terminal form of the one-command inspection silently omitted the
visible/thermal parity gate — the check that catches a flight flown with the
thermal payload off, which has already cost a real sortie. START-HERE.md offers
`python -m tnv run sites\<name>` as "the same thing" as the GUI's Run button,
and it was not.

The frames folder is now resolved from the site's own
`[detect.rjpeg_frame].frames_dir`, by the SAME function the GUI panel uses, and
skipping is an explicit `--skip-audit`.
"""

from pathlib import Path

import pytest

from tnv.run_pipeline import (
    PipelineGateFailed,
    configured_frames_dir,
    run_inspection,
)


def _site(tmp_path: Path, frames: "Path | None") -> Path:
    site = tmp_path / "sites" / "s1"
    site.mkdir(parents=True)
    body = "[site]\nshort_id = 's1'\n"
    if frames is not None:
        body += (
            "\n[detect]\nsource_type = 'rjpeg_frame'\n"
            "\n[detect.rjpeg_frame]\n"
            f"frames_dir = '{frames.as_posix()}'\n"
        )
    (site / "site.toml").write_text(body, encoding="utf-8")
    return site


# ---------------------------------------------------------------------------
# The resolver
# ---------------------------------------------------------------------------

def test_resolves_the_configured_frames_dir(tmp_path):
    frames = tmp_path / "DCIM"
    frames.mkdir()
    site = _site(tmp_path, frames)
    assert configured_frames_dir(site) == frames


@pytest.mark.parametrize(
    "make",
    [
        lambda tmp: tmp / "sites" / "nope",                      # no site dir
        lambda tmp: _site(tmp, None),                            # no [detect] block
    ],
    ids=["missing-site", "not-an-rjpeg-site"],
)
def test_absent_configuration_resolves_to_none(tmp_path, make):
    assert configured_frames_dir(make(tmp_path)) is None


def test_unreadable_site_toml_resolves_to_none_rather_than_guessing(tmp_path):
    """Malformed config is detect's problem to report with its own
    operator-facing message — never a reason to invent a frames folder."""
    site = tmp_path / "sites" / "s1"
    site.mkdir(parents=True)
    (site / "site.toml").write_text("this is not = valid = toml", encoding="utf-8")
    assert configured_frames_dir(site) is None


# ---------------------------------------------------------------------------
# The gate actually runs
# ---------------------------------------------------------------------------

def test_the_audit_runs_without_being_told_where_the_frames_are(tmp_path, monkeypatch):
    """The regression. An empty frames folder fails the audit, and the run must
    stop — previously it sailed past into Detect because nobody passed
    --frames-dir."""
    frames = tmp_path / "DCIM"
    frames.mkdir()  # empty: no visible/thermal pairs at all
    site = _site(tmp_path, frames)

    # Stub every later stage so the ingest audit is the ONLY thing that can
    # stop this run — otherwise removing the gate fails the test via whatever
    # downstream stage happens to complain first, which would mask a
    # regression here behind an unrelated error.
    ran: list[str] = []
    for stage in ("detect_run", "analyze_run", "report_generate"):
        monkeypatch.setattr(
            f"tnv.run_pipeline.{stage}",
            lambda *a, _s=stage, **k: ran.append(_s),
        )

    with pytest.raises(PipelineGateFailed) as exc:
        run_inspection(site)
    assert exc.value.stage == "Ingest audit"
    assert ran == [], f"the run continued past a failed audit: {ran}"


def test_skip_audit_is_the_only_way_past_it(tmp_path, monkeypatch):
    """Skipping is now an explicit choice. It used to be what happened when a
    caller simply said nothing."""
    frames = tmp_path / "DCIM"
    frames.mkdir()
    site = _site(tmp_path, frames)

    calls = []
    for stage in ("detect_run", "analyze_run", "report_generate"):
        monkeypatch.setattr(
            f"tnv.run_pipeline.{stage}",
            lambda *a, _s=stage, **k: calls.append(_s),
        )

    run_inspection(site, skip_audit=True)
    assert "detect_run" in calls, "skip_audit should bypass the gate, not the run"


def test_a_site_that_does_not_use_frames_still_runs(tmp_path, monkeypatch):
    """Resolution returning None must mean "no audit applies here", not a
    failure — an ortho-sourced site has no frames folder by design."""
    site = _site(tmp_path, None)
    calls = []
    for stage in ("detect_run", "analyze_run", "report_generate"):
        monkeypatch.setattr(
            f"tnv.run_pipeline.{stage}",
            lambda *a, _s=stage, **k: calls.append(_s),
        )
    run_inspection(site)
    assert "detect_run" in calls


def test_an_explicit_frames_dir_still_wins(tmp_path, monkeypatch):
    """Passing a folder audits THAT folder, so a one-off card can be checked
    against a site configured for another."""
    configured = tmp_path / "configured"
    configured.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    site = _site(tmp_path, configured)

    audited: list = []

    def fake_audit(path):
        audited.append(Path(path))
        class _R:
            passed = True
            issues: list = []
        return _R()

    monkeypatch.setattr("tnv.run_pipeline.audit_folder", fake_audit)
    for stage in ("detect_run", "analyze_run", "report_generate"):
        monkeypatch.setattr(f"tnv.run_pipeline.{stage}", lambda *a, **k: None)

    run_inspection(site, frames_dir=other)
    assert audited == [other]


def test_the_gui_and_the_cli_share_one_resolver():
    """A private copy behind PySide6 is what let the two front doors disagree:
    the CLI could not import it, so it simply had no resolution at all."""
    pytest.importorskip("PySide6")
    from terranova_operator.screens.pipeline_panels import run_inspection as panel

    assert panel._configured_frames_dir is configured_frames_dir
