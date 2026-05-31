from __future__ import annotations

"""Fixtures for the operator-HMI tests.

Forces ``QT_QPA_PLATFORM=offscreen`` before any PySide6 import so the
suite runs identically under the CI Windows runner and on a developer
laptop without a display. CI also sets the env var on the pytest step
as belt-and-braces, but the assignment here makes ``pytest tests/operator``
work locally without environment setup.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
