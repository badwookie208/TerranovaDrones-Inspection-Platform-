"""Machine-local delivery credentials.

The credentials the delivery channels need are **operator-machine
state**, not customer state: they authenticate *this workstation* to a
service, they're identical across every customer the operator serves,
and they must never enter version control. ``customers/`` is a tracked
directory mirrored to GitHub, so a secret written into a
``customer.toml`` is a secret published to the remote.

Storage layout: ``~/.tnv/delivery.toml`` — the same per-OS-user
convention already used by :mod:`tnv.last_aircraft_cache`
(``~/.tnv/last_aircraft.toml``) and the DJI SDK locator
(``~/.tnv/dji_sdk.toml``)::

    # ~/.tnv/delivery.toml
    [cloud_publish]
    secret = "…"

Resolution order for the cloud-publish shared secret, highest first:

1. ``$TNV_CLOUD_PUBLISH_SECRET`` — for CI and for scripts driving many
   sites non-interactively. Deliberately NOT the daily-flow mechanism
   (Strategic Priority #2: no env vars in the operator's daily flow).
2. ``~/.tnv/delivery.toml``'s ``[cloud_publish].secret`` — **the
   operator path**, and the file the delivery-settings dialog (gap-review
   C2) will read and write once it exists.
3. ``[delivery.cloud_publish].secret`` in ``customer.toml`` —
   back-compat for existing configs and test fixtures. Supported, but a
   value here is logged as a warning: it means a live credential is
   sitting in a tracked file.

The machine-local file deliberately outranks ``customer.toml`` so that a
placeholder or stale value committed by someone else cannot override the
real credential on the operator's own machine.

Contract: reads never raise. A missing or malformed file resolves to the
next source in the order above, exactly like a missing one.
"""
from __future__ import annotations

import logging
import os
import tomllib
from pathlib import Path
from typing import Any, Mapping

logger = logging.getLogger(__name__)

ENV_CLOUD_PUBLISH_SECRET = "TNV_CLOUD_PUBLISH_SECRET"
"""Env-var override for the cloud-publish shared secret (CI / scripted runs)."""

_CLOUD_PUBLISH_SECTION = "cloud_publish"


def resolve_credentials_path() -> Path:
    """Return ``~/.tnv/delivery.toml`` resolved against the OS user's home.

    The file is never created by this module — it's written by the
    operator (or, later, by the delivery-settings dialog). A missing file
    is an ordinary "not configured here" state, not an error.
    """
    return Path.home() / ".tnv" / "delivery.toml"


def load_delivery_credentials() -> dict[str, Any]:
    """Return the parsed ``~/.tnv/delivery.toml``, or ``{}``.

    Best-effort: a missing file, an unreadable file, and a malformed file
    all resolve to ``{}`` so a broken credentials file degrades to
    "unconfigured" rather than breaking a delivery run. The parse failure
    is logged at WARNING (a malformed file is usually a typo the operator
    wants to know about); a merely-absent file logs nothing.

    Decoded as ``utf-8-sig`` so a **UTF-8 BOM is tolerated**. This file is
    hand-created by an operator on Windows, where the obvious ways to write
    it — ``Out-File``, ``>``, Notepad's "UTF-8" — all emit a BOM. Feeding
    that to ``tomllib.load`` (which reads bytes) fails with the maximally
    unhelpful "Invalid statement (at line 1, column 1)" while the file
    looks perfect on screen. The operator did nothing wrong, so this reads
    the file rather than blaming them (Strategic Priority #2).
    """
    path = resolve_credentials_path()
    if not path.is_file():
        return {}
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning(
            "delivery credentials: could not read %s (%s) — treating as "
            "unconfigured. The file must be UTF-8 text.",
            path, exc,
        )
        return {}
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        logger.warning(
            "delivery credentials: could not parse %s (%s) — treating as "
            "unconfigured; check the file for a TOML syntax error",
            path, exc,
        )
        return {}
    return doc if isinstance(doc, dict) else {}


def resolve_cloud_publish_secret(cloud_cfg: Mapping[str, Any] | None = None) -> str:
    """Return the cloud-publish shared secret, or ``""`` if unconfigured.

    *cloud_cfg* is the ``[delivery.cloud_publish]`` block from
    ``customer.toml`` — consulted last, only for back-compat. See the
    module docstring for the full precedence order.

    The returned value is used two ways depending on how the *cloud* is
    configured (see :mod:`tnv.delivery.saas`): as the HMAC key for the
    ``X-Terranova-Signature`` service token when the backend has
    ``EDGE_INGEST_SHARED_SECRET`` set, and as the ``Authorization:
    Bearer`` value otherwise. Both come from this one resolution, so the
    two call sites in :mod:`tnv.delivery.ship` cannot drift apart.
    """
    from_env = os.environ.get(ENV_CLOUD_PUBLISH_SECRET, "").strip()
    if from_env:
        return from_env

    section = load_delivery_credentials().get(_CLOUD_PUBLISH_SECTION)
    if isinstance(section, Mapping):
        from_file = section.get("secret")
        if isinstance(from_file, str) and from_file.strip():
            return from_file.strip()

    if isinstance(cloud_cfg, Mapping):
        from_customer_toml = cloud_cfg.get("secret")
        if isinstance(from_customer_toml, str) and from_customer_toml.strip():
            logger.warning(
                "delivery credentials: using the cloud-publish secret from "
                "customer.toml. customers/ is version-controlled — move this "
                "value to %s under [cloud_publish].secret and delete it from "
                "the committed file.",
                resolve_credentials_path(),
            )
            return from_customer_toml.strip()

    return ""


__all__ = [
    "ENV_CLOUD_PUBLISH_SECRET",
    "load_delivery_credentials",
    "resolve_cloud_publish_secret",
    "resolve_credentials_path",
]
