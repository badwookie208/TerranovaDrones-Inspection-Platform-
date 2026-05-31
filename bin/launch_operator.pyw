"""Desktop entry point for the Terranova Operator HMI.

Launching this .pyw with the repo venv's pythonw.exe opens the operator
GUI without a console window. The same bootstrap is exercised by
``python -m terranova_operator`` from a terminal and by the pytest-qt
smoke test under :mod:`tests.operator.test_app_boot`.
"""

import sys
from pathlib import Path

# bin/ is one level below the repo root; ensure imports resolve when this
# script is double-clicked rather than launched via the venv's entry-point.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from terranova_operator.app import run

if __name__ == "__main__":
    sys.exit(run(sys.argv))
