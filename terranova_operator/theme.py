from __future__ import annotations

"""Visual theme for the operator HMI.

Color palette derived from ``assets/terranova_logo.png`` — deep navy
text + brighter blue accent on near-white. The shared QSS stylesheet
gives the whole application a consistent identity without per-widget
styling code in screen modules; per-widget tweaks (priority pills,
audit severity bands) sit in their own modules and read the
constants below for harmonized colors.

Constants
---------

* ``NAVY``          — header bars, primary text, sidebar separator
* ``BLUE``          — buttons, focus outline, links
* ``BLUE_HOVER``    — button hover state
* ``LIGHT_SURFACE`` — main canvas background
* ``CARD``          — card / panel surface
* ``CARD_BORDER``   — card edge
* ``TEXT``          — body text
* ``TEXT_MUTED``    — secondary text, sub-labels
* ``SUCCESS``       — pass / OK badges (harmonized with the navy palette)
* ``WARNING``       — DUE 30d / Medium-priority badges
* ``DANGER``        — OVERDUE / P0 / critical errors

The :data:`PRIORITY_COLORS` dict and :func:`severity_color` helper
keep the HelioSight P0-P3 mapping (anomaly priority pills) wired to
the same palette as the rest of the chrome.
"""

from PySide6.QtGui import QColor

# ---------------------------------------------------------------------------
# Core palette
# ---------------------------------------------------------------------------

NAVY = "#1B2A4A"
NAVY_DARK = "#11203E"
BLUE = "#2E6FCB"
BLUE_HOVER = "#3D81DD"
BLUE_PRESSED = "#1F5BB3"
LIGHT_SURFACE = "#F5F8FD"
CARD = "#FFFFFF"
CARD_BORDER = "#D4DCEC"
TEXT = "#222B3B"
TEXT_MUTED = "#5C6577"
SUCCESS = "#3FA796"
WARNING = "#E8A33D"
DANGER = "#C04545"
DISABLED = "#A6AEBF"


# ---------------------------------------------------------------------------
# Anomaly priority pills — same hues as the chrome
# ---------------------------------------------------------------------------

PRIORITY_COLORS: dict[str, QColor] = {
    "P0": QColor(DANGER),
    "P1": QColor(WARNING),
    "P2": QColor("#E8C547"),
    "P3": QColor(SUCCESS),
}


SEVERITY_COLORS: dict[str, QColor] = {
    "critical": QColor(DANGER),
    "error":    QColor("#D77531"),
    "warning":  QColor(WARNING),
    "notice":   QColor("#E8EEF7"),
    "info":     QColor("#EEF1F7"),
}


def severity_color(severity: str) -> QColor | None:
    return SEVERITY_COLORS.get(severity)


def priority_color(priority: str) -> QColor | None:
    return PRIORITY_COLORS.get(priority)


# ---------------------------------------------------------------------------
# Stylesheet
# ---------------------------------------------------------------------------

