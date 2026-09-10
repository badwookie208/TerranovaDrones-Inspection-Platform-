"""Settling a module a human confirmed two different ways.

⛔ THE CONFLICT IS A QUEUE DEFECT, NOT INSPECTOR ERROR. The review queue keys
on `module_id`, which is FRAME-LOCAL, so one physical module appears as several
independent queue items — at different points in the queue, showing crops taken
from different angles. The reviewer judged each on its merits and **was never
shown that they were the same glass**.

⭐ MEASURED ON BLOCK 087: 11 modules carry conflicting confirmed classes (10
after the reject-class gate removes one side of one of them), and the
disagreements are not random:

| pair | n | why they are confusable |
|---|---|---|
| `bypass_diode` vs `multi_cell_hotspot` | 7 | a diode activation warms a whole substring, which is what a multi-cell hotspot looks like |
| `multi_cell_hotspot` vs `single_cell_hotspot` | 4 | an extent call, from different angles |

⛔⛔ NOTHING MECHANICAL CAN SETTLE THEM, measured rather than assumed:

* **later-verdict-wins is inapplicable** — 0 of 11 have differing timestamps on
  every verdict. `save_adjudications` stamps at SAVE time, so one session
  writes one identical instant across everything it touched.
* **majority vote leaves 6 of 11 tied.**
* picking by ΔT would be this codebase's own fabrication pattern wearing a
  heuristic.

So the tooling puts every observation of one module on one page and a human
settles it. Nothing here decides a class.
"""

import json
import pathlib

import pytest

from tnv.screening import (
    CONTESTED_WORKSHEET,
    ScreeningClaimError,
    rank_confirmed,
    resolve_contested_module,
    write_contested_worksheet,
)

_MV = "hotspot_unet-0.4.0-candidate"


def _contested_world():
    """One module seen twice and called two things, plus one settled module."""
    adj = {
        "a": {"verdict": "confirmed", "verdict_class": "bypass_diode"},
        "b": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"},
        "c": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"},
    }
    dets = {
        "a": {"detection_id": "a", "track_id": "trk:X:r0m0",
              "module_id": "f0:r0m0", "artifact_score": 0.001,
              "delta_t_c": 7.8, "model_version": _MV,
              "source_frame_name": "F0.JPG"},
        "b": {"detection_id": "b", "track_id": "trk:X:r0m0",
              "module_id": "f1:r0m0", "artifact_score": 0.002,
              "delta_t_c": 7.4, "model_version": _MV,
              "source_frame_name": "F1.JPG"},
        "c": {"detection_id": "c", "track_id": "trk:Y:r0m0",
              "module_id": "f0:r1m0", "artifact_score": 0.003,
              "delta_t_c": 9.0, "model_version": _MV,
              "source_frame_name": "F0.JPG"},
    }
    return adj, dets


# --------------------------------------------------------------------------
# The groups are collected from the SAME traversal that withholds them
# --------------------------------------------------------------------------

def test_collect_reports_the_contested_group():
    adj, dets = _contested_world()
    got: dict = {}
    out = rank_confirmed(adj, dets, {}, top_n=10, collect=got)

    assert [e.detection_id for e in out] == ["c"], "the contested pair shipped"
    groups = got["contested_groups"]
    assert len(groups) == 1
    assert groups[0]["classes"] == ["bypass_diode", "multi_cell_hotspot"]
    assert len(groups[0]["observations"]) == 2


def test_the_group_carries_what_a_reviewer_needs():
    """⛔ Naming the module and its two classes says WHAT is unsettled. Settling
    it needs every observation's crops — the whole reason they disagree is that
    the reviewer saw them one at a time."""
    adj, dets = _contested_world()
    got: dict = {}
    rank_confirmed(adj, dets, {}, top_n=10, collect=got)
    obs = got["contested_groups"][0]["observations"]
    for o in obs:
        assert {"verdict_class", "delta_t_c", "source_frame_name",
                "thermal_thumbnail", "rgb_thumbnail"} <= set(o)
    # Hottest first: the reviewer should open the clearest view first.
    assert obs[0]["delta_t_c"] >= obs[1]["delta_t_c"]


