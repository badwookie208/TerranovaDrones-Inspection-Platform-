"""Every delivery method the GUI can store must map to a channel or a refusal.

The operator GUI stores a per-customer delivery preference in
`[delivery].method`. **Nothing read it at ship time.** The channel came only
from `--channel`, so a customer configured for `secure-link` would be emailed
if the operator typed `--channel email`, and the stored setting was decorative.

⚠️ The two vocabularies were never the same words:

| GUI writes | ship() performs |
|---|---|
| `secure-link` | `signed_link` |
| `customer-s3` | `signed_link` — the customer's bucket, same mechanism |
| `email` | `email` |
| `usb` | **nothing — a physical handover** |
| — | `cmms_webhook` (CLI-only, no GUI option) |

Same family as `[masking]` being inert (#808/#809), `--sensitivity` defaulting
past the site (#810), and the class-slug mismatch (#816): two components naming
the same concept differently, with nothing checking they agree.

⛔ `usb` is mapped EXPLICITLY to a refusal rather than left to fall through.
Silently substituting a network channel would send a customer's data over the
wire when the operator's recorded intent was to hand them a drive.
"""

import pytest

from terranova_operator.services.customer_write import DELIVERY_METHOD_CHOICES
from tnv.delivery.ship import (
    _METHOD_TO_CHANNEL,
    _METHODS_NOT_SHIPPABLE,
    resolve_channel,
)


def _cust(method):
    return {"delivery": {"method": method}} if method is not None else {}


# --------------------------------------------------------------------------
# The mapping is TOTAL over what the GUI can write
# --------------------------------------------------------------------------

def test_the_gui_vocabulary_is_non_empty():
    """⛔ THE CONTROL. The totality check below iterates this list; an empty or
    renamed constant would make it pass by covering nothing."""
    assert len(DELIVERY_METHOD_CHOICES) >= 4, DELIVERY_METHOD_CHOICES
    assert "secure-link" in DELIVERY_METHOD_CHOICES


@pytest.mark.parametrize("method", sorted(DELIVERY_METHOD_CHOICES))
def test_every_gui_method_is_handled(method):
    """🔴 THE DRIFT GUARD. Adding an option to the GUI's dropdown without a
    mapping here would otherwise ship as "unknown method" at the moment an
    operator tries to deliver — in front of a customer.

    Handled means EITHER mapped to a channel OR explicitly refused. Falling
    through is not handling.
    """
    assert method in _METHOD_TO_CHANNEL or method in _METHODS_NOT_SHIPPABLE, (
        "the GUI can store [delivery].method=%r and ship() has no mapping and "
        "no refusal for it" % method)


def test_no_method_is_both_mapped_and_refused():
    """An entry in both tables would resolve by dict order rather than by
    intent."""
    assert not (set(_METHOD_TO_CHANNEL) & set(_METHODS_NOT_SHIPPABLE))


@pytest.mark.parametrize("channel", sorted(set(_METHOD_TO_CHANNEL.values())))
def test_every_mapped_channel_is_one_ship_performs(channel):
    """The mapping must not invent a channel name. `ship()` branches on these
    strings; an unrecognised one falls to the email branch."""
    import inspect

    from tnv.delivery import ship as ship_mod

    src = inspect.getsource(ship_mod.ship)
    assert 'channel == "%s"' % channel in src


# --------------------------------------------------------------------------
# Resolution
# --------------------------------------------------------------------------

@pytest.mark.parametrize("method,expected", [
    ("secure-link", "signed_link"),
    ("customer-s3", "signed_link"),
    ("email", "email"),
])
def test_the_stored_preference_selects_the_channel(method, expected):
    assert resolve_channel(_cust(method)) == expected


def test_an_explicit_channel_overrides_the_preference():
    """The operator in front of the customer knows things the file may not."""
    assert resolve_channel(_cust("secure-link"), "email") == "email"
    assert resolve_channel(_cust("usb"), "email") == "email"


# --------------------------------------------------------------------------
# It fails closed
# --------------------------------------------------------------------------

