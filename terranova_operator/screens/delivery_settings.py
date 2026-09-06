from __future__ import annotations

"""Delivery settings — where an operator configures how deliverables ship.

Gap-review C2. Before this dialog, every delivery credential lived in
environment variables (``TNV_SMTP_*``) and boto3's default chain, so a
week-one operator ticked the DLP checklist, clicked Ship on a real customer
deliverable, and got told to go set an environment variable. That is the
Strategic-Priority-#2 violation this closes: no env vars in the daily flow,
no "open a terminal", readable errors.

Writes :mod:`tnv.delivery.credentials`' machine-local
``~/.tnv/delivery.toml``. The same file the ``tnv`` CLI reads, so configuring
here configures both surfaces.

**Verify, don't just save.** Each section has a Verify button that actually
connects — SMTP logs in without sending; S3 does a ``head_bucket`` without
uploading. Saving a credential is not the same as it being correct: on
2026-07-28 the edge→cloud wire had two correctly-matching secrets and still
could not carry a request. Config that *looks* right is exactly what this
dialog must not let an operator trust.
"""

import logging
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.screens.intake_panels._base import (
    make_card,
    make_section_header,
)
from terranova_operator.workers.verify_worker import VerifyWorker

logger = logging.getLogger(__name__)

_PLACEHOLDER = "••••••••"
"""Shown in a password box when a value is already stored.

The stored secret is never loaded into the widget: a saved password should
not be readable by anyone who opens the dialog (or recoverable from a
screenshot with the reveal button). Leaving the box untouched keeps the
existing value; typing replaces it. See :meth:`_password_value`.
"""


def _password_row(parent: QWidget, object_name: str, has_value: bool) -> QLineEdit:
    field = QLineEdit(parent)
    field.setObjectName(object_name)
    field.setEchoMode(QLineEdit.EchoMode.Password)
    if has_value:
        field.setPlaceholderText(_PLACEHOLDER + "  (saved — leave blank to keep)")
    return field


