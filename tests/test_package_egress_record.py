"""The record `--package` emits must describe what actually happened.

Three fields on one audit record were wrong, and every one of them is a
repeat of a defect this repo has already fixed somewhere else.

| field | was | why it is wrong |
|---|---|---|
| `domain` | hardcoded `"solar"` | **#810 exactly** — an egress record labelled `domain: solar` on a substation deliverable — sitting two lines above a sensitivity class the #810 fix resolves from the site |
| `tenant_id` | `""` on the real run | block 087's `[customer]` has `name` and `logo_path` and **no `slug`**; `ship()` resolves through three fallbacks, this path through none |
| `channel` | always `"physical_media"` | packaging is not transmission |

⛔ THE CHANNEL ONE IS THE WORST, because it is not a missing value but a false
one. `physical_media` names a specific set of DLP controls — FIPS-validated
hardware encryption, chain of custody, NIST 800-88 sanitisation. Staging a file
in `outbox/` performs none of them, and if the operator then emails the PDF the
record affirmatively misdescribes the channel it went by. It was asserted
unconditionally, at a moment BEFORE the operator has chosen how to send.

⭐ An audit record that cannot say who received something, in what domain, over
what channel, is not an audit record — and `deliverable.egressed` is named in
the DPA and NDA templates as the artefact a tenant auditor is entitled to.
"""

import json

import pytest

from tnv.screening import _digest_of, _intended_channel, _resolve_tenant_id


# --------------------------------------------------------------------------
# tenant_id: "" is not a tenant
# --------------------------------------------------------------------------

def test_an_explicit_slug_wins(tmp_path):
    assert _resolve_tenant_id({"customer": {"slug": "permian"}},
                              tmp_path / "permian-block087") == "permian"


def test_a_customer_with_a_name_and_no_slug_still_resolves(tmp_path):
    """🔴 THE REAL CASE. This is block 087's `[customer]` block verbatim in
    shape: a name, a logo path, no slug. It recorded `tenant_id: ''` on the
    only deliverable the platform has ever sent."""
    cfg = {"customer": {"name": "Permian Basin Solar LLC",
                        "logo_path": "logo.png"}}
    assert _resolve_tenant_id(cfg, tmp_path / "x") == "permian-basin-solar-llc"


def test_it_falls_back_to_the_site_directory(tmp_path):
    assert _resolve_tenant_id({}, tmp_path / "permian-block087-2026-08-11") \
        == "permian"


def test_it_never_returns_the_empty_string(tmp_path):
    """⛔ `""` reads as a field nobody filled in; `"unknown"` reads as a fact.
    An auditor can act on the second one."""
    # A directory whose leading token is empty ("-block087" -> ""), which is
    # the only way the last fallback can come back with nothing.
    assert _resolve_tenant_id({}, tmp_path / "-block087") == "unknown"
    assert _resolve_tenant_id({"customer": {"name": "   "}},
                              tmp_path / "-block087") == "unknown"
    assert _resolve_tenant_id({"customer": {"name": "!!!"}},
                              tmp_path / "-block087") == "unknown"


# --------------------------------------------------------------------------
# channel: never a guess, and never a claim packaging cannot support
# --------------------------------------------------------------------------

def _customer(tmp_path, monkeypatch, method):
    root = tmp_path / "repo"
    d = root / "customers" / "acme"
    d.mkdir(parents=True)
    body = "[identity]\nslug = \"acme\"\n"
    if method is not None:
        body += "\n[delivery]\nmethod = \"%s\"\n" % method
    (d / "customer.toml").write_text(body, encoding="utf-8")
    monkeypatch.setattr("tnv.report.find_repo_root", lambda: root)
    return root


@pytest.mark.parametrize("method,expected", [
    ("secure-link", "signed_link"),
    ("customer-s3", "signed_link"),
    ("email", "email"),
])
def test_the_stored_preference_names_the_channel(tmp_path, monkeypatch,
                                                 method, expected):
    _customer(tmp_path, monkeypatch, method)
    assert _intended_channel("acme") == expected


