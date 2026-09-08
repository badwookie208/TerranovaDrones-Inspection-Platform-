"""Every domain that exports a punchlist must pass `site_toml` to it.

`export_all` reads the `[masking]` block itself — but only out of the
`site_toml` dict it is handed. Called without one it builds a **no-op policy
from `{}`**, writes unmasked XLSX / GeoJSON / KML, emits no `data.masked`
audit event, and returns success.

Measured before this change:

| domain | caller | passed `site_toml` |
|---|---|---|
| solar | `tnv/analyze.py` | yes |
| substation | `tnv/substation.py` | yes |
| **methane** | `tnv/methane.py` | **no** |
| **agriculture** | `tnv/agriculture.py` | **no** |

So an operator who configured `redact_metadata_keys` and
`coordinate_precision_m` on a methane or agriculture site got a fully
unmasked deliverable, and nothing said so.

⚠️ THE EXISTING TESTS COULD NOT CATCH THIS, and that is why this file is
structural rather than another round-trip. `test_methane_punchlist.py` and
`test_agriculture_punchlist.py` both pass `site_toml=` themselves and then
assert the output is masked — so they verify the machinery while calling it
the way the production caller did **not**. Both suites were green throughout.

This asserts the wiring instead, by reading the call sites out of the AST. It
covers a domain added later without being told about it, which a
hand-maintained list of four modules would not.
"""

import ast
import pathlib

import pytest


REPO = pathlib.Path(__file__).resolve().parents[1]


def _export_all_calls():
    """(module, lineno, keyword-names) for every `export_all(...)` call in tnv/."""
    out = []
    for py in sorted((REPO / "tnv").glob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = (fn.attr if isinstance(fn, ast.Attribute)
                    else getattr(fn, "id", None))
            if name != "export_all":
                continue
            # The definition's own module re-exports it; only calls matter.
            out.append((py.name, node.lineno,
                        {k.arg for k in node.keywords if k.arg}))
    return out


def test_the_call_sites_are_found_at_all():
    """⛔ THE CONTROL, AND IT IS NOT OPTIONAL.

    Every assertion below is a loop over this list. If the AST walk stopped
    matching — a rename, a move out of `tnv/`, an import alias — the list goes
    empty and every test in this file passes vacuously, reporting that masking
    is wired everywhere precisely because it checked nowhere.

    Four domains export punchlists today: solar, substation, methane,
    agriculture.
    """
    calls = _export_all_calls()
    assert len(calls) >= 4, calls
    modules = {m for m, _, _ in calls}
    for expected in ("analyze.py", "substation.py", "methane.py",
                     "agriculture.py"):
        assert expected in modules, (expected, modules)


@pytest.mark.parametrize("module", ["analyze.py", "substation.py",
                                    "methane.py", "agriculture.py"])
def test_every_domain_passes_site_toml(module):
    calls = [c for c in _export_all_calls() if c[0] == module]
    assert calls, "no export_all call found in %s" % module
    for mod, lineno, kwargs in calls:
        assert "site_toml" in kwargs, (
            "%s:%d calls export_all without site_toml — the [masking] block "
            "in site.toml will be silently ignored for this domain" % (mod, lineno))


def test_every_domain_passes_site_dir_so_the_audit_event_can_fire():
    """`export_all` skips the `data.masked` audit event when `site_dir` is
    None. Masking that leaves no audit trail is not evidence that masking
    happened, which is the whole point of emitting it."""
    for mod, lineno, kwargs in _export_all_calls():
        assert "site_dir" in kwargs, (
            "%s:%d calls export_all without site_dir — masking would apply "
            "but emit no data.masked audit event" % (mod, lineno))
