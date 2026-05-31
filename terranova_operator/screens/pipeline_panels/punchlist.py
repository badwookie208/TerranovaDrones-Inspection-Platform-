from __future__ import annotations

"""Punchlist (review) panel — standalone QWidget version of the
wizard's ReviewPage. Loads
``sites/<short_id>/analysis/anomalies.json`` after the pipeline runs
and renders the priority-pilled QTableView."""

from pathlib import Path

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QTableView,
    QVBoxLayout,
)

from terranova_operator.models.anomaly_model import (
    AnomalyTableModel,
    COLUMN_ADDRESS,
)
from terranova_operator.screens.intake_panels._base import (
    make_card,
    make_section_header,
)
from terranova_operator.screens.pipeline_panels._base import PipelinePanelBase
from terranova_operator.services.anomalies import load_anomalies, load_summary


class PunchlistPanel(PipelinePanelBase):
    section_title = "Punchlist"

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._anomalies = []
        self._summary: dict = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        self._stats_label = QLabel("Submit the intake + run Process first.", card)
        self._stats_label.setObjectName("punchlistStatsLabel")
        card_layout.addWidget(self._stats_label)

        self._model = AnomalyTableModel()
        self._table = QTableView(card)
        self._table.setObjectName("punchlistTable")
        self._table.setModel(self._model)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            COLUMN_ADDRESS, QHeaderView.ResizeMode.Stretch
        )
        card_layout.addWidget(self._table)

        layout.addWidget(card)

    def set_site(self, short_id: str, vertical: str) -> None:
        super().set_site(short_id, vertical)
        self.refresh()

    def refresh(self) -> None:
        site_dir = self._resolved_site_dir()
        if site_dir is None:
            self._anomalies = []
            self._summary = {}
            self._model.set_anomalies([])
            self._stats_label.setText("(no site — submit the intake first)")
            return
        self._anomalies = load_anomalies(site_dir)
        self._summary = load_summary(site_dir)
        self._model.set_anomalies(self._anomalies)
        priority_count = self._count_by_priority()
        self._stats_label.setText(
            f"{len(self._anomalies)} classified anomalies  ·  "
            f"P0={priority_count.get('P0', 0)}  "
            f"P1={priority_count.get('P1', 0)}  "
            f"P2={priority_count.get('P2', 0)}  "
            f"P3={priority_count.get('P3', 0)}  ·  "
            f"high-severity={self._summary.get('high_severity_count', 0)}  ·  "
            f"$loss/yr={self._format_loss()}"
        )

    # public test affordances ------------------------------------------
    def model(self) -> AnomalyTableModel:
        return self._model

    def anomalies(self):
        return list(self._anomalies)

    def summary_dict(self) -> dict:
        return dict(self._summary)

    # internals --------------------------------------------------------
    def _resolved_site_dir(self) -> Path | None:
        if not self._short_id:
            return None
        return self._repo_root / "sites" / self._short_id

    def _count_by_priority(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for a in self._anomalies:
            counts[a.priority] = counts.get(a.priority, 0) + 1
        return counts

    def _format_loss(self) -> str:
        loss = self._summary.get("annual_revenue_loss_usd")
        if not isinstance(loss, (int, float)):
            return "-"
        return f"${loss:,.0f}"
