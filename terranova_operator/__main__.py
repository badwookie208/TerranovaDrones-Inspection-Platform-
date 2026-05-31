from __future__ import annotations

"""``python -m terranova_operator`` entry point.

Kept thin so the same bootstrap path is exercised by the .pyw launcher,
the test suite, and ad-hoc CLI invocation. All real work lives in
:mod:`terranova_operator.app`.
"""

import sys

from terranova_operator.app import run


if __name__ == "__main__":
    sys.exit(run(sys.argv))
