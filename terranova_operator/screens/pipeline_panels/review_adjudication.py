from __future__ import annotations

"""Review-queue adjudication panel — the active-learning label surface (arc B2).

Scoping: ``docs/scoping/automation-and-active-learning-arc-2026-07-20.md``.

Workstream B1 (``tnv.review_queue``) captures an unpublishable run's flagged
detections into ``<site>/review_queue/queue.json`` ranked by |ΔT|. This panel is
where the operator turns that machine output into **labels**: for each detection,
a verdict (confirmed / rejected / unsure) and — when confirmed — an IEC defect
class. Those adjudications are the field-defect labels the train-detectors arc
proved we lack; each one grows the corpus that lets the detector eventually clear
the publishability gate.

Read-only Punchlist (``punchlist.py``) is the layout cousin, but this panel adds
the net-new bits Punchlist has no notion of: a detail pane with the thermal + RGB
crops, editable verdict/class controls, and a write-back path.

Durability (key design point): verdicts are saved to a SEPARATE
``review_queue/adjudications.json`` (``tnv.review_queue.save_adjudications``), NOT
back into ``queue.json`` — the queue is regenerable machine output that a pipeline
re-run overwrites, while the human labels must survive. On load the panel overlays
the saved verdicts onto the freshly-loaded queue.

Class vocabulary: the full IEC ``[anomaly_classes]`` set (owner decision
2026-07-21), read at runtime from ``config/iec_thresholds.toml`` via
``tnv.classify.anomaly_class_catalog`` so the picker tracks the config, not a
hardcoded copy. (This does NOT map 1:1 onto the pixel gold-set vocabulary
``{single_cell, multi_cell, diode}`` — the queue→gold-set append owes a class
translation, a later step in Workstream B.)
"""

import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tnv.classify import anomaly_class_catalog
from terranova_operator.services.operator_actor import operator_actor
from tnv.keypress_log import append_keypress, prior_of
from tnv.review_queue import (
    REJECTION_REASONS,
    VERDICTS,
    load_adjudications,
    load_review_queue,
    save_adjudications,
    summarize_verdicts,
    ACTOR_FIELD,
    KEYED_AT_FIELD,
    ON_ITEM_FIELD,
    ON_SCREEN_FIELD,
    SHOWN_AT_FIELD,
)

from terranova_operator.error_presenter import present_failure
from terranova_operator.screens.intake_panels._base import (
    make_card,
    make_section_header,
)
from terranova_operator.screens.pipeline_panels._base import PipelinePanelBase

logger = logging.getLogger(__name__)

_VERDICT_UNSET = "(unset)"

#: The single key that records each verdict. Chosen as the initial of the word
#: so there is nothing to memorise, and shown on the button itself.
_VERDICT_KEYS = {"confirmed": "C", "rejected": "R", "unsure": "U"}
#: One letter REJECTS WITH THE REASON and advances — one keypress, like C.
#: Before this a reason cost R → Up → mouse on the combo, and 541 of 988
#: rejects on block 087 carry none; the reason is the hard-negative label the
#: detector gates are trained against (readiness memo item 6; owner's choice
#: 2026-10-20). `R` stays "rejected, reason not recorded"; the stats line
#: counts those so the omission is visible. Keyed by the gates' own reason
#: vocabulary (`REJECTION_REASONS`); a reason without a key here is reachable
#: from the combo only, and the legend test keeps the two in step.
_REASON_KEYS = {"ground": "G", "reflection": "F", "shadow": "S", "edge": "E", "other": "O"}
_VERDICT_LABELS = {"confirmed": "Confirm", "rejected": "Reject", "unsure": "Unsure"}

#: Separator between the two halves of the keycap legend. One line, so the
#: label wraps naturally at any panel width.
_LEGEND_SEP = "   " + chr(0x2022) + "   "
_REASON_UNSET = "(not recorded)"


def _now_utc_iso() -> str:
    """The instant a verdict is decided, i.e. when its key is pressed.

    A function rather than an inline call so tests can pin the clock. Written
    to the record as `keyed_at_utc` — a field of its own, because the existing
    `decided_at_utc` is stamped at SAVE time and keeps that meaning: one
    session writes one instant across every verdict it touched (block 087:
    314 stamps over 3 instants, plus 11 single-verdict saves that LOOK like
    keypress times and would read as 0.8 s per verdict). Only this field may
    be used to measure how long a verdict takes.
    """
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def _shown_now_utc_iso() -> str:
    """The instant the current row changes — the operator stops looking at
    one item and starts looking at another. Feeds `shown_at_utc` (first look
    in the sitting) and `on_screen_s` (seconds as the current row, summed
    over visits, up to the keypress) beside each keypress.

    A clock of its own, not :func:`_now_utc_iso`: the keypress clock is pinned
    by name in the tests with one instant per verdict, and a row change that
    consumed one would silently re-date the verdicts after it.
    """
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def _seconds_between(start_iso: str, end_iso: str) -> Optional[float]:
    """``end − start`` in seconds, or ``None`` when it cannot be measured — a
    malformed instant, or a clock that stepped backwards between the two
    reads. ⛔ Never 0.0 for either: a zero here would enter the throughput
    report as a verdict decided instantly (measurement review 2026-10-20),
    and a ``None`` is what makes the field ABSENT on the record, which the
    report counts as excluded. Never raises."""
    from datetime import datetime

    try:
        seconds = (datetime.fromisoformat(end_iso) - datetime.fromisoformat(start_iso)).total_seconds()
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def _add_seconds(total: Optional[float], more: Optional[float]) -> Optional[float]:
    """Sum that stays ``None`` once any part was unmeasurable."""
    if total is None or more is None:
        return None
    return total + more

#: Operator-facing wording for each reason. The stored value stays the gate's own
#: slug so the two vocabularies cannot drift; only the label is humanised.
_REASON_LABELS: dict[str, str] = {
    "ground": "Ground / bare dirt in the crop",
    "reflection": "Reflection / sun glint",
    "shadow": "Shadow (row or torque tube)",
    "edge": "Edge band / crop straddles a boundary",
    "other": "Other artifact",
}
#: List-row marker per verdict, so the operator sees progress at a glance.
_VERDICT_MARKER = {
    "confirmed": "[✓]",
    "rejected": "[✗]",
    "unsure": "[?]",
}


#: Module crops are saved at this size and ``defect_bbox_crop_px`` is expressed
#: in those pixels (`crop_thumbnails._OUT`). Named here so the facts line judges
#: a box against the geometry it was recorded in, not against whatever the
#: on-screen QLabel happens to be scaled to.
_CROP_PX = 256


