"""The dependency-audit gate (scripts/check_dependency_audit.py).

The gate exists because pip-audit's exit code cannot say "clean": it is 1 for
a finding and 1 for a network failure. These tests pin the cases where the
gate must refuse to answer, not just the case where it finds something.
"""
from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_dependency_audit.py"
_spec = importlib.util.spec_from_file_location("check_dependency_audit", _SCRIPT)
gate = importlib.util.module_from_spec(_spec)
import sys  # noqa: E402

sys.modules[_spec.name] = gate  # dataclasses resolve annotations via sys.modules
_spec.loader.exec_module(gate)

TODAY = date(2026, 12, 27)
PINS = {"pillow": "13.0.0", "pyjwt": "2.15.1"}
VULN = {"id": "CVE-2026-1", "aliases": ["GHSA-aaaa-bbbb-cccc"], "fix_versions": []}


def _report(*deps):
    return {"dependencies": list(deps), "fixes": []}


def _dep(name, version, *vulns):
    return {"name": name, "version": version, "vulns": list(vulns)}


def _accept(advisory="GHSA-aaaa-bbbb-cccc", review_by=date(2027, 3, 31), package="pillow"):
    return {(package, advisory.upper()): gate.Acceptance(package, advisory, review_by, "not reachable")}


def test_clean_report_is_clean():
    v = gate.judge(_report(_dep("Pillow", "13.0.0"), _dep("PyJWT", "2.15.1")), PINS, {}, TODAY)
    assert (v.exit_code, v.audited, v.open, v.untrusted) == (0, 2, [], [])


def test_an_advisory_is_open():
    v = gate.judge(_report(_dep("pillow", "13.0.0", VULN), _dep("pyjwt", "2.15.1")), PINS, {}, TODAY)
    assert v.exit_code == 1
    assert len(v.open) == 1 and "CVE-2026-1" in v.open[0] and "no fixed release" in v.open[0]


def test_an_advisory_on_an_unpinned_transitive_package_is_open():
    report = _report(_dep("pillow", "13.0.0"), _dep("pyjwt", "2.15.1"), _dep("h11", "0.1", VULN))
    assert gate.judge(report, PINS, {}, TODAY).exit_code == 1


def test_acceptance_matches_by_alias_and_closes_the_advisory():
    report = _report(_dep("pillow", "13.0.0", VULN), _dep("pyjwt", "2.15.1"))
    v = gate.judge(report, PINS, _accept(), TODAY)
    assert v.exit_code == 0 and len(v.accepted) == 1 and v.unused_acceptances == []


def test_acceptance_past_its_review_date_is_open_again():
    report = _report(_dep("pillow", "13.0.0", VULN), _dep("pyjwt", "2.15.1"))
    v = gate.judge(report, PINS, _accept(review_by=date(2026, 12, 26)), TODAY)
    assert v.exit_code == 1 and "due for review" in v.open[0]
    on_the_day = gate.judge(report, PINS, _accept(review_by=TODAY), TODAY)
    assert on_the_day.exit_code == 0


def test_acceptance_does_not_cover_a_different_advisory():
    other = {"id": "CVE-2026-2", "aliases": [], "fix_versions": ["13.0.1"]}
    report = _report(_dep("pillow", "13.0.0", VULN, other), _dep("pyjwt", "2.15.1"))
    v = gate.judge(report, PINS, _accept(), TODAY)
    assert v.exit_code == 1 and len(v.open) == 1 and "CVE-2026-2" in v.open[0]


def test_unused_acceptance_is_named_but_does_not_fail():
    v = gate.judge(_report(_dep("pillow", "13.0.0"), _dep("pyjwt", "2.15.1")), PINS, _accept(), TODAY)
    assert v.exit_code == 0 and v.unused_acceptances == ["pillow GHSA-aaaa-bbbb-cccc"]


def test_acceptance_stops_applying_once_a_fixed_release_exists():
    fixed = {**VULN, "fix_versions": ["13.0.1"]}
    report = _report(_dep("pillow", "13.0.0", fixed), _dep("pyjwt", "2.15.1"))
    v = gate.judge(report, PINS, _accept(), TODAY)
    assert v.exit_code == 1 and "fixed release now exists" in v.open[0]
    assert v.unused_acceptances == []