def test_usb_is_the_one_case_physical_media_is_true(tmp_path, monkeypatch):
    """⭐ `ship()` REFUSES `usb` because it cannot perform a physical handover.
    Packaging is exactly the step that prepares one — so here it is the
    honest label, and the only configuration for which it is."""
    _customer(tmp_path, monkeypatch, "usb")
    assert _intended_channel("acme") == "physical_media"


@pytest.mark.parametrize("method", [None, "", "carrier-pigeon"])
def test_an_unknown_preference_is_undetermined_not_a_default(
        tmp_path, monkeypatch, method):
    """⛔ NEVER A GUESS. The old code asserted `physical_media` for every
    customer regardless; a default here would restate that defect with a
    different word."""
    _customer(tmp_path, monkeypatch, method)
    assert _intended_channel("acme") == "undetermined"


def test_a_customer_with_no_file_is_undetermined(tmp_path, monkeypatch):
    _customer(tmp_path, monkeypatch, "email")
    assert _intended_channel("nobody") == "undetermined"


def test_it_never_raises_into_the_caller(tmp_path, monkeypatch):
    """The file is staged either way; a record saying "undetermined" beats no
    record at all."""
    monkeypatch.setattr("tnv.report.find_repo_root",
                        lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert _intended_channel("acme") == "undetermined"


# --------------------------------------------------------------------------
# domain: resolved, not asserted
# --------------------------------------------------------------------------

def _emit_call(src: str) -> str:
    """Just the `_emit(...)` arguments, with the explanatory comments dropped.

    ⛔ READ THE CALL, NOT THE FILE. A prose mention of the old literal in a
    comment explaining the defect is not the defect, and a substring search
    over the whole function cannot tell them apart — the domain test below
    failed on its own explanatory comment the first time it ran.
    """
    body = src[src.index('event_type="deliverable.egressed"'):]
    return "\n".join(line for line in body.splitlines()
                     if not line.lstrip().startswith("#"))


def test_the_domain_is_not_hardcoded():
    """🔴 #810 FOUND EXACTLY THIS — an egress record stamped `domain: solar`
    on a substation deliverable — and the fix for it landed two lines below
    this field without covering it."""
    import inspect

    from tnv import screening

    # ⛔ Read the CALL, not the file. A prose mention of the old literal in a
    # comment explaining the defect is not the defect — a substring search over
    # the whole function cannot tell them apart, and this test failed on its
    # own explanatory comment the first time it ran.
    src = inspect.getsource(screening.cli)
    call = _emit_call(src)
    assert 'domain="solar"' not in call, (
        "the packaged egress record hardcodes its domain again")
    assert "domain=_domain" in call
    # ⛔ THE SHARED RESOLVER, not a second inference. The first cut here
    # reimplemented ship()'s chain, dropped its `or "solar"` tail, and stamped
    # `domain: "platform"` on a solar site — LESS accurate than the hardcode it
    # replaced. Two components naming one concept differently is the shape.
    assert "resolve_domain_for_site(_cfg)" in src


def test_the_channel_claim_is_not_hardcoded():
    import inspect

    from tnv import screening

    src = inspect.getsource(screening.cli)
    call = _emit_call(src)
    assert '"channel": "physical_media"' not in call, (
        "packaging is asserting a transmission channel it does not perform")
    assert '"channel": _intended_channel(' in call
    assert '"egress_stage": "packaged_for_handoff"' in src, (
        "the record must say the file was STAGED, not transmitted")


# --------------------------------------------------------------------------
# The staged bytes are named
# --------------------------------------------------------------------------

def test_the_record_names_the_exact_bytes(tmp_path):
    import hashlib

    p = tmp_path / "x.pdf"
    p.write_bytes(b"%PDF-1.4 selftest")
    assert _digest_of(p) == hashlib.sha256(b"%PDF-1.4 selftest").hexdigest()


def test_the_recipient_is_absent_rather_than_empty():
    """Packaging stages a file; it does not name a person. `None` says "not
    applicable at this step"; `""` says "we tried and got nothing"."""
    import inspect

    from tnv import screening

    src = inspect.getsource(screening.cli)
    assert '"recipient_id": None' in src
    assert '"recipient_id": ""' not in src
