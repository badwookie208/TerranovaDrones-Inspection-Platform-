"""Tests for `tnv docs render-field-reference` — closes S2.3 from
the 2026-06-26 fresh-hire pilot/tech assessment by turning
field-reference.md into double-clickable HTML.

Subprocess to pandoc is mocked so tests run without the binary on
PATH (CI Windows runners may or may not have it; we don't want this
to be environment-fragile)."""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from tnv.docs import cli as docs_cli
from tnv.docs.field_reference import (
    FieldReferenceError,
    render_field_reference,
)


def _fake_pandoc_run(html_body: str = "<html><body>ok</body></html>"):
    """Patch subprocess.run to behave like a successful pandoc invocation
    that writes the requested HTML body to the requested -o output path."""
    def _impl(cmd, **kwargs):
        # cmd is [pandoc_path, source.md, --standalone, --metadata, title=..., -o, target.html]
        # Pull the -o argument.
        out_idx = cmd.index("-o") + 1
        Path(cmd[out_idx]).write_text(html_body, encoding="utf-8")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout="", stderr="",
        )
    return _impl


@patch("tnv.docs.field_reference.shutil.which", return_value="C:/pandoc.exe")
@patch("tnv.docs.field_reference.subprocess.run", side_effect=_fake_pandoc_run())
def test_render_field_reference_default_output(mock_run, _mock_which, tmp_path, monkeypatch):
    """With no --output, writes next to docs/operator/field-reference.md.

    🔴 THIS TEST USED TO OVERWRITE THE REAL DOCUMENT. It called
    `render_field_reference()` with no output path against the REAL repo root,
    so every run replaced `docs/operator/field-reference.html` — the operator's
    only browser-readable field reference — with the mock's body. The file sat
    at 28 bytes reading "ok" against a 6,496-byte markdown source, and
    `.gitignore` hid it, two lines under a comment explaining that the markdown
    "is the truth". The test passed (`<html>` IS in the text), the file existed,
    git was clean: nothing anywhere said the document was a stub.

    The fixture now points the repo root at `tmp_path`, so the SAME contract —
    "the default output lands next to the source" — is asserted without writing
    into the working tree. The `tmp_path` fixture was already being requested
    and simply never used.
    """
    docs_dir = tmp_path / "docs" / "operator"
    docs_dir.mkdir(parents=True)
    (docs_dir / "field-reference.md").write_text(
        "# Field reference" + chr(10), encoding="utf-8"
    )
    monkeypatch.setattr(
        "tnv.docs.field_reference._find_repo_root", lambda: tmp_path
    )

    out = render_field_reference()
    # Under tmp_path, not in the repo.
    assert tmp_path in out.parents
    assert out.name == "field-reference.html"
    assert out.parent.name == "operator"
    assert out.is_file()
    assert "<html>" in out.read_text(encoding="utf-8")
    # Confirm pandoc was called once with --standalone.
    assert mock_run.call_count == 1
    cmd = mock_run.call_args.args[0]
    assert "--standalone" in cmd


@patch("tnv.docs.field_reference.shutil.which", return_value="C:/pandoc.exe")
@patch("tnv.docs.field_reference.subprocess.run", side_effect=_fake_pandoc_run())
def test_render_field_reference_custom_output(_mock_run, _mock_which, tmp_path):
    target = tmp_path / "custom" / "fr.html"
    out = render_field_reference(target)
    assert out == target
    assert target.is_file()


@patch("tnv.docs.field_reference.shutil.which", return_value=None)
def test_render_field_reference_no_pandoc(_mock_which):
    with pytest.raises(FieldReferenceError, match="pandoc not on PATH"):
        render_field_reference()


@patch("tnv.docs.field_reference.shutil.which", return_value="C:/pandoc.exe")
def test_render_field_reference_pandoc_returns_nonzero(_mock_which):
    fake_run = MagicMock(return_value=subprocess.CompletedProcess(
        args=["pandoc"], returncode=2,
        stdout="", stderr="pandoc: out of memory",
    ))
    with patch("tnv.docs.field_reference.subprocess.run", fake_run):
        with pytest.raises(FieldReferenceError, match="pandoc failed"):
            render_field_reference()


def test_render_field_reference_repo_root_discovery_fails_outside_repo(tmp_path):
    """If we can't find docs/operator/field-reference.md upward from
    this file, raise a clear error rather than blowing up inside pandoc."""
    # Patch the function to start its upward walk from a tmp_path that
    # has no docs/operator/.
    with patch(
        "tnv.docs.field_reference._find_repo_root",
        side_effect=FieldReferenceError("Could not locate ..."),
    ):
        with pytest.raises(FieldReferenceError, match="Could not locate"):
            render_field_reference()


# ---------------------------------------------------------------------------
# CLI integration
# ---------------------------------------------------------------------------


@patch("tnv.docs.field_reference.shutil.which", return_value="C:/pandoc.exe")
@patch("tnv.docs.field_reference.subprocess.run", side_effect=_fake_pandoc_run())
def test_cli_render_field_reference(_mock_run, _mock_which, capsys, tmp_path):
    target = tmp_path / "fr.html"
    rc = docs_cli.cli(["render-field-reference", "--output", str(target)])
    assert rc == 0
    out = capsys.readouterr().out.strip()
    assert "fr.html" in out
    assert target.is_file()


@patch("tnv.docs.field_reference.shutil.which", return_value=None)
def test_cli_render_field_reference_no_pandoc_returns_rc1(_mock_which, capsys):
    rc = docs_cli.cli(["render-field-reference"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "pandoc not on PATH" in err


def test_cli_render_field_reference_appears_in_help(capsys):
    with pytest.raises(SystemExit) as excinfo:
        docs_cli.cli(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "render-field-reference" in out
