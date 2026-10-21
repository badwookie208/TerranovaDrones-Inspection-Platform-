"""A GUI-created site must carry the economics Analyze needs.

`tnv.analyze` reads `cfg["loss_model"]["module_w_dc"]` by DIRECT SUBSCRIPT —
no `.get`, no default. Until 2026-09-06 the GUI intake never wrote a
`[loss_model]` block at all (0 occurrences of `loss_model`, `tariff` or
`performance_ratio` in `intake_draft.py`), so a site created entirely in the
app ran Detect for ~an hour on ~1,455 frames and then died at Analyze with
`KeyError: 'loss_model'`.

⛔ And the operator could not tell why: the worker discarded `str(exc)`, so it
surfaced as "This step didn't finish. Try again." They retry. It dies again,
an hour later.

The CLI wizard has always cascaded these. `docs/operator/daily-workflow.md`
Phase 2 asserts the form "cascades [technical_defaults] and
[economics_defaults] out of customer.toml automatically" — TRUE of the CLI,
FALSE of the GUI, which is the surface that sentence describes. Fourth
instance of the named GUI/CLI parity gap (#555, #563, #564, this).
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from terranova_operator.services import intake_draft as idraft

REPO = Path(__file__).resolve().parents[2]
SLUG = "acme-energy"


@pytest.fixture(autouse=True)
def _root(monkeypatch):
    monkeypatch.setattr(idraft, "_REPO_ROOT_FOR_DRAFT", REPO)


def _draft(slug=SLUG):
    d = idraft.IntakeDraft()
    d.short_id = "x-2026-09-06"
    d.site_name = "X"
    d.customer_slug = slug
    return d


def _customer_cfg():
    p = REPO / "customers" / SLUG / "customer.toml"
    if not p.is_file():
        pytest.skip("acme-energy customer record not present")
    return tomllib.loads(p.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# The block exists, and carries the CUSTOMER's numbers
# --------------------------------------------------------------------------

def test_a_gui_created_site_gets_a_loss_model_block():
    out = idraft._apply_draft_to_site_dict({}, _draft())
    assert "loss_model" in out, (
        "without this, Analyze raises KeyError('loss_model') after a full "
        "Detect run")


def test_analyze_can_read_every_key_it_subscripts():
    """Pins the exact four `tnv.analyze` reads, three without a default."""
    lm = idraft._apply_draft_to_site_dict({}, _draft())["loss_model"]
    for key in ("module_w_dc", "specific_yield_kwh_per_kw",
                "tariff_usd_per_kwh", "performance_ratio"):
        assert key in lm
        assert isinstance(lm[key], float)


def test_the_values_are_the_CUSTOMERS_not_the_template_defaults():
    """A cascade that silently emitted fallbacks would look identical."""
    cfg = _customer_cfg()
    lm = idraft._apply_draft_to_site_dict({}, _draft())["loss_model"]
    econ = cfg.get("economics_defaults") or {}
    tech = cfg.get("technical_defaults") or {}
    if "tariff_usd_per_kwh" in econ:
        assert lm["tariff_usd_per_kwh"] == float(econ["tariff_usd_per_kwh"])
    if "module_w_dc" in tech:
        assert lm["module_w_dc"] == float(tech["module_w_dc"])


def test_the_provenance_is_recorded():
    """#601 was a pricing error nobody could trace — every dollar in every
    delivered report ~17% low from a double-applied performance ratio."""
    lm = idraft._apply_draft_to_site_dict({}, _draft())["loss_model"]
    assert lm["source"] == "customer_defaults"
    assert lm["source_customer_slug"] == SLUG


# --------------------------------------------------------------------------
# What it must NOT do
# --------------------------------------------------------------------------

def test_a_site_negotiated_tariff_is_NOT_overwritten():
    """Inheritance fills a gap; it does not win an argument.

    Silently replacing a negotiated tariff with the portfolio default would
    move every dollar figure in that site's report with nothing on screen to
    show it happened.
    """
    own = {"loss_model": {"module_w_dc": 600.0, "tariff_usd_per_kwh": 0.099}}
    out = idraft._apply_draft_to_site_dict(own, _draft())
    assert out["loss_model"]["tariff_usd_per_kwh"] == 0.099
    assert out["loss_model"]["module_w_dc"] == 600.0


def test_an_unknown_customer_yields_NO_block_rather_than_invented_economics():
    """Absent must not read as a set of defaults."""
    out = idraft._apply_draft_to_site_dict({}, _draft(slug="no-such-customer"))
    assert "loss_model" not in out


def test_an_empty_slug_yields_no_block():
    out = idraft._apply_draft_to_site_dict({}, _draft(slug=""))
    assert "loss_model" not in out


def test_a_missing_repo_root_does_not_crash_submit(monkeypatch):
    """Submit must still work if the root was never recorded."""
    monkeypatch.setattr(idraft, "_REPO_ROOT_FOR_DRAFT", None)
    out = idraft._apply_draft_to_site_dict({}, _draft())
    assert "loss_model" not in out
    assert out["site"]["short_id"] == "x-2026-09-06"


def test_a_customer_file_that_omits_a_key_still_yields_a_complete_block(tmp_path,
                                                                        monkeypatch):
    """A partial customer record must not produce a block Analyze can't read."""
    (tmp_path / "customers" / "partial").mkdir(parents=True)
    (tmp_path / "customers" / "partial" / "customer.toml").write_text(
        '[technical_defaults]\nmodule_w_dc = 400\n', encoding="utf-8")
    monkeypatch.setattr(idraft, "_REPO_ROOT_FOR_DRAFT", tmp_path)
    lm = idraft._apply_draft_to_site_dict({}, _draft(slug="partial"))["loss_model"]
    assert lm["module_w_dc"] == 400.0
    for key in ("specific_yield_kwh_per_kw", "tariff_usd_per_kwh",
                "performance_ratio"):
        assert isinstance(lm[key], float)


