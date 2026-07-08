from __future__ import annotations

"""Fixtures for the operator-HMI tests.

Forces ``QT_QPA_PLATFORM=offscreen`` before any PySide6 import so the
suite runs identically under the CI Windows runner and on a developer
laptop without a display. CI also sets the env var on the pytest step
as belt-and-braces, but the assignment here makes ``pytest tests/operator``
work locally without environment setup.

Also pins ``MPLBACKEND=Agg`` (hypothesis #3 for the operator-shard
CI flake, 2026-06-27 evening). Removes the qtagg backend from
matplotlib's discovery chain so its atexit handler can't race with
QApplication destruction at process exit. The AcquisitionPanel
still uses ``FigureCanvasQTAgg`` (explicit class instantiation;
backend choice doesn't gate it), but setting ``MPLBACKEND=Agg``
ensures pyplot + backend-discovery code paths use the non-Qt
backend. Compounds with #1 (drain windows + figures + GC; PR #212)
and #2 (explicit shiboken6.delete on the QApplication; PR #222).

Synthetic repo fixtures
-----------------------

:func:`make_synthetic_customer` and :func:`make_synthetic_site` build
minimal TOML files matching the schemas in ``customers/_template/``
and ``sites/*/site.toml`` so tests don't depend on the real on-disk
data (which evolves between PRs).
"""

import os
import textwrap
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Hypothesis #3 of the operator-shard CI flake. Must be set BEFORE
# any matplotlib import in the test path — once matplotlib has
# resolved its backend, the env var is no longer consulted.
# `setdefault` so a deliberate dev override (e.g., debugging the
# embedded chart visually) still wins.
os.environ.setdefault("MPLBACKEND", "Agg")


# Module-level backstop: workers that refuse to join within the timeout
# are parked here permanently so their Python wrapper is never released.
# Destroying a QThread wrapper whose C++ thread is still running is the
# exact crash we're preventing — a leaked reference is strictly safer
# than std::terminate. In practice this stays empty; it only catches a
# genuinely hung worker (a real bug, which then surfaces as a hang, not
# a silent exit-1).
_UNJOINED_WORKERS: list = []


@pytest.fixture(autouse=True)
def _join_started_workers(monkeypatch):
    """Join every ``PipelineWorker`` QThread started in a test BEFORE its
    Python wrapper can be garbage-collected — the actual source fix for
    the operator-shard flake.

    Signature of the flake: the whole suite PASSES, then a bare
    ``Process completed with exit code 1`` fires with no traceback and no
    faulthandler dump. That is Qt's ``QThread: Destroyed while thread is
    still running`` → ``std::terminate()``. It happens because
    ``PipelineWorker.run`` emits its terminal signal
    (``finished_work`` / ``failed`` / ``cancelled``) one line *before*
    ``run()`` returns. A test does ``with qtbot.waitSignal(...):
    worker.start()``, the wait unblocks the instant the signal arrives,
    the test asserts and returns — and the function-local ``worker``
    refcount hits zero and CPython destroys the wrapper *synchronously at
    function return*, while the C++ thread is still unwinding
    (``isRunning()`` still True).

    Why the existing teardown chasers (``_qt_resource_cleanup`` below and
    ``pytest_sessionfinish``) never closed it: the wrapper is destroyed at
    function-return, which is BEFORE any fixture/session teardown runs, so
    by the time they walk gc for orphan threads the object — and the crash
    — is already gone. The only place to intervene is to stop the wrapper
    from being released while the thread runs.

    This fixture wraps ``PipelineWorker.start`` to register each started
    instance in a fixture-owned list (a strong ref that outlives the test
    frame, so no synchronous destruction at return), then ``wait()``s each
    at teardown. After ``wait()`` returns, ``run()`` has returned and the
    thread has terminated, so releasing the wrapper is safe.

    Inert for the sync-start worker suites (``test_process_worker.py`` /
    ``test_ship_worker.py``): those monkeypatch the *subclass* ``start`` to
    ``QTimer.singleShot(0, self.run)``, which wins over this base-class
    patch by MRO and spawns no thread — nothing to track or join.
    """
    try:
        from terranova_operator.workers.base import PipelineWorker
    except ImportError:  # pragma: no cover — no-op without the operator pkg
        yield
        return

    started: list = []
    orig_start = PipelineWorker.start

    def _tracked_start(self, *args, **kwargs):
        started.append(self)
        return orig_start(self, *args, **kwargs)

    monkeypatch.setattr(PipelineWorker, "start", _tracked_start)

    yield

    for worker in started:
        try:
            if worker.isRunning() and not worker.wait(5000):
                # Genuinely stuck — park it so we never destroy a running
                # QThread. Surfaces as a leak, not a process abort.
                _UNJOINED_WORKERS.append(worker)
        except RuntimeError:
            # C++ side already gone (e.g. deleteLater ran) — nothing to join.
            continue
    started.clear()


