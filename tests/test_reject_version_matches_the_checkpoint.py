"""The `reject` registry row must name the checkpoint that actually loads.

`ml/inference/solar/thermal/models/artifact_rejector.py` says it outright:

    ⚠️ This and the "reject" row in `_version.py` MUST move together. If the file
    says 0.2.0 and the registry says 0.1.0, the stamped version is a lie.

They had drifted — registry 0.2.0, checkpoint 0.3.0 — from the 2026-08-19 retrain
until 2026-08-23. Nothing lied, because `detect._artifact_rejector_version()` reads
the version off the LOADED checkpoint and no code reads the registry row at all. But
"wrong and unread" is one refactor away from "wrong and read", and the registry is
the file a human consults to answer *what version is the rejector?*

This ties the two together so the next retrain cannot land one without the other.
"""

from __future__ import annotations

import pytest


def test_the_registry_row_names_the_default_checkpoint():
    from ml.inference.solar.thermal._version import MODEL_VERSION_REGISTRY
    from ml.inference.solar.thermal.models import artifact_rejector as ar

    row = MODEL_VERSION_REGISTRY["reject"]
    assert f"{row}.joblib" == ar._DEFAULT_CKPT, (
        "the `reject` registry row and _DEFAULT_CKPT have drifted apart — a "
        "retrain moved one without the other"
    )


def test_the_registry_row_matches_the_version_INSIDE_the_checkpoint():
    """Stronger than the filename check: the artefact's own `model_version` is
    what gets stamped onto every detection, so that is what the registry must
    agree with. A correctly-named file carrying the wrong metadata would pass the
    test above and still stamp a lie."""
    joblib = pytest.importorskip("joblib")
    from pathlib import Path

    from ml.inference.solar.thermal._version import MODEL_VERSION_REGISTRY
    from ml.inference.solar.thermal.models import artifact_rejector as ar

    ckpt = Path(ar._CKPT_DIR) / ar._DEFAULT_CKPT
    if not ckpt.is_file():
        pytest.skip(f"checkpoint not present: {ckpt}")

    inside = joblib.load(ckpt).get("model_version")
    assert inside == str(MODEL_VERSION_REGISTRY["reject"]), (
        f"checkpoint says {inside!r}, registry says "
        f"{str(MODEL_VERSION_REGISTRY['reject'])!r}"
    )


# ---------------------------------------------------------------------------
# The MODEL CARD is the third copy of this version, and the only one a human
# reads before touching the model. It had no guard at all until 2026-08-27, and
# it had drifted twice over: it named `0.2.0-candidate` while `0.3.0` shipped,
# and it described the score as consumed only for queue ORDER — under a heading
# reading "🔴 Out-of-scope use — it does not reject anything" — while
# `tnv/suppression.py` had been withholding customer findings on it since #681.
#
# The two tests above tie the registry to the checkpoint. These tie the CARD to
# the checkpoint and to what the code actually does with the score.
# ---------------------------------------------------------------------------

CARD = "ml/cards/solar/thermal/artifact_rejector.md"


def _card_text():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    return (root / CARD).read_text(encoding="utf-8")


def test_the_card_names_the_version_that_actually_loads():
    """A card naming a stale stage sends every reader to the wrong numbers."""
    import re

    from ml.inference.solar.thermal.detect import _artifact_rejector_version

    shipped = _artifact_rejector_version()
    if shipped is None:
        pytest.skip("no checkpoint on this machine")

    m = re.search(r"Model version \(current stage\): `([^`]+)`", _card_text())
    assert m, "the card no longer states a current stage in the expected form"
    assert m.group(1) == shipped, (
        f"the model card says `{m.group(1)}` but the checkpoint that loads is "
        f"`{shipped}` — the card is the document a human reads before touching "
        f"this model"
    )


def test_the_card_does_not_claim_the_score_is_unused_while_it_gates_delivery():
    """⛔ The card described a live customer-facing gate as inert.

    This asserts the claim against the CODE rather than against a fixed string:
    if `tnv.suppression` can withhold on this score, the card must say so, and
    must not carry the old "it does not reject anything" heading.
    """
    from tnv import suppression

    text = _card_text()
    gate_is_live = suppression.suppression_threshold() is not None

    if not gate_is_live:
        pytest.skip("suppression is inert on this checkpoint; nothing to claim")

    assert "## 🔴 Out-of-scope use — it does not reject anything" not in text, (
        "the suppression gate is LIVE but the card still heads its scope "
        "section with 'it does not reject anything'"
    )
    assert "tnv/suppression.py" in text, (
        "the card must name the consumer that decides what a customer is shown"
    )


def test_the_card_does_not_restate_the_suppression_threshold():
    """One quantity in two places drifts, and here it did: the card's own
    "SHIPPING model" table held `0.906601` / 5% cost while the checkpoint carried
    `0.7343239124519392` / 10% after the 2026-08-23 re-decision.

    The threshold is a measurement paired to a model and lives in the artifact.
    A card that repeats it can only go stale, so the value must appear at most
    once — in the cost section that explains the owner decision behind it.
    """
    import re

    from tnv import suppression

    thr = suppression.suppression_threshold()
    if thr is None:
        pytest.skip("no threshold on this checkpoint")

    text = _card_text()
    # Historical values quoted as history are fine; the CURRENT one repeated as
    # fact is what drifts.
    # NB `repr` and `str` of a float are the same string in Python 3 — counting
    # both double-counts every occurrence, which is how this test first failed
    # against a card that was already correct.
    hits = len(re.findall(re.escape(repr(thr)), text))
    assert hits <= 1, (
        f"the live threshold {thr} appears {hits} times in the card; keep it in "
        f"one place or it will drift again"
    )