def test_collect_is_optional():
    """⛔ Existing callers pass nothing and must be unaffected."""
    adj, dets = _contested_world()
    assert len(rank_confirmed(adj, dets, {}, top_n=10)) == 1


def test_a_settled_site_reports_no_groups():
    """⛔ THE CONTROL. If this reported groups for agreeing verdicts, the
    worksheet would send an operator to re-judge settled work."""
    adj, dets = _contested_world()
    adj["a"]["verdict_class"] = "multi_cell_hotspot"
    got: dict = {}
    rank_confirmed(adj, dets, {}, top_n=10, collect=got)
    assert not got.get("contested_groups")


# --------------------------------------------------------------------------
# The worksheet
# --------------------------------------------------------------------------

def test_the_worksheet_is_an_operator_artefact(tmp_path):
    """🔴 It names UNSETTLED judgements. Writing it anywhere a customer bundle
    is assembled would be one wrong copy away from shipping them."""
    adj, dets = _contested_world()
    got: dict = {}
    rank_confirmed(adj, dets, {}, top_n=10, collect=got)
    path = write_contested_worksheet(tmp_path, got["contested_groups"])

    assert path.parent.name == "review_queue"
    assert "deliverable" not in str(path)
    body = path.read_text(encoding="utf-8")
    assert "NOT FOR A CUSTOMER" in body


def test_the_worksheet_names_the_key_and_the_command(tmp_path):
    """An operator reads this and has to know what to type next."""
    adj, dets = _contested_world()
    got: dict = {}
    rank_confirmed(adj, dets, {}, top_n=10, collect=got)
    body = write_contested_worksheet(
        tmp_path, got["contested_groups"]).read_text(encoding="utf-8")

    assert "trk:X:r0m0" in body
    assert "--resolve" in body
    assert "bypass_diode" in body and "multi_cell_hotspot" in body


def test_the_worksheet_explains_that_this_is_not_inspector_error(tmp_path):
    """⚠️ An operator told only "you contradicted yourself" re-judges warily.
    Told the queue showed them the same module as separate items, they judge
    the module."""
    adj, dets = _contested_world()
    got: dict = {}
    rank_confirmed(adj, dets, {}, top_n=10, collect=got)
    body = write_contested_worksheet(
        tmp_path, got["contested_groups"]).read_text(encoding="utf-8")
    assert "not an inspector mistake" in body.lower()


# --------------------------------------------------------------------------
# Settling one
# --------------------------------------------------------------------------

def _site(tmp_path):
    adj, dets = _contested_world()
    (tmp_path / "analysis").mkdir(parents=True)
    (tmp_path / "analysis" / "solar_detections.json").write_text(
        json.dumps(list(dets.values())), encoding="utf-8")
    (tmp_path / "review_queue").mkdir(parents=True)
    (tmp_path / "review_queue" / "adjudications.json").write_text(
        json.dumps({"schema_version": 1, "adjudications": adj}),
        encoding="utf-8")
    return tmp_path


def _adj(site):
    return json.loads((site / "review_queue" / "adjudications.json")
                      .read_text(encoding="utf-8"))["adjudications"]


def test_settling_writes_one_class_across_every_observation(tmp_path):
    """⭐ THE OPERATION THE DATA MODEL SHOULD ALWAYS HAVE HAD. A human judges a
    MODULE; the platform stored that per OBSERVATION."""
    site = _site(tmp_path)
    n = resolve_contested_module(site, "trk:X:r0m0", "bypass_diode")
    assert n == 1                       # only the one that disagreed changed
    a = _adj(site)
    assert a["a"]["verdict_class"] == "bypass_diode"
    assert a["b"]["verdict_class"] == "bypass_diode"


def test_what_it_replaced_is_recorded(tmp_path):
    """⚠️ A changed human judgement is a fact about the corpus and must not
    vanish silently."""
    site = _site(tmp_path)
    resolve_contested_module(site, "trk:X:r0m0", "bypass_diode")
    assert _adj(site)["b"]["superseded_verdict_class"] == "multi_cell_hotspot"


