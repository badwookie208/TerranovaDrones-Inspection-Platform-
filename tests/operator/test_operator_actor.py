"""`operator_actor` names the seat — git e-mail, else login name, else a
visible "unknown" — and never raises: an actor lookup must not cost a save
of human judgement. One copy, shared by the verdict panel, the deliver panel
and customer writes, so the three name the same person the same way."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

from terranova_operator.services import operator_actor as mod


def _git(monkeypatch, *, stdout="", returncode=0, raises=None):
    def fake(cmd, **kw):
        if raises:
            raise raises
        assert cmd[:3] == ["git", "config", "user.email"] and kw.get("timeout")
        return SimpleNamespace(returncode=returncode, stdout=stdout)
    monkeypatch.setattr(mod.subprocess, "run", fake)


def test_git_email_wins_when_configured(monkeypatch, tmp_path):
    _git(monkeypatch, stdout="someone@terranova.example\n")
    assert mod.operator_actor(tmp_path) == "operator:someone@terranova.example"


def test_login_name_when_git_has_no_email(monkeypatch, tmp_path):
    _git(monkeypatch, returncode=1)
    monkeypatch.setenv("USERNAME", "fieldtech")
    assert mod.operator_actor(tmp_path) == "operator:fieldtech"


def test_a_missing_or_failing_git_never_raises(monkeypatch, tmp_path):
    _git(monkeypatch, raises=FileNotFoundError("git"))
    monkeypatch.setenv("USERNAME", "fieldtech")
    assert mod.operator_actor(tmp_path) == "operator:fieldtech"
    _git(monkeypatch, raises=subprocess.TimeoutExpired("git", 5))
    assert mod.operator_actor(tmp_path) == "operator:fieldtech"


def test_nobody_known_is_a_visible_word_not_an_absent_field(monkeypatch, tmp_path):
    _git(monkeypatch, returncode=1)
    monkeypatch.delenv("USERNAME", raising=False)
    monkeypatch.delenv("USER", raising=False)
    assert mod.operator_actor(tmp_path) == mod.UNKNOWN_ACTOR == "operator:unknown"


def test_the_two_older_copies_delegate_to_the_one_helper(monkeypatch, tmp_path):
    from terranova_operator.screens.pipeline_panels import deliver
    from terranova_operator.services import customer_write

    monkeypatch.setattr(mod, "operator_actor", lambda root: "operator:shared")
    monkeypatch.setattr(deliver, "operator_actor", mod.operator_actor)
    monkeypatch.setattr(customer_write, "operator_actor", mod.operator_actor)
    assert deliver._operator_actor(tmp_path) == "operator:shared"
    assert customer_write._operator_actor(tmp_path) == "operator:shared"
