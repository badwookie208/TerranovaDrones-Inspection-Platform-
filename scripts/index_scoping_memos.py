"""Generate `docs/scoping/INDEX.md` from the memos themselves.

⭐ WHY THIS EXISTS, measured. On 2026-08-27 I scoped a fix for `is_ground_crop`
and designed against a refuted approach for an hour before finding
`ground-gate-ceiling-2026-08-13.md`, which had already CLOSED hand-tuned ground
gates on 500 labels two weeks earlier. That memo is 1 of 101 in this directory.
93 of them declare a `**Status:**`, 14 declare themselves CLOSED or SUPERSEDING
another memo — and nothing surfaced any of it.

A memo that closes a line of attack only works if it is found BEFORE the work
starts. So the index leads with those, not with the newest.

⛔ GENERATED, never hand-edited. A hand-maintained index drifts from the thing it
indexes, which is the failure this whole directory just demonstrated twice over
(the model card's stage, and the suppression threshold in two places). `pytest
tests/test_scoping_index.py` regenerates and compares, so drift fails CI.

    python scripts/index_scoping_memos.py            # rewrite the index
    python scripts/index_scoping_memos.py --check    # exit 1 if stale
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCOPING = ROOT / "docs" / "scoping"
INDEX = SCOPING / "INDEX.md"

#: Ordered most-consequential first. The FIRST bucket whose pattern matches wins,
#: so "closed" beats "in progress" when a status says both — a memo that closes a
#: line of attack is the one a reader must not miss.
#:
#: 🔴 Conservative on purpose: anything unmatched lands in `unclassified` rather
#: than being guessed into `open`. Mislabelling a CLOSED memo as open is the
#: expensive direction — it invites exactly the re-scoping this file prevents.
BUCKETS: list[tuple[str, str, str]] = [
    ("closed", r"\bCLOSE[SD]?\b|\bSUPERSED|\bREFUTED\b|\bDO NOT\b|\bABANDONED\b",
     "⛔ CLOSED / SUPERSEDED / REFUTED — read before scoping anything nearby"),
    ("complete", r"\bARC COMPLETE\b|\bCOMPLETE\b|\bSHIPPED\b|\bDELIVERED\b",
     "✅ COMPLETE — shipped; open for history and gotchas"),
    ("in_progress", r"\bIN PROGRESS\b|\bPHASE \d+\b|\bPARTIAL\b",
     "🔨 IN PROGRESS"),
    ("blocked", r"\bBLOCKED\b|\bPARKED\b|\bDEFERRED\b|\bWAITING\b|\bON HOLD\b",
     "⏸️ BLOCKED / PARKED"),
    ("scoped", r"\bSCOPED\b|\bNOT STARTED\b|\bPROPOSAL\b|\bDRAFT\b",
     "📋 SCOPED — not started"),
    ("measured", r"\bMEASURED\b|\bFINDING\b|\bEVIDENCE\b|\bAUDIT\b",
     "📐 MEASURED — a finding, not a plan"),
]

#: Tolerates BOTH forms: a bare code-span and the linked form that
#: `linkify_scoping_refs.py` produces — ``supersedes [`x.md`](x.md)``. It
#: matched only the bare form until 2026-08-27, so linkifying the corpus
#: silently emptied the supersession column of this index. The guard in
#: `tests/test_scoping_index.py` is what caught it.
_SUPERSEDES = re.compile(
    r"supersed\w*\s+\**\[?`?([a-z0-9][a-z0-9._-]*\.md)`?", re.I)
#: 🔴 NEGATED forms, stripped before classification. "Supersedes NO decision" and
#: "does not close" both contain the closure keywords while asserting the
#: opposite, and a survey memo was classified CLOSED on exactly that. A false
#: CLOSED is not the safe direction: it tells a reader a live line of attack is
#: settled, which is the same failure this index exists to prevent, pointed the
#: other way.
_NEGATED = re.compile(
    r"supersedes?\s+no\b|closes?\s+no\b|does\s+not\s+(close|supersede|refute)"
    r"|not\s+(closed|superseded|refuted)|cannot\s+(close|supersede)",
    re.I,
)
_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_STRIP = re.compile(r"[*`_]|<[^>]+>")


def _clean(text: str, limit: int = 190) -> str:
    text = _STRIP.sub("", text)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse(path: Path) -> dict:
    """Title, status blurb, bucket and supersession for one memo."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()

    title = ""
    for line in lines:
        if line.startswith("# "):
            title = _clean(line[2:], 120)
            break

    status_lines: list[str] = []
    for i, line in enumerate(lines):
        if line.lstrip().startswith("**Status:**"):
            status_lines.append(line.split("**Status:**", 1)[1])
            # A status often wraps onto the following lines; take them until a
            # blank line or the next bold field, or the blurb is truncated mid-
            # sentence and reads as a different claim than the memo makes.
            for nxt in lines[i + 1:]:
                if not nxt.strip() or nxt.lstrip().startswith("**"):
                    break
                status_lines.append(nxt)
            break
    status_raw = " ".join(status_lines)

    upper = _NEGATED.sub(" ", status_raw).upper()
    bucket = "unclassified"
    for key, pattern, _ in BUCKETS:
        if re.search(pattern, upper):
            bucket = key
            break

    return {
        "file": path.name,
        "title": title or path.stem,
        "status": _clean(status_raw) if status_raw.strip() else "",
        "bucket": bucket,
        "date": (_DATE.search(path.name) or _DATE.search(status_raw) or [None, ""])[1]
        if (_DATE.search(path.name) or _DATE.search(status_raw)) else "",
        "supersedes": sorted({m.group(1) for m in _SUPERSEDES.finditer(status_raw)}),
    }


