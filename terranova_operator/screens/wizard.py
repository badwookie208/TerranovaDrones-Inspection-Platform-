from __future__ import annotations

"""Inspection wizard — embedded QWizard hosting the operator's
end-to-end flow from "I have an SD card" to "delivery is queued".

PR 4a (this PR) lands the skeleton + the two configuration pages:

  Intro -> Customer & Site -> Vertical -> Summary placeholder

The pages later in the flow (Ingest, Validate, Process, Review,
Deliver) plug in behind the Summary page as PRs 4b / 4c / 4d ship.
The page id surface is the contract those PRs build against; the
wizard already exposes ``selected_customer_slug``,
``selected_site_short_id``, and ``selected_vertical`` helpers that
the future ``PipelineWorker(QThread)`` will read off the wizard to
know which orchestrator to invoke and which site dir to operate on.

Why not Qt's field mechanism
----------------------------

``QWizardPage.registerField`` plumbs values across pages via Qt's
metaobject system, but it requires the source to be a Qt property
(``Property(...)`` decorated) rather than a plain Python method.
Wrapping every getter in ``Property(str, ...)`` ceremony doubled the
code; instead this module wires page-to-page data lookups directly
(``SummaryPage.initializePage`` pulls from the other pages via
``self.wizard().page(PAGE_*)``). The result is the same data flow
with much less Qt-binding boilerplate.

QWizard vs custom flow
----------------------

Used QWizard despite the embedded-in-tab use case (vs the usual modal
dialog) because its built-in completeChanged signal handling and
Back/Next button management are exactly the machinery a multi-page
wizard needs; reimplementing those on a QStackedWidget would be more
code than re-using Qt's. The default ClassicStyle renders cleanly
inside the QStackedWidget tab; the Cancel button is hidden via
``QWizard.NoCancelButton`` (the operator changes their mind by
switching tabs).
"""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.customers import (
    Customer,
    Site,
    load_customers,
    load_sites,
    sites_for_customer,
)
from terranova_operator.workers.ingest_worker import IngestWorker
from terranova_operator.workers.validate_worker import ValidateWorker


PAGE_INTRO = 0
PAGE_CUSTOMER_SITE = 1
PAGE_VERTICAL = 2
PAGE_INGEST = 3
PAGE_VALIDATE = 4
PAGE_SUMMARY = 5


@dataclass(frozen=True)
class VerticalChoice:
    key: str
    label: str
    orchestrator: str


VERTICAL_CHOICES: tuple[VerticalChoice, ...] = (
    VerticalChoice("solar", "Solar PV thermography", "tnv.detect"),
    VerticalChoice("methane", "Methane (OGI / TDLAS)", "tnv.methane"),
    VerticalChoice("substation", "Substation", "tnv.substation"),
    VerticalChoice("agriculture", "Agriculture", "tnv.agriculture"),
)

_SITE_SHORT_ID_ROLE = 256  # Qt.UserRole — kept as bare int to avoid Qt-import noise here.


class IntroPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Start a new inspection")
        self.setSubTitle(
            "This wizard walks one inspection from SD-card ingest "
            "to delivery. Later pages (Ingest, Validate, Process, "
            "Review, Deliver) land in PRs 4b–4d."
        )
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "You'll be asked for:\n"
                "  1. The customer and (optionally) an existing site folder\n"
                "  2. The inspection vertical (solar / methane / substation / agriculture)\n"
                "  3. The DJI flight folder for ingest audit\n"
                "  4. The radiometric ortho .tif for the validate gate\n"
                "  5. Processing (lands in PR 4c)\n"
                "  6. Review and deliver (lands in PR 4d)\n\n"
                "Click Next to begin.",
                self,
            )
        )


