from __future__ import annotations

"""Delivery-settings dialog (gap-review C2).

The dialog that replaces `TNV_SMTP_*` environment variables as the way an
operator configures delivery. Two behaviours carry real risk and get the most
attention here:

* a saved password must never be readable from the dialog, and must not be
  wiped by someone who opened it to change an unrelated field;
* Verify must check what is ON SCREEN, not what was last saved, or an
  operator fixing a typo is told about the old value.

Worker start is dispatched synchronously (the suite's standard recipe) so no
OS thread is spawned.
"""

import pytest
from PySide6.QtCore import QTimer

from terranova_operator.screens.delivery_settings import DeliverySettingsDialog
from terranova_operator.workers.verify_worker import VerifyWorker

pytestmark = pytest.mark.usefixtures("qtbot")


@pytest.fixture(autouse=True)
def _sync_verify_worker_start(monkeypatch):
    def _sync_start(self) -> None:
        QTimer.singleShot(0, self.run)

    monkeypatch.setattr(VerifyWorker, "start", _sync_start)


_DOC = {
    "smtp": {
        "host": "smtp.office365.com", "port": 465, "user": "ops@example.com",
        "password": "stored-smtp-password", "from": "ops@example.com",
    },
    "aws": {
        "access_key_id": "AKIAX", "secret_access_key": "stored-aws-secret",
        "region": "us-east-2",
    },
    "cloud_publish": {"secret": "stored-cloud-secret"},
}


@pytest.fixture
def dialog(qtbot):
    dlg = DeliverySettingsDialog()
    qtbot.addWidget(dlg)
    return dlg


# --- loading ---------------------------------------------------------------


def test_loads_non_secret_fields(dialog):
    dialog.load_from(_DOC)

    assert dialog._smtp_host.text() == "smtp.office365.com"
    assert dialog._smtp_port.value() == 465
    assert dialog._smtp_user.text() == "ops@example.com"
    assert dialog._aws_key.text() == "AKIAX"
    assert dialog._aws_region.text() == "us-east-2"


def test_stored_secrets_are_never_shown(dialog):
    """Opening the dialog must not reveal a saved credential — not on screen,
    not via the reveal button, not in a screenshot."""
    dialog.load_from(_DOC)

    for field in (dialog._smtp_password, dialog._aws_secret, dialog._cloud_secret):
        assert field.text() == ""
    for secret in ("stored-smtp-password", "stored-aws-secret", "stored-cloud-secret"):
        assert secret not in dialog._smtp_password.placeholderText()
        assert secret not in dialog._aws_secret.placeholderText()
        assert secret not in dialog._cloud_secret.placeholderText()


def test_empty_document_loads_cleanly(dialog):
    dialog.load_from({})

    assert dialog._smtp_host.text() == ""
    assert dialog._smtp_port.value() == 587
    assert dialog.to_document() == {}


def test_malformed_port_falls_back(dialog):
    dialog.load_from({"smtp": {"host": "h", "port": "not-a-number"}})

    assert dialog._smtp_port.value() == 587


# --- saving ----------------------------------------------------------------


def test_blank_password_keeps_the_stored_one(dialog):
    """The dangerous case: open to change a port, click Save, and silently
    wipe every stored password. The next delivery would fail for a reason the
    operator could not connect to what they just did."""
    dialog.load_from(_DOC)
    dialog._smtp_port.setValue(587)

    doc = dialog.to_document()

    assert doc["smtp"]["password"] == "stored-smtp-password"
    assert doc["aws"]["secret_access_key"] == "stored-aws-secret"
    assert doc["cloud_publish"]["secret"] == "stored-cloud-secret"
    assert doc["smtp"]["port"] == 587, "the actual edit still applied"


def test_typed_password_replaces_the_stored_one(dialog):
    dialog.load_from(_DOC)
    dialog._smtp_password.setText("brand-new-password")

    assert dialog.to_document()["smtp"]["password"] == "brand-new-password"


def test_unconfigured_sections_are_omitted_not_blanked(dialog):
    """An absent section must stay absent, rather than being written as empty
    strings that read as 'configured' to the readiness check."""
    dialog.load_from({})
    dialog._smtp_host.setText("smtp.example")
    dialog._smtp_user.setText("u")
    dialog._smtp_password.setText("p")
    dialog._smtp_from.setText("f@example")

    doc = dialog.to_document()

    assert "smtp" in doc
    assert "aws" not in doc
    assert "cloud_publish" not in doc