class ReviewAdjudicationPanel(PipelinePanelBase):
    section_title = "Review queue"

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = Path(repo_root)
        self._items: list = []                      # list[ReviewItem]
        self._total_flagged: int = 0                 # full count before the top-N cap
        #: "active_learning" or "holdout". The two queues are ordered by
        #: different things and mean different things, and the stats line said
        #: "ranked by ΔT" unconditionally -- which is FALSE for a holdout queue
        #: and, worse, false in the direction that hides the one property the
        #: operator has to preserve: work it FROM THE TOP, in order.
        self._queue_kind: str = "active_learning"
        self._prefix_target = None
        self._pending: dict[str, dict] = {}         # detection_id -> {verdict, verdict_class}
        #: Loaded ids the operator SET or CLEARED this session. On Save the
        #: panel is authoritative for these and only these; for every other
        #: loaded id the file on disk wins, present or absent. Without this
        #: the panel wrote its load-time snapshot back over anything another
        #: writer (the assistant's re-class tool, a CLI resolver, the field
        #: tablet) had put on disk since, and DROPPED a verdict on a loaded
        #: item it had never had one for (code review 2026-10-22, #902).
        self._touched: set[str] = set()
        #: True when the last flush could not write, so `refresh` keeps
        #: `_touched` (a clear lives nowhere else) beside the carried map.
        self._flush_failed: bool = False
        # detection_id -> ISO instant the verdict's key was pressed. Kept apart
        # from `_pending` so the decision record stays exactly the human
        # judgement; the stamp joins it (as `keyed_at_utc`) on the way to disk.
        self._keyed_at: dict[str, str] = {}
        # Per keypress, beside `_keyed_at`: the instant the item was FIRST the
        # current row this sitting (`shown_at_utc`) and the seconds it was the
        # current row before the key, summed over visits (`on_screen_s`).
        # Captured at the keypress because they only mean anything beside it.
        self._keyed_shown_at: dict[str, str] = {}
        self._keyed_on_screen_s: dict[str, float] = {}
        # Sitting-wide bookkeeping behind those two: when each item first
        # became current, the seconds of its COMPLETED visits (None once any
        # visit could not be timed), and when the current visit began. Set on
        # row change only — never by the detail re-sync `set_verdict` does.
        # ⚠️ The keyboard path is C → auto-advance → Up → digit: the class
        # pick is a REVISIT, so "time since last shown" would be the digit
        # press alone (measurement review 2026-10-20) — hence the sum over
        # visits. ⚠️ A "sitting" is the panel's life on ONE site: `refresh()`
        # runs on every section click and must NOT reset these, or a click
        # on Punchlist between C and the digit would lose the look (same
        # review, second pass). `reset_for_new_site` is where they go.
        self._first_shown_at: dict[str, str] = {}
        self._dwell_s: dict[str, Optional[float]] = {}
        self._current_shown_at: Optional[str] = None
        # Per KEYPRESS window (measurement review 2026-10-20): the seconds
        # each item was current since the LAST keypress on this panel
        # (completed visits only), and when the current visit's share of
        # that window began — the row change or the keypress, whichever came
        # later. Reset at every keypress. `on_item_since_key_s` is the keyed
        # item's entry plus its open visit; the interval minus it is time
        # with another row current, which a per-item on-screen TOTAL cannot
        # tell apart (it covers every visit, inside other items' intervals).
        self._since_key_dwell: dict[str, Optional[float]] = {}
        self._since_key_at: Optional[str] = None
        self._keyed_on_item_s: dict[str, float] = {}
        # Every row's seconds inside the keypress window just closed (the
        # keyed row included), for the log line: with it the self-check can
        # tell a look at a row keyed LATER (labour on a verdict that landed
        # in this interval) from a row browsed and never keyed. Rows whose
        # visit could not be timed are left out, never written as 0.
        self._last_window_rows_s: dict[str, float] = {}
        # `operator:<git user.email or USERNAME>`, resolved once per panel on
        # first use (a git call per keypress would be the wrong price) and
        # written as `actor` beside each keypress. Self-reported, not
        # authenticated — see `terranova_operator.services.operator_actor`.
        self._actor_cache: Optional[str] = None
        #: Keypress-log lines that could not be written this panel life.
        #: Counted and said on screen, never allowed to block a verdict.
        self._log_failures: int = 0
        #: True when `_pending` holds verdicts not yet on disk. Drives the flush
        #: on navigation / rebind / close — see `_flush_unsaved`. Overlaying a
        #: verdict that came FROM disk does not set it; only operator edits do.
        self._dirty: bool = False
        self._current: Optional[int] = None
        # Canonical (slug, label) IEC classes for the class picker.
        try:
            self._class_catalog = anomaly_class_catalog(self._repo_root)
        except Exception:
            self._class_catalog = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        self._stats_label = QLabel("Run an inspection first — no review queue yet.", card)
        self._stats_label.setObjectName("reviewStatsLabel")
        card_layout.addWidget(self._stats_label)

        # Left: ranked item list. Right: detail + verdict controls.
        split = QHBoxLayout()

        self._items_list = QListWidget(card)
        self._items_list.setObjectName("reviewItemsList")
        self._items_list.setMaximumWidth(320)
        self._items_list.currentRowChanged.connect(self._on_item_selected)
        split.addWidget(self._items_list)

        detail = QWidget(card)
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(0, 0, 0, 0)

        thumbs_row = QHBoxLayout()
        self._thermal_label = QLabel("(select a detection)", detail)
        self._thermal_label.setObjectName("reviewThermalThumb")
        self._thermal_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thermal_label.setMinimumSize(220, 180)
        self._rgb_label = QLabel("", detail)
        self._rgb_label.setObjectName("reviewRgbThumb")
        self._rgb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rgb_label.setMinimumSize(220, 180)
        thumbs_row.addWidget(self._thermal_label)
        thumbs_row.addWidget(self._rgb_label)
        detail_layout.addLayout(thumbs_row)

        facts_row = QHBoxLayout()
        self._facts_label = QLabel("", detail)
        self._facts_label.setObjectName("reviewFactsLabel")
        self._facts_label.setWordWrap(True)
        facts_row.addWidget(self._facts_label, stretch=1)

        # Open the WHOLE frame. Disabled (with a reason in the tooltip) whenever
        # the file cannot be found — normally because the SD card is not mounted,
        # which is not an error: the crops are on disk and review works without
        # it. A button that silently does nothing would be worse than a disabled
        # one that says why.
        self._open_frame_btn = QPushButton("Open source frame", detail)
        self._open_frame_btn.setObjectName("reviewOpenFrameButton")
        self._open_frame_btn.setProperty("secondary", True)
        self._open_frame_btn.clicked.connect(self._on_open_frame)
        self._open_frame_btn.setEnabled(False)
        facts_row.addWidget(self._open_frame_btn)
        detail_layout.addLayout(facts_row)

        verdict_row = QHBoxLayout()
        verdict_row.addWidget(QLabel("Verdict:", detail))

        # ⛔ BUTTONS, NOT A COMBO — and the reason is not cosmetic.
        #
        # The verdict was a QComboBox wired to `currentTextChanged`. After
        # clicking a verdict the focus sits on that combo, so pressing Down —
        # the natural "next item" gesture — silently rewrote `confirmed` to
        # `rejected` on the platform's only irreplaceable human output, with no
        # confirmation and no undo.
        #
        # Three checkable buttons that NEVER TAKE FOCUS (NoFocus below) remove
        # the hazard at the root: the arrow keys always belong to the item
        # list, so navigating can never change a judgement. They are also a
        # ~44px target instead of a ~26px combo, which matters across a
        # 300-item queue.
        self._verdict_buttons: dict[str, QPushButton] = {}
        for verdict, key in _VERDICT_KEYS.items():
            btn = QPushButton(f"{_VERDICT_LABELS[verdict]}  [{key}]", detail)
            btn.setObjectName(f"reviewVerdict_{verdict}")
            btn.setCheckable(True)
            btn.setAutoExclusive(False)  # cleared explicitly; see _select_verdict_ui
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setMinimumHeight(38)
            btn.setProperty("verdict", verdict)
            btn.clicked.connect(
                lambda _checked=False, v=verdict: self._on_verdict_button(v)
            )
            self._verdict_buttons[verdict] = btn
            verdict_row.addWidget(btn)

        verdict_row.addWidget(QLabel("Class:", detail))
        self._class_combo = QComboBox(detail)
        self._class_combo.setObjectName("reviewClassCombo")
        self._class_combo.addItem("(none)", userData=None)
        for slug, label in self._class_catalog:
            self._class_combo.addItem(f"{label}  [{slug}]", userData=slug)
        self._class_combo.currentIndexChanged.connect(self._on_class_changed)
        # Same reason as the verdict buttons: while the class combo holds
        # focus, Up/Down changes the CLASS instead of moving through the queue
        # — and class is a 3.3x money difference (see the signature note
        # below). The combo is still mouse- and digit-key-driven; the arrow
        # keys stay with the list.
        self._class_combo.setFocusPolicy(Qt.NoFocus)
        verdict_row.addWidget(self._class_combo, stretch=1)
        detail_layout.addLayout(verdict_row)

        # 🔴 WHAT THE CLASS ACTUALLY MEANS, next to the box that picks it.
        #
        # `bypass_diode` carries derate 0.333 against multi_cell's 0.1 and
        # single_cell's 0.05 — 3.3x and 6.7x the money — and the difference
        # between them is a SHAPE, not a temperature: a conducting diode takes
        # out one substring, so it reads as a band across ~1/3 of the module.
        #
        # ⚠️ Measured 2026-09-10 across every site: all 31 findings ever
        # labelled `bypass_diode` were assigned by an inspector (the model has
        # never emitted the class), their median localised extent is 0.33 m
        # against the 0.67 m one substring requires, and 29 of 31 sit below the
        # class's own 15 K floor. The criterion existed only in an expert's
        # head; this is it on the screen, read from the class config so it
        # cannot drift from the derate it justifies.
        self._signature_label = QLabel("", detail)
        self._signature_label.setObjectName("reviewClassSignature")
        self._signature_label.setWordWrap(True)
        self._signature_label.setProperty("role", "hint")
        detail_layout.addWidget(self._signature_label)

        # WHY it was rejected, in the gates' own words. ⚠️ "ground" is NOT a
        # clean per-gate miss rate any more: since 2026-08-27 is_ground_crop
        # ANNOTATES instead of dropping, so a crop it flagged still reaches this
        # queue. Condition on the record's `rgb_gate_hint` to tell a real miss
        # (None) from a flag we queued anyway ("ground"). `reflection` and
        # `shadow` still drop, so for those the miss-rate reading holds.
        # Optional by owner
        # decision: a rejection with no reason stays valid, and the summary
        # reports how many carry none so silence cannot read as zero.
        reason_row = QHBoxLayout()
        reason_row.addWidget(QLabel("Rejected because:", detail))
        self._reason_combo = QComboBox(detail)
        self._reason_combo.setObjectName("reviewReasonCombo")
        self._reason_combo.addItem(_REASON_UNSET, userData=None)
        for r in REJECTION_REASONS:
            self._reason_combo.addItem(_REASON_LABELS.get(r, r), userData=r)
        self._reason_combo.currentIndexChanged.connect(self._on_reason_changed)
        self._reason_combo.setFocusPolicy(Qt.NoFocus)  # arrows belong to the list
        reason_row.addWidget(self._reason_combo, stretch=1)
        detail_layout.addLayout(reason_row)

        split.addWidget(detail, stretch=1)
        card_layout.addLayout(split)

        action_row = QHBoxLayout()
        self._save_btn = QPushButton("Save adjudications", card)
        self._save_btn.setObjectName("reviewSaveButton")
        self._save_btn.setEnabled(False)
        self._save_btn.clicked.connect(self.save)
        action_row.addWidget(self._save_btn)
        action_row.addStretch(1)
        self._status_label = QLabel("", card)
        self._status_label.setObjectName("reviewStatusLabel")
        action_row.addWidget(self._status_label)
        card_layout.addLayout(action_row)

        # Keycap legend — the shortcuts are worthless if nobody knows them,
        # and this queue is worked for hours at a time.
        self._keys_label = QLabel(self._keys_legend_text(), card)
        self._keys_label.setObjectName("reviewKeysLegend")
        self._keys_label.setProperty("role", "hint")
        self._keys_label.setWordWrap(True)
        card_layout.addWidget(self._keys_label)

        layout.addWidget(card)
        self._install_shortcuts()
        self._set_detail_enabled(False)

    # ------------------------------------------------------------------
    # Keyboard
    # ------------------------------------------------------------------

    def _digit_classes(self) -> list[tuple[str, str]]:
        """The classes reachable by a digit key, in catalog order.

        Capped at nine because there are only nine digit keys; the rest stay
        available in the combo. The catalog is the same one the combo is built
        from, so a digit can never name a class the combo does not offer.
        """
        return list(self._class_catalog[:9])

    def _keys_legend_text(self) -> str:
        verdicts = "   ".join(
            f"[{k}] {_VERDICT_LABELS[v].lower()}" for v, k in _VERDICT_KEYS.items()
        )
        digits = "   ".join(
            f"[{i + 1}] {label}" for i, (_slug, label) in enumerate(self._digit_classes())
        )
        reasons = "   ".join(
            f"[{k}] {r}" for r, k in _REASON_KEYS.items() if r in REJECTION_REASONS
        )
        return (
            f"{verdicts}   [Backspace] clear   [Up/Down] move   "
            f"[Ctrl+S] save" + _LEGEND_SEP + f"Class (after Confirm):   {digits}"
            + _LEGEND_SEP + f"Reject because:   {reasons}"
        )

    def _install_shortcuts(self) -> None:
        """Bind the adjudication keys.

        ⛔ Before this there was not ONE keyboard shortcut in the whole operator
        application — `QShortcut`, `setShortcut`, `keyPressEvent` and
        `QKeySequence` appeared nowhere. A verdict cost 3-6 precise clicks on
        ~26px targets with no auto-advance, so a 300-item holdout pass was
        roughly 1,350 pointer actions. `set_verdict`'s own docstring already
        said it existed to back exactly this.

        Scoped to the panel (`Qt.WidgetWithChildrenShortcut`) so a bare `C`
        cannot fire from another screen, and so these keys never shadow the
        shell's own.
        """
        def bind(seq: str, fn) -> None:
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

        for verdict, key in _VERDICT_KEYS.items():
            bind(key, lambda v=verdict: self._record_and_advance(v))
        # One letter = reject WITH the reason, then advance. Only reasons the
        # vocabulary still has are bound, so a renamed reason loses its key
        # loudly (legend test) instead of writing a word the gates never used.
        for reason, key in _REASON_KEYS.items():
            if reason in REJECTION_REASONS:
                bind(key, lambda r=reason: self._reject_because_and_advance(r))
        # Clear does NOT advance: you cleared it to look again.
        bind("Backspace", lambda: self._apply_verdict(None))
        bind("Delete", lambda: self._apply_verdict(None))
        bind("Ctrl+S", self.save)
        # ⚠️ Bound by POSITION, unconditionally, and resolved to a slug at
        # press time. Binding `enumerate(self._digit_classes())` here instead
        # would capture the catalog as it was at construction — and the catalog
        # load is wrapped in a try/except that falls back to an empty list, so
        # one unreadable config would silently leave the operator with no digit
        # keys at all and nothing on screen to say why.
        for i in range(9):
            bind(str(i + 1), lambda idx=i: self._apply_class_index(idx))

    def _apply_class_index(self, index: int) -> None:
        """Digit `index+1`. Resolves against the catalog as it is NOW, and is a
        no-op when the catalog is shorter than the digit pressed."""
        classes = self._digit_classes()
        if not (0 <= index < len(classes)):
            return
        self._apply_class_key(classes[index][0])

    def _apply_class_key(self, slug: str) -> None:
        """Set the class by digit. Only meaningful on a CONFIRMED item, which
        is also the only state where the class combo is live — a digit must not
        quietly attach a class to a rejection."""
        did = self.current_detection_id()
        if did is None:
            return
        rec = self._pending.get(did)
        if not rec or rec.get("verdict") != "confirmed":
            return
        self.set_verdict(did, "confirmed", slug)

    # ------------------------------------------------------------------
    # PipelinePanelBase
    # ------------------------------------------------------------------

    def set_site(self, short_id: str, vertical: str) -> None:
        super().set_site(short_id, vertical)
        self.refresh()

    def reset_for_new_site(self) -> None:
        """Rebinding to a different site: flush first, then drop the state.

        ``PipelinePanelBase.set_site`` calls this BEFORE assigning the new
        short_id, so ``_resolved_site_dir()`` still points at the site whose
        verdicts these are — the flush lands in the right directory. Clearing
        afterwards is what stops one site's labels leaking onto another.
        """
        self._flush_unsaved()
        self._pending = {}
        self._touched = set()
        self._keyed_at = {}
        self._keyed_shown_at = {}
        self._keyed_on_screen_s = {}
        self._first_shown_at = {}
        self._dwell_s = {}
        self._current_shown_at = None
        self._since_key_dwell = {}
        self._since_key_at = None
        self._keyed_on_item_s = {}
        self._last_window_rows_s = {}
        self._dirty = False

    def shutdown(self) -> None:
        """Called by the shell's ``closeEvent``. Last chance before the process
        goes away — an operator who adjudicates and then closes the window has
        done nothing wrong."""
        self._flush_unsaved()

    def has_unsaved_adjudications(self) -> bool:
        return self._dirty

    def _flush_unsaved(self) -> dict[str, dict]:
        """Persist verdicts the operator has not explicitly saved.

        Returns the pending map when it could NOT be written, so the caller can
        keep it on screen rather than discarding work into a failed save.
        ``save()`` already merges over what is on disk and raises its own
        operator-facing dialog on failure, so this is a thin, quiet wrapper:
        nothing to flush is the common case and must not touch the disk at all.
        """
        if not self._dirty:
            self._flush_failed = False
            return {}
        carried = dict(self._pending)
        if self.save() is None:          # save() has already told the operator
            # A CLEAR cannot be carried in `_pending` (there is nothing in
            # it); `_touched` is what carries it, so the reload must keep
            # the set, not only the map (code review 2026-10-22).
            self._flush_failed = True
            return carried
        self._dirty = False
        self._flush_failed = False
        return {}

    def refresh(self) -> None:
        # 🔴 THIS METHOD USED TO BEGIN BY DISCARDING THE OPERATOR'S WORK.
        #
        # `self._pending = {}` below is unconditional, and the shell calls
        # `refresh()` on EVERY entry into a pipeline panel
        # (`InspectionIntakeScreen._on_section_changed`). So adjudicating
        # twenty detections, clicking Punchlist to check a number, and clicking
        # back discarded all twenty — silently, with the stats line quietly
        # resetting to "0 adjudicated · 20 left". Driven before this fix:
        #
        #     adjudicated             : 20
        #     after one sub-nav click : 0
        #
        # This is the one screen whose output is irreplaceable human labour —
        # every verdict is a field-defect label the train-detectors arc exists
        # to collect — and it had no unsaved-work protection of any kind.
        #
        # 🔑 The fix is to PERSIST rather than to guard. Adjudications live in
        # their own `adjudications.json` and `save()` merges over what is
        # already there, so writing partial work is harmless and idempotent —
        # there is no "discard my labels" workflow for an early save to break.
        # Guarding `refresh()` instead would have left the same work exposed to
        # a site rebind, a close, or a crash.
        carried = self._flush_unsaved()
        # Clear the list while `_items` still names the current row, so the
        # row change closes the open visit (`_on_item_selected(-1)` adds it to
        # `_dwell_s`). Cleared after `_items = []` the visit would be lost —
        # 14 s of a look gone from `on_screen_s` on the next section click.
        self._items_list.clear()

        site_dir = self._resolved_site_dir()
        self._items = []
        self._total_flagged = 0
        self._queue_kind = "active_learning"
        self._prefix_target = None
        # Anything the flush could not write stays in the panel and stays dirty,
        # so the reload never becomes the thing that loses it.
        self._pending = dict(carried)
        # Everything the flush could not write — a set verdict (in `carried`)
        # or a clear (only in `_touched`) — stays the operator's decision.
        self._touched = set(self._touched) if self._flush_failed else set()
        # A carried verdict keeps the instant it was decided; everything else
        # reloads from disk, where its stamp (if any) already lives.
        self._keyed_at = {d: t for d, t in self._keyed_at.items() if d in carried}
        self._keyed_shown_at = {d: t for d, t in self._keyed_shown_at.items() if d in carried}
        self._keyed_on_screen_s = {d: t for d, t in self._keyed_on_screen_s.items() if d in carried}
        self._keyed_on_item_s = {d: t for d, t in self._keyed_on_item_s.items() if d in carried}
        # NOT `_first_shown_at` / `_dwell_s`: a reload is a section click, not
        # a new sitting (see __init__). The visit that was open was closed by
        # the list clear above.
        self._current_shown_at = None
        self._since_key_at = None
        self._dirty = bool(carried) or bool(self._touched)
        self._current = None

        if site_dir is None:
            self._stats_label.setText("(no site — submit the intake first)")
            self._save_btn.setEnabled(False)
            self._set_detail_enabled(False)
            return

        queue = load_review_queue(site_dir)
        if queue is None or not queue.items:
            # 🔴 THIS PANEL IS SOLAR-ONLY, AND SAID "NOTHING HERE".
            #
            # `load_review_queue` reads `review_queue/queue.json`. Substation
            # writes `review_queue/substation_queue.json` — a different file
            # with a different item shape, reachable only from
            # `python -m tnv substation-adjudicate`. So the screen an operator
            # actually opens rendered the same "No review queue yet" whether
            # the Ohio flight produced zero findings or forty.
            #
            # ⛔ Same class as the dashboard's "All sites in good condition":
            # a surface asserting an absence it never checked for. Rendering
            # substation items HERE is real work — item shape, crops and the
            # NETA severity vocabulary all differ — but claiming there is
            # nothing when there is something costs an operator the flight
            # they just flew, so the count and the route are surfaced now.
            n = self._substation_queue_size(site_dir)
            if n:
                self._stats_label.setText(
                    "%d SUBSTATION finding(s) are waiting — this panel cannot "
                    "display them yet.\n"
                    "Adjudicate them from a terminal:\n"
                    "    python -m tnv substation-adjudicate %s" % (n, site_dir)
                )
            else:
                self._stats_label.setText(
                    "No review queue yet. Run an inspection; an unpublishable "
                    "run captures its flagged detections here for "
                    "adjudication."
                )
            self._save_btn.setEnabled(False)
            self._set_detail_enabled(False)
            return

        saved = load_adjudications(site_dir)
        # 🔴 A SECOND INDEX, BY module_id. A verdict is keyed by the
        # `detection_id` current when it was recorded, and `detection_id` is
        # uuid4 -- it survives 0 of 102 re-detects. So after a re-run
        # `saved.get(it.detection_id)` misses on every previously judged item
        # and the panel renders it as UNANSWERED.
        #
        # Measured 2026-09-04 on the block-087 holdout queue: **30 of the first
        # 200 already carried a verdict and the panel showed 0 of them.** The
        # operator would have re-judged all 30 -- wasted work, and each save
        # minted a SECOND record on the same module, which is the state the
        # trainer refuses on. One module already carried two.
        #
        # ⚠️ Ambiguous modules are skipped, not picked: two verdicts on
        # one module cannot be attributed, and choosing one would put a human's
        # judgement on glass they did not look at. Those stay unanswered and
        # visible, which is the honest rendering of a contradiction.
        _by_mod = self._by_module_index(saved)

        self._items = list(queue.items)
        self._total_flagged = queue.total_flagged
        self._queue_kind = getattr(queue, "queue_kind", "active_learning")
        self._prefix_target = getattr(queue, "holdout_prefix_target", None)
        for it in self._items:
            rec = self._disk_record_for(it, saved, _by_mod)
            # Only overlay a VALID verdict — a malformed/wrong-typed one (schema drift
            # or a hand-edited file) is ignored, not allowed to crash the detail combos.
            # A carried verdict is NEWER than the file (the write is what failed),
            # so disk must not overwrite it — and neither must it overwrite a
            # CLEAR the flush could not write (still in `_touched`).
            loaded = self._loaded_record(rec)
            if (loaded is not None and it.detection_id not in carried
                    and it.detection_id not in self._touched):
                self._pending[it.detection_id] = loaded
            self._items_list.addItem(QListWidgetItem(self._row_text(it)))

        self._stats_label.setText(self._stats_text())
        self._save_btn.setEnabled(True)
        self._items_list.setCurrentRow(0)

    @staticmethod
    def _by_module_index(saved: dict) -> dict:
        """Verdicts by ``module_id`` — only modules with exactly ONE record.
        Two verdicts on one module cannot be attributed, and choosing one
        would put a human's judgement on glass they did not look at; those
        stay unanswered and visible, the honest rendering of a contradiction."""
        by_mod: dict = {}
        for _k, _r in saved.items():
            _m = _r.get("module_id") if isinstance(_r, dict) else None
            if _m:
                by_mod.setdefault(_m, []).append(_r)
        return {_m: _v[0] for _m, _v in by_mod.items() if len(_v) == 1}

    @staticmethod
    def _disk_record_for(it, saved: dict, by_mod: dict):
        """The verdict on disk for queue item ``it``: under its own
        detection id, else under its module id, else under any of the
        module's OTHER VIEWS. A queue item is one PHYSICAL MODULE carrying
        every frame that saw it, and a verdict recorded against any of those
        views is a verdict on this item; without the fallbacks a module
        judged through one view renders as UNANSWERED under another and the
        operator judges it a second time — how block 087 ended up with 11
        modules confirmed as two different classes. One lookup for the load
        AND the post-save re-read: the first cut of the re-read had only the
        own-id lookup, and a re-keyed verdict flipped to unanswered on Save
        (code review 2026-10-22)."""
        rec = saved.get(it.detection_id)
        if rec is None and getattr(it, "module_id", None):
            rec = by_mod.get(it.module_id)
        if rec is None:
            for _obs in getattr(it, "observations", None) or []:
                rec = saved.get(_obs.get("detection_id"))
                if rec is None and _obs.get("module_id"):
                    rec = by_mod.get(_obs["module_id"])
                if rec is not None:
                    break
        return rec

    @staticmethod
    def _loaded_record(rec) -> Optional[dict]:
        """The panel's shape of a verdict read from disk, or ``None`` when
        the record is absent or malformed (schema drift, a hand edit)."""
        if not isinstance(rec, dict):
            return None
        verdict = rec.get("verdict")
        if verdict not in VERDICTS:
            return None
        loaded = {
            "verdict": verdict,
            "verdict_class": rec.get("verdict_class") if verdict == "confirmed" else None,
        }
        # Same discipline as the write: only a KNOWN reason, only on the
        # verdict it belongs to, and only when there is one.
        reason = rec.get("rejection_reason")
        if verdict == "rejected" and reason in REJECTION_REASONS:
            loaded["rejection_reason"] = reason
        return loaded

    # ------------------------------------------------------------------
    # public test affordances
    # ------------------------------------------------------------------

    def items(self) -> list:
        return list(self._items)

    def pending(self) -> dict[str, dict]:
        return dict(self._pending)

    def current_detection_id(self) -> Optional[str]:
        if self._current is None or not (0 <= self._current < len(self._items)):
            return None
        return self._items[self._current].detection_id

    def status_text(self) -> str:
        return self._status_label.text()

    def set_verdict(
        self, detection_id: str, verdict: Optional[str], verdict_class: Optional[str] = None,
        rejection_reason: Optional[str] = None,
    ) -> None:
        """Programmatic verdict set (used by tests + could back keyboard shortcuts).

        ``verdict=None`` clears the item's pending verdict. A non-confirmed verdict
        drops any class (a class only means something on a confirmed defect), and
        symmetrically a non-rejected verdict drops any rejection reason — changing
        your mind from rejected to confirmed must not leave "because: ground"
        attached to a confirmed defect."""
        prior = self._pending.get(detection_id)
        if not verdict or verdict == _VERDICT_UNSET:
            # Clearing a row that holds nothing is not a decision: Backspace
            # on an unanswered item (one past the auto-advance, say) must not
            # make Save delete what another writer put on disk for it, with
            # no keypress logged (code review 2026-10-22).
            if prior is not None:
                self._touched.add(detection_id)
            self._pending.pop(detection_id, None)
            self._keyed_at.pop(detection_id, None)
            self._keyed_shown_at.pop(detection_id, None)
            self._keyed_on_screen_s.pop(detection_id, None)
            self._keyed_on_item_s.pop(detection_id, None)
            if prior is not None:
                # Backspace on a decided item is a keypress with a look
                # behind it. The record forgets it (there is nothing to
                # save); the log keeps it — with the look, measured the
                # same way as a verdict's — so the time stays on the
                # timeline instead of landing on the next item.
                keyed = _now_utc_iso()
                shown = on_screen = None
                if detection_id == self.current_detection_id() and self._current_shown_at:
                    shown = self._first_shown_at.get(detection_id, self._current_shown_at)
                    total = _add_seconds(self._dwell_s.get(detection_id, 0.0),
                                         _seconds_between(self._current_shown_at, keyed))
                    on_screen = None if total is None else round(total, 3)
                on_item = self._on_item_since_key(detection_id, keyed)
                self._log_keypress(detection_id, None, prior, keyed, shown, on_screen, on_item,
                                   self._last_window_rows_s)
        else:
            self._touched.add(detection_id)
            rec = {
                "verdict": verdict,
                "verdict_class": verdict_class if verdict == "confirmed" else None,
            }
            # Written ONLY when there is one. Its presence therefore means "a
            # reason was recorded" and its absence means "not recorded" — the
            # same absent-vs-zero distinction count_stability makes by returning
            # None. Adding a permanently-null key to every record would also
            # rewrite the shape of a file of human judgements to carry nothing.
            if verdict == "rejected" and rejection_reason in REJECTION_REASONS:
                rec["rejection_reason"] = rejection_reason
            # Stamped HERE, at the keypress, not at save — and only when the
            # decision CHANGED. Re-deciding an item (a changed mind, a class
            # picked after the verdict) is a new decision and gets a new
            # instant. Pressing the key an item already has is not: a
            # "check my verdicts" re-walk at 2 s an item must not overwrite
            # the first-pass timing (measurement review, 2026-10-19), so an
            # unchanged record keeps its instant — in memory here, or on
            # disk via `stamp_decision_times` when it was loaded.
            if self._pending.get(detection_id) != rec:
                keyed = _now_utc_iso()
                self._keyed_at[detection_id] = keyed
                # The screen-time facts belong to the item ON SCREEN. A verdict
                # set on any other item (a programmatic caller) has no "shown"
                # moment and gets none — never the current row's.
                on_screen = (detection_id == self.current_detection_id()
                             and self._current_shown_at)
                self._keyed_shown_at.pop(detection_id, None)
                self._keyed_on_screen_s.pop(detection_id, None)
                if on_screen:
                    self._keyed_shown_at[detection_id] = self._first_shown_at.get(
                        detection_id, self._current_shown_at)
                    total = _add_seconds(self._dwell_s.get(detection_id, 0.0),
                                         _seconds_between(self._current_shown_at, keyed))
                    if total is not None:           # else: absent, never 0.0
                        self._keyed_on_screen_s[detection_id] = round(total, 3)
                self._keyed_on_item_s.pop(detection_id, None)
                on_item = self._on_item_since_key(detection_id, keyed)
                if on_item is not None:                 # else: absent, never 0.0
                    self._keyed_on_item_s[detection_id] = on_item
                self._log_keypress(detection_id, rec, prior, keyed,
                                   self._keyed_shown_at.get(detection_id),
                                   self._keyed_on_screen_s.get(detection_id),
                                   self._keyed_on_item_s.get(detection_id),
                                   self._last_window_rows_s)
            self._pending[detection_id] = rec
        # Every route into a verdict change lands here — the combos, the tests,
        # and any future keyboard shortcut — so this is the one place the dirty
        # flag needs setting. CLEARING a verdict counts: the removal is itself
        # unsaved work, and `save()` is authoritative for loaded ids, so the
        # flush is what makes the deletion stick.
        self._dirty = True
        self._refresh_row_for(detection_id)
        if detection_id == self.current_detection_id():
            self._load_detail(self._current)  # keep combos in sync
        self._refresh_stats()

    def save(self) -> Optional[Path]:
        site_dir = self._resolved_site_dir()
        if site_dir is None:
            return None
        # Merge over what's already on disk so verdicts for detections NOT in the
        # currently-loaded queue (orphans — detection_ids churn across pipeline
        # re-runs) are preserved, not clobbered. For a loaded id the operator
        # SET or CLEARED this session the panel is authoritative (so clearing a
        # verdict here correctly removes it). For every OTHER loaded id the
        # file wins, present or absent: the panel only ever held a snapshot of
        # it taken at load, and another writer may have changed it since —
        # the assistant's re-class tool writes a verdict on an item this panel
        # shows as unanswered, and the old rule dropped that verdict on the
        # next Save (code review 2026-10-22, #902). The record goes back WHOLE,
        # so an unchanged decision keeps its stamps without relying on the
        # carry in `stamp_decision_times`.
        on_disk = load_adjudications(site_dir)
        merged = {did: rec for did, rec in on_disk.items() if did not in self._touched}
        # Only the operator's own decisions are written from the panel; an
        # untouched entry in `_pending` is the load-time snapshot of a disk
        # record and must not overwrite what the file holds now.
        merged.update({did: rec for did, rec in self._build_adjudications().items()
                       if did in self._touched})
        for did in self._touched:
            if did not in self._pending:
                merged.pop(did, None)               # cleared here: stays cleared

        # A failed save must never be silent. Without this the exception escapes
        # the Qt slot: the operator gets no dialog, the status label simply never
        # changes, and an hour of irreplaceable adjudication is gone with nothing
        # on screen to say so. `self._pending` is deliberately NOT cleared here,
        # so the verdicts stay in the panel and Save can just be pressed again.
        try:
            out = save_adjudications(site_dir, merged, site_short_id=self._short_id)
        except Exception as exc:  # noqa: BLE001 - operator-facing boundary
            logger.exception("saving adjudications failed for %s", site_dir)
            headline, action = present_failure(
                type(exc).__name__, str(exc), stage="save adjudications",
            )
            self._status_label.setText(f"NOT saved: {headline}")
            QMessageBox.critical(
                self,
                "Adjudications were NOT saved",
                f"{headline}\n\n{action}\n\nYour verdicts are still on screen — "
                "fix the problem and press Save again. Do not close this panel.",
            )
            return None

        self._dirty = False
        # What the file now holds for the items the operator did not touch is
        # what the rows must show — a verdict another writer put there is no
        # longer invisible behind the load-time snapshot.
        by_mod = self._by_module_index(merged)
        for it in self._items:
            did = it.detection_id
            if did in self._touched:
                continue
            loaded = self._loaded_record(self._disk_record_for(it, merged, by_mod))
            if loaded is None:
                self._pending.pop(did, None)
            else:
                self._pending[did] = loaded
            self._refresh_row_for(did)
        if self._current is not None and 0 <= self._current < len(self._items):
            self._load_detail(self._current)
        self._refresh_stats()
        n = len(self._pending)
        note = (f" Keypress log: {self._log_failures} line(s) NOT written this sitting."
                if self._log_failures else "")
        self._status_label.setText(f"Saved {n} adjudication{'s' if n != 1 else ''}.{note}")
        return out

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------

    def _resolved_site_dir(self) -> Optional[Path]:
        if not self._short_id:
            return None
        return self._repo_root / "sites" / self._short_id

    def _build_adjudications(self) -> dict[str, dict]:
        """Only items the operator actually adjudicated (verdict set) are written,
        each with `keyed_at_utc`, the instant its key was pressed, when this
        panel decided it — plus, when the item was on screen, `shown_at_utc`
        (first look this sitting) and `on_screen_s` (seconds as the current
        row before the key, all visits), and `actor` (whose seat this is). A
        verdict reloaded from disk has no instant here and keeps the fields
        already in the file (see `stamp_decision_times`)."""
        out: dict[str, dict] = {}
        for did, rec in self._pending.items():
            rec = dict(rec)
            stamp = self._keyed_at.get(did)
            if stamp:
                rec[KEYED_AT_FIELD] = stamp
                if did in self._keyed_shown_at:
                    rec[SHOWN_AT_FIELD] = self._keyed_shown_at[did]
                if did in self._keyed_on_screen_s:     # absent when unmeasurable
                    rec[ON_SCREEN_FIELD] = self._keyed_on_screen_s[did]
                if did in self._keyed_on_item_s:
                    rec[ON_ITEM_FIELD] = self._keyed_on_item_s[did]
                rec[ACTOR_FIELD] = self._actor()
            out[did] = rec
        return out

    def _actor(self) -> str:
        if self._actor_cache is None:
            self._actor_cache = operator_actor(self._repo_root)
        return self._actor_cache

    def _log_keypress(self, detection_id: str, rec: Optional[dict],
                      prior: Optional[dict], keyed: str,
                      shown_at: Optional[str] = None,
                      on_screen_s: Optional[float] = None,
                      on_item_s: Optional[float] = None,
                      window_rows_s: Optional[dict] = None) -> None:
        """Append this keypress to `review_queue/keypresses.jsonl` NOW —
        at the key, not at save. The record keeps one keypress per item and
        so forgets a re-key's first pass, the C before its digit and a
        cleared verdict; the log keeps every one (`tnv.keypress_log`).
        The same instant and screen facts as the record, so a keypress in
        both is one keypress. A failed append is counted and said on
        screen; it never blocks the verdict and never pretends."""
        site_dir = self._resolved_site_dir()
        if site_dir is None:
            return
        line: dict = {
            KEYED_AT_FIELD: keyed,
            "detection_id": detection_id,
            "verdict": rec["verdict"] if rec else None,
            "verdict_class": rec.get("verdict_class") if rec else None,
        }
        if rec and "rejection_reason" in rec:
            line["rejection_reason"] = rec["rejection_reason"]
        line["prior"] = prior_of(prior)
        if shown_at:
            line[SHOWN_AT_FIELD] = shown_at
        if on_screen_s is not None:                   # absent when unmeasurable, never 0.0
            line[ON_SCREEN_FIELD] = on_screen_s
        if on_item_s is not None:
            line[ON_ITEM_FIELD] = on_item_s
        if window_rows_s:
            line["window_rows_s"] = dict(window_rows_s)
        line[ACTOR_FIELD] = self._actor()
        line["site_short_id"] = self._short_id
        try:
            append_keypress(site_dir, line)
        except Exception:  # noqa: BLE001 - a log line must never cost a verdict
            self._log_failures += 1
            logger.warning("keypress log line NOT written for %s (%d so far)",
                           site_dir, self._log_failures, exc_info=True)
            self._status_label.setText(
                f"keypress log NOT written ({self._log_failures}) — your verdicts are "
                "unaffected; timing for this sitting is incomplete.")

    def _loaded_ids(self) -> set[str]:
        return {it.detection_id for it in self._items}

    def _row_text(self, item) -> str:
        rec = self._pending.get(item.detection_id)
        marker = _VERDICT_MARKER.get(rec["verdict"], "[?]") if rec else "[ ]"
        dt = item.delta_t_c or 0.0
        # ⭐ SAY HOW MANY VIEWS THIS ONE DECISION COVERS. A row is now a
        # physical module rather than a single frame's crop, and a reviewer who
        # does not know that judges the crop in front of them. The count is
        # what tells them the call applies to a module seen N ways.
        n_views = 1 + len(getattr(item, "observations", None) or [])
        views = f"  ({n_views} views)" if n_views > 1 else ""
        return f"{marker}  {item.detection_id[:8]}  ΔT {dt:+.1f}°C{views}"

    def _refresh_row_for(self, detection_id: str) -> None:
        for row, it in enumerate(self._items):
            if it.detection_id == detection_id:
                list_item = self._items_list.item(row)
                if list_item is not None:
                    list_item.setText(self._row_text(it))
                return

    @staticmethod
    def _substation_queue_size(site_dir) -> int:
        """How many substation findings are waiting, or 0.

        ⛔ NEVER RAISES INTO THE PANEL. This runs on the empty-state path, and
        an exception here would replace an honest "nothing yet" with a
        traceback dialog — worse than the message it is trying to improve.
        A read failure counts as zero, which is the message that was already
        being shown.
        """
        try:
            from tnv.substation_review import load_substation_queue

            return len(load_substation_queue(site_dir).get("items") or [])
        except Exception:  # noqa: BLE001 - see docstring
            logger.debug("could not read the substation review queue",
                         exc_info=True)
            return 0

    def _refresh_stats(self) -> None:
        if not self._items:
            return
        self._stats_label.setText(self._stats_text())

    def _adjudicated_prefix_len(self) -> int:
        """How far the UNBROKEN run of answered items reaches from the top.

        ⚠️ NOT the count of answered items. That is the whole distinction
        `tnv.holdout` exists for: 112 scattered labels gave a prefix of 0, and
        a progress figure that counted them would tell the operator they were
        19% done when the holdout was empty. `unsure` counts -- the adjudicator
        looked, which is coverage.
        """
        n = 0
        for it in self._items:
            rec = self._pending.get(it.detection_id)
            verdict = rec.get("verdict") if isinstance(rec, dict) else None
            if not verdict:
                break
            n += 1
        return n

    def _stats_text(self) -> str:
        s = summarize_verdicts(self._pending, len(self._items))
        if self._queue_kind == "holdout":
            # 🔴 A DIFFERENT SENTENCE, because it is a different job.
            # The holdout is whatever PREFIX of this list ends up fully
            # adjudicated, so "work it in order" is not a preference -- items
            # answered out of order do not join the sample at all, and the
            # operator has no way to know that from a queue that looks like
            # every other queue.
            done = self._adjudicated_prefix_len()
            head = (f"EVALUATION HOLDOUT — {len(self._items)} in DRAW ORDER. "
                    f"Work from the top: the sample is the first {done} "
                    "answered in order")
            if self._prefix_target:
                head += f" (target {self._prefix_target})"
            if self._total_flagged > len(self._items):
                head += (f" — {self._total_flagged - len(self._items)} drawn "
                         "member(s) could NOT be resolved and are missing")
        elif self._total_flagged > len(self._items):
            # Capped queue — make "top N of M" explicit so it never reads as "M total".
            head = f"top {len(self._items)} of {self._total_flagged} flagged (by ΔT)"
        else:
            head = f"{s.total} flagged detections (ranked by ΔT)"
        parts = [
            head,
            f"{s.adjudicated} adjudicated",
            f"{s.unadjudicated} left",
        ]
        # Real-world detector precision from human verdicts (once any are decided).
        if s.confirmed + s.rejected > 0 and s.precision is not None:
            parts.append(f"precision {s.precision:.0%}")
        # How much of what's confirmed could actually become a training label today.
        if s.confirmed > 0:
            parts.append(f"{s.trainable} trainable / {s.unmappable} no training target")
        # Why the rejections happened — a per-gate miss count, since every queued
        # item passed every gate. Reason-less rejections are stated rather than
        # omitted: "no ground rejections" and "nobody said why" are different
        # facts, and hiding the second makes the first look measured.
        if s.rejected_by_reason:
            parts.append("because: " + ", ".join(
                f"{r} {n}" for r, n in sorted(
                    s.rejected_by_reason.items(), key=lambda kv: (-kv[1], kv[0]))))
        if s.rejected_without_reason:
            parts.append(f"{s.rejected_without_reason} rejected w/o reason")
        return "  ·  ".join(parts)

    def summary(self):
        """Live AdjudicationSummary over the panel's current (unsaved) verdicts."""
        return summarize_verdicts(self._pending, len(self._items))

    def _on_item_selected(self, row: int) -> None:
        valid = 0 <= row < len(self._items)
        prev = self.current_detection_id()
        leaving = prev is not None and bool(self._current_shown_at)
        # One clock read per row change, shared by "the previous item's visit
        # ends" and "this item's visit begins". Taken here, on the row change,
        # and nowhere else: `_load_detail` also runs on every verdict edit to
        # re-sync the combos, and stamping there would make "shown" mean
        # "last edited". No read at all when nothing is left or entered (a
        # list clear during `refresh`), so the pinned test clocks stay exact.
        now = _shown_now_utc_iso() if (valid or leaving) else None
        if leaving:
            self._dwell_s[prev] = _add_seconds(self._dwell_s.get(prev, 0.0),
                                               _seconds_between(self._current_shown_at, now))
            self._since_key_dwell[prev] = _add_seconds(
                self._since_key_dwell.get(prev, 0.0),
                _seconds_between(self._since_key_at or self._current_shown_at, now))
        self._current = row if valid else None
        if valid:
            self._current_shown_at = now
            self._since_key_at = now
            self._first_shown_at.setdefault(self._items[row].detection_id, now)
        else:
            self._current_shown_at = None
            self._since_key_at = None
        self._load_detail(self._current)

    def _load_detail(self, row: Optional[int]) -> None:
        if row is None or not (0 <= row < len(self._items)):
            self._set_detail_enabled(False)
            self._facts_label.setText("")
            self._thermal_label.setText("(select a detection)")
            self._thermal_label.setPixmap(QPixmap())
            self._rgb_label.setText("")
            self._rgb_label.setPixmap(QPixmap())
            return

        self._set_detail_enabled(True)
        item = self._items[row]
        # 🔴 THERMAL ONLY. The marker was drawn on BOTH crops until 2026-08-12, on
        # the strength of warp_visible_to_crop's claim that its output is
        # "pixel-aligned to the thermal crop". MEASURED, that claim does not hold
        # — though the numbers that first showed it were themselves wrong, and
        # the reason it does not hold is not the one recorded here until
        # 2026-09-05.
        #
        # ⛔ RETRACTED: "the thermal crops are 0.2% ground while the RGB crops
        # are 19.3% dirt, correlation -0.08; of the modules whose THERMAL is
        # >20% ground the RGB called 38% of them under 5% dirt". The 0.2% came
        # from a >=70 °C rail sitting ~10 K above the panel/ground boundary, so
        # it reads ~0 on a crop that is half ground; the correlation's ceiling
        # was +0.119 against a perfect label; and the 16-of-72 tail does not
        # reproduce (8/415, 3/448, 22/1275).
        #
        # ✅ WHAT IS TRUE: the two cameras do not fire together (~150 ms,
        # ~96 visible px at cruise), so the crops really do frame different
        # patches — a TRANSLATION, not the extent discrepancy that sentence
        # claimed. Corrected in #812. See
        # docs/scoping/rgb-dirt-signal-was-registration-2026-09-05.md.
        #
        # ⚠️ The pane below still shows no box, and must keep showing none
        # until this site is RE-RUN: the correction is in the code, but every
        # thumbnail on disk was written before it.
        #
        # ``defect_bbox_crop_px`` is in THERMAL crop pixels, so on the RGB pane it
        # pointed somewhere the head never fired — in a labelling tool, which
        # produces confidently wrong labels. That is the exact failure this
        # marker was written to prevent ("wrong-place is worse than absent"), so
        # it is removed from the RGB pane until registration is fixed and
        # verified. See docs/scoping/crop-registration-2026-08-12.md.
        bbox = getattr(item, "defect_bbox_crop_px", None)
        self._set_thumb(self._thermal_label, item.thermal_thumbnail, "thermal", bbox)
        self._set_thumb(self._rgb_label, item.rgb_thumbnail, "RGB", None)
        self._facts_label.setText(self._facts_text(item))
        self._refresh_open_frame_button(item)

        rec = self._pending.get(item.detection_id)
        # Reflect the pending verdict into the controls without re-triggering handlers.
        self._class_combo.blockSignals(True)
        self._reason_combo.blockSignals(True)
        self._select_verdict_ui(rec["verdict"] if rec else None)
        self._select_class(rec.get("verdict_class") if rec else None)
        self._class_combo.setEnabled(bool(rec) and rec.get("verdict") == "confirmed")
        # Mirrors the class combo: only live on the verdict it belongs to, so the
        # form cannot show a reason attached to a confirmed defect.
        self._select_reason(rec.get("rejection_reason") if rec else None)
        self._reason_combo.setEnabled(bool(rec) and rec.get("verdict") == "rejected")
        self._class_combo.blockSignals(False)
        self._reason_combo.blockSignals(False)
        # 🔴 The signature is the criterion that separates `bypass_diode`
        # (derate 0.333) from `multi_cell` (0.1) — 3.3x the money. It used to
        # refresh ONLY from `_on_class_changed`, which is blockSignals-
        # suppressed for the whole block above, so navigating to a new item
        # left the PREVIOUS item's criterion on screen. Showing the wrong
        # shape test is worse than showing none.
        self._refresh_signature()

    def _select_reason(self, reason: Optional[str]) -> None:
        idx = self._reason_combo.findData(reason)
        self._reason_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def _on_reason_changed(self, _index: int) -> None:
        did = self.current_detection_id()
        if did is None:
            return
        rec = self._pending.get(did)
        if not rec or rec.get("verdict") != "rejected":
            return
        self.set_verdict(did, "rejected",
                         rejection_reason=self._reason_combo.currentData())

    def _facts_text(self, item) -> str:
        bits = [
            f"Detection {item.detection_id}",
            f"ΔT {(item.delta_t_c or 0.0):+.1f}°C",
        ]
        # ⭐ WHERE the model fired, stated in words, every time. Standing practice
        # since 2026-08-27: the adjudicator must never have to infer which pixels
        # a detection refers to. The magenta box carries it when it can be drawn;
        # this carries it when it cannot, so "no box" is never ambiguous.
        # Referenced through the CLASS, not `self`: `_facts_text` is called with
        # self=None in tests and that convention is worth preserving - it is what
        # lets the facts line be tested without standing up a whole Qt panel.
        status, _ = ReviewAdjudicationPanel._marker_status(
            getattr(item, "defect_bbox_crop_px", None), _CROP_PX, _CROP_PX)
        bits.append(ReviewAdjudicationPanel._MARKER_CAPTIONS[status])

        if item.class_name:
            bits.append(f"pipeline guess: {item.class_name}")
        if item.peak_temp_c is not None:
            bits.append(f"peak {item.peak_temp_c:.1f}°C")
        if item.address:
            bits.append(item.address)
        # 🔴 WHICH BAND, not just "sub_string". `pattern_hint` is the coarse
        # token for all three, so a verdict recorded without this cannot say
        # which variant the operator confirmed — and `two_thirds` / `half_cut`
        # have never had a verdict at all. The band is carried on the record and
        # in the queue JSON; stopping it here would withhold the one thing
        # emitting these candidates was turned on to collect.
        band = getattr(item, "submodule_band", None)
        if band:
            bits.append(f"band {band.replace('_', ' ')}")
        if item.confidence is not None:
            # ⚠️ This is the PIPELINE's confidence in the CLASS (tnv.classify's
            # heuristic), not the detector's confidence that the thing is real —
            # two different quantities that share a word. Say so for a
            # rule-based candidate, which reports no confidence of its own and
            # whose 0.95 here comes from its own pattern hint corroborating the
            # class that same hint selected.
            if getattr(item, "head_key", None) == "submodule":
                bits.append(f"class conf {item.confidence:.2f} (rule — no model score)")
            else:
                bits.append(f"conf {item.confidence:.2f}")
        # The source frame, so the adjudicator can go look at the WHOLE picture.
        # A 256x256 module crop cannot show the row edge, the array geometry or
        # the shadow the module sits in — the context that decides several of the
        # artifact classes, and the reason the RGB pane alone is not enough.
        name = getattr(item, "source_frame_name", None)
        if name:
            bits.append(f"frame {name}")
        return "   ·   ".join(bits)

    def _refresh_open_frame_button(self, item) -> None:
        """Enable the button only when the frame is genuinely openable, and say
        WHY when it is not — the operator should never press something that does
        nothing."""
        name = getattr(item, "source_frame_name", None)
        if not name:
            self._open_frame_btn.setEnabled(False)
            self._open_frame_btn.setToolTip(
                "This detection predates source-frame capture, so the file it "
                "came from was never recorded. Re-run detect to record it."
            )
            return
        path = self.source_frame_path(item)
        self._open_frame_btn.setEnabled(path is not None)
        self._open_frame_btn.setToolTip(
            f"Open {path.name}" if path else
            f"{name} is not reachable — the frames directory in site.toml is not "
            "available (SD card not mounted?). The crops above still work."
        )

    def _on_open_frame(self) -> None:
        item = self._items[self._current] if (
            self._current is not None and 0 <= self._current < len(self._items)
        ) else None
        if item is None:
            return
        path = self.source_frame_path(item)
        if path is None:
            # Should be unreachable — the button is disabled — but a stale
            # enabled state (card ejected mid-session) must not raise out of a
            # Qt slot, where the exception is swallowed and nothing happens.
            self._status_label.setText("Source frame is no longer reachable.")
            return
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        except Exception as exc:  # noqa: BLE001 — never let a viewer sink the panel
            logger.warning("could not open source frame %s: %s", path, exc)
            self._status_label.setText(f"Could not open {path.name}.")

    def source_frame_path(self, item, prefer_visible: bool = True) -> Optional[Path]:
        """Absolute path of the source frame, or ``None`` if it cannot be found.

        Resolves ``[detect].rjpeg_frame.frames_dir`` from the site's own
        ``site.toml`` — the same key detect ran from — and joins the recorded
        basename. ``source_frame_name`` is validated at load to be a bare
        filename (``tnv.review_queue._frame_name``), so the join cannot escape
        the directory.

        The directory is resolved through ``tnv.detect._resolve_path``, the same
        helper detect itself used, because site.toml legitimately holds BOTH
        forms: absolute (``D:/DCIM/...``, a mounted card) and relative to the
        site dir (``raw/thermal``, an ingested copy). Resolving a relative value
        against the process CWD instead would look in a directory that has
        nothing to do with the flight.

        Prefers the ``_V`` visible frame: the ``_T`` is a radiometric R-JPEG
        whose embedded preview is a palette rendering, while the visible frame is
        what actually shows the surroundings a reviewer is trying to see. The
        case variants match ``crop_thumbnails.resolve_visible_frame``, which does
        the same pairing for the RGB thumbnail.

        ``None`` covers the ordinary case where the SD card is not mounted. That
        is not an error — the crops are on disk and the review works without it.
        """
        name = getattr(item, "source_frame_name", None)
        site_dir = self._resolved_site_dir()
        if not name or site_dir is None:
            return None
        try:
            import tomllib

            with open(site_dir / "site.toml", "rb") as f:
                cfg = tomllib.load(f)
        except (OSError, ValueError):
            return None
        frames_dir = (((cfg.get("detect") or {}).get("rjpeg_frame") or {})
                      .get("frames_dir"))
        if not frames_dir:
            return None
        from tnv.detect import _resolve_path

        base = _resolve_path(str(frames_dir), site_dir)
        candidates = []
        if prefer_visible:
            # 🔑 DELEGATE to the inference layer's resolver rather than
            # keeping a fourth copy of the same string surgery.
            #
            # That duplication has already cost twice. The no-op-`replace`
            # guard was earned in one resolver and missing from another, so a
            # `_T.jpg` path resolved to the THERMAL file as its own visible
            # sibling. And on 2026-09-05 the inference resolver gained an
            # INDEX fallback for the 4.5% of frames whose `_V` sibling straddles
            # a clock second -- without this, the RGB pane would show the real
            # colour frame while THIS button opened a palette render of the
            # thermal, on exactly the 165 frames the fix repaired.
            try:
                from ml.inference.solar.thermal.crop_thumbnails import (
                    resolve_visible_frame_path,
                )
                got = resolve_visible_frame_path(
                    {"raw_paths": [str(base / name)]})
                if got is not None:
                    candidates.append(got[1])
            except Exception:   # pragma: no cover - the GUI must still open
                pass
        # ⚠️ The thermal file itself, as a last resort. It is a DJI palette
        # render, not a photograph, and it is offered only because seeing the
        # frame the detection came from beats seeing nothing. The button's
        # tooltip prints the filename, so `_T` is visible to the reader.
        candidates.append(base / name)
        for c in candidates:
            try:
                if c.is_file():
                    return c
            except OSError:      # unmounted drive letter raises, not returns False
                continue
        return None

    def _set_thumb(self, label: QLabel, rel_path: Optional[str], kind: str,
                   bbox: Optional[list] = None) -> None:
        pix = self._load_pixmap(rel_path)
        if pix is None:
            label.setPixmap(QPixmap())
            label.setText(f"({kind} image unavailable)")
            return
        pix = self._with_defect_marker(pix, bbox)
        label.setText("")
        label.setPixmap(
            pix.scaled(
                label.minimumWidth(), label.minimumHeight(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    #: Marker colour. Magenta appears in neither the INFERNO thermal palette
    #: (black->purple->orange->yellow) nor in desert RGB (tan dirt, blue-grey
    #: glass), so it cannot be mistaken for image content on either crop.
    _MARKER_RGB = (255, 0, 255)

    #: What the operator is told when the outline is not drawn. ⛔ Silence is the
    #: one thing that must never happen here: an absent box that says nothing is
    #: indistinguishable from "the detector found nothing to outline", and the
    #: adjudicator then guesses which pixels the model actually fired on. That
    #: guess becomes a training label.
    _MARKER_CAPTIONS = {
        # Says THERMAL ONLY out loud. The RGB pane carries no box on purpose —
        # `defect_bbox_crop_px` is in thermal crop pixels and the two crops are
        # not registered, so a box there would point at a feature the head
        # never fired on. Without this the operator sees a marker on one pane
        # and none on the other and has to guess why.
        "drawn": "fault outlined in magenta (thermal pane; the RGB crop is not "
                 "registered to it, so it carries no box)",
        "absent": "⚠ fault outline: NOT RECORDED for this detection",
        "malformed": "⚠ fault outline: unreadable on this record",
        "outside": ("⚠ fault outline: REFUSED — the recorded box does not fit "
                    "this crop, so the crop geometry changed since the run"),
    }

    @staticmethod
    def _marker_status(bbox, width: int, height: int):
        """``(status, (x0, y0, x1, y1))`` — the single decision both the drawing
        and the caption read, so they can never disagree.

        🔴 ``outside`` is a REFUSAL, not a fallback. The bbox and the thumbnail
        can only disagree if the crop geometry moved since the run, and a box in
        the wrong place is worse than none: it points the adjudicator at a
        feature the model never flagged, and nothing downstream can detect a
        label formed that way.
        """
        if not bbox or len(bbox) != 4:
            return "absent", None
        try:
            x0, y0, x1, y1 = (int(v) for v in bbox)
        except (TypeError, ValueError):
            return "malformed", None
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            return "outside", None
        return "drawn", (x0, y0, x1, y1)

    @staticmethod
    def _with_defect_marker(pix: QPixmap, bbox: Optional[list]) -> QPixmap:
        """Outline where the head fired. Returns *pix* unchanged when unknown.

        ``bbox`` is in the crop's own pixels and the thumbnails ARE that crop
        (thermal saved at crop size; the RGB warp targets the same 256x256 and
        is pixel-aligned to it), so no transform is needed — drawn before
        scaling so the box scales with the image.

        🔴 Draws nothing rather than guessing. An absent marker says "not
        recorded"; a marker in the wrong place would point the adjudicator at a
        feature the model never flagged, and the label that follows would be
        confidently wrong in a way nothing downstream could detect.
        """
        if pix.isNull():
            return pix
        status, box = ReviewAdjudicationPanel._marker_status(
            bbox, pix.width(), pix.height())
        if status != "drawn":
            return pix
        x0, y0, x1, y1 = box

        out = QPixmap(pix)
        painter = QPainter(out)
        try:
            pen = QPen(QColor(*ReviewAdjudicationPanel._MARKER_RGB))
            pen.setWidth(3)
            painter.setPen(pen)
            painter.drawRect(x0, y0, x1 - x0, y1 - y0)
        finally:
            painter.end()
        return out

    def _load_pixmap(self, rel_path: Optional[str]) -> Optional[QPixmap]:
        if not rel_path:
            return None
        site_dir = self._resolved_site_dir()
        candidates = []
        p = Path(rel_path)
        if p.is_absolute():
            candidates.append(p)
        elif site_dir is not None:
            candidates.extend([site_dir / rel_path, site_dir / "analysis" / rel_path])
        for cand in candidates:
            if cand.is_file():
                pix = QPixmap(str(cand))
                if not pix.isNull():
                    return pix
        return None

    def _select_class(self, slug: Optional[str]) -> None:
        idx = self._class_combo.findData(slug)
        self._class_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def _select_verdict_ui(self, verdict: "str | None") -> None:
        """Show `verdict` on the buttons. Pure display — never records."""
        for v, btn in self._verdict_buttons.items():
            btn.setChecked(v == verdict)

    def _apply_verdict(self, verdict: "str | None") -> None:
        """Record `verdict` for the current item, carrying the class/reason
        the combos currently show.

        The funnel for the buttons and the verdict keys, so the two cannot
        drift apart. The reason keys (`_reject_because_and_advance`) name
        their reason outright and go to `set_verdict` directly — the one
        place every route meets.
        """
        did = self.current_detection_id()
        if did is None:
            return
        if verdict is None:
            self.set_verdict(did, None)
            return
        # Preserve an already-picked class when switching to/among verdicts.
        cls = self._class_combo.currentData() if verdict == "confirmed" else None
        # Same for the reason, and only while it still applies: switching AWAY
        # from rejected must not carry "because: ground" onto a confirmation.
        reason = self._reason_combo.currentData() if verdict == "rejected" else None
        self.set_verdict(did, verdict, cls, rejection_reason=reason)

    def _on_verdict_button(self, verdict: str) -> None:
        """A verdict button was clicked. Clicking the SET verdict clears it, so
        a mis-click is undone with the same control that made it."""
        did = self.current_detection_id()
        current = (self._pending.get(did) or {}).get("verdict") if did else None
        self._apply_verdict(None if current == verdict else verdict)

    def _record_and_advance(self, verdict: "str | None") -> None:
        """The keyboard path: record, then move to the next item.

        Auto-advance is the whole point. Without it the operator re-targets the
        list by hand after every single verdict, which is what made a 300-item
        holdout pass ~1,350 precise pointer actions. With it the hand never
        leaves the keyboard.
        """
        if self.current_detection_id() is None:
            return
        self._apply_verdict(verdict)
        self._advance()

    def _reject_because_and_advance(self, reason: str) -> None:
        """The reason keys: reject the current item WITH `reason` in one
        keypress and move on. Goes through `set_verdict` like every other
        route, so the keypress is stamped, logged and carried the same way;
        on an item already rejected without a reason this is a refinement
        (a new decision, a new keypress), never a second reject."""
        did = self.current_detection_id()
        if did is None or reason not in REJECTION_REASONS:
            return
        self.set_verdict(did, "rejected", rejection_reason=reason)
        self._advance()

    def _on_item_since_key(self, detection_id: str, keyed: str) -> Optional[float]:
        """Seconds `detection_id` was the current row inside THIS keypress's
        window — since the previous keypress on this panel — and the start
        of the next window at `keyed`. The time the keyed row stays current
        after its key (nil under auto-advance) belongs to the next window.
        None, never 0.0, when any part could not be timed."""
        rows: dict[str, Optional[float]] = dict(self._since_key_dwell)
        current = self.current_detection_id()
        if current is not None and self._since_key_at:
            rows[current] = _add_seconds(rows.get(current, 0.0),
                                         _seconds_between(self._since_key_at, keyed))
        # A row with no time in the window is left out (auto-advance leaves the
        # keyed row current for 0 s): absent, never 0.
        self._last_window_rows_s = {r: round(s, 3) for r, s in rows.items()
                                    if s is not None and round(s, 3) > 0}   # a 0.2 ms gap rounds to 0: out
        total = rows.get(detection_id, 0.0) if detection_id == current else self._since_key_dwell.get(detection_id, 0.0)
        self._since_key_dwell = {}
        if self._current_shown_at:
            self._since_key_at = keyed
        return None if total is None else round(total, 3)

    def _advance(self) -> None:
        nxt = self._current + 1 if self._current is not None else 0
        if 0 <= nxt < len(self._items):
            self._items_list.setCurrentRow(nxt)
        # Focus belongs to the list so the arrow keys keep working, whether or
        # not there was a next item to move to.
        self._items_list.setFocus()

    def _class_signature(self, slug: "str | None") -> str:
        """The chosen class's shape test, from the class config.

        ⛔ READ FROM THE CONFIG, never restated here. The criterion lives with
        the class that carries the derate; a second copy in the UI is how the
        reviewer and the pricing come to disagree.
        """
        if not slug:
            return ""
        try:
            from tnv.screening import _load_class_config

            cfg = (_load_class_config() or {}).get(slug) or {}
            return str(cfg.get("signature") or "")
        except Exception:  # noqa: BLE001 - a hint, never load-bearing
            logger.debug("class signature unavailable for %s", slug,
                         exc_info=True)
            return ""

    def _refresh_signature(self) -> None:
        text = self._class_signature(self._class_combo.currentData())
        self._signature_label.setText(text)
        self._signature_label.setVisible(bool(text))

    def _on_class_changed(self, _index: int) -> None:
        self._refresh_signature()
        did = self.current_detection_id()
        if did is None:
            return
        rec = self._pending.get(did)
        if not rec or rec.get("verdict") != "confirmed":
            return  # class only applies to a confirmed defect
        self.set_verdict(did, "confirmed", self._class_combo.currentData())

    def _set_detail_enabled(self, enabled: bool) -> None:
        for btn in self._verdict_buttons.values():
            btn.setEnabled(enabled)
        # class combo is further gated on verdict == confirmed in _load_detail
        self._class_combo.setEnabled(False)
        # ...and the reason combo on verdict == rejected, same place.
        self._reason_combo.setEnabled(False)
