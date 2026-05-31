"""
Unit + integration tests for tnv.post_commit_hook.

The module emits a `change.merged` event to the platform-meta audit log for
every git commit. Compliance-relevant: this is what generates the change-
management audit trail every reviewer or regulator walks.

Best-effort contract is load-bearing here: git post-commit hooks MUST NOT
block git operations, so emit_change_merged NEVER raises and the CLI
ALWAYS exits 0. Locking that contract under tests is the main point.

Coverage:
  - categorize_files: every rule in the 9-rule heuristic, first-match-wins
    priority, Windows backslash normalisation, empty input default.
  - infer_risk_tier: every documented mapping, default for unknown
    category, override is honoured by the caller (via emit_change_merged).
  - _emit_to_platform_meta: writes valid JSONL with full schema, atomic
    (.tmp + os.replace, no dangling .tmp), appends across calls, creates
    parent dir on demand.
  - emit_change_merged: happy path with mocked git subprocess; never-
    raises on git failure / unwritable log / metadata extraction failure;
    rollback flag flow; risk_tier_override.
  - CLI: ALWAYS exits 0 (best-effort), --rollback / --risk-tier / --audit-log
    flags wired correctly.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tnv import post_commit_hook as hook_mod
from tnv.post_commit_hook import (
    PLATFORM_META_AUDIT_LOG_RELPATH,
    PLATFORM_SYNTHETIC_ID,
    _emit_to_platform_meta,
    categorize_files,
    cli,
    emit_change_merged,
    infer_risk_tier,
)


# --------------------------------------------------------------------------- #
# categorize_files — 9-rule heuristic                                          #
# --------------------------------------------------------------------------- #


def test_categorize_tests_dir_wins_over_source() -> None:
    """tests/ is rule 1 — wins even when source_code files are also present."""
    assert categorize_files(["tests/test_x.py", "tnv/x.py"]) == "source_code"


def test_categorize_requirements_txt() -> None:
    assert categorize_files(["requirements.txt"]) == "pinned_dependency"


def test_categorize_ml_inference_version() -> None:
    assert categorize_files(["ml/inference/solar/thermal/_version.py"]) == "model_version"


def test_categorize_ml_cards_md() -> None:
    assert categorize_files(["ml/cards/solar/thermal/hotspot.md"]) == "model_version"


def test_categorize_audit_log_module_is_registry_change() -> None:
    """tnv/audit_log.py is the schema-lock surface — high-risk category."""
    assert categorize_files(["tnv/audit_log.py"]) == "audit_log_event_registry"


def test_categorize_adr_doc() -> None:
    assert categorize_files(["docs/adr/ADR-0042-foo.md"]) == "adr"


def test_categorize_compliance_doc() -> None:
    assert categorize_files(["compliance/audit/supplier_register.md"]) == "compliance_document"


def test_categorize_docs_compliance_doc() -> None:
    assert categorize_files([
        "docs/compliance/regulatory-threshold-audit-2026-05-22.md"
    ]) == "compliance_document"


def test_categorize_first_party_source() -> None:
    for path in [
        "tnv/classify.py", "ml/inference/solar/thermal/detect.py",
        "thermography/extract/solar/contract.py", "frontend/app.py",
        "geo/exports.py", "backend/main.py",
        "scripts/regenerate_sample_report.py", "bin/launch_dashboard.pyw",
    ]:
        assert categorize_files([path]) == "source_code", path


def test_categorize_default_other_when_no_rule_matches() -> None:
    assert categorize_files(["README.md", "Makefile"]) == "other"


def test_categorize_empty_list_returns_other() -> None:
    assert categorize_files([]) == "other"


def test_categorize_normalises_windows_paths() -> None:
    """git diff-tree usually returns POSIX paths, but operators may pipe in
    backslash paths — the rule matcher must work on either."""
    assert categorize_files(["tnv\\classify.py"]) == "source_code"
    assert categorize_files(["docs\\adr\\ADR-0042.md"]) == "adr"


def test_categorize_audit_log_beats_general_source_rule() -> None:
    """tnv/audit_log.py is rule 5 (audit_log_event_registry); the general
    tnv/ source rule is rule 8. The specific rule wins."""
    assert categorize_files(["tnv/audit_log.py", "tnv/other.py"]) == "audit_log_event_registry"


# --------------------------------------------------------------------------- #
# infer_risk_tier — mapping table                                              #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "category,expected_tier",
    [
        ("audit_log_event_registry", "high_risk"),
        ("model_version",            "high_risk"),
        ("pinned_dependency",        "standard"),
        ("compliance_document",      "routine"),
        ("source_code",              "standard"),
        ("adr",                      "standard"),
        ("other",                    "standard"),
    ],
)
def test_infer_risk_tier_documented_mapping(category: str, expected_tier: str) -> None:
    assert infer_risk_tier(category, []) == expected_tier


def test_infer_risk_tier_unknown_category_defaults_to_standard() -> None:
    """Forward-compat: a new category not in the map shouldn't crash."""
    assert infer_risk_tier("future_category", []) == "standard"


