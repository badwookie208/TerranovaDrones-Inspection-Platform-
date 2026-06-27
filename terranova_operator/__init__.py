"""Terranova Operator — PySide6 desktop HMI for the office operator.

This package is the GUI shell that operates over the tested ``tnv/`` core.
It is intentionally separated from ``tnv/`` so the pipeline package stays a
pure-logic library with no Qt dependency: ``tnv/`` continues to import-clean
under the existing pytest job, and ``terranova_operator`` runs under a
separate pytest path that depends on Qt + pytest-qt.

Architecture in one paragraph
-----------------------------

``terranova_operator.app`` builds a ``QApplication``; ``main_window`` builds a
single ``QMainWindow`` containing a left-side navigation rail and a
``QStackedWidget`` of six screens (customers, aircraft, sites, wizard,
dashboard, audit; the Aircraft screen joined 2026-06-27 as PR β of the
G7 aircraft-calibration-profile arc). Long pipeline jobs in later PRs will run on ``QThread`` workers
under ``terranova_operator.workers/`` and stream progress to the UI via Qt
signals; the workers import ``tnv/`` directly rather than shelling out, so
there is one source of truth for ingest / process logic and no subprocess
parsing overhead.

PR #1 ships the shell + placeholder screens only. Customers, sites,
dashboard, wizard, and audit fill in across PRs #2-#5 per the implementation
plan in the feat/terranova-hmi-shell PR description.
"""

from terranova_operator.__version__ import __version__

__all__ = ["__version__"]
