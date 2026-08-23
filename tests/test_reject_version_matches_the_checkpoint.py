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
