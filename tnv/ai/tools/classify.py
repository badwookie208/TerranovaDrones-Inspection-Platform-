"""Anomaly re-categorisation tool (side-effect): a VERDICT, then the overlay.

PR δ''.2 of the adaptive-assistant arc. The model invokes this when the
operator says things like "this finding is mis-classified; change it to
bypass_diode". **Side-effect tool.**

🔴 WHY IT WRITES A VERDICT AND NOT ``anomalies.json``. The first cut
edited ``analysis/anomalies.json`` in place: ``class_slug``, a free-text
``class_name`` and ``severity`` from the model's own inputs, and nothing
else. Three things were wrong with that at once (code review 2026-10-22):

* ``tnv.analyze`` REBUILDS ``anomalies.json`` from ``raw_anomalies.json``
  plus ``review_queue/adjudications.json`` on every run, so the edit was
  wiped by the next Process run and left no verdict behind.
* It bypassed the one re-class path the platform has, ``tnv.verdicts
  .apply_verdicts``: the record kept the OLD class's ``recommended_action``
  under the new heading, ``class_source`` still said ``model``,
  ``model_class_slug`` was never recorded and the model's ``confidence``
  stayed beside a class it was not computed for.
* It moved ``severity``, which a verdict deliberately never does —
  severity stays on the ΔT the camera measured (``tnv.verdicts``).

Now the tool records a ``confirmed`` adjudication naming the new class in
``review_queue/adjudications.json`` — the durable record of human
judgement, keyed and merged exactly as the review panel's Save is — and
re-runs ``tnv.analyze`` so the overlay rebuilds ``anomalies.json``. The
class label, the action (with the verify-on-site rule below the class
floor), ``class_source = "inspector"`` and ``model_class_slug`` all come
from that one path. The change survives every later Process run because
it IS the verdict the run reads.

The panel layer (PR δ''.3) is responsible for the operator-approval modal
before this tool runs; the ``approved_by_operator`` flag in the
:data:`tnv.ai.tools.AI_ASSISTANCE_TOOL_CALL` audit event records the
approval traversal. The verdict's ``actor`` is the operator seat the app
runs from (``operator:<git user.email or USERNAME>``, the same string the
review panel writes) — a seat, not an attestation — and its ``notes``
say the assistant proposed it, so the review panel shows where the
verdict came from. It carries NO ``keyed_at_utc``: nobody pressed a key,
and the throughput measurement reads that field as one.

Cloud-egress gate: only available against ``public`` +
``farmer_confidential`` sensitivity classes. Re-categorising a
substation / methane anomaly via a cloud LLM is a compliance gate this
PR doesn't open.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ._types import ToolDef

logger = logging.getLogger(__name__)

#: Tool name for the registry / Anthropic SDK.
RECATEGORISE_TOOL_NAME = "classify.recategorise"

#: Prefix of the verdict's ``notes``: the review panel shows it, so an
#: operator can tell a verdict the assistant proposed from one they keyed.
ASSISTANT_NOTE_PREFIX = "assistant re-class (classify.recategorise), operator-approved"


def _result(status: str, site_dir: str, anomaly_id: str, new_class_slug: str,
            *, old_class_slug=None, wrote_file: bool = False,
            overlay_applied: bool = False, overlay_error=None,
            recommended_action=None) -> dict:
    return {
        "status": status,
        "anomaly_id": anomaly_id,
        "old_class_slug": old_class_slug,
        "new_class_slug": new_class_slug,
        "wrote_file": wrote_file,
        "overlay_applied": overlay_applied,
        "overlay_error": overlay_error,
        "recommended_action": recommended_action,
        "site_id": Path(site_dir).name,
    }


def _class_config() -> dict:
    from tnv.classify import _load_thresholds

    return dict(_load_thresholds().get("anomaly_classes") or {})


def recategorise_tool(
    site_dir: str,
    *,
    anomaly_id: str,
    new_class_slug: str,
    note: str | None = None,
) -> dict:
    """Re-classify one anomaly of *site_dir* by recording a confirmed
    verdict with *new_class_slug* and re-running the analysis overlay.

    Returns a dict with ``status``, ``anomaly_id``, ``old_class_slug``,
    ``new_class_slug``, ``wrote_file`` (the verdict is on disk),
    ``overlay_applied`` (``anomalies.json`` was rebuilt from it),
    ``overlay_error``, ``recommended_action`` (the record's action after
    the overlay, or ``None``) and ``site_id``.

    ``status``:

    * ``"ok"`` — verdict recorded AND the overlay rebuilt the record.
    * ``"verdict_recorded_overlay_failed"`` — the verdict is on disk and
      will be applied by the next Process run, but ``tnv.analyze`` raised
      (``overlay_error`` says why). Not ``"ok"``: the analysis outputs may
      be untouched or PARTIALLY rebuilt (the run writes ``anomalies.json``
      before the summary and exports); ``overlay_applied`` says whether
      the record itself now carries the class. Re-run Process.
    * ``"verdict_recorded_not_applied"`` — the run completed but the
      verdict joined no record: the anomaly id the tool found in
      ``anomalies.json`` is not in the current ``raw_anomalies.json``
      (detect re-ran since; ids are per-run). The verdict is on disk under
      an id nothing will match; the record is unchanged.
    * ``"adjudications_unreadable"`` — ``review_queue/adjudications.json``
      exists but cannot be parsed; nothing written, because writing would
      REPLACE every prior verdict on the site with this one.
    * ``"unknown_class"`` — *new_class_slug* is not a configured class;
      nothing written.
    * ``"reject_class_is_not_a_verdict"`` — *new_class_slug* is a
      configured class of severity ``Reject`` (``reflection_artifact``): a
      finding that IS a reflection is a rejection, which the overlay refuses
      to read as a confirmation and withholds instead (``tnv.verdicts``).
      Nothing written; the operator rejects it in the review panel.
    * ``"not_found"`` / ``"file_missing"`` / ``"read_failed"`` /
      ``"malformed_anomalies_json"`` — the anomaly could not be found in
      ``analysis/anomalies.json``; nothing written.
    * ``"verdict_write_failed"`` — the adjudications file could not be
      written; nothing changed.

    Side-effect: writes a verdict into ``review_queue/adjudications.json``
    and rebuilds the analysis outputs. The panel must require operator
    approval before invoking this tool.
    """
    site = Path(site_dir)
    classes = _class_config()
    if new_class_slug not in classes:
        return _result("unknown_class", site_dir, anomaly_id, new_class_slug)
    if str(classes[new_class_slug].get("severity", "")).lower() == "reject":
        return _result("reject_class_is_not_a_verdict", site_dir, anomaly_id, new_class_slug)

    path = site / "analysis" / "anomalies.json"
    if not path.is_file():
        return _result("file_missing", site_dir, anomaly_id, new_class_slug)
    try:
        with open(path, encoding="utf-8") as f:
            anomalies = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("recategorise_tool: could not read %s: %s", path, exc)
        return _result("read_failed", site_dir, anomaly_id, new_class_slug)
    if not isinstance(anomalies, list):
        return _result("malformed_anomalies_json", site_dir, anomaly_id, new_class_slug)

    old_class_slug = None
    for record in anomalies:
        if isinstance(record, dict) and record.get("id") == anomaly_id:
            old_class_slug = record.get("class_slug")
            break
    else:
        return _result("not_found", site_dir, anomaly_id, new_class_slug)

    # The verdict, keyed and merged as the review panel's Save keys and
    # merges: the whole file is passed back so no other verdict is lost,
    # and `save_adjudications` stamps decision times, module ids and
    # locators itself.
    from tnv.post_commit_hook import _git_actor
    from tnv.review_queue import ACTOR_FIELD, load_adjudications, save_adjudications

    merged = dict(load_adjudications(site))
    if not merged and not _adjudications_file_readable(site):
        # `load_adjudications` answers {} for a MISSING file and for a
        # CORRUPT one alike; through this tool the second would become a
        # valid one-verdict file, every prior human verdict gone, status ok
        # (silent-failure review 2026-10-22). Nothing is written.
        return _result("adjudications_unreadable", site_dir, anomaly_id,
                       new_class_slug, old_class_slug=old_class_slug)
    prior = dict(merged.get(anomaly_id) or {})
    # A verdict already on this item is REPLACED. The record is built
    # FRESH, as the panel builds its own: a prior record passed back whole
    # would keep its `decided_at_utc` ("the caller knows better") and date
    # this decision to the old one, carry keypress facts (when it was
    # shown, for how long) that describe the OLD decision beside a new
    # instant (measurement review 2026-10-20), and keep a rejection reason
    # for a verdict that no longer stands. What it WAS is recorded, not
    # dropped: `superseded_verdict` / `superseded_verdict_class` (the
    # review queue's own fields) and the old notes inside the new ones, so
    # the panel still shows them. Only `module_id`, the join key that
    # survives a re-detect, is carried.
    #
    # ⛔ NO `keyed_at_utc`. Nobody pressed a key: that field is the panel's,
    # and the sole input to `tnv adjudication-throughput`, which would read
    # an assistant re-class as a keypress and the time before it as
    # adjudication labour in the figures the price rests on (code review
    # 2026-10-22). `actor` without a keypress is kept as sent — "a
    # command-line writer may name who decided without timing it" — and
    # `save_adjudications` stamps `decided_at_utc` for the new decision.
    verdict = {k: prior[k] for k in ("module_id",) if prior.get(k)}
    notes = f"{ASSISTANT_NOTE_PREFIX}: {note}" if note else ASSISTANT_NOTE_PREFIX
    if prior.get("notes"):
        notes = f"{notes} (previously: {prior['notes']})"
    if prior.get("verdict") and prior.get("verdict") != "confirmed":
        verdict["superseded_verdict"] = prior["verdict"]
    if prior.get("verdict_class") and prior.get("verdict_class") != new_class_slug:
        verdict["superseded_verdict_class"] = prior["verdict_class"]
    verdict.update({
        "verdict": "confirmed",
        "verdict_class": new_class_slug,
        "notes": notes,
        ACTOR_FIELD: _git_actor(site),
    })
    merged[anomaly_id] = verdict
    try:
        save_adjudications(site, merged)
    except Exception as exc:  # noqa: BLE001 - the tool reports, the panel shows
        logger.warning("recategorise_tool: could not write the verdict for %s: %s",
                       site, exc)
        return _result("verdict_write_failed", site_dir, anomaly_id, new_class_slug,
                       old_class_slug=old_class_slug)

    # The overlay: the same run the Process panel performs, so the record
    # every deliverable reads is rebuilt by the one re-class path.
    try:
        from tnv.analyze import run as analyze_run

        analyze_run(site)
    except Exception as exc:  # noqa: BLE001 - the verdict is on disk either way
        logger.exception("recategorise_tool: verdict recorded for %s but the "
                         "analysis overlay failed", site)
        # The run writes anomalies.json BEFORE the summary and the exports:
        # a failure late in it leaves the record rebuilt and the rest stale.
        # Report what the record actually says, not what the plan was.
        after = _record_after(path, anomaly_id)
        return _result("verdict_recorded_overlay_failed", site_dir, anomaly_id,
                       new_class_slug, old_class_slug=old_class_slug, wrote_file=True,
                       overlay_applied=after.get("class_slug") == new_class_slug,
                       overlay_error=f"{type(exc).__name__}: {exc}",
                       recommended_action=after.get("recommended_action"))

    after = _record_after(path, anomaly_id)
    if after.get("class_slug") != new_class_slug:
        # The run completed and the verdict joined nothing: the id the tool
        # found in a stale anomalies.json is not in the current raw
        # anomalies (ids are per detect run), so the rebuilt file no longer
        # carries it, or carries it under the model's class. Not ok.
        return _result("verdict_recorded_not_applied", site_dir, anomaly_id,
                       new_class_slug, old_class_slug=old_class_slug, wrote_file=True,
                       overlay_error=("the verdict joined no record of the current "
                                      "analysis (anomaly id not in raw_anomalies.json)"))
    return _result("ok", site_dir, anomaly_id, new_class_slug,
                   old_class_slug=old_class_slug, wrote_file=True,
                   overlay_applied=True, recommended_action=after.get("recommended_action"))


def _record_after(path: Path, anomaly_id: str) -> dict:
    """The record for ``anomaly_id`` as ``anomalies.json`` now has it, or
    ``{}`` when the file has no such record or cannot be read."""
    try:
        for record in json.loads(path.read_text(encoding="utf-8")):
            if isinstance(record, dict) and record.get("id") == anomaly_id:
                return record
    except (OSError, ValueError):
        logger.warning("recategorise_tool: could not re-read %s after the run",
                       path, exc_info=True)
    return {}


def _adjudications_file_readable(site: Path) -> bool:
    """False when the adjudications file EXISTS but is not the JSON object
    the review queue writes — the one case `load_adjudications`'s {} hides."""
    from tnv.review_queue import ADJUDICATIONS_FILENAME, REVIEW_QUEUE_DIRNAME

    f = site / REVIEW_QUEUE_DIRNAME / ADJUDICATIONS_FILENAME
    if not f.is_file():
        return True
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and isinstance(data.get("adjudications"), dict)


