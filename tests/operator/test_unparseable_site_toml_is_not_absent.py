from __future__ import annotations

"""A site.toml that cannot be read is not a site.toml that is not there.

🔴 THE DEFECT. `_read_site_toml` swallowed `TOMLDecodeError` and returned `{}`.
`{}` is what "no file yet" looks like, so the next Submit merged the draft onto
an empty base and wrote the result straight over the unreadable original.
Driven 2026-08-08 before the fix:

    4: [notes] survived         : False
    4: [branding] survived      : False
    4: [detect] survived        : False

`[detect]` is the one that matters. It carries `source_type` and `frames_dir` —
the two keys that tell the pipeline what to process and where it is — so the
site was left unable to run at all, silently, by the very merge whose stated
purpose is to preserve operator-authored blocks.

⚠️ And the trigger is documented and recurring here: a PowerShell-written BOM
breaks `tomllib`, which has happened TWICE on this machine
(`reference-powershell-bom-breaks-toml`). One stray `Set-Content` and a good
site.toml becomes unparseable — after which Submit replaced it.

ABSENT still means `{}`. A first Submit for a new site has no file yet, and that
is a normal state rather than an error; conflating the two in the other
direction would break every new inspection.
"""

import tomllib
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.services.intake_draft import (
    IntakeDraft,
    UnreadableSiteToml,
    load_submitted_site,
    preview_site_toml,
    promote_to_site_toml,
)

#: Valid up to the last line, which is unterminated. Everything above it is
#: exactly the operator-authored content the merge exists to preserve.
BROKEN = (
    '[site]\nname = "Block 086"\nshort_id = "acme-086"\n\n'
    '[notes]\ntext = "row 12 inverter replaced 2026-07-02"\n\n'
    '[branding]\nlogo = "acme.png"\n\n'
    '[detect]\nsource_type = "rjpeg_frame"\n'
    '[detect.rjpeg_frame]\nframes_dir = "D:/DCIM/BLOCK086"\n'
    'trailing = "oops\n'
)


def _site(tmp_path: Path, content: str | None = BROKEN,
          short_id: str = "acme-086") -> Path:
    d = tmp_path / "sites" / short_id
    d.mkdir(parents=True)
    if content is not None:
        (d / "site.toml").write_text(content, encoding="utf-8")
    return d


def _draft(short_id: str = "acme-086") -> IntakeDraft:
    return IntakeDraft(short_id=short_id, customer_slug="acme", site_name="B86")


def test_the_fixture_really_is_unparseable():
    """Guards the guard: if this ever parses, every test below passes for the
    wrong reason."""
    with pytest.raises(tomllib.TOMLDecodeError):
        tomllib.loads(BROKEN)


# --------------------------------------------------------------------------- #
# The overwrite                                                                #
# --------------------------------------------------------------------------- #


def test_promote_refuses_instead_of_overwriting(tmp_path):
    """🔴 THE DEFECT ITSELF."""
    site = _site(tmp_path)

    with pytest.raises(UnreadableSiteToml):
        promote_to_site_toml(tmp_path, _draft())

    assert (site / "site.toml").read_text(encoding="utf-8") == BROKEN, (
        "the unreadable file was modified")


def test_the_operator_authored_blocks_are_still_there(tmp_path):
    """Stated as content, not as a byte-comparison: `[detect]` disappearing is
    what leaves the site unable to run, and it is worth naming."""
    site = _site(tmp_path)

    with pytest.raises(UnreadableSiteToml):
        promote_to_site_toml(tmp_path, _draft())

    after = (site / "site.toml").read_text(encoding="utf-8")
    assert "row 12 inverter replaced" in after      # [notes]
    assert "acme.png" in after                      # [branding]
    assert "D:/DCIM/BLOCK086" in after              # [detect] frames_dir
    assert "rjpeg_frame" in after                   # [detect] source_type


def test_preview_refuses_too(tmp_path):
    """`preview_site_toml` is what the confirm-before-write check validates. If
    it returned a document built on an empty base, the operator would be shown —
    and would approve — a document that silently drops everything on disk."""
    _site(tmp_path)

    with pytest.raises(UnreadableSiteToml):
        preview_site_toml(tmp_path, _draft())


def test_reopening_refuses_with_the_same_error(tmp_path):
    """`load_submitted_site` shares `_read_site_toml` rather than keeping its own
    copy of the try/except — two readers of one file that disagree about what
    "unreadable" means is how one of them ends up overwriting it."""
    _site(tmp_path)

    with pytest.raises(UnreadableSiteToml):
        load_submitted_site(tmp_path, "acme-086")