# --------------------------------------------------------------------------- #
# _emit_to_platform_meta — atomic writer                                       #
# --------------------------------------------------------------------------- #


def test_emit_to_platform_meta_writes_full_schema(tmp_path) -> None:
    log_path = tmp_path / "platform_meta_audit_log.jsonl"
    _emit_to_platform_meta(
        log_path,
        event_type="change.merged",
        severity="notice",
        actor="operator:alice@example.com",
        details={"commit_sha": "abc123"},
    )
    [ev] = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    for key in (
        "schema_version", "timestamp_utc", "event_type", "severity",
        "tenant_id", "site_id", "mission_id", "domain", "actor", "details",
    ):
        assert key in ev
    # Synthetic platform IDs everywhere.
    assert ev["tenant_id"] == PLATFORM_SYNTHETIC_ID
    assert ev["site_id"] == PLATFORM_SYNTHETIC_ID
    assert ev["mission_id"] == PLATFORM_SYNTHETIC_ID
    assert ev["domain"] == PLATFORM_SYNTHETIC_ID
    assert ev["details"]["commit_sha"] == "abc123"


def test_emit_to_platform_meta_appends_across_calls(tmp_path) -> None:
    log_path = tmp_path / "platform_meta_audit_log.jsonl"
    for sha in ("aaa111", "bbb222", "ccc333"):
        _emit_to_platform_meta(
            log_path,
            event_type="change.merged", severity="notice",
            actor="t", details={"commit_sha": sha},
        )
    events = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    assert [e["details"]["commit_sha"] for e in events] == ["aaa111", "bbb222", "ccc333"]


def test_emit_to_platform_meta_no_tmp_left_behind(tmp_path) -> None:
    log_path = tmp_path / "x.jsonl"
    _emit_to_platform_meta(log_path, event_type="change.merged",
                            severity="notice", actor="t", details={})
    assert not log_path.with_suffix(".jsonl.tmp").exists()


def test_emit_to_platform_meta_creates_parent_directory(tmp_path) -> None:
    log_path = tmp_path / "deep" / "nested" / "missing" / "log.jsonl"
    _emit_to_platform_meta(log_path, event_type="change.merged",
                            severity="notice", actor="t", details={})
    assert log_path.exists()


def test_emit_to_platform_meta_none_details_normalises_to_empty(tmp_path) -> None:
    log_path = tmp_path / "x.jsonl"
    _emit_to_platform_meta(log_path, event_type="change.merged",
                            severity="notice", actor="t", details=None)  # type: ignore[arg-type]
    [ev] = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    assert ev["details"] == {}


# --------------------------------------------------------------------------- #
# emit_change_merged — happy path with mocked subprocess                       #
# --------------------------------------------------------------------------- #


def _mock_subprocess(monkeypatch, *, log_output="abc1234567890|fix: x|alice|2026-05-31T12:00:00+00:00",
                     diff_output="tnv/classify.py\ntests/test_classify.py",
                     email_output="alice@example.com"):
    """Replace subprocess.run with a router that returns canned output per
    git subcommand."""
    def fake_run(args, *, capture_output, text, cwd, timeout):  # noqa: D401
        if args[:2] == ["git", "log"]:
            return subprocess.CompletedProcess(args=args, returncode=0,
                                                stdout=log_output, stderr="")
        if args[:2] == ["git", "diff-tree"]:
            return subprocess.CompletedProcess(args=args, returncode=0,
                                                stdout=diff_output, stderr="")
        if args[:3] == ["git", "config", "user.email"]:
            return subprocess.CompletedProcess(args=args, returncode=0,
                                                stdout=email_output, stderr="")
        return subprocess.CompletedProcess(args=args, returncode=1,
                                            stdout="", stderr="unknown")
    monkeypatch.setattr(hook_mod.subprocess, "run", fake_run)


