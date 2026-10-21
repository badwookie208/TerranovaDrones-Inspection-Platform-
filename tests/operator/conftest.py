from __future__ import annotations

"""Fixtures for the operator-HMI tests.

Forces ``QT_QPA_PLATFORM=offscreen`` before any PySide6 import so the
suite runs identically under the CI Windows runner and on a developer
laptop without a display. CI also sets the env var on the pytest step
as belt-and-braces, but the assignment here makes ``pytest tests/operator``
work locally without environment setup.

Also pins ``MPLBACKEND=Agg`` so the headless test environment uses
matplotlib's non-interactive backend. The AcquisitionPanel still uses
``FigureCanvasQTAgg`` explicitly (backend choice doesn't gate that), but
keeping the non-Qt backend out of pyplot + backend-discovery avoids
pulling an interactive backend into a display-less runner.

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
# Must be set BEFORE any matplotlib import in the test path — once
# matplotlib has resolved its backend, the env var is no longer
# consulted. `setdefault` so a deliberate dev override (e.g., debugging
# the embedded chart visually) still wins.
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

    Why a long line of teardown-based fixes (walking gc for orphan
    threads at fixture/session teardown) never closed it: the wrapper is
    destroyed at function-return, which is BEFORE any teardown runs, so by
    the time they look the object — and the crash — is already gone. The
    only place to intervene is to stop the wrapper from being released
    while the thread runs.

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
    """Release per-test Qt resources that would otherwise accumulate.

    Two things leak across the suite if not cleared each teardown:

    1. Top-level dialogs constructed in a test but never explicitly
       closed (e.g. PR #41's customer-delete tests build
       ``CustomerFormDialog`` via ``_open_*_dialog`` and let it fall out
       of scope). ``closeAllWindows()`` + a ``processEvents()`` spin to
       flush the resulting ``deleteLater`` queue clears them.
    2. Matplotlib ``Figure`` instances embedded via
       :class:`FigureCanvasQTAgg` (PR #44 acquisition panel). They are
       not top-level windows, so ``closeAllWindows`` misses them; each
       live canvas has to be cleared and ``deleteLater``'d explicitly.

    Worker QThreads used to be chased here too — walking gc for orphan
    threads and ``wait()``-ing them — but that always raced: the wrapper
    is refcount-collected at test-function return, before this teardown
    runs. ``_join_started_workers`` above now joins every started worker
    deterministically before its wrapper can drop, so no live thread ever
    survives to this point.
    """
    yield

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:  # pragma: no cover — fixture is no-op without Qt
        return

    app = QApplication.instance()
    if app is None:
        return

    # Close any top-level dialogs / windows the test left open.
    try:
        app.closeAllWindows()
    except RuntimeError:
        pass

    # Release matplotlib figures created directly via the ``Figure(...)``
    # constructor (AcquisitionPanel embeds a canvas in a Qt layout rather
    # than using pyplot, so these are NOT in pyplot's global Gcf manager
    # and ``closeAllWindows`` above does not catch them). Skipping this is
    # the leak that crashed PR #47's CI around test 152.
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

        [loss_model]
        module_w_dc = 405        # required since 2026-10-20 (tests append to [flight], so it stays last)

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
