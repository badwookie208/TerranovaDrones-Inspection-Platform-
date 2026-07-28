"""OS-trust-store TLS verification (`tnv._tls`).

Python verifies TLS against a bundled CA list, not the OS trust store, so a
machine running TLS-inspecting antivirus or a corporate proxy fails every
HTTPS call from `tnv` while every browser on that machine works.

Found on the operator workstation 2026-07-28 while verifying the ADR-0033
edge->cloud wire: Norton's "Web/Mail Shield" re-signs all TLS with a root
OpenSSL 3.0 rejects outright (`Basic Constraints of CA cert not marked
critical`). Because `ship()` treats a cloud-publish failure as non-fatal, the
symptom was a deliverable that shipped "successfully" while the SaaS never
received the inspection.

These tests pin the never-raises contract and the wiring at both entry
points. They do NOT open a socket.
"""
from __future__ import annotations

import builtins

import pytest

from tnv import _tls


@pytest.fixture(autouse=True)
def _reset_memo(monkeypatch):
    """`enable_os_trust_store` memoises; each test needs a clean slate."""
    monkeypatch.setattr(_tls, "_enabled", None)


def test_enables_when_truststore_is_available(monkeypatch):
    calls: list[bool] = []

    class _FakeTruststore:
        @staticmethod
        def inject_into_ssl():
            calls.append(True)

    monkeypatch.setitem(__import__("sys").modules, "truststore", _FakeTruststore)

    assert _tls.enable_os_trust_store() is True
    assert calls == [True], "inject_into_ssl must actually be called"


def test_is_memoised_so_repeated_entry_points_inject_once(monkeypatch):
    calls: list[bool] = []

    class _FakeTruststore:
        @staticmethod
        def inject_into_ssl():
            calls.append(True)

    monkeypatch.setitem(__import__("sys").modules, "truststore", _FakeTruststore)

    _tls.enable_os_trust_store()
    _tls.enable_os_trust_store()
    _tls.enable_os_trust_store()

    assert calls == [True], "must inject once even if several entry points call it"


def test_missing_truststore_degrades_to_the_status_quo(monkeypatch):
    """No truststore installed -> Python keeps its bundled CA list.

    That is exactly the behaviour that existed before this module, so the
    worst case is the status quo, never a new failure.
    """
    real_import = builtins.__import__

    def _no_truststore(name, *args, **kwargs):
        if name == "truststore":
            raise ImportError("no truststore here")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_truststore)

    assert _tls.enable_os_trust_store() is False  # must not raise


def test_injection_failure_never_raises(monkeypatch):
    """A platform where injection blows up must not stop the CLI/GUI booting."""
    class _ExplodingTruststore:
        @staticmethod
        def inject_into_ssl():
            raise RuntimeError("unsupported platform")

    monkeypatch.setitem(__import__("sys").modules, "truststore", _ExplodingTruststore)

    assert _tls.enable_os_trust_store() is False  # must not raise


# --- wiring: both operator-facing entry points must enable it --------------


def test_cli_entry_point_enables_the_trust_store(monkeypatch):
    """`tnv <subcommand>` must inject before any delegate can hit the network."""
    from tnv import _top_launcher as launcher

    called: list[str] = []
    monkeypatch.setattr(
        _tls, "enable_os_trust_store", lambda: called.append("cli") or True
    )
    monkeypatch.setattr(launcher, "_resolve_delegate", lambda name: lambda: 0)

    launcher.cli(["detect", "sites/foo"])

    assert called == ["cli"], "tnv CLI entry did not enable the OS trust store"


def test_gui_entry_point_enables_the_trust_store(monkeypatch):
    """The GUI is the canonical operator surface (Strategic Priority #2), so
    it must not depend on the CLI having been run first."""
    pytest.importorskip("PySide6")
    from terranova_operator import app as operator_app

    called: list[str] = []
    monkeypatch.setattr(
        _tls, "enable_os_trust_store", lambda: called.append("gui") or True
    )

    class _FakeApp:
        def exec(self):
            return 0

    monkeypatch.setattr(operator_app, "build_app", lambda argv: _FakeApp())
    monkeypatch.setattr(
        operator_app, "build_main_window", lambda app: type("W", (), {"show": lambda s: None})()
    )

    assert operator_app.run([]) == 0
    assert called == ["gui"], "operator GUI entry did not enable the OS trust store"