def test_the_module_is_no_longer_contested(tmp_path):
    """🔴 THE POINT. After settling, it ships."""
    site = _site(tmp_path)
    resolve_contested_module(site, "trk:X:r0m0", "bypass_diode")
    adj = _adj(site)
    _, dets = _contested_world()
    got: dict = {}
    out = rank_confirmed(adj, dets, {}, top_n=10, collect=got)
    assert not got.get("contested_groups")
    assert len(out) == 2                # the settled module plus the other one


def test_it_never_touches_the_verdict_itself(tmp_path):
    """⛔ Nothing here has standing to turn a rejection into a confirmation."""
    site = _site(tmp_path)
    resolve_contested_module(site, "trk:X:r0m0", "bypass_diode")
    assert all(r["verdict"] == "confirmed" for r in _adj(site).values())


def test_it_leaves_other_modules_alone(tmp_path):
    site = _site(tmp_path)
    resolve_contested_module(site, "trk:X:r0m0", "bypass_diode")
    assert _adj(site)["c"]["verdict_class"] == "multi_cell_hotspot"


def test_an_unknown_key_refuses(tmp_path):
    """⛔ A typo that updated zero records would read exactly like success."""
    site = _site(tmp_path)
    with pytest.raises(ScreeningClaimError, match="nothing was changed"):
        resolve_contested_module(site, "trk:NOPE:r0m0", "bypass_diode")


def test_an_unknown_class_refuses(tmp_path):
    site = _site(tmp_path)
    with pytest.raises(ScreeningClaimError, match="not a class"):
        resolve_contested_module(site, "trk:X:r0m0", "sunburn")


def test_settling_twice_is_idempotent(tmp_path):
    site = _site(tmp_path)
    resolve_contested_module(site, "trk:X:r0m0", "bypass_diode")
    with pytest.raises(ScreeningClaimError, match="nothing was changed"):
        resolve_contested_module(site, "trk:X:r0m0", "bypass_diode")


# --------------------------------------------------------------------------
# The real corpus
# --------------------------------------------------------------------------

_SITE = pathlib.Path("sites/permian-block087-2026-08-11")


@pytest.mark.skipif(not (_SITE / "review_queue" / CONTESTED_WORKSHEET).is_file(),
                    reason="worksheet not generated in this checkout")
def test_the_real_worksheet_covers_every_withheld_module():
    """⭐ THE MEASUREMENT, KEPT. 10 modules withheld, 10 on the worksheet — a
    worksheet short of the withheld set would leave findings unreachable."""
    body = (_SITE / "review_queue" / CONTESTED_WORKSHEET).read_text(
        encoding="utf-8")
    assert body.count("\n* Module key: ") == 10
    assert "10 module(s) to settle" in body


# --------------------------------------------------------------------------
# The page the operator actually works from
# --------------------------------------------------------------------------
#
# ⛔ The markdown worksheet can only NAME crop paths. The decision is "is this
# whole substring warm, or one hot patch within a module", which cannot be made
# from a filename — and opening sixty PNGs one at a time is how a ten-minute
# job becomes one nobody does.


#: A real 1x1 PNG. ⛔ The self-containment test needs crops that EXIST — with
#: no file on disk the page renders its "missing" tile and emits no <img> at
#: all, so an assertion about `src` attributes would pass by finding none.
_PNG = bytes.fromhex(
    "89504e470d0a1a0a"                          # signature
    "0000000d49484452000000010000000108060000001f15c489"   # IHDR 1x1 RGBA
    "0000000a49444154789c63000100000500010d0a2db4"         # IDAT
    "0000000049454e44ae426082")                            # IEND


def _with_crops(tmp_path, groups):
    """Write a crop file for every thumbnail the groups reference."""
    thumbs = tmp_path / "analysis" / "thumbnails"
    thumbs.mkdir(parents=True, exist_ok=True)
    for g in groups:
        for i, o in enumerate(g["observations"]):
            for field in ("thermal_thumbnail", "rgb_thumbnail"):
                if not o.get(field):
                    o[field] = "thumbnails/%s_%d_%s.png" % (
                        g["key"].replace(":", "_"), i, field.split("_")[0])
                (tmp_path / "analysis" / o[field]).write_bytes(_PNG)
    return groups


