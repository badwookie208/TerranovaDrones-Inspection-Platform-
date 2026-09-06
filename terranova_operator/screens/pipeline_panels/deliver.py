from __future__ import annotations

"""Deliver panel — standalone QWidget version of the wizard's DeliverPage.

Lists the contents of ``sites/<short_id>/deliverable/``, exposes an
Open-folder button that hands off to the OS file browser, and (PR #77)
a Ship-to-customer button that fires the :func:`tnv.delivery.ship`
pipeline on a background thread.

The shipping UI gates on:

* deliverable/ directory exists with at least one file
* DLP-framework pre-flight checklist checkbox is ticked
* a channel radio button is selected (defaults to ``signed_link``)

Customer slug is read from ``site.toml``'s ``[customer].slug`` —
orphan sites (no customer record) get a "customer record missing"
message instead of an enabled button.
"""

import logging
import os
import subprocess
import tomllib
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from terranova_operator.screens.intake_panels._base import (
    make_card,
    make_section_header,
)
from terranova_operator.error_presenter import present_failure
from terranova_operator.screens.pipeline_panels._base import PipelinePanelBase
from terranova_operator.workers.ship_worker import ShipWorker

logger = logging.getLogger(__name__)


_SENSITIVITY_CHOICES: tuple[str, ...] = (
    "public",
    "farmer_confidential",
    "BCSI",
    "CEII",
    "pseudonymised",
)

_DEFAULT_SENSITIVITY_BY_VERTICAL: dict[str, str] = {
    "substation": "BCSI",
    "methane":    "CEII",
    "agriculture": "farmer_confidential",
    "solar":      "farmer_confidential",
}


def _default_sensitivity_for_vertical(vertical: str) -> str:
    """The DLP framework's default sensitivity class per vertical.

    Substation findings are BCSI (NERC CIP regulated), methane is
    CEII (utility critical-infrastructure pipeline data), and
    agriculture / solar default to farmer_confidential. The operator
    can always override at ship time — the picker exposes all five
    documented classes."""
    return _DEFAULT_SENSITIVITY_BY_VERTICAL.get(
        (vertical or "").lower(), "farmer_confidential"
    )


