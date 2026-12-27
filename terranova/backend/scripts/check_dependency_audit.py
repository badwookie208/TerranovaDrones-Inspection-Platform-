"""Judge a pip-audit report of the backend's installed dependencies.

Run by .github/workflows/dependency-audit.yml after it installs what the
Docker image installs (`pip install -c constraints.txt ".[pdf]"`) into its own
environment and points pip-audit at it.

WHY THIS IS NOT JUST `pip-audit`'S EXIT CODE
-------------------------------------------
pip-audit exits 1 when it finds an advisory AND when it cannot reach the
advisory service (measured 2026-12-27: a TLS failure to api.osv.dev exits 1
with no report written). So the exit code cannot say "clean", and this script
reads the report instead and refuses to answer when the report cannot be
trusted:

  * no report, or a report listing no packages;
  * a package pip-audit skipped (it was not looked up);
  * a pin in constraints.txt that is not in the report at that exact version
    (the constraints were not what got installed, so what was audited is not
    what production runs).

Exit codes: 0 nothing open; 1 at least one open advisory (or an acceptance
past its review date); 2 the audit cannot be trusted.

ACCEPTED ADVISORIES
-------------------
`audit-accepted.txt`, one per line:

    <advisory id>  <review-by YYYY-MM-DD>  <reason>

The id may be the advisory's id or any of its aliases. After the review date
the advisory counts as open again, so an acceptance is a decision with a date
on it and not a permanent mute.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

# Installer tooling that lives in every virtual environment. It is not an
# application dependency and the image upgrades pip itself at build time.
TOOLING = frozenset({"pip", "setuptools", "wheel"})

EXIT_CLEAN, EXIT_OPEN, EXIT_UNTRUSTED = 0, 1, 2


class AuditInputError(Exception):
    """An input file is missing or cannot be read as what it should be."""


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read_pins(path: Path) -> dict[str, str]:
    """`name==version` lines of a constraints file, by canonical name."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise AuditInputError(f"cannot read constraints file {path}: {exc}") from exc
    pins: dict[str, str] = {}
    for number, raw in enumerate(lines, 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;]+)", line)
        if not match:
            raise AuditInputError(
                f"{path}:{number}: not a `name==version` pin: {raw.strip()!r}"
            )
        pins[canonical(match.group(1))] = match.group(2)
    if not pins:
        raise AuditInputError(f"{path} holds no pins")
    return pins


@dataclass(frozen=True)
class Acceptance:
    advisory: str
    review_by: date
    reason: str


def read_accepted(path: Path) -> dict[str, Acceptance]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise AuditInputError(f"cannot read accepted-advisories file {path}: {exc}") from exc
    accepted: dict[str, Acceptance] = {}
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 2)
        if len(parts) < 3:
            raise AuditInputError(
                f"{path}:{number}: expected `<id> <review-by YYYY-MM-DD> <reason>`"
            )
        try:
            review_by = date.fromisoformat(parts[1])
        except ValueError as exc:
            raise AuditInputError(
                f"{path}:{number}: review-by date {parts[1]!r} is not YYYY-MM-DD"
            ) from exc
        accepted[parts[0].upper()] = Acceptance(parts[0], review_by, parts[2])
    return accepted


def read_report(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AuditInputError(
            f"no audit report at {path}: pip-audit did not finish "
            "(it exits 1 for a network failure as it does for a finding)"
        ) from exc
    except (OSError, ValueError) as exc:
        raise AuditInputError(f"cannot read audit report {path}: {exc}") from exc


@dataclass
class Verdict:
    audited: int = 0
    untrusted: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    accepted: list[str] = field(default_factory=list)
    unused_acceptances: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        if self.untrusted:
            return EXIT_UNTRUSTED
        return EXIT_OPEN if self.open else EXIT_CLEAN


def judge(
    report: dict,
    pins: dict[str, str],
    accepted: dict[str, Acceptance],
    today: date,
) -> Verdict:
    verdict = Verdict()
    dependencies = report.get("dependencies") if isinstance(report, dict) else None
    if not isinstance(dependencies, list) or not dependencies:
        verdict.untrusted.append("the report lists no packages")
        return verdict

    seen: dict[str, str | None] = {}
    used: set[str] = set()
    for dep in dependencies:
        name = canonical(str(dep.get("name", "")))
        if name in TOOLING:
            continue
        if "skip_reason" in dep:
            seen[name] = None
            verdict.untrusted.append(
                f"{name}: skipped by pip-audit ({dep['skip_reason']})"
            )
            continue
        version = dep.get("version")
        seen[name] = version
        verdict.audited += 1
        reported: set[str] = set()
        for vuln in dep.get("vulns") or []:
            ids = [str(vuln.get("id", ""))] + [str(a) for a in vuln.get("aliases") or []]
            ids = [i for i in ids if i]
            key = ids[0] if ids else "?"
            if key in reported:
                continue
            reported.add(key)
            fix = ", ".join(vuln.get("fix_versions") or []) or "no fixed release"
            label = f"{name} {version}: {' / '.join(ids)} (fix: {fix})"
            match = next((accepted[i.upper()] for i in ids if i.upper() in accepted), None)
            if match is None:
                verdict.open.append(label)
            elif today > match.review_by:
                used.add(match.advisory.upper())
                verdict.open.append(
                    f"{label} -- acceptance was due for review on {match.review_by}"
                )
            else:
                used.add(match.advisory.upper())
                verdict.accepted.append(
                    f"{label} -- accepted until {match.review_by}: {match.reason}"
                )

    for name, pinned in sorted(pins.items()):
        if name not in seen:
            verdict.untrusted.append(
                f"{name}=={pinned} is pinned but was not in the audited environment"
            )
        elif seen[name] is not None and seen[name] != pinned:
            verdict.untrusted.append(
                f"{name}: audited {seen[name]} but constraints.txt pins {pinned}"
            )

    verdict.unused_acceptances = sorted(
        a.advisory for key, a in accepted.items() if key not in used
    )
    return verdict


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--audit-json", type=Path, required=True)
    parser.add_argument("--constraints", type=Path, required=True)
    parser.add_argument("--accepted", type=Path, required=True)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)

    try:
        pins = read_pins(args.constraints)
        accepted = read_accepted(args.accepted)
        report = read_report(args.audit_json)
    except AuditInputError as exc:
        print(f"AUDIT NOT TRUSTED: {exc}")
        return EXIT_UNTRUSTED

    verdict = judge(report, pins, accepted, args.today or date.today())
    print(f"Packages audited: {verdict.audited} ({len(pins)} pinned in constraints.txt)")
    for line in verdict.accepted:
        print(f"accepted: {line}")
    for advisory in verdict.unused_acceptances:
        print(
            f"::warning::{advisory} is in audit-accepted.txt but no audited "
            "package carries it any more; remove the line"
        )
    for line in verdict.untrusted:
        print(f"NOT TRUSTED: {line}")
    for line in verdict.open:
        print(f"OPEN: {line}")
    if verdict.untrusted:
        print("AUDIT NOT TRUSTED: what was audited is not what constraints.txt pins.")
    elif verdict.open:
        print(f"{len(verdict.open)} open advisory(ies).")
    else:
        print("No open advisories.")
    return verdict.exit_code


if __name__ == "__main__":
    sys.exit(main())