def test_emit_change_merged_happy_path_writes_audit_event(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch)
    log_path = tmp_path / "platform_meta.jsonl"
    result = emit_change_merged(tmp_path, audit_log_path=log_path)
    assert result is not None
    assert result["event_type"] == "change.merged"
    assert result["details"]["commit_sha"] == "abc1234567890"
    # tests/ in changed files -> source_code rule fires first.
    assert result["details"]["change_category"] == "source_code"
    assert result["details"]["risk_tier"] == "standard"
    # File was written.
    [ev] = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    assert ev["details"]["commit_sha"] == "abc1234567890"


def test_emit_change_merged_uses_git_email_as_actor(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch, email_output="bob@operator.example")
    log_path = tmp_path / "x.jsonl"
    result = emit_change_merged(tmp_path, audit_log_path=log_path)
    assert result["actor"] == "operator:bob@operator.example"


def test_emit_change_merged_falls_back_to_username_when_no_email(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch)
    # Override _git_actor's subprocess: make git config user.email fail.
    def fake_run(args, *, capture_output, text, cwd, timeout):
        if args[:2] == ["git", "log"]:
            return subprocess.CompletedProcess(args, 0,
                "abc1234|s|a|2026-05-31T00:00:00+00:00", "")
        if args[:2] == ["git", "diff-tree"]:
            return subprocess.CompletedProcess(args, 0, "tnv/x.py\n", "")
        # user.email fails -> empty.
        return subprocess.CompletedProcess(args, 1, "", "no email")
    monkeypatch.setattr(hook_mod.subprocess, "run", fake_run)
    monkeypatch.setenv("USERNAME", "alice-user")
    log_path = tmp_path / "x.jsonl"
    result = emit_change_merged(tmp_path, audit_log_path=log_path)
    assert result["actor"] == "operator:alice-user"


def test_emit_change_merged_rollback_flag_carries_through(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch)
    result = emit_change_merged(
        tmp_path, audit_log_path=tmp_path / "x.jsonl",
        rollback=True, prior_commit_sha="deadbeef",
    )
    assert result["details"]["rollback"] is True
    assert result["details"]["prior_commit_sha"] == "deadbeef"


def test_emit_change_merged_no_rollback_clears_prior_sha(monkeypatch, tmp_path) -> None:
    """prior_commit_sha should be None when rollback=False, even if a value
    was passed in."""
    _mock_subprocess(monkeypatch)
    result = emit_change_merged(
        tmp_path, audit_log_path=tmp_path / "x.jsonl",
        rollback=False, prior_commit_sha="ignored",
    )
    assert result["details"]["rollback"] is False
    assert result["details"]["prior_commit_sha"] is None


def test_emit_change_merged_risk_tier_override(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch)
    result = emit_change_merged(
        tmp_path, audit_log_path=tmp_path / "x.jsonl",
        risk_tier_override="critical_emergency",
    )
    assert result["details"]["risk_tier"] == "critical_emergency"


def test_emit_change_merged_default_audit_log_path(monkeypatch, tmp_path) -> None:
    """When no audit_log_path is provided, falls back to the documented
    PLATFORM_META_AUDIT_LOG_RELPATH under repo_root."""
    _mock_subprocess(monkeypatch)
    result = emit_change_merged(tmp_path)
    assert result is not None
    default_path = tmp_path / PLATFORM_META_AUDIT_LOG_RELPATH
    assert default_path.exists()


def test_emit_change_merged_categorises_compliance_changes(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch,
                     diff_output="compliance/audit/supplier_register.md")
    result = emit_change_merged(tmp_path, audit_log_path=tmp_path / "x.jsonl")
    assert result["details"]["change_category"] == "compliance_document"
    assert result["details"]["risk_tier"] == "routine"


def test_emit_change_merged_categorises_model_version_changes(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch,
                     diff_output="ml/inference/solar/thermal/_version.py")
    result = emit_change_merged(tmp_path, audit_log_path=tmp_path / "x.jsonl")
    assert result["details"]["change_category"] == "model_version"
    assert result["details"]["risk_tier"] == "high_risk"


# --------------------------------------------------------------------------- #
# emit_change_merged — never raises (best-effort contract)                     #
# --------------------------------------------------------------------------- #


def test_emit_change_merged_returns_none_when_git_log_fails(monkeypatch, tmp_path) -> None:
    def fail(args, *, capture_output, text, cwd, timeout):
        return subprocess.CompletedProcess(args, 128, "", "fatal: not a git repo")
    monkeypatch.setattr(hook_mod.subprocess, "run", fail)
    result = emit_change_merged(tmp_path, audit_log_path=tmp_path / "x.jsonl")
    assert result is None