def test_save_writes_the_store(dialog, monkeypatch, tmp_path):
    from tnv.delivery import credentials

    cred_path = tmp_path / ".tnv" / "delivery.toml"
    monkeypatch.setattr(credentials, "resolve_credentials_path", lambda: cred_path)

    dialog.load_from({})
    dialog._smtp_host.setText("smtp.example")
    dialog._smtp_user.setText("u")
    dialog._smtp_password.setText("p")
    dialog._smtp_from.setText("f@example")

    assert dialog.save() == cred_path
    assert cred_path.is_file()


def test_save_failure_tells_the_operator(dialog, monkeypatch):
    """Saving must not fail quietly — the operator would discover it
    mid-delivery with nothing linking it back to this moment."""
    from terranova_operator.screens import delivery_settings

    def _boom(doc):
        raise OSError("disk full")

    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "tnv.delivery.credentials.save_delivery_credentials", _boom
    )
    monkeypatch.setattr(
        delivery_settings.QMessageBox, "critical",
        lambda parent, title, text: shown.append((title, text)),
    )

    dialog.load_from({})
    dialog._on_save_clicked()

    assert shown, "a failed save must be surfaced"
    assert "not saved" in shown[0][1]
    assert dialog.result() != DeliverySettingsDialog.DialogCode.Accepted


# --- verify ----------------------------------------------------------------


def test_verify_smtp_checks_the_on_screen_values(dialog, qtbot, monkeypatch):
    """An operator who fixes a typo and clicks Verify must be told about the
    NEW value, not the last-saved one."""
    seen: dict = {}

    def _fake_verify(creds, **kwargs):
        seen["host"] = creds.host
        seen["password"] = creds.password
        return type("R", (), {"ok": True, "summary": "Signed in.", "hint": ""})()

    monkeypatch.setattr("tnv.delivery.verify.verify_smtp", _fake_verify)

    dialog.load_from(_DOC)
    dialog._smtp_host.setText("smtp.corrected.example")
    dialog._on_verify_smtp()
    qtbot.waitUntil(lambda: "host" in seen, timeout=3000)

    assert seen["host"] == "smtp.corrected.example"
    assert seen["password"] == "stored-smtp-password", "blank box keeps the saved one"


def test_verify_success_is_shown(dialog, qtbot, monkeypatch):
    monkeypatch.setattr(
        "tnv.delivery.verify.verify_smtp",
        lambda creds, **kw: type(
            "R", (), {"ok": True, "summary": "Signed in to smtp.", "hint": ""}
        )(),
    )
    dialog.load_from(_DOC)
    dialog._on_verify_smtp()

    qtbot.waitUntil(lambda: "Signed in" in dialog.status_text(), timeout=3000)
    assert dialog.status_text().startswith("✓")


def test_verify_failure_shows_summary_and_hint(dialog, qtbot, monkeypatch):
    monkeypatch.setattr(
        "tnv.delivery.verify.verify_smtp",
        lambda creds, **kw: type(
            "R", (), {
                "ok": False,
                "summary": "The server rejected that username and password.",
                "hint": "You may need an app password.",
            },
        )(),
    )
    dialog.load_from(_DOC)
    dialog._on_verify_smtp()

    qtbot.waitUntil(lambda: "rejected" in dialog.status_text(), timeout=3000)
    text = dialog.status_text()
    assert text.startswith("✗")
    assert "app password" in text, "the next action must reach the operator"


def test_verify_button_is_re_enabled_after_a_check(dialog, qtbot, monkeypatch):
    monkeypatch.setattr(
        "tnv.delivery.verify.verify_smtp",
        lambda creds, **kw: type("R", (), {"ok": True, "summary": "ok", "hint": ""})(),
    )
    dialog.load_from(_DOC)
    dialog._on_verify_smtp()

    qtbot.waitUntil(lambda: dialog._smtp_verify_btn.isEnabled(), timeout=3000)


def test_verify_s3_uses_the_customer_bucket(dialog, qtbot, monkeypatch):
    """The bucket lives in customer.toml, not in this dialog — it has to be
    passed in, or Verify would have nothing to check."""
    seen: dict = {}

    def _fake_verify_s3(bucket, creds=None):
        seen["bucket"] = bucket
        return type("R", (), {"ok": True, "summary": "Reached.", "hint": ""})()

    monkeypatch.setattr("tnv.delivery.verify.verify_s3", _fake_verify_s3)

    dialog.load_from(_DOC, bucket_hint="permian-deliverables")
    dialog._on_verify_s3()
    qtbot.waitUntil(lambda: "bucket" in seen, timeout=3000)

    assert seen["bucket"] == "permian-deliverables"


def test_bucket_hint_appears_in_the_ui(dialog):
    dialog.load_from(_DOC, bucket_hint="permian-deliverables")

    assert "permian-deliverables" in dialog._aws_hint.text()
