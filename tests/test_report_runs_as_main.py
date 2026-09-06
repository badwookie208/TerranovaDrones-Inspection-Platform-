"""`python -m tnv.report` must actually run.

Until 2026-09-06 the `if __name__ == "__main__": raise SystemExit(cli())`
guard sat in the MIDDLE of tnv/report.py, above `_emissivity_display` — a
helper `render_html` calls. Running the module as `__main__` executed `cli()`
before the interpreter reached that def, so EVERY site failed with
`NameError: name '_emissivity_display' is not defined`.

⚠️ WHY NOTHING CAUGHT IT. `tnv run` IMPORTS this module, so the whole body
executes before anything is called and the name exists. And
`tests/test_report_emissivity_row.py` does `from tnv.report import
_emissivity_display` — also an import. An import-based test cannot observe a
module-execution-ORDER bug. It was found by a new-employee dry run following
the per-site README, which is the only documented path that runs it as
`__main__`.

These tests therefore use a SUBPROCESS on purpose. Importing here would
reproduce the same blind spot.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MODULE = REPO / "tnv" / "report.py"


def test_the_main_guard_is_the_last_statement_in_the_file():
    """Anything defined after it is invisible to `python -m`."""
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    guards = [
        i for i, node in enumerate(tree.body)
        if isinstance(node, ast.If)
        and ast.dump(node.test).find("__name__") != -1
    ]
    assert guards, "no `if __name__ == '__main__'` guard found"
    assert guards[-1] == len(tree.body) - 1, (
        "the __main__ guard must be the LAST top-level statement; %d "
        "statement(s) follow it and are unreachable when the module is run "
        "with `python -m`" % (len(tree.body) - 1 - guards[-1])
    )


DEMO = REPO / "sites" / "permian-demo-block-a-2026-05-18"


@pytest.mark.skipif(not DEMO.is_dir(), reason="demo fixture site not present")
def test_running_the_module_as_main_RENDERS(tmp_path):
    """Renders a real site as `__main__` — the only path that trips the bug.

    ⚠️ MY FIRST VERSION OF THIS TEST USED `--help` AND COULD NOT FAIL.
    `tnv.report` treats its argument as a path, so `--help` exits with
    "Not a directory: --help" long before `render_html` — and
    `_emissivity_display` is only reachable from `render_html`. A mutation
    restoring the bug passed against it. The test has to actually render.

    Copied to tmp_path so the fixture's own deliverable is never touched.
    """
    import shutil

    site = tmp_path / DEMO.name
    shutil.copytree(DEMO, site)
    r = subprocess.run(
        [sys.executable, "-m", "tnv.report", str(site)],
        cwd=REPO, capture_output=True, text=True, timeout=600,
    )
    assert "NameError" not in r.stderr, (
        "`python -m tnv.report <site>` raised a NameError — a helper is "
        "defined below the __main__ guard:\n%s" % r.stderr[-900:]
    )
    assert r.returncode == 0, r.stderr[-900:]