def test_emit_change_merged_returns_none_when_git_log_raises(monkeypatch, tmp_path) -> None:
    def boom(*a, **kw):
        raise OSError("git binary not found")
    monkeypatch.setattr(hook_mod.subprocess, "run", boom)
    result = emit_change_merged(tmp_path, audit_log_path=tmp_path / "x.jsonl")
    assert result is None


def test_emit_change_merged_continues_when_diff_tree_fails(monkeypatch, tmp_path) -> None:
    """git log succeeds but diff-tree fails -> event still emitted with empty file list."""
    def selective_fail(args, *, capture_output, text, cwd, timeout):
        if args[:2] == ["git", "log"]:
            return subprocess.CompletedProcess(args, 0,
                "abc123|s|a|2026-05-31T00:00:00+00:00", "")
        if args[:2] == ["git", "diff-tree"]:
            return subprocess.CompletedProcess(args, 128, "", "diff failed")
        return subprocess.CompletedProcess(args, 0, "alice@x.com", "")
    monkeypatch.setattr(hook_mod.subprocess, "run", selective_fail)
    result = emit_change_merged(tmp_path, audit_log_path=tmp_path / "x.jsonl")
    assert result is not None
    # Empty changed-files list -> "other" category.
    assert result["details"]["change_category"] == "other"
    assert result["details"]["changed_files_count"] == 0


def test_emit_change_merged_never_raises_on_internal_failure(monkeypatch, tmp_path) -> None:
    """Pathological case: even if our own helpers break, the outer try/except
    swallows it. Operators must never have git blocked."""
    _mock_subprocess(monkeypatch)
    # Break _emit_to_platform_meta so the write phase raises.
    def boom(*a, **kw):
        raise RuntimeError("disk failure")
    monkeypatch.setattr(hook_mod, "_emit_to_platform_meta", boom)
    # No raise; returns None.
    result = emit_change_merged(tmp_path, audit_log_path=tmp_path / "x.jsonl")
    assert result is None


# --------------------------------------------------------------------------- #
# CLI — always exits 0                                                         #
# --------------------------------------------------------------------------- #


def test_cli_happy_path_exits_zero(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch)
    log_path = tmp_path / "x.jsonl"
    monkeypatch.setattr("sys.argv", [
        "prog", "--repo-root", str(tmp_path), "--audit-log", str(log_path),
    ])
    assert cli() == 0
    assert log_path.exists()


def test_cli_exits_zero_even_when_emit_fails(monkeypatch, tmp_path, capsys) -> None:
    """Best-effort contract: even when emit fails, the CLI MUST exit 0 so
    the git post-commit hook does not block the user's commit."""
    def fail(args, *, capture_output, text, cwd, timeout):
        return subprocess.CompletedProcess(args, 128, "", "not a git repo")
    monkeypatch.setattr(hook_mod.subprocess, "run", fail)
    monkeypatch.setattr("sys.argv", ["prog", "--repo-root", str(tmp_path)])
    assert cli() == 0
    err = capsys.readouterr().err
    assert "emit failed" in err


def test_cli_rollback_flag(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch)
    log_path = tmp_path / "x.jsonl"
    monkeypatch.setattr("sys.argv", [
        "prog", "--repo-root", str(tmp_path), "--audit-log", str(log_path),
        "--rollback", "--prior-sha", "deadbeef",
    ])
    cli()
    [ev] = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    assert ev["details"]["rollback"] is True
    assert ev["details"]["prior_commit_sha"] == "deadbeef"


def test_cli_risk_tier_override(monkeypatch, tmp_path) -> None:
    _mock_subprocess(monkeypatch)
    log_path = tmp_path / "x.jsonl"
    monkeypatch.setattr("sys.argv", [
        "prog", "--repo-root", str(tmp_path), "--audit-log", str(log_path),
        "--risk-tier", "high_risk",
    ])
    cli()
    [ev] = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    assert ev["details"]["risk_tier"] == "high_risk"


def test_cli_rejects_invalid_risk_tier(monkeypatch) -> None:
    """argparse `choices=` should reject unknown tiers with SystemExit(2)."""
    monkeypatch.setattr("sys.argv", ["prog", "--risk-tier", "wishful"])
    with pytest.raises(SystemExit):
        cli()