def render(memos: list[dict]) -> str:
    superseded: set[str] = set()
    for m in memos:
        superseded.update(m["supersedes"])

    out: list[str] = [
        "# Scoping memo index",
        "",
        "⛔ **GENERATED — do not hand-edit.** `python scripts/index_scoping_memos.py`;",
        "`tests/test_scoping_index.py` fails if this drifts from the memos.",
        "",
        "Ordered by consequence, not date. A memo that CLOSED a line of attack is",
        "the one worth finding before you scope anything near it — that is what this",
        "file is for, after a fix was designed for an hour against an approach a memo",
        "here had already refuted two weeks earlier.",
        "",
        f"{len(memos)} memos · {sum(1 for m in memos if m['bucket'] == 'closed')} closed"
        f" · {len(superseded)} superseded by a later memo",
        "",
    ]

    for key, _, heading in BUCKETS + [("unclassified", "", "❔ No parsed status")]:
        rows = [m for m in memos if m["bucket"] == key]
        if not rows:
            continue
        out += [f"## {heading}", ""]
        for m in sorted(rows, key=lambda r: r["date"], reverse=True):
            flag = " 🪦 **superseded**" if m["file"] in superseded else ""
            out.append(f"- [`{m['file']}`]({m['file']}) — **{m['title']}**{flag}")
            if m["status"]:
                out.append(f"  - {m['status']}")
            if m["supersedes"]:
                out.append("  - supersedes: "
                           + ", ".join(f"`{s}`" for s in m["supersedes"]))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def build() -> str:
    memos = [parse(p) for p in sorted(SCOPING.glob("*.md")) if p.name != INDEX.name]
    return render(memos)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if the index on disk is stale")
    args = ap.parse_args(argv[1:])

    built = build()
    if args.check:
        current = INDEX.read_text(encoding="utf-8") if INDEX.is_file() else ""
        if current != built:
            print("docs/scoping/INDEX.md is STALE — run "
                  "`python scripts/index_scoping_memos.py`", file=sys.stderr)
            return 1
        print("index is current")
        return 0

    INDEX.write_text(built, encoding="utf-8")
    print(f"wrote {INDEX.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
