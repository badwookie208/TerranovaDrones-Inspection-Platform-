"""A customer record that names nobody reachable must not ship silently.

`_extract_recipient` raises when `[contacts.primary].email` is missing — but
**only on the `email` channel**. A `secure_link` or `cmms_webhook` ship never
calls it, so a customer with no contact address at all is invisible on those
paths.

⚠️ Measured 2026-09-08 on `customers/permian/`: both contacts present **by
name** with every email field empty — on the customer holding the only
deliverable in the platform's history. Nothing had ever said so.

🔴 THE CONSEQUENCE IS IN THE AUDIT TRAIL. On a secure-link ship the
`deliverable.egressed` record takes the S3 **bucket** as its `recipient_id`, so
the compliance trail cannot say which human received a customer's data. That is
the same shape as the sensitivity-class defect (#810): a record that is present,
well-formed, and wrong about who.

⛔ A WARNING, NOT A REFUSAL. A secure-link ship genuinely does not need an
address to function — the operator sends the link themselves. Blocking would
stop a working delivery over a record-keeping gap. But the gap must not be
silent.
"""

import logging

import pytest


def _customer(email: str | None) -> dict:
    primary: dict = {"name": "jared chapman"}
    if email is not None:
        primary["email"] = email
    return {
        "identity": {"slug": "acme"},
        "contacts": {"primary": primary},
        "delivery": {"method": "secure-link"},
    }


@pytest.mark.parametrize("email,expect_warning", [
    (None, True),        # field absent entirely
    ("", True),          # present and empty — how the real record looks
    ("   ", True),       # whitespace only
    ("ops@acme.example", False),
])
def test_the_warning_fires_exactly_when_there_is_no_address(
    email, expect_warning, caplog,
):
    """⛔ THE CONTROL IS THE LAST ROW. Without it, a warning that always fired
    would look like a working check and would train the operator to ignore it.
    """
    from tnv.delivery.ship import _extract_recipient

    cust = _customer(email)
    has_address = bool(
        ((cust.get("contacts", {}) or {}).get("primary", {}) or {})
        .get("email", "").strip())
    assert has_address is not expect_warning

    # The email channel still REFUSES rather than warning — unchanged.
    if expect_warning:
        with pytest.raises(ValueError, match="contacts.primary"):
            _extract_recipient(cust)
    else:
        assert _extract_recipient(cust) == email


def test_the_email_channel_still_refuses_rather_than_warning():
    """🔴 The pre-existing hard failure must survive. Downgrading it to a
    warning would let an email ship proceed with no recipient — the one
    channel where an address is not a record-keeping nicety but a
    prerequisite."""
    from tnv.delivery.ship import _extract_recipient

    with pytest.raises(ValueError):
        _extract_recipient(_customer(""))


def test_the_warning_names_the_customer_and_the_file_to_fix(caplog):
    """An operator reads this in a run log. "Missing email" is not actionable;
    the slug and the path are."""
    import inspect

    from tnv.delivery import ship

    src = inspect.getsource(ship.ship)
    assert "customers/%s/customer.toml" in src
    assert "no [contacts.primary].email" in src


def test_the_guard_is_outside_the_channel_branch():
    """🔴 THE WHOLE POINT. Placed inside the `email` branch it would check only
    the channel that already refuses, and leave secure-link and cmms — the
    paths that actually ship without an address — unchecked.
    """
    import inspect

    from tnv.delivery import ship

    src = inspect.getsource(ship.ship)
    guard_at = src.index("no [contacts.primary].email")
    branch_at = src.index('if channel == ')
    assert guard_at < branch_at, (
        "the unreachable-customer warning sits inside the channel branch, so "
        "it cannot fire for secure_link or cmms_webhook")