def test_a_customer_without_a_nameplate_yields_a_block_without_one_not_550(tmp_path, monkeypatch):
    """🔴 The cascade used to fill in 550 W for a customer whose file omitted
    the field — and `tnv.analyze` then priced the site on it. Now the key is
    left out, and Analyze refuses to run the loss model and names it."""
    (tmp_path / "customers" / "bare").mkdir(parents=True)
    (tmp_path / "customers" / "bare" / "customer.toml").write_text(
        '[economics_defaults]\ntariff_usd_per_kwh = 0.06\n', encoding="utf-8")
    monkeypatch.setattr(idraft, "_REPO_ROOT_FOR_DRAFT", tmp_path)
    lm = idraft._apply_draft_to_site_dict({}, _draft(slug="bare"))["loss_model"]
    assert "module_w_dc" not in lm
    assert lm["tariff_usd_per_kwh"] == 0.06 and isinstance(lm["performance_ratio"], float)
    (tmp_path / "customers" / "bare" / "customer.toml").write_text(
        '[technical_defaults]\nmodule_w_dc = 0\n', encoding="utf-8")
    assert "module_w_dc" not in idraft._apply_draft_to_site_dict({}, _draft(slug="bare"))["loss_model"]


def test_an_existing_block_without_a_nameplate_is_back_filled_from_the_customer_and_nothing_else_moves(
    tmp_path, monkeypatch,
):
    """🔴 Code review: once the cascade stops inventing 550, a site whose
    [loss_model] block predates the customer's nameplate is stuck — Analyze
    refuses, the operator fixes the customer record, Submit again, same
    error. Gap-fill the ONE missing key; never touch a negotiated tariff."""
    (tmp_path / "customers" / "late").mkdir(parents=True)
    (tmp_path / "customers" / "late" / "customer.toml").write_text(
        '[technical_defaults]\nmodule_w_dc = 405\n[economics_defaults]\ntariff_usd_per_kwh = 0.06\n',
        encoding="utf-8")
    monkeypatch.setattr(idraft, "_REPO_ROOT_FOR_DRAFT", tmp_path)
    own = {"loss_model": {"tariff_usd_per_kwh": 0.099, "specific_yield_kwh_per_kw": 1700.0}}
    out = idraft._apply_draft_to_site_dict(dict(own), _draft(slug="late"))
    assert out["loss_model"]["module_w_dc"] == 405.0
    assert out["loss_model"]["tariff_usd_per_kwh"] == 0.099            # the site's own, kept
    assert out["loss_model"]["specific_yield_kwh_per_kw"] == 1700.0
    # a block carrying 0 is back-filled too; one carrying a real value is not touched
    out = idraft._apply_draft_to_site_dict({"loss_model": {"module_w_dc": 0}}, _draft(slug="late"))
    assert out["loss_model"]["module_w_dc"] == 405.0
    out = idraft._apply_draft_to_site_dict({"loss_model": {"module_w_dc": 600.0}}, _draft(slug="late"))
    assert out["loss_model"]["module_w_dc"] == 600.0
    # ...and when the customer has none either, the gap stays visible
    (tmp_path / "customers" / "late" / "customer.toml").write_text('[economics_defaults]\n', encoding="utf-8")
    out = idraft._apply_draft_to_site_dict({"loss_model": {"tariff_usd_per_kwh": 0.099}}, _draft(slug="late"))
    assert "module_w_dc" not in out["loss_model"] and out["loss_model"]["tariff_usd_per_kwh"] == 0.099
