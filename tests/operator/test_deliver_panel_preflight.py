from __future__ import annotations

"""Ship-button credential pre-flight (gap-review C2, bite 3).

Before this, Ship gated only on "deliverable files exist + DLP checklist
ticked". An operator with no SMTP configuration ticked the checklist, clicked
Ship on a real customer deliverable, and only then got an error naming an
environment variable.

Now the panel refuses to arm Ship until the selected channel's credentials
exist, says which ones are missing, and offers the dialog that fixes it.
"""

from pathlib import Path

import pytest

from terranova_operator.screens.pipeline_panels.deliver import DeliverPanel

pytestmark = pytest.mark.usefixtures("qtbot")


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """A submitted site with a deliverable and a wired customer record."""
    repo = tmp_path
    site_dir = repo / "sites" / "acme-solar-2026-07-28"
    (site_dir / "deliverable").mkdir(parents=True)
    (site_dir / "deliverable" / "report.pdf").write_text("x", encoding="utf-8")
    (site_dir / "site.toml").write_text(
        '[customer]\nslug = "acme"\n', encoding="utf-8",
    )
    customer_dir = repo / "customers" / "acme"
    customer_dir.mkdir(parents=True)
    (customer_dir / "customer.toml").write_text(
        '[delivery]\nmethod = "secure-link"\n'
        'customer_s3_bucket = "acme-deliverables"\n',
        encoding="utf-8",
    )
    return repo


@pytest.fixture
def panel(qtbot, site: Path) -> DeliverPanel:
    p = DeliverPanel(site)
    qtbot.addWidget(p)
    p.set_site("acme-solar-2026-07-28", "solar")
    return p


def _set_readiness(monkeypatch, *, ready: bool, summary: str = "needs things"):
    from tnv.delivery import credentials

    def _fake(channel):
        return credentials.ChannelReadiness(
            channel=channel,
            ready=ready,
            missing=() if ready else ("Password",),
            summary="All good." if ready else summary,
        )

    monkeypatch.setattr(credentials, "delivery_readiness", _fake)


def test_ship_blocked_when_credentials_are_missing(panel, monkeypatch):
    _set_readiness(monkeypatch, ready=False, summary="Email delivery needs: Password")
    panel._checklist_check.setChecked(True)

    assert panel.is_ship_button_enabled() is False


def test_the_reason_is_shown_not_just_the_block(panel, monkeypatch):
    """A disabled button with no explanation is its own dead end."""
    _set_readiness(monkeypatch, ready=False, summary="Email delivery needs: Password")
    panel._checklist_check.setChecked(True)

    assert "Password" in panel._readiness_label.text()


def test_ship_enabled_once_credentials_exist(panel, monkeypatch):
    _set_readiness(monkeypatch, ready=True)
    panel._checklist_check.setChecked(True)

    assert panel.is_ship_button_enabled() is True
    assert panel._readiness_label.text() == "", "no noise when there's nothing to fix"


def test_credentials_alone_do_not_arm_ship(panel, monkeypatch):
    """The pre-existing DLP checklist gate must still hold — credentials
    being present is not consent to egress customer data."""
    _set_readiness(monkeypatch, ready=True)
    panel._checklist_check.setChecked(False)

    assert panel.is_ship_button_enabled() is False


def test_switching_channel_rechecks_the_right_credentials(panel, monkeypatch):
    """S3 and email need different credentials; the gate must follow the
    radio rather than whichever channel happened to be checked first."""
    from tnv.delivery import credentials

    asked: list[str] = []

    def _fake(channel):
        asked.append(channel)
        return credentials.ChannelReadiness(
            channel=channel, ready=channel == "signed_link",
            missing=(), summary="x",
        )

    monkeypatch.setattr(credentials, "delivery_readiness", _fake)

    panel._checklist_check.setChecked(True)
    assert panel.is_ship_button_enabled() is True  # signed_link is ready

    panel._channel_email.setChecked(True)
    assert "email" in asked
    assert panel.is_ship_button_enabled() is False


def test_gate_is_rechecked_when_the_site_has_no_deliverable(qtbot, tmp_path, monkeypatch):
    """Switching to a site with nothing to ship must not leave Ship armed
    from the previous site."""
    _set_readiness(monkeypatch, ready=True)
    repo = tmp_path
    (repo / "sites" / "empty-site").mkdir(parents=True)

    p = DeliverPanel(repo)
    qtbot.addWidget(p)
    p.set_site("empty-site", "solar")
    p._checklist_check.setChecked(True)

    assert p.is_ship_button_enabled() is False


# --- the settings dialog hand-off ------------------------------------------


def test_settings_button_passes_the_customer_bucket(panel, monkeypatch):
    """The bucket lives in customer.toml, so the panel must hand it to the
    dialog or S3 Verify has nothing to check."""
    from terranova_operator.screens import delivery_settings

    captured: dict = {}

    class _FakeDialog:
        def __init__(self, parent=None):
            pass

        def load_from(self, doc=None, *, bucket_hint=""):
            captured["bucket"] = bucket_hint

        def exec(self):
            return 0

    monkeypatch.setattr(delivery_settings, "DeliverySettingsDialog", _FakeDialog)
    panel._on_open_delivery_settings()

    assert captured["bucket"] == "acme-deliverables"


def test_gate_is_rechecked_after_the_dialog_closes(panel, monkeypatch):
    """Save the credentials, close the dialog, and Ship must arm without
    needing a panel switch to notice."""
    from terranova_operator.screens import delivery_settings

    _set_readiness(monkeypatch, ready=False)
    panel._checklist_check.setChecked(True)
    assert panel.is_ship_button_enabled() is False

    class _FakeDialog:
        def __init__(self, parent=None):
            pass

        def load_from(self, doc=None, *, bucket_hint=""):
            pass

        def exec(self):
            _set_readiness(monkeypatch, ready=True)  # operator saved
            return 1

    monkeypatch.setattr(delivery_settings, "DeliverySettingsDialog", _FakeDialog)
    panel._on_open_delivery_settings()

    assert panel.is_ship_button_enabled() is True


def test_missing_customer_record_yields_no_bucket(qtbot, tmp_path, monkeypatch):
    """An orphan site must not crash the settings hand-off."""
    _set_readiness(monkeypatch, ready=True)
    repo = tmp_path
    site_dir = repo / "sites" / "orphan"
    (site_dir / "deliverable").mkdir(parents=True)
    (site_dir / "site.toml").write_text("[site]\n", encoding="utf-8")

    p = DeliverPanel(repo)
    qtbot.addWidget(p)
    p.set_site("orphan", "solar")

    assert p._customer_s3_bucket() == ""


def test_malformed_customer_toml_yields_no_bucket(panel, site):
    (site / "customers" / "acme" / "customer.toml").write_text(
        "[delivery\nbroken", encoding="utf-8",
    )

    assert panel._customer_s3_bucket() == ""