def _summarise_recategorise(outputs: dict) -> dict:
    """Audit summary: status + IDs + old/new class + whether the verdict
    was written and the overlay applied. Captures everything compliance
    needs to verify the side-effect ran as expected; no full anomaly
    payload."""
    return {
        "status": outputs.get("status", ""),
        "anomaly_id": outputs.get("anomaly_id", ""),
        "old_class_slug": outputs.get("old_class_slug"),
        "new_class_slug": outputs.get("new_class_slug", ""),
        "wrote_file": outputs.get("wrote_file", False),
        "overlay_applied": outputs.get("overlay_applied", False),
        "overlay_error": outputs.get("overlay_error"),
        "site_id": outputs.get("site_id", ""),
    }


RECATEGORISE_TOOL = ToolDef(
    name=RECATEGORISE_TOOL_NAME,
    description=(
        "Re-classify one anomaly: records a confirmed verdict with the new "
        "class in the site's review_queue/adjudications.json (as the review "
        "panel would) and re-runs the analysis so anomalies.json carries the "
        "new class, its label and its recommended action. Side-effect: "
        "writes the verdict and rebuilds the analysis outputs on disk. Use "
        "only when the operator has explicitly confirmed the change. The "
        "class must be one of the configured anomaly classes."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "site_dir": {
                "type": "string",
                "description": "Absolute path to the inspection site directory.",
            },
            "anomaly_id": {
                "type": "string",
                "description": "The anomaly's `id` field (e.g. 'A-001').",
            },
            "new_class_slug": {
                "type": "string",
                "description": (
                    "The configured class slug to assign (e.g. 'bypass_diode'). "
                    "The label, severity band and recommended action follow "
                    "from the class configuration, not from the request."
                ),
            },
            "note": {
                "type": ["string", "null"],
                "description": (
                    "Optional: why, in the operator's words. Recorded on the "
                    "verdict's notes beside the assistant marker."
                ),
            },
        },
        "required": ["site_dir", "anomaly_id", "new_class_slug"],
    },
    callable=recategorise_tool,
    allowed_sensitivity_classes=(
        "public",
        "farmer_confidential",
    ),
    side_effects=True,
    summarise_output=_summarise_recategorise,
)
