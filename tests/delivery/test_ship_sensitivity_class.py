"""A shipped bundle must be labelled by the SITE, not by an argparse default.

`ship()` records `sensitivity_class` into the `deliverable.egressed` audit
event — the NERC CIP evidence trail — and its default was
`"farmer_confidential"`. Its docstring said *"Override at the call site for
substation (BCSI) or utility (CEII)"*.

⛔ **No call site ever did.** The only caller, `tnv/delivery/cli.py`, defaulted
`--sensitivity` to `"farmer_confidential"` too, so unless an operator typed the
flag by hand every substation egress was recorded as non-BCSI and every methane
egress as non-CEII. `resolve_sensitivity_class_for_site` — the function that
computes the right answer, and which exists precisely for this — was **never
called anywhere in `tnv/`**.

⚠️ A safe default that depends on every caller remembering to change it is not
a default.

🔴 The same audit record carried a SECOND wrong label from the same cause.
`vertical` read `[identity].vertical` with a `"solar"` fallback, and that key is
absent from every site.toml the GUI has ever written — so a substation egress
was also stamped `domain: solar`. Fixing one label and leaving the other would
have left the record wrong while looking fixed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.delivery.ship import ship


def _write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.strip("\n") + "\n", encoding="utf-8")


@pytest.fixture
def customer(tmp_path: Path) -> Path:
    cust = tmp_path / "customers" / "acme"
    _write(cust / "customer.toml", """
[identity]
slug = "acme"

[contacts.primary]
email = "ops@acme.example"

[delivery]
method = "cmms-webhook"

[delivery.cmms_webhook]
url = "https://cmms.example/hooks/intake"
secret = "shh"
timeout_seconds = 5
""")
    return cust


def _site(tmp_path: Path, name: str, extra_block: str) -> Path:
    site = tmp_path / "sites" / name
    deliv = site / "deliverable"
    deliv.mkdir(parents=True)
    (deliv / (name + "-customer-portal.html")).write_text(
        "<html>x</html>", encoding="utf-8")
    (deliv / (name + "-inspection-report.pdf")).write_bytes(b"%PDF fake")
    # ⚠️ NO [identity].vertical — the real shape of every GUI-written file.
    _write(site / "site.toml", """
[site]
short_id = "%s"

[customer]
slug = "acme"

[flight]
date = "2026-09-07"

%s
""" % (name, extra_block))
    analysis = site / "analysis"
    analysis.mkdir()
    (analysis / "summary.json").write_text(json.dumps({}), encoding="utf-8")
    (analysis / "anomalies.json").write_text(json.dumps([]), encoding="utf-8")
    return site


@pytest.fixture
def substation_site(tmp_path: Path) -> Path:
    return _site(tmp_path, "ohio-sub-2026-09-07", "[substation]\nbays = 4")


@pytest.fixture
def solar_site(tmp_path: Path) -> Path:
    return _site(tmp_path, "acme-2026-06-15", "[solar]\nmodules = 500")


@pytest.fixture
def fake_webhook(monkeypatch):
    class _Resp:
        status = 200

        def read(self):
            return b'{"work_order_id":"WO-1"}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen",
                        lambda req, timeout=None: _Resp())


def _ship(site, customer, **kw):
    return ship(site, customer, channel="cmms_webhook",
                pre_flight_checklist_completed=True, **kw)


def _egress_events(site: Path) -> list:
    log = site / "analysis" / "audit_log.jsonl"
    if not log.is_file():
        return []
    return [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()
            if l.strip() and json.loads(l).get("event_type")
            == "deliverable.egressed"]


# --------------------------------------------------------------------------
# Resolved from the site, with no flag typed
# --------------------------------------------------------------------------

def test_a_substation_site_ships_as_bcsi(substation_site, customer,
                                         fake_webhook):
    """The defect, directly: no `[identity].vertical`, no `--sensitivity`."""
    assert _ship(substation_site, customer).sensitivity_class == "BCSI"


def test_a_solar_site_still_ships_as_farmer_confidential(solar_site, customer,
                                                         fake_webhook):
    """⛔ THE CONTROL. Without it, "always BCSI" would look like success and
    would mislabel every solar delivery in the other direction."""
    assert _ship(solar_site,
                 customer).sensitivity_class == "farmer_confidential"


def test_the_audit_record_carries_the_resolved_class(substation_site, customer,
                                                     fake_webhook):
    """Source-level correctness is not the deliverable. The audit log IS the
    compliance record, so the value has to land in it."""
    _ship(substation_site, customer)
    egress = _egress_events(substation_site)
    assert egress, "no deliverable.egressed event was written"
    assert egress[-1]["details"]["sensitivity_class"] == "BCSI"


def test_the_domain_label_on_the_same_record_is_also_right(substation_site,
                                                           customer,
                                                           fake_webhook):
    """🔴 THE SECOND LABEL. `vertical` fell back to "solar" from the same
    missing key, so the record said `domain: solar` for a substation."""
    _ship(substation_site, customer)
    egress = _egress_events(substation_site)
    assert egress, "no deliverable.egressed event was written"
    assert egress[-1]["domain"] == "substation"


# --------------------------------------------------------------------------
# Explicit overrides
# --------------------------------------------------------------------------

def test_an_explicit_upward_override_is_honoured(solar_site, customer,
                                                 fake_webhook):
    """The operator knows something the file does not. Upward is their call."""
    assert _ship(solar_site, customer,
                 sensitivity_class="CEII").sensitivity_class == "CEII"


def test_an_explicit_downgrade_of_a_bcsi_site_is_refused(substation_site,
                                                         customer,
                                                         fake_webhook):
    """⛔ HARD REFUSAL, not a warning.

    `farmer_confidential` is inside `tnv.ai.client._CLOUD_ALLOWED_CLASSES`.
    Accepting it would write the original defect back into the record by hand,
    with the authority of an explicit operator choice.
    """
    with pytest.raises(ValueError, match="cloud-eligible"):
        _ship(substation_site, customer,
              sensitivity_class="farmer_confidential")


def test_the_refusal_happens_before_anything_egresses(substation_site,
                                                      customer, monkeypatch):
    """A refusal raised after the upload would be a leak with an error
    message attached."""
    def _boom(*a, **k):
        raise AssertionError("egress attempted despite the refusal")

    monkeypatch.setattr("tnv.delivery.cmms.urllib.request.urlopen", _boom)
    with pytest.raises(ValueError, match="cloud-eligible"):
        _ship(substation_site, customer,
              sensitivity_class="farmer_confidential")
    assert not _egress_events(substation_site)


def test_a_downgrade_on_a_solar_site_is_fine(solar_site, customer,
                                             fake_webhook):
    """The refusal is scoped to sites carrying a regulatory duty. Solar has no
    BCSI/CEII obligation, so `public` is a legitimate operator choice."""
    assert _ship(solar_site, customer,
                 sensitivity_class="public").sensitivity_class == "public"
