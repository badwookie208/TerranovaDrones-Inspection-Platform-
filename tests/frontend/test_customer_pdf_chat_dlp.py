"""C8 gap-review — DLP hardening of the customer-PDF review chat.

Before C8, ``frontend.customer_pdf_chat.ask`` instantiated a
``ClaudeAPIClient`` directly (no sensitivity routing, no per-tenant
opt-in), sent the full findings JSON incl. the free-text ``notes``
field raw in the system prompt (no ``redact_for_egress``), and only
emitted audit events when ``site_dir`` was passed (the review panel
didn't pass it). These tests lock the fix:

1. Redaction strips ``notes`` (and other non-allow-listed fields)
   before egress for the review default (``farmer_confidential``).
2. ``BCSI`` / ``CEII`` sensitivity — OR a tenant that hasn't opted
   in — routes to ``UnavailableClient``; NO cloud call is attempted.
3. Audit #32 + #33 events fire for the review chat.
4. The source-aware capability survives redaction (the ``source``
   field + the "honor the source field" rule reach the model).

The anthropic SDK boundary is stubbed via ``sys.modules`` (same
pattern as ``test_customer_assistant.py``) so these run green with
or without the real ``anthropic`` package installed. A call counter
on the stub's ``create`` lets us assert "no cloud call attempted".
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from frontend import customer_pdf_chat
from tnv.customer_pdf.schema import (
    Coordinates,
    Finding,
    FindingSource,
)

#: Sentinel BCSI-relevant free-text an operator might type into the
#: ``notes`` field. It must NEVER appear in the egress payload for a
#: non-``public`` class.
NOTES_SENTINEL = "INV-03/STR-12 backfeed topology — BCSI_SENTINEL_LEAK"


@pytest.fixture(autouse=True)
def _clear_lru_cache(monkeypatch):
    customer_pdf_chat.is_available.cache_clear()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield
    customer_pdf_chat.is_available.cache_clear()


def _stub_anthropic(monkeypatch, *, reply_text: str = "stub reply"):
    """Install a stub ``anthropic.Anthropic`` and return a capture
    dict. ``capture['calls']`` counts how many times the SDK's
    ``messages.create`` was invoked — 0 means no cloud call was
    attempted (the route landed on ``UnavailableClient``)."""
    capture: dict = {"calls": 0, "last_kwargs": None}

    class _StubMessages:
        @staticmethod
        def create(**kwargs):
            capture["calls"] += 1
            capture["last_kwargs"] = kwargs
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=reply_text)],
                model="claude-sonnet-4-6",
                usage=SimpleNamespace(input_tokens=150, output_tokens=42),
            )

    class _StubClient:
        messages = _StubMessages()

    if "anthropic" not in sys.modules:
        stub_mod = SimpleNamespace(Anthropic=lambda *a, **kw: _StubClient())
        monkeypatch.setitem(sys.modules, "anthropic", stub_mod)
    else:
        monkeypatch.setattr(
            sys.modules["anthropic"],
            "Anthropic",
            lambda *a, **kw: _StubClient(),
            raising=False,
        )
    return capture


def _findings() -> list[Finding]:
    """One customer-PDF finding + one own-inspection finding, both
    carrying the BCSI sentinel in ``notes``."""
    customer = Finding.new(
        source=FindingSource.CUSTOMER_PDF,
        component_id="MOD-01",
        component_type="module",
        defect_type="bypass diode",
        severity="critical",
        coordinates=Coordinates(x=-103.512345678, y=31.612345678),
        notes=NOTES_SENTINEL,
    )
    own = Finding.new(
        source=FindingSource.OWN_INSPECTION,
        component_id="MOD-02",
        component_type="module",
        defect_type="hot spot",
        severity="high",
        notes=NOTES_SENTINEL,
    )
    return [customer, own]


def _read_audit_events(site_dir: Path) -> list[dict]:
    path = site_dir / "analysis" / "audit_log.jsonl"
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


# --------------------------------------------------------------------------- #
# (1) Redaction before egress                                                  #
# --------------------------------------------------------------------------- #


def test_notes_redacted_before_egress_farmer_confidential(monkeypatch):
    """The review default (farmer_confidential) must strip `notes` —
    the operator's free-text BCSI context must not reach the cloud."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    capture = _stub_anthropic(monkeypatch)
    reply = customer_pdf_chat.ask(_findings(), "summarise the criticals")
    assert reply == "stub reply"
    assert capture["calls"] == 1
    system_prompt = capture["last_kwargs"]["system"]
    assert NOTES_SENTINEL not in system_prompt
    assert '"notes"' not in system_prompt