@pytest.fixture(autouse=True)
def _qt_resource_cleanup():
    """Bound Qt resource accumulation across the operator suite.

    The CI Windows runner crashes the pytest process around test N
    (no traceback, no FAILED marker) when Qt resource handles leak
    across many tests. Four things were observed to accumulate:

    1. ``QThread`` instances from :class:`PipelineWorker` tests that
       return as soon as the worker's first relevant signal arrives,
       leaving the C++ thread still terminating. (PR #35.)
    2. Top-level dialogs constructed in tests but never explicitly
       closed (PR #41 customer-delete tests construct
       ``CustomerFormDialog`` via ``_open_*_dialog`` and let it fall
       out of scope).
    3. ``deleteLater`` calls that don't execute until the event loop
       processes pending events.
    4. Matplotlib ``Figure`` instances embedded via
       :class:`FigureCanvasQTAgg` (PR #44 acquisition panel). They are
       not top-level windows so ``closeAllWindows`` does not catch
       them; matplotlib holds a global registry that has to be
       explicitly cleared with ``pyplot.close("all")``.

    Walking the application's children at teardown and waiting on
    threads + closing windows + processing events + closing matplotlib
    figures bounds the live handle backlog to at most one per test
    regardless of how the test wired its Qt objects.
    """
    yield

    try:
        from PySide6.QtCore import QThread
        from PySide6.QtWidgets import QApplication
    except ImportError:  # pragma: no cover — fixture is no-op without Qt
        return

    app = QApplication.instance()
    if app is None:
        return

    # Walk Qt's child tree first — covers parented workers.
    threads: list[QThread] = list(app.findChildren(QThread))

    # Then walk Python's gc to catch *unparented* QThreads. The PR #35
    # fixture only handled parented workers; tests/operator/test_workers.py
    # constructs PipelineWorker subclasses with no parent argument, so
    # ``findChildren(QThread)`` does NOT see them. After ~200 such tests
    # the orphan C++ thread shells exhaust Windows handles and the runner
    # aborts at ~20% with no traceback (diagnosed via PR #60).
    #
    # Filter by ``type(obj) in qthread_classes`` (a flat set built from
    # ``QThread.__subclasses__()`` recursively) instead of
    # ``isinstance(obj, QThread)``. isinstance walks ``__mro__`` on each
    # candidate and was triggering torch's deprecation-warning shim on
    # ``torch.distributed.reduce_op`` for ~every object in gc. type()
    # is a single lookup; set membership is O(1).
    import gc

    qthread_classes: set[type] = set()

    def _collect(cls: type) -> None:
        qthread_classes.add(cls)
        for sub in cls.__subclasses__():
            _collect(sub)

    _collect(QThread)

    seen_ids = {id(t) for t in threads}
    for obj in gc.get_objects():
        if type(obj) in qthread_classes and id(obj) not in seen_ids:
            threads.append(obj)
            seen_ids.add(id(obj))

    for thread in threads:
        try:
            if thread.isRunning():
                thread.wait(2000)
        except RuntimeError:
            # C++ object already deleted by deleteLater — nothing to wait on.
            continue

    # Close any top-level dialogs / windows the test left open.
    try:
        app.closeAllWindows()
    except RuntimeError:
        pass

    # Release matplotlib figures created directly via the
    # ``Figure(...)`` constructor (what AcquisitionPanel does, since
    # it embeds a canvas in a Qt layout rather than using pyplot).
    # These are NOT in pyplot's global Gcf manager — they have to be
    # cleared by walking the live FigureCanvasQTAgg widgets +
    # calling ``figure.clear()`` + ``deleteLater``. Skipping this is
    # the leak that crashed PR #47's CI around test 152.
    #
    # No pyplot.close("all") here — hypothesis #4a of the operator-
    # shard CI flake (2026-06-27 evening): pyplot was previously
    # imported here as a defensive close for tests that USED pyplot
    # directly (none today). Importing pyplot registers its atexit
    # handler regardless of Gcf contents; the goal is to keep
    # pyplot OUT of the operator test path's import chain entirely
    # so no matplotlib-side atexit ever fires. With MPLBACKEND=Agg
    # already pinned (hypothesis #3) the Agg backend's atexit would
    # be benign anyway, but the absent import is cleaner. A future
    # test that uses pyplot.figure() must clean up after itself
    # (the global close-all here was a hidden assumption that's
    # better made explicit at the test site).
    try:
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

        for canvas in list(app.findChildren(FigureCanvasQTAgg)):
            try:
                canvas.figure.clear()
                canvas.deleteLater()
            except RuntimeError:
                continue
    except ImportError:  # pragma: no cover
        pass

    # Flush deleteLater queues so the C++ objects actually get destroyed
    # before the next test starts adding its own.
    try:
        app.processEvents()
    except RuntimeError:
        pass

    # When this test left a live QThread behind, force a Python GC pass
    # so the Python wrapper + qtbot signal-connection objects (which
    # hold references back to the worker via their slot closures) drop
    # their refcounts and the C++ thread shell actually frees. Without
    # this, PR #61's gc.get_objects() walk SAW the orphan thread and
    # waited on it but the C++ object stayed alive because Python still
    # held the wrapper — the CI runner aborted mid-test on
    # test_process_worker.py::test_unknown_vertical_emits_failed_value_
    # error around 19%. Gating on ``had_threads`` keeps the common case
    # (most tests have no live QThread at teardown) free of the gc cost
    # — full suite went 17s → 33s when we collected unconditionally.
    #
    # PR #72: drop the local ``threads`` + ``seen_ids`` references
    # BEFORE ``gc.collect()``. The PR #62 version of this gating left
    # ``threads`` (a list of refs to every QThread the fixture found)
    # alive in this function's frame — so gc.collect() couldn't free
    # the Python wrappers, the C++ thread shells stayed open, and the
    # ``test_solar_worker_runs_all_three_stages`` flake kept firing
    # ~1-in-8 PRs even after the matrix shard. Dropping the refs
    # before collect() lets gc actually release them; the trailing
    # processEvents() drains any deleteLater scheduled by the C++
    # destructors as a result.
    had_threads = bool(threads)
    threads.clear()
    seen_ids.clear()
    if had_threads:
        gc.collect()
        try:
            app.processEvents()
        except RuntimeError:
            pass