def test_acceptance_for_one_package_does_not_cover_the_advisory_on_another():
    report = _report(_dep("pillow", "13.0.0"), _dep("pyjwt", "2.15.1"), _dep("h11", "0.1", VULN))
    v = gate.judge(report, PINS, _accept(), TODAY)
    assert v.exit_code == 1 and v.open[0].startswith("h11 0.1")


@pytest.mark.parametrize("entry", [
    {"name": "pyjwt", "vulns": []},                       # no version
    {"name": "pyjwt", "version": None, "vulns": []},
    {"name": "pyjwt", "version": "2.15.1"},               # no advisory list
    {"name": "pyjwt", "version": "2.15.1", "vulns": [{"id": None, "aliases": []}]},
    {"name": "pyjwt", "version": "2.15.1", "vulns": ["x"]},
    "pyjwt",
    {"version": "2.15.1", "vulns": []},
])
def test_a_malformed_entry_is_not_trusted(entry):
    v = gate.judge(_report(_dep("pillow", "13.0.0"), entry), PINS, {}, TODAY)
    assert v.exit_code == 2 and v.untrusted


def test_a_package_listed_twice_is_not_trusted():
    report = _report(_dep("pillow", "12.3.0"), _dep("pillow", "13.0.0"), _dep("pyjwt", "2.15.1"))
    assert gate.judge(report, PINS, {}, TODAY).exit_code == 2


def test_a_null_advisory_id_cannot_be_matched_by_an_acceptance():
    vuln = {"id": None, "aliases": ["CVE-2026-9"], "fix_versions": []}
    report = _report(_dep("pillow", "13.0.0", vuln), _dep("pyjwt", "2.15.1"))
    v = gate.judge(report, PINS, _accept(advisory="NONE"), TODAY)
    assert v.exit_code == 1 and "CVE-2026-9" in v.open[0]


def test_setuptools_and_wheel_are_audited():
    report = _report(_dep("pillow", "13.0.0"), _dep("pyjwt", "2.15.1"), _dep("setuptools", "70.0", VULN))
    assert gate.judge(report, PINS, {}, TODAY).exit_code == 1


@pytest.mark.parametrize("report", [{}, {"dependencies": []}, {"dependencies": None}, []])
def test_a_report_with_no_packages_is_not_trusted(report):
    v = gate.judge(report, PINS, {}, TODAY)
    assert v.exit_code == 2 and v.untrusted


def test_a_pin_missing_from_the_audited_environment_is_not_trusted():
    v = gate.judge(_report(_dep("pillow", "13.0.0")), PINS, {}, TODAY)
    assert v.exit_code == 2 and "pyjwt==2.15.1" in v.untrusted[0]


def test_a_pin_audited_at_another_version_is_not_trusted():
    v = gate.judge(_report(_dep("pillow", "12.3.0"), _dep("pyjwt", "2.15.1")), PINS, {}, TODAY)
    assert v.exit_code == 2 and "audited 12.3.0" in v.untrusted[0]


def test_a_skipped_package_is_not_trusted():
    skipped = {"name": "pyjwt", "skip_reason": "could not be audited"}
    v = gate.judge(_report(_dep("pillow", "13.0.0"), skipped), PINS, {}, TODAY)
    assert v.exit_code == 2 and "skipped" in v.untrusted[0]


def test_not_trusted_outranks_open():
    v = gate.judge(_report(_dep("pillow", "12.3.0", VULN), _dep("pyjwt", "2.15.1")), PINS, {}, TODAY)
    assert v.open and v.exit_code == 2


def test_installer_tooling_is_left_out():
    report = _report(_dep("pillow", "13.0.0"), _dep("pyjwt", "2.15.1"), _dep("pip", "25.2", VULN))
    v = gate.judge(report, PINS, {}, TODAY)
    assert (v.exit_code, v.audited) == (0, 2)


def test_same_advisory_listed_twice_is_reported_once():
    v = gate.judge(_report(_dep("pillow", "13.0.0", VULN, VULN), _dep("pyjwt", "2.15.1")), PINS, {}, TODAY)
    assert len(v.open) == 1