def test_full_coordinates_rounded_before_egress(monkeypatch):
    """farmer_confidential rounds coordinates to ~1m (5dp); the raw
    high-precision lon must not egress verbatim."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    capture = _stub_anthropic(monkeypatch)
    customer_pdf_chat.ask(_findings(), "where are they")
    system_prompt = capture["last_kwargs"]["system"]
    assert "-103.512345678" not in system_prompt
    assert "-103.51235" in system_prompt  # rounded to 5dp


# --------------------------------------------------------------------------- #
# (2) Sensitivity + tenant routing — no cloud call attempted                   #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("cls", ["BCSI", "CEII", "pseudonymised"])
def test_classified_class_never_reaches_cloud(monkeypatch, cls):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    capture = _stub_anthropic(monkeypatch)
    out = customer_pdf_chat.ask(
        _findings(), "what is this?", sensitivity_class=cls
    )
    assert out == ""  # UnavailableClient → silent degradation
    assert capture["calls"] == 0  # no cloud call attempted


def test_tenant_not_opted_in_never_reaches_cloud(monkeypatch, tmp_path):
    """A cloud-eligible class but a tenant_dir with no
    cloud_service.enabled opt-in → UnavailableClient; no cloud call."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    capture = _stub_anthropic(monkeypatch)
    tenant_dir = tmp_path / "customers" / "acme"
    tenant_dir.mkdir(parents=True)
    out = customer_pdf_chat.ask(
        _findings(), "what is this?",
        tenant_id="acme", tenant_dir=tenant_dir,
        sensitivity_class="farmer_confidential",
    )
    assert out == ""
    assert capture["calls"] == 0


# --------------------------------------------------------------------------- #
# (3) Audit #32 + #33 fire for the review chat                                 #
# --------------------------------------------------------------------------- #


def test_audit_events_fire_on_success(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    site_dir = tmp_path / "sites" / "permian-block-a-2026-05-18"
    site_dir.mkdir(parents=True)
    customer_pdf_chat.ask(
        _findings(), "summarise",
        site_dir=site_dir, tenant_id="permian-block-a-2026-05-18",
    )
    events = _read_audit_events(site_dir)
    queries = [e for e in events if e["event_type"] == "ai_assistance.query"]
    responses = [e for e in events if e["event_type"] == "ai_assistance.response"]
    assert len(queries) == 1
    assert len(responses) == 1
    assert queries[0]["details"]["surface"] == "customer_pdf_chat"
    assert responses[0]["details"]["unavailable_reason"] is None


def test_audit_records_bcsi_attempt_even_though_blocked(monkeypatch, tmp_path):
    """Compliance trail: a BCSI attempt renders unavailable but the
    audit still records it (with the routing reason)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    site_dir = tmp_path / "sites" / "utility-bcsi-2026-05-18"
    site_dir.mkdir(parents=True)
    customer_pdf_chat.ask(
        _findings(), "explain",
        site_dir=site_dir, tenant_id="utility",
        sensitivity_class="BCSI",
    )
    events = _read_audit_events(site_dir)
    responses = [e for e in events if e["event_type"] == "ai_assistance.response"]
    assert len(responses) == 1
    assert responses[0]["details"]["unavailable_reason"] == "backend_not_yet_wired"
    assert responses[0]["details"]["sensitivity_class"] == "BCSI"


def test_audit_fires_on_empty_question(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    site_dir = tmp_path / "sites" / "s"
    site_dir.mkdir(parents=True)
    out = customer_pdf_chat.ask(
        _findings(), "   ", site_dir=site_dir, tenant_id="t"
    )
    assert out == ""
    events = _read_audit_events(site_dir)
    responses = [e for e in events if e["event_type"] == "ai_assistance.response"]
    assert len(responses) == 1
    assert responses[0]["details"]["unavailable_reason"] == "empty_question"


# --------------------------------------------------------------------------- #
# (4) Source-aware capability preserved                                        #
# --------------------------------------------------------------------------- #


def test_source_field_survives_redaction(monkeypatch):
    """The "how many did THEY flag vs OURS" capability needs the
    `source` field + the source rule to reach the model."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    capture = _stub_anthropic(monkeypatch)
    customer_pdf_chat.ask(
        _findings(), "how many panels did the customer flag vs ours?"
    )
    system_prompt = capture["last_kwargs"]["system"]
    payload_part = system_prompt.split("Findings (2 total):\n", 1)[1]
    payload = json.loads(payload_part)
    sources = {entry.get("source") for entry in payload}
    assert sources == {"customer_pdf", "own_inspection"}
    assert "honor the source field" in system_prompt.lower()
    # And the sentinel still did not leak alongside the surviving source.
    assert NOTES_SENTINEL not in system_prompt