def _write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(contents).lstrip(), encoding="utf-8")


def make_synthetic_customer(
    repo_root: Path,
    slug: str,
    *,
    legal_name: str = "Synthetic Holdings",
    trade_name: str = "",
    total_sites: int = 0,
    total_capacity_mw: float = 100.0,
    inspection_cadence: str = "annual",
    date_onboarded: str = "2026-01-01",
    delivery_sla_hours: int = 48,
) -> Path:
    customer_dir = repo_root / "customers" / slug
    _write(
        customer_dir / "customer.toml",
        f"""
        [identity]
        legal_name     = "{legal_name}"
        trade_name     = "{trade_name}"
        slug           = "{slug}"
        naics          = "221114"
        date_onboarded = "{date_onboarded}"
        nda_on_file    = false

        [portfolio]
        total_sites        = {total_sites}
        total_capacity_mw  = {total_capacity_mw}
        inspection_cadence = "{inspection_cadence}"

        [delivery]
        delivery_sla_hours = {delivery_sla_hours}
        """,
    )
    return customer_dir


def make_synthetic_site(
    repo_root: Path,
    folder: str,
    *,
    name: str,
    customer_slug: str,
    customer_name: str = "",
    flight_date: str = "2026-03-15",
    capacity_mw: float = 50.0,
    location: str = "Test Basin, TX",
    aircraft: str = "M3T",
) -> Path:
    site_dir = repo_root / "sites" / folder
    slug_line = f'slug = "{customer_slug}"\n' if customer_slug else ""
    _write(
        site_dir / "site.toml",
        f"""
        [site]
        name        = "{name}"
        short_id    = "{folder}"
        capacity_mw = {capacity_mw}
        location    = "{location}"

        [customer]
        {slug_line}name = "{customer_name or customer_slug}"

        [flight]
        date     = "{flight_date}"
        aircraft = "{aircraft}"
        """,
    )
    return site_dir


