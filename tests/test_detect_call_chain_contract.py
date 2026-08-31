"""The caller and the callee must agree, and no mock may stand in for that.

🔴 From 2026-08-30 until this test existed, EVERY rjpeg detect run raised

    TypeError: detect() got an unexpected keyword argument 'lattice_sink'

on the first frame. #742/#743 added `gsd_calibration`, `module_gap_m` and
`lattice_sink` to `_detect_per_module` (the callee) and to `tnv.detect` (the
caller), and skipped `detect()` — the function sitting between them.

⚠️ WHY THE SUITE DID NOT NOTICE. Every test that reaches this layer replaces it
with ``lambda extraction, **kw: []``. That double is MORE PERMISSIVE than the
real function: `**kw` absorbs exactly the arguments the real signature rejects.
A mock that accepts anything cannot test a signature, and 5,600 passing tests
said nothing.

⚠️ AND WHY THE EXISTING GUARD DID NOT EITHER. `test_lattice_check.py` asserts
the signature of `_detect_per_module` and the SOURCE TEXT of `tnv/detect.py` —
both ends of the chain, never the link between them. Two true assertions with a
hole in the middle.

So this test reads the caller's ACTUAL keyword arguments out of the source and
checks the callee accepts every one. It needs no fixture, no frames and no
model, and it fails for any future parameter added at one end only.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

# ⚠️ The package's __init__ does `from .detect import detect`, which REBINDS the
# submodule name to the function inside the package namespace. So BOTH
# `from ml.inference.solar.thermal import detect` AND
# `import ml.inference.solar.thermal.detect as m` hand back the FUNCTION, not
# the module -- the second resolves `m` through getattr(package, "detect").
# importlib is the only form that reliably returns the module.
import importlib

detect_mod = importlib.import_module("ml.inference.solar.thermal.detect")

REPO = Path(__file__).resolve().parents[1]
CALLER = REPO / "tnv" / "detect.py"


def _kwargs_passed_to(func_name: str, source: Path) -> "set[str]":
    """Every keyword name the source passes to ``func_name(...)``.

    Parsed from the AST rather than grepped: a regex over source text is how the
    existing guard convinced itself the plumbing was connected.
    """
    tree = ast.parse(source.read_text(encoding="utf-8"))
    names: set = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        called = getattr(f, "id", None) or getattr(f, "attr", None)
        if called != func_name:
            continue
        names |= {kw.arg for kw in node.keywords if kw.arg is not None}
    return names


def test_the_caller_passes_nothing_detect_cannot_accept():
    """The regression that took the platform down, and its whole family."""
    passed = _kwargs_passed_to("detect", CALLER)
    assert passed, "found no detect(...) call in tnv/detect.py - has it moved?"

    accepted = set(inspect.signature(detect_mod.detect).parameters)
    unknown = sorted(passed - accepted)
    assert not unknown, (
        f"tnv/detect.py passes {unknown} to "
        f"ml.inference.solar.thermal.detect.detect(), which does not accept "
        f"them. Every rjpeg run will raise TypeError on the first frame. "
        f"detect() accepts: {sorted(accepted)}"
    )


@pytest.mark.parametrize("param", ["gsd_calibration", "module_gap_m",
                                   "lattice_sink"])
def test_the_three_params_that_were_dropped_are_accepted(param):
    """Named explicitly so a revert cannot quietly re-open it."""
    assert param in inspect.signature(detect_mod.detect).parameters


def test_detect_forwards_them_rather_than_swallowing_them():
    """Accepting a parameter and ignoring it is the same bug wearing a hat.

    Asserts the forwarding at the `_detect_per_module` call site, which is the
    only consumer that can act on them.
    """
    src = Path(inspect.getfile(detect_mod))
    passed_on = _kwargs_passed_to("_detect_per_module", src)
    for p in ("gsd_calibration", "module_gap_m", "lattice_sink"):
        assert p in passed_on, (
            f"detect() accepts {p} but never passes it to _detect_per_module; "
            f"it would be silently discarded")