def test_a_file_that_cannot_be_OPENED_is_also_refused(tmp_path, monkeypatch):
    """A locked file, a permissions problem or a failing drive is just as much
    "contents unknown" as a syntax error, and overwriting is just as lossy."""
    import terranova_operator.services.intake_draft as mod

    _site(tmp_path, content='[site]\nname = "fine"\n')
    real_open = mod.open if hasattr(mod, "open") else open

    def _boom(path, *a, **kw):
        if str(path).endswith("site.toml"):
            raise PermissionError("locked by another process")
        return real_open(path, *a, **kw)

    monkeypatch.setattr("builtins.open", _boom)

    with pytest.raises(UnreadableSiteToml):
        promote_to_site_toml(tmp_path, _draft())


# --------------------------------------------------------------------------- #
# Absent is still absent — the fix must not break a first Submit               #
# --------------------------------------------------------------------------- #


def test_a_brand_new_site_still_submits(tmp_path):
    """🔑 Guards the guard, and it is the common case: every new inspection has
    no site.toml. Failing closed on absence would break all of them."""
    _site(tmp_path, content=None)

    path = promote_to_site_toml(tmp_path, _draft())

    assert path.is_file()
    assert tomllib.loads(path.read_text(encoding="utf-8"))["site"]["name"] == "B86"


def test_a_valid_file_still_merges_and_preserves_unknown_blocks(tmp_path):
    """The behaviour this whole function exists for, unchanged."""
    good = ('[site]\nname = "old"\n\n[notes]\ntext = "keep me"\n\n'
            '[detect]\nsource_type = "rjpeg_frame"\n')
    site = _site(tmp_path, content=good)

    promote_to_site_toml(tmp_path, _draft())

    doc = tomllib.loads((site / "site.toml").read_text(encoding="utf-8"))
    assert doc["site"]["name"] == "B86", "the draft should still write through"
    assert doc["notes"]["text"] == "keep me"
    assert doc["detect"]["source_type"] == "rjpeg_frame"


# --------------------------------------------------------------------------- #
# The operator is told, in a slot Qt would otherwise swallow                   #
# --------------------------------------------------------------------------- #


def test_submit_shows_a_dialog_and_does_not_emit(qtbot, tmp_path, monkeypatch):
    """🔴 `UnreadableSiteToml` is not a ValueError, so the panel's existing
    handler does not catch it. Uncaught it escapes the slot, and Qt prints to a
    stderr that is `None` under pythonw — a Submit button that silently does
    nothing, which is the failure mode the whole 2026-08-07 audit was about."""
    import terranova_operator.screens.intake_panels.review_submit as mod

    shown: list[tuple] = []
    monkeypatch.setattr(mod.QMessageBox, "critical",
                        lambda *a, **kw: shown.append(a))
    monkeypatch.setattr(mod.QMessageBox, "question",
                        lambda *a, **kw: mod.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(mod.QMessageBox, "warning", lambda *a, **kw: None)

    _site(tmp_path)
    panel = mod.ReviewSubmitPanel(tmp_path)
    qtbot.addWidget(panel)
    emitted: list[str] = []
    panel.submitted.connect(emitted.append)
    panel.populate_from_draft(_draft())

    panel._on_submit()

    assert shown, "the operator was told nothing"
    assert emitted == [], "the pipeline was activated for a site that was not written"


def test_the_message_says_what_happened_and_what_to_do(qtbot, tmp_path, monkeypatch):
    """"Could not write site.toml" would be the opposite of the truth — nothing
    was written, the EXISTING file could not be read — and would send the
    operator to look at permissions."""
    import terranova_operator.screens.intake_panels.review_submit as mod

    shown: list[tuple] = []
    monkeypatch.setattr(mod.QMessageBox, "critical",
                        lambda *a, **kw: shown.append(a))
    monkeypatch.setattr(mod.QMessageBox, "question",
                        lambda *a, **kw: mod.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(mod.QMessageBox, "warning", lambda *a, **kw: None)

    _site(tmp_path)
    panel = mod.ReviewSubmitPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(_draft())

    panel._on_submit()

    title, body = shown[0][1], shown[0][2]
    assert "could not be read" in title.lower()
    assert "Nothing was changed" in body
    assert "[detect]" in body, "does not say what would have been lost"
    assert "BOM" in body, "does not name the cause that has hit this machine twice"
