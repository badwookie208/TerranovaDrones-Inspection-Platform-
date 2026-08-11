"""The committed demo bundle must match what the current code renders.

🔴 WHY. `sites/permian-demo-block-a-2026-05-18/deliverable/` is a TRACKED,
customer-facing artifact -- the report a prospect is shown -- and nothing
verified it still matched the template that supposedly produced it. It drifted:
when #629 regenerated it, the diff contained not only that change but a #627
sentence written two PRs earlier and never rendered. The bundle had been stale
for days and the only reason anyone noticed was an unrelated render.

⭐ THE GUARD IS THE POINT, NOT THE ONE-TIME REFRESH. Regenerating without this
test would leave the exact conditions that produced the drift: a customer-facing
artifact whose freshness depends on a human remembering a manual step.

## Why HTML and not the PDF or the previews

The PDF is produced by headless Microsoft Edge (`tnv.report.find_edge` +
subprocess) and the previews by PyMuPDF, which is not in `requirements.txt`.
Neither is available on every CI shard, and a guard that quietly skips is worse
than no guard -- that is exactly how the cross-org isolation test (#581) passed
for months while testing nothing. So this compares the HTML, which needs only
jinja2, runs on every shard, and is the layer drift ORIGINATES in: the PDF and
previews are both derived from it, so HTML equality is the real invariant.

`scripts/regenerate_report_previews.py` covers the derived artifacts.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_NAME = "permian-demo-block-a-2026-05-18"
COMMITTED_SITE = REPO_ROOT / "sites" / SITE_NAME
DELIVERABLE = COMMITTED_SITE / "deliverable"
COMMITTED_REPORT = DELIVERABLE / f"{SITE_NAME}-inspection-report.html"

#: ⚠️ TWO DIFFERENT `_find_repo_root` FUNCTIONS ARE IN PLAY, and they resolve
#: to different roots. `tnv.report._find_repo_root` walks up from **its own
#: module file**, so templates, branding, IEC thresholds and customer profiles
#: always come from the REAL repo -- which is what makes this guard meaningful,
#: since it is the current template that must reproduce the artifact.
#: `tnv.yoy.panel._find_repo_root` walks up from the **site dir**, so the copied
#: site needs a repo-shaped parent or the trend panel is skipped entirely.
#: Hence the fake root below carries only the two DETECTION markers plus
#: `sites/`; copying `templates/` contents would imply they are rendered from
#: there, and they are not.


def _committed_stamp() -> str:
    """The `generated_at` the committed report says it was rendered with.

    ⭐ READ OUT OF THE ARTIFACT rather than hardcoded here. The regeneration
    script has its own default stamp, and duplicating that literal in the test
    would create precisely the two-copies-of-one-fact split this suite has
    spent several PRs removing. Reading it back means the guard asks the only
    question that matters: *given the stamp this file claims, does today's code
    reproduce this file?*
    """
    html = COMMITTED_REPORT.read_text(encoding="utf-8")
    match = re.search(r'Report date</span><span class="v">([^<]+)</span>', html)
    assert match, (
        "could not read the report date back out of the committed bundle -- if "
        "the cover template changed, update this guard's extractor"
    )
    return match.group(1).strip()


def _fake_repo_root(tmp_path: Path) -> Path:
    """A repo-shaped tree containing a COPY of the demo site.

    🔴 The site MUST live at `<root>/sites/<short_id>` with `DESIGN.md` and
    `templates/` beside it. `tnv.report` locates the repo root by walking up
    for those two, and the year-over-year panel resolves its run history from
    `<root>/sites/`. Rendering from a bare tmp dir silently DROPS the entire
    "Trend vs Prior Inspection" section -- which first showed up here as a
    convincing false 'the bundle is stale' diff.
    """
    root = tmp_path / "repo"
    (root / "sites").mkdir(parents=True)
    # Both markers exist only so the YoY panel recognises this as a repo root.
    (root / "DESIGN.md").write_text("stub for repo-root detection", encoding="utf-8")
    (root / "templates").mkdir()
    shutil.copytree(COMMITTED_SITE, root / "sites" / SITE_NAME,
                    ignore=shutil.ignore_patterns("preview"))
    return root


@pytest.fixture(scope="module")
def freshly_rendered(tmp_path_factory: pytest.TempPathFactory) -> str:
    from tnv.report import render_html

    root = _fake_repo_root(tmp_path_factory.mktemp("freshness"))
    return render_html(root / "sites" / SITE_NAME,
                       generated_at=_committed_stamp()).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# ⭐ The guard                                                                 #
# --------------------------------------------------------------------------- #


def test_the_committed_demo_report_matches_a_fresh_render(freshly_rendered):
    """⭐ THE GUARD. If this fails, the demo bundle is stale: the template or
    the code that feeds it changed and the tracked artifact was not regenerated.

    Fix (do not edit the HTML by hand -- it is generated):

        python scripts/regenerate_sample_report.py
        python scripts/regenerate_report_previews.py
    """
    committed = COMMITTED_REPORT.read_text(encoding="utf-8")
    if committed == freshly_rendered:
        return

    import difflib

    diff = [line for line in difflib.unified_diff(
        committed.splitlines(), freshly_rendered.splitlines(),
        "committed", "fresh render", lineterm="", n=1)][:40]
    pytest.fail(
        "the committed demo bundle no longer matches what the current code "
        "renders -- regenerate it (see this test's docstring):\n"
        + "\n".join(diff))


def test_the_render_is_deterministic(freshly_rendered, tmp_path):
    """The guard is only meaningful if a second render of unchanged inputs is
    identical. Were it not, the guard above would fail at random and be
    disabled -- the usual fate of a flaky guard."""
    from tnv.report import render_html

    root = _fake_repo_root(tmp_path)
    again = render_html(root / "sites" / SITE_NAME,
                        generated_at=_committed_stamp()).read_text(encoding="utf-8")
    assert again == freshly_rendered, (
        "two renders of identical inputs differ -- something in the report is "
        "non-deterministic (a timestamp, a set iteration, an unseeded hash)"
    )


def test_the_guard_can_actually_fail(freshly_rendered, tmp_path):
    """A guard nobody has seen go red is not known to work (#585).

    Perturbs the site's INPUT DATA and asserts the comparison notices. Without
    this, a render path that silently returned a constant -- or a comparison
    against the wrong file -- would pass everything above.

    ⚠️ Perturbing the copied `templates/` would NOT work, and the first version
    of this test tried exactly that: `tnv.report` loads templates from the real
    repo root, so the edit never reached the render. That failure is the reason
    the module docstring can state which root does what.
    """
    import json

    from tnv.report import render_html

    root = _fake_repo_root(tmp_path)
    summary_path = root / "sites" / SITE_NAME / "analysis" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["anomaly_count"] = summary["anomaly_count"] + 1000
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    perturbed = render_html(root / "sites" / SITE_NAME,
                            generated_at=_committed_stamp()).read_text(encoding="utf-8")
    assert str(summary["anomaly_count"]) in perturbed, (
        "the perturbation did not reach the render")
    assert perturbed != freshly_rendered
    assert perturbed != COMMITTED_REPORT.read_text(encoding="utf-8")


def test_the_fresh_render_includes_the_trend_panel(freshly_rendered):
    """The fake root exists to make the year-over-year panel resolve. If it ever
    stops doing so the guard still fails (the committed file HAS the panel), but
    it would fail pointing at the panel rather than at the root -- so assert the
    cause directly and keep the diagnosis short."""
    assert "Trend vs Prior Inspection" in freshly_rendered, (
        "the trend panel was skipped -- the site copy is not being seen as "
        "living inside a repo root (see _fake_repo_root)")


# --------------------------------------------------------------------------- #
# The derived artifacts                                                        #
# --------------------------------------------------------------------------- #


def test_every_pdf_page_has_a_preview(freshly_rendered):
    """Catches a PARTIAL preview regeneration -- the previews were once only 5
    of the report's 30 pages (#621), which reads as a complete preview set."""
    previews = sorted(
        int(p.stem.split("-")[1]) for p in (DELIVERABLE / "preview").glob("page-*.png"))
    assert previews, "the demo bundle has no page previews"
    assert previews == list(range(1, len(previews) + 1)), (
        f"preview page numbers are not contiguous from 1: {previews}")

    pdf = (DELIVERABLE / f"{SITE_NAME}-inspection-report.pdf").read_bytes()
    page_count = len(re.findall(rb"/Type\s*/Page[^s]", pdf))
    assert page_count > 0, "could not count pages in the committed PDF"
    assert len(previews) == page_count, (
        f"{len(previews)} previews for a {page_count}-page report -- run "
        f"scripts/regenerate_report_previews.py")


def test_the_preview_generator_is_committed():
    """🔴 The previews were tracked artifacts produced by NO script (the #607
    trap). An artifact nobody can reproduce cannot be kept in step."""
    assert (REPO_ROOT / "scripts" / "regenerate_report_previews.py").is_file()