def test_usb_is_refused_not_substituted():
    """⛔ THE ONE THAT MATTERS. The operator's recorded intent is a physical
    handover; quietly sending over the network instead would be an egress they
    did not choose."""
    with pytest.raises(ValueError, match="physical handover"):
        resolve_channel(_cust("usb"))


def test_an_unknown_method_refuses_rather_than_defaulting():
    with pytest.raises(ValueError, match="no channel mapping"):
        resolve_channel(_cust("carrier-pigeon"))


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_no_preference_and_no_flag_refuses(empty):
    """Defaulting to any channel here would pick how a customer's data leaves
    the building on their behalf."""
    with pytest.raises(ValueError, match="no --channel"):
        resolve_channel(_cust(empty))


def test_the_refusal_names_the_override():
    """An operator hits this mid-delivery. The message has to say what to do
    next, not only what is wrong."""
    with pytest.raises(ValueError, match="--channel"):
        resolve_channel(_cust("usb"))


# --------------------------------------------------------------------------
# ship() actually USES the resolver
# --------------------------------------------------------------------------
#
# 🔴 EVERYTHING ABOVE TESTS THE RESOLVER IN ISOLATION, AND A MUTATION PROVED
# THAT INSUFFICIENT: replacing `channel = resolve_channel(customer, channel)`
# inside `ship()` with `channel = channel or "email"` passed all 197 delivery
# tests. The mapping was correct and unused — the exact defect this change
# exists to fix, reintroduced one layer up.

_SITE_TOML = """
[site]
short_id = "s"

[customer]
slug = "acme"

[flight]
date = "2026-09-09"

[solar]
modules = 1
"""

_CUSTOMER_TOML = """
[identity]
slug = "acme"

[contacts.primary]
name = "a"
email = "ops@acme.example"

[delivery]
method = "%s"
"""


def _world(tmp_path, method):
    import json

    site = tmp_path / "site"
    (site / "deliverable").mkdir(parents=True)
    (site / "deliverable" / "s-customer-portal.html").write_text(
        "<html></html>", encoding="utf-8")
    (site / "site.toml").write_text(_SITE_TOML, encoding="utf-8")
    (site / "analysis").mkdir(exist_ok=True)
    (site / "analysis" / "summary.json").write_text(json.dumps({}),
                                                    encoding="utf-8")
    (site / "analysis" / "anomalies.json").write_text(json.dumps([]),
                                                      encoding="utf-8")

    cust = tmp_path / "cust"
    cust.mkdir(parents=True)
    (cust / "customer.toml").write_text(_CUSTOMER_TOML % method,
                                        encoding="utf-8")
    return site, cust


def test_ship_honours_the_stored_preference_without_a_flag(tmp_path):
    """A `secure-link` customer must take the signed_link path with no
    `--channel`. That path refuses without a bucket, and the refusal names the
    bucket key — which is proof of WHICH branch was chosen."""
    from tnv.delivery.ship import ship

    site, cust = _world(tmp_path, "secure-link")
    with pytest.raises(ValueError, match="customer_s3_bucket"):
        ship(site, cust, pre_flight_checklist_completed=True)


def test_ship_refuses_a_usb_customer_rather_than_sending(tmp_path):
    """⛔ THE ONE THAT MATTERS. Nothing may go over the network when the
    operator's recorded intent was to hand over a drive."""
    from tnv.delivery.ship import ship

    site, cust = _world(tmp_path, "usb")
    with pytest.raises(ValueError, match="physical handover"):
        ship(site, cust, pre_flight_checklist_completed=True)


def test_an_explicit_channel_still_overrides_inside_ship(tmp_path):
    """The override has to survive the wiring too, not just the resolver.
    signed_link refuses on the missing bucket, which proves `usb` was
    overridden rather than refused."""
    from tnv.delivery.ship import ship

    site, cust = _world(tmp_path, "usb")
    with pytest.raises(ValueError, match="customer_s3_bucket"):
        ship(site, cust, channel="signed_link",
             pre_flight_checklist_completed=True)
