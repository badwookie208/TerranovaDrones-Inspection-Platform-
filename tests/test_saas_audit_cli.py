"""Tests for ``tnv.saas_audit_cli`` — the operator CLI that queries
the SaaS backend's audit_log table.

The backend endpoint itself is covered by
``terranova/backend/tests/test_audit_log_endpoint.py``; this file
covers the CLI's argv parsing, HTTP request construction, error
handling, and output formatting via stubbed urlopen.
"""
from __future__ import annotations

import io
import json
import sys
from unittest.mock import MagicMock, patch

import pytest

from tnv import saas_audit_cli


@pytest.fixture(autouse=True)
def _set_token(monkeypatch):
    monkeypatch.setenv("TERRANOVA_API_TOKEN", "dev-admin@test.dev")
    monkeypatch.setenv("TERRANOVA_API_URL", "http://localhost:8000")


def _mk_response(payload):
    body = json.dumps(payload).encode("utf-8")
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=MagicMock(read=lambda: body))
    ctx.__exit__ = MagicMock(return_value=False)
    return ctx


def _capture_urlopen(payload):
    """Return (patch_target, captured_url_box) so tests can assert the URL."""
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        return _mk_response(payload)

    return fake_urlopen, captured


def test_bare_call_prints_picker(capsys):
    rc = saas_audit_cli.cli([])
    out = capsys.readouterr().out
    assert rc == 0
    assert "tnv saas-audit" in out
    assert "tail" in out
    assert "query" in out
    assert "show" in out


def test_missing_token_exits_with_helpful_message(monkeypatch, capsys):
    monkeypatch.delenv("TERRANOVA_API_TOKEN", raising=False)
    with pytest.raises(SystemExit) as exc:
        saas_audit_cli.cli(["tail"])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "TERRANOVA_API_TOKEN" in err


def test_tail_default_limit_50(capsys):
    fake_urlopen, captured = _capture_urlopen({"items": [], "total": 0, "limit": 50, "offset": 0})
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=fake_urlopen):
        rc = saas_audit_cli.cli(["tail"])
    assert rc == 0
    assert "limit=50" in captured["url"]
    assert captured["url"].startswith("http://localhost:8000/api/v1/audit-log")


def test_tail_custom_n_passes_through(capsys):
    fake_urlopen, captured = _capture_urlopen({"items": [], "total": 0, "limit": 10, "offset": 0})
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=fake_urlopen):
        rc = saas_audit_cli.cli(["tail", "--n", "10"])
    assert rc == 0
    assert "limit=10" in captured["url"]


def test_tail_sends_bearer_auth(capsys):
    fake_urlopen, captured = _capture_urlopen({"items": [], "total": 0, "limit": 50, "offset": 0})
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=fake_urlopen):
        saas_audit_cli.cli(["tail"])
    assert captured["headers"].get("Authorization") == "Bearer dev-admin@test.dev"


def test_query_passes_all_filter_params(capsys):
    fake_urlopen, captured = _capture_urlopen({"items": [], "total": 0, "limit": 50, "offset": 0})
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=fake_urlopen):
        saas_audit_cli.cli([
            "query",
            "--since", "2026-06-01T00:00:00Z",
            "--until", "2026-06-23T23:59:59Z",
            "--resource-type", "defect",
            "--action", "update",
        ])
    url = captured["url"]
    assert "since=2026" in url
    assert "until=2026" in url
    assert "resource_type=defect" in url
    assert "action=update" in url


def test_query_json_format_pretty_prints(capsys):
    fake_urlopen, _ = _capture_urlopen({
        "items": [{"id": 1, "method": "POST", "path": "/api/v1/sites"}],
        "total": 1, "limit": 50, "offset": 0,
    })
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=fake_urlopen):
        saas_audit_cli.cli(["query"])
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert parsed[0]["id"] == 1


def test_query_csv_format_writes_header_row(capsys):
    fake_urlopen, _ = _capture_urlopen({
        "items": [
            {"id": 1, "method": "POST", "path": "/api/v1/sites", "extra": {}},
            {"id": 2, "method": "PATCH", "path": "/api/v1/sites/abc", "extra": {}},
        ],
        "total": 2, "limit": 50, "offset": 0,
    })
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=fake_urlopen):
        saas_audit_cli.cli(["query", "--format", "csv"])
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.strip()]
    assert lines[0].startswith("id,method,path")
    assert "POST" in lines[1]
    assert "PATCH" in lines[2]


def test_show_hits_singular_endpoint(capsys):
    fake_urlopen, captured = _capture_urlopen({"id": 42, "method": "DELETE"})
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=fake_urlopen):
        rc = saas_audit_cli.cli(["show", "--id", "42"])
    assert rc == 0
    assert "/api/v1/audit-log/42" in captured["url"]


def test_404_exits_nonzero_with_diagnostic(monkeypatch, capsys):
    import urllib.error
    def boom(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b'{"detail":"gone"}'))
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=boom):
        with pytest.raises(SystemExit) as exc:
            saas_audit_cli.cli(["show", "--id", "999"])
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "404" in err


def test_network_failure_exits_with_url_in_message(capsys):
    import urllib.error
    def boom(req, timeout=None):
        raise urllib.error.URLError("nodename nor servname known")
    with patch("tnv.saas_audit_cli.urllib.request.urlopen", side_effect=boom):
        with pytest.raises(SystemExit) as exc:
            saas_audit_cli.cli(["tail"])
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "could not reach backend" in err
    assert "TERRANOVA_API_URL" in err


def test_launcher_registers_saas_audit():
    """Drift-guard: `saas-audit` is in the launcher's _TOP_TABLE +
    _DELEGATIONS so `tnv saas-audit ...` actually routes here."""
    from tnv import _top_launcher as launcher
    names = [e.name for e in launcher._TOP_TABLE]
    assert "saas-audit" in names
    assert "saas-audit" in launcher._DELEGATIONS
    module_name, attr = launcher._DELEGATIONS["saas-audit"]
    assert module_name == "tnv.saas_audit_cli"
    assert attr == "cli"