class CustomerSitePage(QWizardPage):
    def __init__(self, repo_root: Path) -> None:
        super().__init__()
        self._repo_root = repo_root
        self._customers: list[Customer] = []
        self._all_sites: list[Site] = []
        self._initial_slug: str = ""

        self.setTitle("Customer & site")
        self.setSubTitle(
            "Pick the customer this inspection is for. Existing site "
            "folders for that customer are listed below; pick one to "
            "re-flight, or leave the site list unselected to create a "
            "fresh site folder in PR 4b."
        )

        layout = QVBoxLayout(self)

        customer_row = QHBoxLayout()
        customer_row.addWidget(QLabel("Customer:", self))
        self._customer_picker = QComboBox(self)
        self._customer_picker.setObjectName("wizardCustomerPicker")
        self._customer_picker.setMinimumWidth(280)
        self._customer_picker.currentIndexChanged.connect(self._on_customer_changed)
        customer_row.addWidget(self._customer_picker)
        customer_row.addStretch(1)
        layout.addLayout(customer_row)

        layout.addWidget(QLabel("Existing inspections for this customer:", self))
        self._sites_list = QListWidget(self)
        self._sites_list.setObjectName("wizardSitesList")
        self._sites_list.currentRowChanged.connect(lambda _r: self.completeChanged.emit())
        layout.addWidget(self._sites_list)

    def set_initial_slug(self, slug: str) -> None:
        self._initial_slug = slug

    def initializePage(self) -> None:
        self._customers = load_customers(self._repo_root)
        self._all_sites = load_sites(self._repo_root)

        prior_slug = self.selected_customer_slug() or self._initial_slug
        self._customer_picker.blockSignals(True)
        self._customer_picker.clear()
        for customer in self._customers:
            self._customer_picker.addItem(customer.display_name, customer.slug)
        if prior_slug:
            for i in range(self._customer_picker.count()):
                if self._customer_picker.itemData(i) == prior_slug:
                    self._customer_picker.setCurrentIndex(i)
                    break
        self._customer_picker.blockSignals(False)
        self._refresh_sites()

    def _on_customer_changed(self, _index: int) -> None:
        self._refresh_sites()

    def _refresh_sites(self) -> None:
        self._sites_list.clear()
        slug = self.selected_customer_slug()
        if not slug:
            self.completeChanged.emit()
            return
        for site in sites_for_customer(self._all_sites, slug):
            display = (
                f"{site.flight_date or '----'}    "
                f"{site.name or site.short_id}    ({site.short_id})"
            )
            item = QListWidgetItem(display)
            item.setData(_SITE_SHORT_ID_ROLE, site.short_id)
            self._sites_list.addItem(item)
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return bool(self.selected_customer_slug())

    def selected_customer_slug(self) -> str:
        data = self._customer_picker.currentData()
        return data if isinstance(data, str) else ""

    def selected_site_short_id(self) -> str:
        item = self._sites_list.currentItem()
        if item is None:
            return ""
        value = item.data(_SITE_SHORT_ID_ROLE)
        return value if isinstance(value, str) else ""


class VerticalPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Vertical")
        self.setSubTitle(
            "Which inspection vertical is this? The vertical selects "
            "the orchestrator module that runs in the Process step."
        )

        layout = QVBoxLayout(self)
        self._group = QButtonGroup(self)
        self._buttons: dict[str, QRadioButton] = {}
        for choice in VERTICAL_CHOICES:
            btn = QRadioButton(f"{choice.label}    ({choice.orchestrator})", self)
            btn.setObjectName(f"verticalRadio_{choice.key}")
            btn.toggled.connect(lambda _checked: self.completeChanged.emit())
            self._group.addButton(btn)
            self._buttons[choice.key] = btn
            layout.addWidget(btn)
        self._buttons[VERTICAL_CHOICES[0].key].setChecked(True)

    def isComplete(self) -> bool:
        return any(btn.isChecked() for btn in self._buttons.values())

    def selected_vertical(self) -> str:
        for key, btn in self._buttons.items():
            if btn.isChecked():
                return key
        return ""


class _WorkerPageBase(QWizardPage):
    """Shared scaffolding for pages that run one tnv/ call on a
    PipelineWorker thread and display the resulting dataclass."""

    def __init__(self) -> None:
        super().__init__()
        self._worker = None
        self._result = None
        self._busy: bool = False

    def reset_result(self) -> None:
        self._result = None
        self.completeChanged.emit()

    def isComplete(self) -> bool:
        return self._result is not None and getattr(self._result, "passed", False)

    def result(self):
        return self._result