def _page(tmp_path, groups=None, with_crops=True):
    from tnv.contested_review_page import write_contested_review_page

    if groups is None:
        adj, dets = _contested_world()
        got: dict = {}
        rank_confirmed(adj, dets, {}, top_n=10, collect=got)
        groups = got["contested_groups"]
    if with_crops:
        _with_crops(tmp_path, groups)
    return write_contested_review_page(tmp_path, groups)


def test_the_page_is_self_contained(tmp_path):
    """Every image is a data URI, so the page survives being moved or copied
    to another machine. A relative `src` would render as broken evidence."""
    import re

    body = _page(tmp_path).read_text(encoding="utf-8")
    srcs = re.findall(r"<img src='([^']*)'", body)
    assert srcs, "no images rendered at all"
    assert all(s.startswith("data:image/png;base64,") for s in srcs), (
        "a crop is referenced by path; the page is not self-contained")


def test_a_missing_crop_is_visible_not_blank(tmp_path):
    """⛔ A view whose image is gone must not look like a view with nothing to
    see — that reads as evidence of absence."""
    groups = [{
        "key": "trk:X:r0m0",
        "module_id": "f0:r0m0",
        "classes": ["bypass_diode", "multi_cell_hotspot"],
        "observations": [
            {"verdict_class": "bypass_diode", "delta_t_c": 7.8,
             "source_frame_name": "F0.JPG",
             "thermal_thumbnail": "thumbnails/gone_t.png",
             "rgb_thumbnail": "thumbnails/gone_r.png"},
        ],
    }]
    body = _page(tmp_path, groups, with_crops=False).read_text(
        encoding="utf-8")
    assert "crop<br>missing" in body


def test_the_page_says_it_is_not_for_a_customer(tmp_path):
    """🔴 Confidential thermal crops of a named site, showing judgements that
    are NOT settled. It must say so on its own face."""
    body = _page(tmp_path).read_text(encoding="utf-8")
    assert "not for a customer" in body.lower()


def test_it_carries_the_command_for_each_candidate_class(tmp_path):
    """An operator decides, then has to run something. Both options are
    copy-ready so the decision is the only work."""
    body = _page(tmp_path).read_text(encoding="utf-8")
    assert body.count("data-cmd=") == 2
    assert "--resolve trk:X:r0m0=bypass_diode" in body
    assert "--resolve trk:X:r0m0=multi_cell_hotspot" in body


def test_it_shows_how_many_views_said_each_class(tmp_path):
    """Not a vote — the operator still decides — but a 3-vs-1 split is
    information they should not have to count by eye."""
    body = _page(tmp_path).read_text(encoding="utf-8")
    assert "view said this" in body


def test_the_two_classes_are_tinted_differently(tmp_path):
    """The whole decision is "which of these two", so which views said which
    has to read at a glance rather than from every caption."""
    from tnv.contested_review_page import _CLASS_TINT

    body = _page(tmp_path).read_text(encoding="utf-8")
    assert all(t in body for t in _CLASS_TINT[:2])


def test_html_in_the_data_cannot_break_the_page(tmp_path):
    """⛔ Class names and frame names come from config and from a camera, not
    from this module. An unescaped one would corrupt the markup."""
    groups = [{
        "key": "trk:<script>alert(1)</script>",
        "module_id": "m",
        "classes": ["a<b", "c&d"],
        "observations": [{"verdict_class": "a<b", "delta_t_c": 1.0,
                          "source_frame_name": "<img onerror=x>",
                          "thermal_thumbnail": None, "rgb_thumbnail": None}],
    }]
    body = _page(tmp_path, groups, with_crops=False).read_text(
        encoding="utf-8")
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;" in body
    assert "<img onerror=x>" not in body


def test_the_page_lives_beside_the_worksheet(tmp_path):
    """Same directory, same audience, never near a deliverable."""
    p = _page(tmp_path)
    assert p.parent.name == "review_queue"
    assert "deliverable" not in str(p)


def test_contested_writes_both_artefacts():
    """The markdown stays for grep and diff; the page is what gets worked
    from. A CLI that wrote only one of them would leave one of those broken."""
    import inspect

    from tnv import screening

    src = inspect.getsource(screening.cli)
    assert "write_contested_worksheet(site_dir, groups)" in src
    assert "write_contested_review_page(site_dir, groups)" in src
