"""Render `docs/operator/field-reference.md` to HTML via Pandoc.

Closes S2.3 from the 2026-06-26 fresh-hire pilot/tech assessment:
`install.ps1` used to tell the new tech to "Review
`docs\\operator\\field-reference.md` before the first flight" —
but markdown opened on a stock Windows laptop renders as raw `#`
and `|` syntax in Notepad. This module turns the markdown into a
standalone HTML page the tech can double-click to open in their
default browser.

Pandoc is already installed by `install.ps1` Step 4 (winget
package `JohnMacFarlane.Pandoc`), so we don't need to bundle a
renderer. We subprocess to pandoc with `--standalone` to produce a
self-contained HTML file with default Pandoc CSS.

PDF output via pandoc would need a LaTeX install (~3 GB). HTML is
plenty for a 100-line cheat sheet a tech opens in the field.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


class FieldReferenceError(RuntimeError):
    """Operator-visible failure during HTML render.

    Single-line message; no Python traceback (priority 2).
    """


def _find_repo_root(start: Path | None = None) -> Path:
    """Walk upwards from this file until we find the repo root.

    Repo root = the directory containing `docs/operator/`.
    """
    here = (start or Path(__file__)).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "docs" / "operator" / "field-reference.md").is_file():
            return candidate
    raise FieldReferenceError(
        "Could not locate docs/operator/field-reference.md from "
        f"{here} upward."
    )


def render_field_reference(output_path: Path | None = None) -> Path:
    """Run pandoc to convert field-reference.md to a standalone HTML.

    Output defaults to `<repo_root>/docs/operator/field-reference.html`
    next to the source markdown — easy to find, easy to share.
    """
    repo_root = _find_repo_root()
    source = repo_root / "docs" / "operator" / "field-reference.md"
    if not source.is_file():
        raise FieldReferenceError(
            f"field-reference.md not found at {source}"
        )

    target = output_path or (
        repo_root / "docs" / "operator" / "field-reference.html"
    )
    target.parent.mkdir(parents=True, exist_ok=True)

    pandoc = shutil.which("pandoc")
    if not pandoc:
        raise FieldReferenceError(
            "pandoc not on PATH. install.ps1 Step 4 adds it via winget "
            "(JohnMacFarlane.Pandoc); install it and re-run."
        )

    result = subprocess.run(
        [
            pandoc,
            str(source),
            "--standalone",
            "--metadata", "title=Terranova field reference",
            "-o", str(target),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise FieldReferenceError(
            f"pandoc failed (rc={result.returncode}): "
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return target
