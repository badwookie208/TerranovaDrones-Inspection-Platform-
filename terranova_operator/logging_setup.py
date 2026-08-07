"""Give the operator app somewhere to log — it had nowhere.

🔴 THE BUG THIS FIXES. Nothing in `terranova_operator/` ever called
``logging.basicConfig`` (or added a handler, or read a logging config). The root
logger therefore had no handlers at all, and the shipped entry point is
``bin/launch_operator.pyw`` under **pythonw.exe**, where ``sys.stderr`` and
``sys.stdout`` are ``None``. So every ``logger.debug/info/warning/exception`` call in
the GUI — and in ``tnv/`` when driven by the GUI — wrote to nothing.

That is not a cosmetic gap. This codebase deliberately uses "best-effort, but we log
it" as its safety pattern in dozens of handlers:

    except Exception:
        logger.warning("...", exc_info=True)   # <- went nowhere, in production

Every one of those was `except: pass` on the shipped path. Qt swallows exceptions
raised inside slots on top of that, so a broken handler produced no dialog, no console
output, and no file. It is the reason a batch of real defects — a dead button, a
server that reported "listening" without binding, an intake that silently zeroed
measured radiometry — survived review, a green suite, and live use.

Design notes, each load-bearing:

* **A FILE handler, always.** Under pythonw a stream handler is worse than useless:
  ``logging.StreamHandler()`` defaults to ``sys.stderr``, which is ``None``, and
  emitting to it raises inside the logging machinery.
* **Rotating**, so an operator who never clears it cannot fill a field laptop's disk
  mid-flight.
* **Never raises.** Setup failure must not stop the app from starting — an operator in
  a truck cannot act on "logging could not initialise". It degrades to no logging,
  which is exactly today's behaviour, so this can only improve matters.
* **Idempotent.** Called twice (tests, a re-entrant launcher) it must not double every
  line.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path

#: Beside `error_presenter.ERROR_LOG_PATH`, which already owns this directory.
LOG_DIR = Path.home() / ".terranova"
LOG_PATH = LOG_DIR / "operator.log"

#: 2 MB x 3 keeps a few sessions of history without ever being something an operator
#: has to think about.
MAX_BYTES = 2 * 1024 * 1024
BACKUP_COUNT = 3

#: Marks our handler so a second call can recognise its own work.
_HANDLER_NAME = "terranova-operator-file"

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s %(message)s"


def configure_logging(level: int | None = None) -> Path | None:
    """Attach a rotating file handler to the root logger. Returns the path, or None.

    ``level`` defaults to INFO, or DEBUG when ``TNV_OPERATOR_DEBUG`` is set — the
    escape hatch for "reproduce it on my machine with everything on".

    Returns ``None`` when logging could not be set up, so a caller may mention it;
    never raises.
    """
    if level is None:
        level = logging.DEBUG if os.environ.get("TNV_OPERATOR_DEBUG") else logging.INFO

    root = logging.getLogger()
    for existing in root.handlers:
        if getattr(existing, "name", None) == _HANDLER_NAME:
            # Already configured. Honour a level change, add nothing.
            root.setLevel(level)
            existing.setLevel(level)
            return Path(getattr(existing, "baseFilename", LOG_PATH))

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            LOG_PATH, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT,
            encoding="utf-8", delay=False,
        )
    except OSError:
        # Read-only home, permissions, a full disk. The app still starts.
        return None

    handler.name = _HANDLER_NAME
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(handler)
    root.setLevel(min(root.level or level, level) if root.level else level)
    return LOG_PATH


def install_qt_exception_logging() -> None:
    """Route unhandled exceptions to the log instead of nowhere.

    ⚠️ Qt swallows exceptions raised inside slots: PySide6 prints the traceback to
    ``sys.stderr`` and continues. Under pythonw that stream is ``None``, so a slot
    that raises is COMPLETELY invisible — the button appears to do nothing and there
    is no trace of why.

    Installing ``sys.excepthook`` catches what Python routes through it. Never raises;
    a failure here just leaves the previous behaviour.
    """
    import sys

    logger = logging.getLogger("terranova_operator.unhandled")
    previous = sys.excepthook

    def _hook(exc_type, exc, tb):  # pragma: no cover - exercised via the unit test
        try:
            logger.error("unhandled exception", exc_info=(exc_type, exc, tb))
        except Exception:
            pass
        try:
            previous(exc_type, exc, tb)
        except Exception:
            pass

    try:
        sys.excepthook = _hook
    except Exception:
        pass