class IngestPage(_WorkerPageBase):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Ingest")
        self.setSubTitle(
            "Audit a folder of raw DJI flight photos: parity check "
            "(_V vs _T frames), EXIF spot-check (emissivity, reflected "
            "temp, camera model), and dimensions sanity. Wraps "
            "tnv.ingest.audit_folder."
        )

        layout = QVBoxLayout(self)

        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel("Flight folder:", self))
        self._folder_edit = QLineEdit(self)
        self._folder_edit.setObjectName("ingestFolderEdit")
        self._folder_edit.setReadOnly(True)
        folder_row.addWidget(self._folder_edit, stretch=1)
        self._browse_btn = QPushButton("Browse…", self)
        self._browse_btn.setObjectName("ingestBrowseButton")
        self._browse_btn.clicked.connect(self._on_browse)
        folder_row.addWidget(self._browse_btn)
        layout.addLayout(folder_row)

        action_row = QHBoxLayout()
        self._run_btn = QPushButton("Audit folder", self)
        self._run_btn.setObjectName("ingestRunButton")
        self._run_btn.setEnabled(False)
        self._run_btn.clicked.connect(self.start_audit)
        action_row.addWidget(self._run_btn)
        action_row.addStretch(1)
        self._status_label = QLabel("Idle.", self)
        self._status_label.setObjectName("ingestStatusLabel")
        action_row.addWidget(self._status_label)
        layout.addLayout(action_row)

        self._log = QTextEdit(self)
        self._log.setObjectName("ingestLog")
        self._log.setReadOnly(True)
        layout.addWidget(self._log)

    # ------------------------------------------------------------------
    # public test affordances
    # ------------------------------------------------------------------

    def set_folder(self, path: Path) -> None:
        self._folder_edit.setText(str(path))
        self._run_btn.setEnabled(True)

    def folder(self) -> str:
        return self._folder_edit.text()

    def start_audit(self) -> None:
        folder = self.folder()
        if not folder or self._busy:
            return
        self.reset_result()
        self._busy = True
        self._run_btn.setEnabled(False)
        self._status_label.setText("Auditing…")
        self._log.clear()

        worker = IngestWorker(Path(folder))
        worker.log.connect(self._append_log)
        worker.finished_work.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.start()
        self._worker = worker

    # ------------------------------------------------------------------
    # slots
    # ------------------------------------------------------------------

    def _on_browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select flight folder")
        if path:
            self.set_folder(Path(path))

    def _append_log(self, line: str) -> None:
        self._log.append(line)

    def _on_finished(self, report) -> None:
        self._busy = False
        self._result = report
        self._run_btn.setEnabled(True)
        self._status_label.setText(
            f"PASS  (V={report.visible_count}, T={report.thermal_count})"
            if report.passed
            else f"FAIL  ({len(report.issues)} issue(s))"
        )
        self.completeChanged.emit()

    def _on_failed(self, exc_type: str, traceback_text: str) -> None:
        self._busy = False
        self._run_btn.setEnabled(True)
        self._status_label.setText(f"ERROR  ({exc_type})")
        self._append_log(traceback_text)
        self.completeChanged.emit()


class ValidatePage(_WorkerPageBase):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Validate radiometric ortho")
        self.setSubTitle(
            "After DJI Terra or Pix4D produces a thermal ortho .tif, "
            "validate that it is radiometric (single-band float32 °C) "
            "and not a visualization. Wraps tnv.validate.validate_ortho."
        )

        layout = QVBoxLayout(self)

        path_row = QHBoxLayout()
        path_row.addWidget(QLabel("Radiometric ortho:", self))
        self._path_edit = QLineEdit(self)
        self._path_edit.setObjectName("validateOrthoEdit")
        self._path_edit.setReadOnly(True)
        path_row.addWidget(self._path_edit, stretch=1)
        self._browse_btn = QPushButton("Browse…", self)
        self._browse_btn.setObjectName("validateBrowseButton")
        self._browse_btn.clicked.connect(self._on_browse)
        path_row.addWidget(self._browse_btn)
        layout.addLayout(path_row)

        action_row = QHBoxLayout()
        self._run_btn = QPushButton("Validate", self)
        self._run_btn.setObjectName("validateRunButton")
        self._run_btn.setEnabled(False)
        self._run_btn.clicked.connect(self.start_validation)
        action_row.addWidget(self._run_btn)
        action_row.addStretch(1)
        self._status_label = QLabel("Idle.", self)
        self._status_label.setObjectName("validateStatusLabel")
        action_row.addWidget(self._status_label)
        layout.addLayout(action_row)

        self._log = QTextEdit(self)
        self._log.setObjectName("validateLog")
        self._log.setReadOnly(True)
        layout.addWidget(self._log)

    def set_ortho_path(self, path: Path) -> None:
        self._path_edit.setText(str(path))
        self._run_btn.setEnabled(True)

    def ortho_path(self) -> str:
        return self._path_edit.text()

    def start_validation(self) -> None:
        path = self.ortho_path()
        if not path or self._busy:
            return
        self.reset_result()
        self._busy = True
        self._run_btn.setEnabled(False)
        self._status_label.setText("Validating…")
        self._log.clear()

        worker = ValidateWorker(Path(path))
        worker.log.connect(self._append_log)
        worker.finished_work.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.start()
        self._worker = worker

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select radiometric ortho", filter="GeoTIFF (*.tif *.tiff);;All files (*)"
        )
        if path:
            self.set_ortho_path(Path(path))

    def _append_log(self, line: str) -> None:
        self._log.append(line)

    def _on_finished(self, result) -> None:
        self._busy = False
        self._result = result
        self._run_btn.setEnabled(True)
        self._status_label.setText(
            "PASS" if result.passed else f"FAIL  ({len(result.issues)} issue(s))"
        )
        self.completeChanged.emit()

    def _on_failed(self, exc_type: str, traceback_text: str) -> None:
        self._busy = False
        self._run_btn.setEnabled(True)
        self._status_label.setText(f"ERROR  ({exc_type})")
        self._append_log(traceback_text)
        self.completeChanged.emit()


class SummaryPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Configuration captured")
        self.setSubTitle(
            "PR 4b stops here. PR 4c wires the Process page "
            "(detect / classify / production_loss / punchlist / report) "
            "behind this page; PR 4d adds Review + Deliver."
        )

        layout = QVBoxLayout(self)
        self._summary = QLabel("", self)
        self._summary.setObjectName("wizardSummary")
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)
        self.setFinalPage(True)

    def initializePage(self) -> None:
        wiz = self.wizard()
        cs_page = wiz.page(PAGE_CUSTOMER_SITE)
        v_page = wiz.page(PAGE_VERTICAL)
        ingest_page = wiz.page(PAGE_INGEST)
        validate_page = wiz.page(PAGE_VALIDATE)
        slug = cs_page.selected_customer_slug() if cs_page is not None else ""
        site_id = (
            cs_page.selected_site_short_id() if cs_page is not None else ""
        ) or "(new site, to be created)"
        vertical = v_page.selected_vertical() if v_page is not None else ""
        ingest_report = ingest_page.result() if ingest_page is not None else None
        validate_result = validate_page.result() if validate_page is not None else None
        ingest_line = (
            f"V={ingest_report.visible_count} T={ingest_report.thermal_count} "
            f"passed={ingest_report.passed}"
            if ingest_report is not None
            else "(not run)"
        )
        validate_line = (
            f"passed={validate_result.passed} "
            f"issues={len(validate_result.issues)} "
            f"warnings={len(validate_result.warnings)}"
            if validate_result is not None
            else "(not run)"
        )
        self._summary.setText(
            f"Customer slug:  {slug}\n"
            f"Site folder:    {site_id}\n"
            f"Vertical:       {vertical}\n"
            f"Ingest:         {ingest_line}\n"
            f"Validate:       {validate_line}\n"
        )


class WizardScreen(QWidget):
    """Outer screen widget that hosts the embedded QWizard.

    Exposes typed accessors so future PRs (4b workers, 4c process
    page, 4d review page) can pull selections without digging through
    page references themselves.
    """

    inspectionConfigured = Signal(str, str, str)

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()

        self._wizard = QWizard(self)
        self._wizard.setObjectName("inspectionWizard")
        self._wizard.setOption(QWizard.WizardOption.NoCancelButton, True)
        self._wizard.setOption(QWizard.WizardOption.IndependentPages, False)

        self._intro_page = IntroPage()
        self._customer_site_page = CustomerSitePage(self._repo_root)
        self._vertical_page = VerticalPage()
        self._ingest_page = IngestPage()
        self._validate_page = ValidatePage()
        self._summary_page = SummaryPage()

        self._wizard.setPage(PAGE_INTRO, self._intro_page)
        self._wizard.setPage(PAGE_CUSTOMER_SITE, self._customer_site_page)
        self._wizard.setPage(PAGE_VERTICAL, self._vertical_page)
        self._wizard.setPage(PAGE_INGEST, self._ingest_page)
        self._wizard.setPage(PAGE_VALIDATE, self._validate_page)
        self._wizard.setPage(PAGE_SUMMARY, self._summary_page)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._wizard)

        self._wizard.finished.connect(self._on_finished)
        # Embedded QWizard sits at currentId() == -1 until shown or
        # explicitly started; restart() puts it on the first page so
        # tests and the embedded view both see PAGE_INTRO immediately.
        self._wizard.restart()

    def set_initial_customer(self, slug: str) -> None:
        """Pre-fill the customer slug; used by the Sites screen
        hand-off so the operator doesn't have to re-pick."""
        self._customer_site_page.set_initial_slug(slug)
        self._wizard.restart()

    def restart(self) -> None:
        self._customer_site_page.set_initial_slug("")
        self._wizard.restart()

    def selected_customer_slug(self) -> str:
        return self._customer_site_page.selected_customer_slug()

    def selected_site_short_id(self) -> str:
        return self._customer_site_page.selected_site_short_id()

    def selected_vertical(self) -> str:
        return self._vertical_page.selected_vertical()

    def ingest_result(self):
        return self._ingest_page.result()

    def validate_result(self):
        return self._validate_page.result()

    def current_page_id(self) -> int:
        return self._wizard.currentId()

    def wizard(self) -> QWizard:
        return self._wizard

    def _on_finished(self, result: int) -> None:
        if result != QWizard.DialogCode.Accepted:
            return
        self.inspectionConfigured.emit(
            self.selected_customer_slug(),
            self.selected_site_short_id(),
            self.selected_vertical(),
        )