def attach_analysis(
    site_dir: Path,
    *,
    anomaly_count: int = 12,
    high_severity_count: int = 3,
    annual_revenue_loss_usd: float = 5000.0,
    affected_kw: float = 8.5,
) -> Path:
    """Attach analysis/summary.json — bumps the site to >= post-analysis."""
    summary_path = site_dir / "analysis" / "summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    import json
    summary_path.write_text(
        json.dumps(
            {
                "anomaly_count": anomaly_count,
                "high_severity_count": high_severity_count,
                "annual_revenue_loss_usd": annual_revenue_loss_usd,
                "affected_kw": affected_kw,
            }
        ),
        encoding="utf-8",
    )
    return summary_path


def attach_deliverable_pdf(site_dir: Path, *, name: str = "synthetic") -> Path:
    """Attach deliverable/*-inspection-report.pdf — bumps to delivered."""
    pdf_path = site_dir / "deliverable" / f"{name}-inspection-report.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(b"%PDF-1.4\n%test\n")
    return pdf_path


def attach_anomalies(
    site_dir: Path, anomalies: list[dict] | None = None
) -> Path:
    """Attach analysis/anomalies.json with a default mix of priorities."""
    import json

    if anomalies is None:
        anomalies = [
            {
                "id": "A001",
                "lat": 31.5,
                "lon": -103.5,
                "delta_t_c": 18.4,
                "class_slug": "bypass_diode",
                "class_name": "Bypass Diode Failure",
                "severity": "High",
                "confidence": 0.88,
                "recommended_action": "Replace bypass diode",
                "production_derate": 0.33,
                "address": "INV-03/STR-12/MOD-08",
                "kw_affected": 0.18,
                "annual_loss_usd": 320.0,
                "priority": "P0",
            },
            {
                "id": "A002",
                "lat": 31.51,
                "lon": -103.51,
                "delta_t_c": 9.2,
                "class_slug": "pid",
                "class_name": "Potential-Induced Degradation",
                "severity": "Medium-High",
                "confidence": 0.71,
                "recommended_action": "Schedule re-inspection in 90d",
                "production_derate": 0.12,
                "address": "INV-04/STR-02/MOD-22",
                "kw_affected": 0.066,
                "annual_loss_usd": 120.0,
                "priority": "P1",
            },
            {
                "id": "A003",
                "lat": 31.52,
                "lon": -103.52,
                "delta_t_c": 4.1,
                "class_slug": "soiling",
                "class_name": "Soiling / Bird Droppings",
                "severity": "Low",
                "confidence": 0.62,
                "recommended_action": "Cleaning crew dispatch",
                "production_derate": 0.02,
                "address": "INV-01/STR-08/MOD-04",
                "kw_affected": 0.011,
                "annual_loss_usd": 18.0,
                "priority": "P3",
            },
        ]
    path = site_dir / "analysis" / "anomalies.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(anomalies), encoding="utf-8")
    return path


@pytest.fixture
def synthetic_repo(tmp_path: Path) -> Path:
    """A tmp_path repo with two customers and a mix of associated / orphan sites."""
    make_synthetic_customer(
        tmp_path, "acme", trade_name="Acme Energy", total_capacity_mw=850
    )
    make_synthetic_customer(tmp_path, "permian", legal_name="Orsted", total_capacity_mw=120)
    # _template should be ignored.
    make_synthetic_customer(tmp_path, "_template")

    make_synthetic_site(
        tmp_path, "acme-east-2026-03-15", name="Acme East", customer_slug="acme",
        flight_date="2026-03-15",
    )
    make_synthetic_site(
        tmp_path, "acme-west-2026-04-20", name="Acme West", customer_slug="acme",
        flight_date="2026-04-20",
    )
    make_synthetic_site(
        tmp_path, "permian-1-2026-05-01", name="Permian 1", customer_slug="permian",
        flight_date="2026-05-01",
    )
    # Orphan: slug points at a customer that doesn't exist.
    make_synthetic_site(
        tmp_path, "ghost-2026-05-22", name="Ghost", customer_slug="terranova-demo",
        flight_date="2026-05-22",
    )
    # Orphan: empty slug.
    make_synthetic_site(
        tmp_path, "example-methane-2026-05-20", name="Example Methane", customer_slug="",
        flight_date="2026-05-20",
    )
    return tmp_path