# ---- files ----------------------------------------------------------------

def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def _run(tmp_path, *, report, constraints="Pillow==13.0.0\nPyJWT==2.15.1  # note\n", accepted=""):
    args = [
        "--constraints", str(_write(tmp_path, "constraints.txt", constraints)),
        "--accepted", str(_write(tmp_path, "accepted.txt", accepted)),
        "--today", "2026-12-27",
    ]
    path = tmp_path / "audit.json"
    if report is not None:
        path.write_text(report if isinstance(report, str) else json.dumps(report), encoding="utf-8")
    return gate.main(["--audit-json", str(path), *args])


GOOD = _report(_dep("pillow", "13.0.0"), _dep("pyjwt", "2.15.1"))


def test_main_clean(tmp_path, capsys):
    assert _run(tmp_path, report=GOOD) == 0
    assert "No open advisories." in capsys.readouterr().out


def test_main_missing_report_is_not_trusted(tmp_path, capsys):
    assert _run(tmp_path, report=None) == 2
    assert "AUDIT NOT TRUSTED" in capsys.readouterr().out


def test_main_unparsable_report_is_not_trusted(tmp_path):
    assert _run(tmp_path, report="{not json") == 2


def test_main_open_advisory_exits_1(tmp_path, capsys):
    report = _report(_dep("pillow", "13.0.0", VULN), _dep("pyjwt", "2.15.1"))
    assert _run(tmp_path, report=report) == 1
    assert "OPEN: pillow 13.0.0" in capsys.readouterr().out


def test_main_accepted_file_closes_it(tmp_path):
    report = _report(_dep("pillow", "13.0.0", VULN), _dep("pyjwt", "2.15.1"))
    line = "# why\nPillow  ghsa-aaaa-bbbb-cccc  2027-03-31  not reachable here\n"
    assert _run(tmp_path, report=report, accepted=line) == 0
    other = "pyjwt  GHSA-aaaa-bbbb-cccc  2027-03-31  not reachable here\n"
    assert _run(tmp_path, report=report, accepted=other) == 1


def test_main_reads_files_saved_with_a_byte_order_mark(tmp_path):
    report = _report(_dep("pillow", "13.0.0", VULN), _dep("pyjwt", "2.15.1"))
    assert _run(
        tmp_path, report=report,
        constraints="\ufeffPillow==13.0.0\nPyJWT==2.15.1\n",
        accepted="\ufeffpillow GHSA-aaaa-bbbb-cccc 2027-03-31 not reachable\n",
    ) == 0


@pytest.mark.parametrize("accepted", [
    "pillow GHSA-aaaa-bbbb-cccc 2027-03-31\n",              # no reason
    "pillow GHSA-aaaa-bbbb-cccc someday not reachable\n",   # no date
    "GHSA-aaaa-bbbb-cccc 2027-03-31 not reachable here\n",  # no package
    "pillow GHSA-a 2027-03-31 x\nPillow ghsa-a 2027-04-30 y\n",  # listed twice
])
def test_main_malformed_acceptance_is_not_trusted(tmp_path, accepted):
    assert _run(tmp_path, report=GOOD, accepted=accepted) == 2


@pytest.mark.parametrize("constraints", [
    "", "# only a comment\n", "pillow>=13\n", "-r other.txt\n",
    "Pillow==13.0.0\npillow==12.3.0\nPyJWT==2.15.1\n",   # pinned twice
])
def test_main_constraints_without_exact_pins_are_not_trusted(tmp_path, constraints):
    assert _run(tmp_path, report=GOOD, constraints=constraints) == 2


def test_the_real_constraints_and_accepted_files_parse():
    backend = _SCRIPT.parents[1]
    pins = gate.read_pins(backend / "constraints.txt")
    assert {"pillow", "pyjwt", "weasyprint", "fastapi"} <= set(pins)
    accepted = gate.read_accepted(backend / "audit-accepted.txt")
    for (package, _), acceptance in accepted.items():
        assert acceptance.reason.strip()
        assert package in pins, f"{package} is accepted but not pinned"