def _operator_actor(repo_root: Path) -> str:
    """``operator:<git-user.email>`` with USERNAME fallback. Same
    helper shape as :func:`terranova_operator.services.customer_write._operator_actor`
    — duplicated to avoid the customer_write import path."""
    try:
        result = subprocess.run(
            ["git", "config", "user.email"],
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"operator:{result.stdout.strip()}"
    except (OSError, subprocess.SubprocessError):
        pass
    username = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
    return f"operator:{username}"


class DeliverPanel(PipelinePanelBase):
    section_title = "Deliver"

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        self._site_label = QLabel("Site folder:  (submit intake first)", card)
        self._site_label.setObjectName("deliverSiteLabel")
        card_layout.addWidget(self._site_label)

        self._files_list = QListWidget(card)
        self._files_list.setObjectName("deliverFilesList")
        card_layout.addWidget(self._files_list)

        button_row = QHBoxLayout()
        self._open_btn = QPushButton("Open deliverable folder", card)
        self._open_btn.setObjectName("deliverOpenButton")
        self._open_btn.setEnabled(False)
        self._open_btn.clicked.connect(self._on_open_folder)
        button_row.addWidget(self._open_btn)
        button_row.addStretch(1)
        self._status_label = QLabel("", card)
        self._status_label.setObjectName("deliverStatusLabel")
        button_row.addWidget(self._status_label)
        card_layout.addLayout(button_row)

        # ----- Ship to customer (PR #77) -----
        ship_header = QLabel("<b>Ship to customer</b>", card)
        ship_header.setContentsMargins(0, 16, 0, 4)
        card_layout.addWidget(ship_header)

        channel_row = QHBoxLayout()
        self._channel_signed_link = QRadioButton("S3 signed link", card)
        self._channel_signed_link.setObjectName("deliverChannelSignedLinkRadio")
        self._channel_signed_link.setChecked(True)
        self._channel_email = QRadioButton("Email", card)
        self._channel_email.setObjectName("deliverChannelEmailRadio")
        self._channel_group = QButtonGroup(card)
        self._channel_group.addButton(self._channel_signed_link)
        self._channel_group.addButton(self._channel_email)
        channel_row.addWidget(self._channel_signed_link)
        channel_row.addWidget(self._channel_email)
        channel_row.addStretch(1)
        card_layout.addLayout(channel_row)

        # Switching channel changes which credentials are required, so the
        # readiness line and the Ship gate have to follow the radio.
        self._channel_signed_link.toggled.connect(self._refresh_ship_state)
        self._channel_email.toggled.connect(self._refresh_ship_state)

        # ----- Credential pre-flight (gap-review C2) -----
        readiness_row = QHBoxLayout()
        self._readiness_label = QLabel("", card)
        self._readiness_label.setObjectName("deliverReadinessLabel")
        self._readiness_label.setWordWrap(True)
        readiness_row.addWidget(self._readiness_label, 1)
        self._settings_btn = QPushButton("Delivery settings…", card)
        self._settings_btn.setObjectName("deliverSettingsButton")
        self._settings_btn.clicked.connect(self._on_open_delivery_settings)
        readiness_row.addWidget(self._settings_btn)
        card_layout.addLayout(readiness_row)

        sensitivity_row = QFormLayout()
        sensitivity_row.setContentsMargins(0, 0, 0, 0)
        self._sensitivity_combo = QComboBox(card)
        self._sensitivity_combo.setObjectName("deliverSensitivityCombo")
        for choice in _SENSITIVITY_CHOICES:
            self._sensitivity_combo.addItem(choice, choice)
        sensitivity_row.addRow("Sensitivity class:", self._sensitivity_combo)
        card_layout.addLayout(sensitivity_row)

        self._checklist_check = QCheckBox(
            "Pre-flight DLP checklist completed", card
        )
        self._checklist_check.setObjectName("deliverChecklistCheck")
        self._checklist_check.toggled.connect(self._refresh_ship_state)
        card_layout.addWidget(self._checklist_check)

        ship_row = QHBoxLayout()
        self._ship_btn = QPushButton("Ship to customer", card)
        self._ship_btn.setObjectName("deliverShipButton")
        self._ship_btn.setEnabled(False)
        self._ship_btn.clicked.connect(self._on_ship_clicked)
        ship_row.addWidget(self._ship_btn)
        ship_row.addStretch(1)
        self._ship_status_label = QLabel("", card)
        self._ship_status_label.setObjectName("deliverShipStatusLabel")
        ship_row.addWidget(self._ship_status_label)
        card_layout.addLayout(ship_row)

        self._ship_worker: ShipWorker | None = None

        layout.addWidget(card)
        layout.addStretch(1)

    def set_site(self, short_id: str, vertical: str) -> None:
        super().set_site(short_id, vertical)
        self._apply_default_sensitivity(vertical)
        self.refresh()

    def reset_for_new_site(self) -> None:
        """🔴 The DLP tick is a per-SITE attestation and must not survive a
        rebind.

        ``_refresh_ship_state`` re-gates Ship on every ``refresh()``, so the
        deliverable-exists and credentials halves of the gate follow the new
        site correctly. The checklist half did not: it is operator state, it
        lived in the checkbox, and nothing cleared it. Ship on site B then
        turned on the moment B had files — carrying an attestation made for
        site A, potentially a different customer, into
        ``pre_flight_checklist_completed=True`` on B's delivery record.

        Reachable before this change only by submitting twice in one session;
        now that the Sites screen can open any submitted site, it is one click.
        """
        self._checklist_check.setChecked(False)
        self._ship_status_label.setText("")
        self._readiness_label.setText("")

    def _apply_default_sensitivity(self, vertical: str) -> None:
        """Pick the DLP default for the vertical. Doesn't lock — the
        operator can still override before clicking Ship."""
        default = _default_sensitivity_for_vertical(vertical)
        for idx in range(self._sensitivity_combo.count()):
            if self._sensitivity_combo.itemData(idx) == default:
                self._sensitivity_combo.setCurrentIndex(idx)
                return

    def refresh(self) -> None:
        site_dir = self._resolved_site_dir()
        self._files_list.clear()
        if site_dir is None:
            self._site_label.setText("Site folder:  (submit intake first)")
            self._open_btn.setEnabled(False)
            self._status_label.setText("")
            # Re-gate on every path, not just the happy one — otherwise
            # switching to a site with no deliverable leaves the Ship button
            # enabled from the previous site.
            self._refresh_ship_state()
            return

        deliverable = site_dir / "deliverable"
        self._site_label.setText(f"Site folder:  {site_dir}")
        if not deliverable.is_dir():
            self._open_btn.setEnabled(False)
            self._status_label.setText("(no deliverable/ folder yet — run Process)")
            self._refresh_ship_state()
            return

        for path in sorted(deliverable.iterdir()):
            if not path.is_file():
                continue
            size_kb = path.stat().st_size / 1024
            self._files_list.addItem(f"{path.name}    ({size_kb:,.1f} KB)")
        self._open_btn.setEnabled(True)
        self._status_label.setText(
            f"{self._files_list.count()} file{'s' if self._files_list.count() != 1 else ''} in deliverable/"
        )
        self._refresh_ship_state()

    # public test affordances ------------------------------------------
    def deliverable_dir(self) -> Path | None:
        site_dir = self._resolved_site_dir()
        return site_dir / "deliverable" if site_dir is not None else None

    # internals --------------------------------------------------------
    def _resolved_site_dir(self) -> Path | None:
        if not self._short_id:
            return None
        return self._repo_root / "sites" / self._short_id

    def _on_open_folder(self) -> None:
        path = self.deliverable_dir()
        if path is None or not path.is_dir():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ------------------------------------------------------------------
    # Ship (PR #77)
    # ------------------------------------------------------------------

    def _selected_channel(self) -> str:
        return (
            "signed_link" if self._channel_signed_link.isChecked() else "email"
        )

    def _refresh_ship_state(self) -> None:
        """Gate Ship on deliverable-exists + checklist-confirmed + the
        selected channel's credentials being configured.

        The credential check is the gap-review C2 fix. Without it the
        operator ticks the DLP checklist, clicks Ship on a real customer
        deliverable, and only then discovers SMTP was never set up — with
        an error naming an environment variable. Now the panel says what is
        missing before anything is sent, and the button next to it fixes it.
        """
        from tnv.delivery.credentials import delivery_readiness

        deliverable = self.deliverable_dir()
        has_files = (
            deliverable is not None
            and deliverable.is_dir()
            and any(p.is_file() for p in deliverable.iterdir())
        )

        readiness = delivery_readiness(self._selected_channel())
        if readiness.ready:
            # Don't crowd the panel with a green tick for the normal case;
            # say nothing when there is nothing to fix.
            self._readiness_label.setText("")
        else:
            self._readiness_label.setText(readiness.summary)

        self._ship_btn.setEnabled(
            has_files and self._checklist_check.isChecked() and readiness.ready
        )

    def _customer_s3_bucket(self) -> str:
        """The customer's bucket, for the settings dialog's S3 Verify.

        Lives in ``customer.toml`` rather than the machine-local store, so
        the dialog can only check a real bucket if the panel hands it over.
        """
        customer_dir = self._customer_dir()
        if customer_dir is None:
            return ""
        customer_toml = customer_dir / "customer.toml"
        if not customer_toml.is_file():
            return ""
        try:
            with open(customer_toml, "rb") as f:
                data = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError):
            return ""
        delivery = data.get("delivery")
        if not isinstance(delivery, dict):
            return ""
        return str(delivery.get("customer_s3_bucket") or "").strip()

    def _on_open_delivery_settings(self) -> None:
        from terranova_operator.screens.delivery_settings import (
            DeliverySettingsDialog,
        )

        dialog = DeliverySettingsDialog(self)
        dialog.load_from(bucket_hint=self._customer_s3_bucket())
        dialog.exec()
        # Re-check regardless of Save/Cancel: the operator may have saved
        # and the gate must reflect it immediately, without a panel switch.
        self._refresh_ship_state()

    def _customer_dir(self) -> Path | None:
        """Resolve ``customers/<slug>/`` from the site's
        ``site.toml``. Returns ``None`` for orphan sites (no slug)
        or when the customer directory doesn't exist on disk."""
        site_dir = self._resolved_site_dir()
        if site_dir is None:
            return None
        site_toml = site_dir / "site.toml"
        if not site_toml.is_file():
            return None
        try:
            with open(site_toml, "rb") as f:
                data = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError):
            return None
        slug = ((data.get("customer") or {}).get("slug") or "").strip()
        if not slug:
            return None
        customer_dir = self._repo_root / "customers" / slug
        return customer_dir if customer_dir.is_dir() else None

    def _on_ship_clicked(self) -> None:
        site_dir = self._resolved_site_dir()
        if site_dir is None:
            return
        customer_dir = self._customer_dir()
        if customer_dir is None:
            QMessageBox.warning(
                self,
                "Customer record not found",
                "site.toml is missing [customer].slug or the matching "
                "customers/<slug>/ directory doesn't exist. Wire the site "
                "to a customer record before shipping.",
            )
            return
        channel = (
            "signed_link"
            if self._channel_signed_link.isChecked()
            else "email"
        )

        self._ship_btn.setEnabled(False)
        self._ship_status_label.setText("Shipping…")
        sensitivity = (
            self._sensitivity_combo.currentData() or "farmer_confidential"
        )
        self._ship_worker = ShipWorker(
            site_dir,
            customer_dir,
            channel=channel,
            pre_flight_checklist_completed=self._checklist_check.isChecked(),
            sensitivity_class=sensitivity,
            actor=_operator_actor(self._repo_root),
            parent=self,
        )
        self._ship_worker.finished_work.connect(self._on_ship_finished)
        self._ship_worker.failed.connect(self._on_ship_failed)
        self._ship_worker.start()

    def _on_ship_finished(self, result) -> None:
        # result is a tnv.delivery.ship.ShipResult.
        channel = getattr(result, "channel", "unknown")
        if channel == "signed_link" and result.upload is not None:
            msg = (
                f"Shipped via S3.\n\nSigned URL (expires "
                f"{result.upload.expires_at_utc}):\n\n"
                f"{result.upload.signed_url}"
            )
        elif channel == "email" and result.email is not None:
            mode = result.email.mode
            msg = (
                f"Shipped via email ({mode} mode) to "
                f"{result.email.recipient}.\n\nSubject: {result.email.subject}"
            )
        else:
            msg = f"Shipped via {channel}."
        QMessageBox.information(self, "Ship complete", msg)
        self._ship_status_label.setText("Shipped.")
        self._refresh_ship_state()

    def _on_ship_failed(
        self, exc_type: str, message: str, traceback_text: str
    ) -> None:
        # No traceback to the operator (GUI-first mandate): map to a plain-language
        # headline + next action; the full trace goes to the error log file.
        headline, action = present_failure(
            exc_type, traceback_text, stage="ship", message=message
        )
        self._ship_status_label.setText(f"Ship failed: {headline}")
        QMessageBox.critical(self, "Ship failed", f"{headline}\n\n{action}")
        self._refresh_ship_state()

    # Test affordances ---------------------------------------------------
    def is_ship_button_enabled(self) -> bool:
        return self._ship_btn.isEnabled()