# ---------------------------------------------------------------------------
# Session-end Qt shutdown.
#
# Operator-shard CI hit ~5 flakes in the 2026-06-24 session with a
# distinct signature from the historical mid-suite resource leak
# (PRs #55, #61/#62/#72): all tests PASS through 99%, then
# `Process completed with exit code 1` fires <20 ms later, with no
# pytest session summary printed and no faulthandler dump (despite
# `PYTHONFAULTHANDLER=1`). That means pytest itself dies between
# "last test passed" and "render the summary" — almost certainly
# PySide6's QApplication destructor racing with Python's atexit
# handlers (matplotlib's qtagg backend, threading._shutdown, etc).
#
# `pytest_sessionfinish` runs INSIDE pytest's lifecycle, after all
# tests complete but BEFORE pytest's own atexit shutdown. Cleaning
# up Qt here is the predictable spot; whatever Qt's C++ side throws
# becomes a controlled exception we swallow rather than the
# wild-card "exit code 1" GitHub Actions surfaces.
#
# Hypothesis #1 (PR #212; 2026-06-26; INVALIDATED 2026-06-27 when
# the same flake signature recurred on PR #221's first attempt):
# closing windows + matplotlib figures + GC + processEvents was
# insufficient — the QApplication Python wrapper still survived
# until interpreter shutdown, racing with atexit handlers.
#
# Hypothesis #2 (this iteration; 2026-06-27 evening): explicitly
# destroy the QApplication via shiboken6 at the END of our hook,
# AFTER all the early cleanup. After shiboken6.delete(app):
#   - The C++ QApplication object is destroyed NOW under pytest's
#     control rather than during atexit
#   - The Python wrapper is invalidated (any further access raises
#     RuntimeError "Internal C++ object already deleted")
#   - Subsequent atexit handlers find no live QApplication +
#     either no-op or get a clean exception
#
# If this hypothesis is ALSO insufficient, the next-likely path is
# `os._exit(exitstatus)` in pytest_unconfigure — nuclear option
# that skips atexit entirely. But that suppresses pytest's summary
# line which is exactly the flake signature we're trying to fix.
# Better to keep iterating on the lifecycle than to mask it.
# ---------------------------------------------------------------------------


def pytest_sessionfinish(session, exitstatus):  # type: ignore[unused-argument]
    """Drain + destroy QApplication while pytest is still in control.

    Idempotent: safe to call when no QApplication exists (e.g. a dev
    laptop running a subset of tests that never imported Qt).
    """
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return

    app = QApplication.instance()
    if app is None:
        return

    # Close any leftover top-level widgets so closeEvent finalizers run.
    try:
        app.closeAllWindows()
    except RuntimeError:
        pass

    # Drain any pending deleteLater queued by closeAllWindows.
    try:
        app.processEvents()
    except RuntimeError:
        pass

    # Hypothesis #4a (2026-06-27 evening): no pyplot.close("all")
    # here. Same reasoning as the per-test fixture above — pyplot is
    # not imported anywhere in the operator test path now that this
    # call is gone, so its atexit handler never gets a chance to
    # register. The defensive close ran against an empty Gcf anyway
    # because no test uses pyplot.figure() directly. The per-test
    # FigureCanvasQTAgg widget walk above remains the actual matplotlib
    # cleanup mechanism for AcquisitionPanel-style direct-Figure use.

    # Force Python GC so wrapper objects holding C++ Qt references drop
    # their refcounts. The C++ destructors then run on the next event-
    # loop spin (processEvents below) under pytest's control, not during
    # interpreter shutdown.
    import gc
    gc.collect()

    try:
        app.processEvents()
    except RuntimeError:
        pass

    # Final pass so any deleteLater queued by the GC-triggered
    # destructors also runs while the QApplication still exists.
    try:
        app.processEvents()
    except RuntimeError:
        pass

    # Hypothesis #2 (2026-06-27 evening): explicit QApplication
    # destruction via shiboken6. Signal the event loop to exit,
    # drain whatever quit() queues, then force-destroy the C++
    # object NOW. After shiboken6.delete(app) returns, the Python
    # wrapper is invalidated — don't touch `app` again.
    try:
        app.quit()
    except RuntimeError:
        pass

    try:
        app.processEvents()
    except RuntimeError:
        pass

    try:
        import shiboken6
        if shiboken6.isValid(app):
            shiboken6.delete(app)
    except ImportError:  # pragma: no cover — PySide6 always ships shiboken6
        pass
    except Exception:  # pragma: no cover — best-effort; never block teardown
        pass

    # Final GC pass after the QApplication is gone — releases the
    # Python wrappers whose C++ counterparts just got destroyed.
    gc.collect()