_STYLESHEET = f"""
QWidget {{
    background-color: {LIGHT_SURFACE};
    color: {TEXT};
    font-family: "Segoe UI", "Inter", "Arial", sans-serif;
    font-size: 10pt;
}}

QMainWindow, QDialog {{
    background-color: {LIGHT_SURFACE};
}}

/* Left nav rail container — the vertical strip holding the rail +
   the branded logo plaque. Stays navy in the gap between the last
   nav entry and the plaque so the rail's colour reads cleanly. */
QWidget#navRailContainer {{
    background-color: {NAVY};
}}

/* Branded logo plaque pinned to the foot of the rail. The Terranova
   logo asset is navy text + drone silhouette on white; we host it
   on a white plaque so the navy-on-white composition reads cleanly
   against the navy rail above. */
QLabel#navRailLogo {{
    background-color: #FFFFFF;
    border-top: 1px solid {NAVY_DARK};
}}

/* Left nav rail on MainWindow */
QListWidget#navRail {{
    background-color: {NAVY};
    color: #DCE5F2;
    border: none;
    outline: 0;
    padding-top: 12px;
}}
QListWidget#navRail::item {{
    padding: 12px 18px;
    border-left: 3px solid transparent;
}}
QListWidget#navRail::item:hover {{
    background-color: {NAVY_DARK};
}}
QListWidget#navRail::item:selected {{
    background-color: {NAVY_DARK};
    color: #FFFFFF;
    border-left: 3px solid {BLUE};
}}

/* Intake screen sub-nav (lighter than the main rail) */
QListWidget#intakeSubNav {{
    background-color: {CARD};
    color: {TEXT};
    border: none;
    border-right: 1px solid {CARD_BORDER};
    outline: 0;
    padding-top: 8px;
}}
QListWidget#intakeSubNav::item {{
    padding: 10px 16px;
    border-left: 3px solid transparent;
}}
QListWidget#intakeSubNav::item:hover {{
    background-color: {LIGHT_SURFACE};
}}
QListWidget#intakeSubNav::item:selected {{
    background-color: {LIGHT_SURFACE};
    color: {NAVY};
    border-left: 3px solid {BLUE};
    font-weight: 600;
}}

QStatusBar {{
    background-color: {CARD};
    color: {TEXT_MUTED};
    border-top: 1px solid {CARD_BORDER};
}}

/* Buttons */
QPushButton {{
    background-color: {BLUE};
    color: #FFFFFF;
    border: 1px solid {BLUE};
    border-radius: 4px;
    padding: 6px 14px;
}}
QPushButton:hover {{
    background-color: {BLUE_HOVER};
    border-color: {BLUE_HOVER};
}}
QPushButton:pressed {{
    background-color: {BLUE_PRESSED};
    border-color: {BLUE_PRESSED};
}}
QPushButton:disabled {{
    background-color: {DISABLED};
    border-color: {DISABLED};
    color: #FFFFFF;
}}

/* Secondary buttons keep the chrome but with a transparent fill */
QPushButton[secondary="true"] {{
    background-color: transparent;
    color: {BLUE};
}}
QPushButton[secondary="true"]:hover {{
    background-color: rgba(46, 111, 203, 0.12);
}}

/* Inputs */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {CARD};
    border: 1px solid {CARD_BORDER};
    border-radius: 4px;
    padding: 4px 8px;
    selection-background-color: {BLUE};
    selection-color: #FFFFFF;
}}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus,
QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {BLUE};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}

/* Tables */
QTableView, QTableWidget, QListWidget {{
    background-color: {CARD};
    alternate-background-color: {LIGHT_SURFACE};
    border: 1px solid {CARD_BORDER};
    border-radius: 4px;
    gridline-color: {CARD_BORDER};
    selection-background-color: rgba(46, 111, 203, 0.18);
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background-color: {NAVY};
    color: #FFFFFF;
    padding: 6px 8px;
    border: 0;
    border-right: 1px solid {NAVY_DARK};
    font-weight: 600;
}}

/* Card surface helper — apply via objectName = "card" */
QWidget#card {{
    background-color: {CARD};
    border: 1px solid {CARD_BORDER};
    border-radius: 6px;
}}

/* Headers used in cards / panels */
QLabel#cardTitle {{
    color: {NAVY};
    font-size: 12pt;
    font-weight: 600;
    padding-bottom: 4px;
}}
QLabel#sectionHeader {{
    color: {NAVY};
    font-size: 14pt;
    font-weight: 700;
}}
QLabel#fieldLabel {{
    color: {TEXT_MUTED};
}}

/* Tab widget (used in customer form) */
QTabWidget::pane {{
    border: 1px solid {CARD_BORDER};
    background-color: {CARD};
    border-radius: 4px;
}}
QTabBar::tab {{
    background-color: {LIGHT_SURFACE};
    color: {TEXT_MUTED};
    padding: 6px 14px;
    border: 1px solid {CARD_BORDER};
    border-bottom: none;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
}}
QTabBar::tab:selected {{
    background-color: {CARD};
    color: {NAVY};
    font-weight: 600;
}}

/* Radio + checkbox */
QRadioButton, QCheckBox {{
    spacing: 8px;
}}

/* Field-tablet panel: troubleshooting hint shown below the URL/QR
   while the server is running. Muted so it sits under the operator's
   eye rather than competing with the URL. */
QLabel#fieldTabletLanHint {{
    color: {TEXT_MUTED};
    background-color: {LIGHT_SURFACE};
    border: 1px solid {CARD_BORDER};
    border-radius: 4px;
    padding: 8px 12px;
    font-size: 9pt;
}}
"""


def apply_palette(app) -> None:
    """Attach the platform-wide stylesheet to a ``QApplication``."""
    app.setStyleSheet(_STYLESHEET)


def stylesheet() -> str:
    return _STYLESHEET