class DeliverySettingsDialog(QDialog):
    """Machine-local delivery credentials: email, S3, and cloud publish.

    Public surface (used by the Deliver panel and the tests):

    * :meth:`load_from` — populate from a credentials document.
    * :meth:`to_document` — the document that would be saved.
    * :meth:`save` — persist and return the path.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("deliverySettingsDialog")
        self.setWindowTitle("Delivery settings")
        self.setModal(True)
        self._verify_worker: VerifyWorker | None = None
        self._saved_secrets: dict[str, str] = {}
        self._bucket_hint: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header("Delivery settings", self))

        intro = QLabel(
            "How this workstation sends deliverables to customers. Stored on "
            "this machine only — never in the project files.",
            self,
        )
        intro.setObjectName("deliverySettingsIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        layout.addWidget(self._build_smtp_card())
        layout.addWidget(self._build_aws_card())
        layout.addWidget(self._build_cloud_card())

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("deliverySettingsStatusLabel")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.setObjectName("deliverySettingsButtons")
        buttons.accepted.connect(self._on_save_clicked)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        layout.addStretch(1)

    # --- construction -----------------------------------------------------

    def _build_smtp_card(self) -> QWidget:
        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]
        card_layout.addWidget(QLabel("<b>Email (SMTP)</b>", card))

        form = QFormLayout()
        self._smtp_host = QLineEdit(card)
        self._smtp_host.setObjectName("smtpHostField")
        self._smtp_host.setPlaceholderText("smtp.office365.com")
        form.addRow("Server:", self._smtp_host)

        self._smtp_port = QSpinBox(card)
        self._smtp_port.setObjectName("smtpPortField")
        self._smtp_port.setRange(1, 65535)
        self._smtp_port.setValue(587)
        form.addRow("Port:", self._smtp_port)

        self._smtp_user = QLineEdit(card)
        self._smtp_user.setObjectName("smtpUserField")
        form.addRow("Username:", self._smtp_user)

        self._smtp_password = _password_row(card, "smtpPasswordField", False)
        form.addRow("Password:", self._smtp_password)

        self._smtp_from = QLineEdit(card)
        self._smtp_from.setObjectName("smtpFromField")
        form.addRow("From address:", self._smtp_from)
        card_layout.addLayout(form)

        self._smtp_verify_btn = QPushButton("Verify email settings", card)
        self._smtp_verify_btn.setObjectName("smtpVerifyButton")
        self._smtp_verify_btn.clicked.connect(self._on_verify_smtp)
        card_layout.addLayout(self._verify_row(card, self._smtp_verify_btn))

        hint = QLabel("Signs in to check the settings. No email is sent.", card)
        hint.setObjectName("smtpVerifyHint")
        card_layout.addWidget(hint)
        return card

    def _build_aws_card(self) -> QWidget:
        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]
        card_layout.addWidget(QLabel("<b>Secure link (Amazon S3)</b>", card))

        form = QFormLayout()
        self._aws_key = QLineEdit(card)
        self._aws_key.setObjectName("awsAccessKeyField")
        self._aws_key.setPlaceholderText("AKIA…")
        form.addRow("Access key:", self._aws_key)

        self._aws_secret = _password_row(card, "awsSecretKeyField", False)
        form.addRow("Secret key:", self._aws_secret)

        self._aws_region = QLineEdit(card)
        self._aws_region.setObjectName("awsRegionField")
        self._aws_region.setPlaceholderText("us-east-2")
        form.addRow("Region:", self._aws_region)
        card_layout.addLayout(form)

        self._aws_verify_btn = QPushButton("Verify S3 access", card)
        self._aws_verify_btn.setObjectName("awsVerifyButton")
        self._aws_verify_btn.clicked.connect(self._on_verify_s3)
        card_layout.addLayout(self._verify_row(card, self._aws_verify_btn))

        self._aws_hint = QLabel(
            "Checks the customer's bucket is reachable. Nothing is uploaded.",
            card,
        )
        self._aws_hint.setObjectName("awsVerifyHint")
        self._aws_hint.setWordWrap(True)
        card_layout.addWidget(self._aws_hint)
        return card

    def _build_cloud_card(self) -> QWidget:
        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]
        card_layout.addWidget(QLabel("<b>Terranova dashboard publishing</b>", card))

        form = QFormLayout()
        self._cloud_secret = _password_row(card, "cloudPublishSecretField", False)
        form.addRow("Shared secret:", self._cloud_secret)
        card_layout.addLayout(form)

        hint = QLabel(
            "Lets a completed inspection appear in the customer's web "
            "dashboard. Must match the value set on the server.",
            card,
        )
        hint.setObjectName("cloudPublishHint")
        hint.setWordWrap(True)
        card_layout.addWidget(hint)
        return card

    @staticmethod
    def _verify_row(card: QWidget, button: QPushButton) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(button)
        row.addStretch(1)
        return row

    # --- load / save ------------------------------------------------------

    def load_from(self, doc: dict | None = None, *, bucket_hint: str = "") -> None:
        """Populate the form. ``None`` reads the machine-local store.

        Stored secrets are NOT put into the password boxes — only a
        "saved" placeholder — so opening this dialog never reveals a
        credential. `bucket_hint` is the customer's S3 bucket, used by
        Verify (it lives in customer.toml, not here).
        """
        if doc is None:
            from tnv.delivery.credentials import load_delivery_credentials
            doc = load_delivery_credentials()

        self._bucket_hint = (bucket_hint or "").strip()
        if self._bucket_hint:
            self._aws_hint.setText(
                f"Checks bucket '{self._bucket_hint}' is reachable. "
                "Nothing is uploaded."
            )

        smtp = doc.get("smtp") if isinstance(doc.get("smtp"), dict) else {}
        self._smtp_host.setText(str(smtp.get("host", "") or ""))
        try:
            self._smtp_port.setValue(int(smtp.get("port") or 587))
        except (TypeError, ValueError):
            self._smtp_port.setValue(587)
        self._smtp_user.setText(str(smtp.get("user", "") or ""))
        self._smtp_from.setText(str(smtp.get("from", "") or ""))

        aws = doc.get("aws") if isinstance(doc.get("aws"), dict) else {}
        self._aws_key.setText(str(aws.get("access_key_id", "") or ""))
        self._aws_region.setText(str(aws.get("region", "") or ""))

        cloud = (
            doc.get("cloud_publish")
            if isinstance(doc.get("cloud_publish"), dict)
            else {}
        )

        self._saved_secrets = {
            "smtp_password": str(smtp.get("password", "") or ""),
            "aws_secret": str(aws.get("secret_access_key", "") or ""),
            "cloud_secret": str(cloud.get("secret", "") or ""),
        }
        for key, field in (
            ("smtp_password", self._smtp_password),
            ("aws_secret", self._aws_secret),
            ("cloud_secret", self._cloud_secret),
        ):
            field.clear()
            if self._saved_secrets[key]:
                field.setPlaceholderText(
                    _PLACEHOLDER + "  (saved — leave blank to keep)"
                )

    def _password_value(self, field: QLineEdit, saved_key: str) -> str:
        """Typed value, or the previously-saved one when left blank.

        Without this, opening the dialog to change a port and clicking Save
        would silently wipe every stored password — the operator's next
        delivery would fail for a reason they had no way to connect to what
        they just did.
        """
        typed = field.text()
        return typed if typed else self._saved_secrets.get(saved_key, "")

    def to_document(self) -> dict:
        """The credentials document this form would save.

        Empty sections are omitted rather than written as blanks, so a
        never-configured channel stays absent instead of looking configured
        with empty strings.
        """
        doc: dict[str, dict] = {}

        smtp = {
            "host": self._smtp_host.text().strip(),
            "port": int(self._smtp_port.value()),
            "user": self._smtp_user.text().strip(),
            "password": self._password_value(self._smtp_password, "smtp_password"),
            "from": self._smtp_from.text().strip(),
        }
        if any(v for k, v in smtp.items() if k != "port"):
            doc["smtp"] = smtp

        aws = {
            "access_key_id": self._aws_key.text().strip(),
            "secret_access_key": self._password_value(self._aws_secret, "aws_secret"),
            "region": self._aws_region.text().strip(),
        }
        if any(aws.values()):
            doc["aws"] = aws

        cloud_secret = self._password_value(self._cloud_secret, "cloud_secret")
        if cloud_secret:
            doc["cloud_publish"] = {"secret": cloud_secret}

        return doc

    def save(self) -> Path:
        from tnv.delivery.credentials import save_delivery_credentials

        return save_delivery_credentials(self.to_document())

    def _on_save_clicked(self) -> None:
        try:
            path = self.save()
        except OSError as exc:
            # Saving is the one place that must NOT fail quietly: an operator
            # who believes their credentials are stored will hit the failure
            # later, mid-delivery, with no connection to this moment.
            logger.warning("could not save delivery settings: %s", exc)
            QMessageBox.critical(
                self,
                "Couldn't save delivery settings",
                f"Your settings were not saved.\n\n{exc}",
            )
            return
        logger.info("delivery settings saved to %s", path)
        self.accept()

    # --- verify -----------------------------------------------------------

    def _run_verify(self, button: QPushButton, check: Callable[[], object]) -> None:
        if self._verify_worker is not None:
            return  # a check is already running
        button.setEnabled(False)
        self._status_label.setText("Checking…")
        self._verify_worker = VerifyWorker(check, parent=self)
        self._verify_worker.finished_work.connect(
            lambda result: self._on_verify_finished(button, result)
        )
        self._verify_worker.failed.connect(
            lambda exc_type, message, tb: self._on_verify_failed(button, exc_type)
        )
        self._verify_worker.start()

    def _on_verify_finished(self, button: QPushButton, result) -> None:
        self._verify_worker = None
        button.setEnabled(True)
        summary = getattr(result, "summary", str(result))
        hint = getattr(result, "hint", "")
        ok = bool(getattr(result, "ok", False))
        self._status_label.setText(("✓ " if ok else "✗ ") + summary)
        if not ok and hint:
            self._status_label.setText(f"✗ {summary}\n{hint}")

    def _on_verify_failed(self, button: QPushButton, exc_type: str) -> None:
        self._verify_worker = None
        button.setEnabled(True)
        self._status_label.setText(
            f"✗ The check couldn't run ({exc_type}). See the error log."
        )

    def _on_verify_smtp(self) -> None:
        from tnv.delivery.credentials import SmtpCredentials
        from tnv.delivery.verify import verify_smtp

        creds = SmtpCredentials(
            host=self._smtp_host.text().strip(),
            port=int(self._smtp_port.value()),
            user=self._smtp_user.text().strip(),
            password=self._password_value(self._smtp_password, "smtp_password"),
            sender=self._smtp_from.text().strip(),
        )
        # Verify what is ON SCREEN, not what was last saved — otherwise the
        # operator fixes a typo, clicks Verify, and is told about the old value.
        self._run_verify(self._smtp_verify_btn, lambda: verify_smtp(creds))

    def _on_verify_s3(self) -> None:
        from tnv.delivery.credentials import AwsCredentials
        from tnv.delivery.verify import verify_s3

        key = self._aws_key.text().strip()
        secret = self._password_value(self._aws_secret, "aws_secret")
        creds = (
            AwsCredentials(
                access_key_id=key,
                secret_access_key=secret,
                region=self._aws_region.text().strip(),
            )
            if key and secret
            else None
        )
        bucket = self._bucket_hint
        self._run_verify(self._aws_verify_btn, lambda: verify_s3(bucket, creds))

    # --- test affordances -------------------------------------------------

    def status_text(self) -> str:
        return self._status_label.text()
