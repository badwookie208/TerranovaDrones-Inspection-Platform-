from __future__ import annotations

"""Shared placeholder builder for the five screens shipped empty in PR #1.

Each screen module in PR #1 calls :func:`build_placeholder` with a title
and a "lands in PR #N" caption. Replacing a placeholder with the real
implementation is a one-file change: rewrite the screen module, delete
its import of :func:`build_placeholder`, and PR #1's main_window
factory table picks up the new widget unchanged.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


def build_placeholder(title: str, caption: str) -> QWidget:
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.setSpacing(12)

    title_label = QLabel(title, widget)
    title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_font = title_label.font()
    title_font.setPointSize(20)
    title_font.setBold(True)
    title_label.setFont(title_font)

    caption_label = QLabel(caption, widget)
    caption_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    caption_label.setWordWrap(True)
    caption_label.setMaximumWidth(480)

    layout.addWidget(title_label)
    layout.addWidget(caption_label)
    return widget
