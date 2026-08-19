"""Presigned URLs for customer-confidential objects.

The storage bucket serves two very different populations of object:

* ``orgs/{org_id}/logo.*`` — org logos, deliberately world-readable. The bucket
  policy in ``docs/operator/runbooks/render-deploy.md`` grants anonymous
  ``s3:GetObject`` on ``/orgs/*`` and nothing else.
* everything else, under ``sites/`` — report PDFs, defect photos, orthomosaics,
  uploaded documents. Customer-confidential (ADR-0032).

Until this module, the API returned the raw ``s3://bucket/key`` URI and the
frontend concatenated it onto ``NEXT_PUBLIC_S3_PUBLIC_URL``, signing nothing.
That works only while the bucket is world-readable at ``/*``, which is exactly
what the runbook forbids — and it means a forwarded report URL is an
unrevocable, unauthenticated grant to that object, because object keys are
deterministic.

🔑 WHY SIGNING LIVES IN THE SCHEMA, NOT THE SERVICE. A missed field FAILS OPEN
and does so INVISIBLY: an unsigned URL still renders perfectly today, and only
becomes a leak once the bucket policy is scoped. There is no test that naturally
goes red. So the rule is enforced at the one place every response passes
through — Pydantic serialization — and
``tests/test_object_url_signing.py::test_every_returned_url_field_is_signed``
walks every route's response model and fails on any ``*_url`` field that is
neither signed nor explicitly listed as public.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Annotated, Optional

from pydantic import PlainSerializer

logger = logging.getLogger(__name__)

#: Key prefixes the bucket policy makes world-readable. Objects under these are
#: returned UNSIGNED so the frontend keeps building a plain public URL for them:
#: a logo is fetched by every page, is not confidential, and a 15-minute
#: signature on it would only add churn.
#:
#: 🔴 Adding a prefix here makes those objects publicly readable FOREVER by way
#: of the bucket policy, not merely unsigned. It is a security decision, not a
#: caching one.
PUBLIC_KEY_PREFIXES: tuple[str, ...] = ("orgs/",)

#: How long a signature stays valid. Short enough that a leaked or forwarded URL
#: stops working within the hour, long enough that a customer can open a report,
#: read it, and still download the ortho. S3 checks the signature when the
#: request STARTS, so a large download already in flight is not interrupted.
SIGNED_URL_EXPIRY_SECONDS: int = 900

_S3_SCHEME = "s3://"


@lru_cache(maxsize=1)
def _store():
    """The process-wide store, built once.

    Cached because ``make_store_from_settings`` constructs an ``S3Store`` whose
    ``__init__`` calls ``head_bucket`` — a network round trip. Signing is
    otherwise a local HMAC with no I/O, and a response can carry dozens of URLs,
    so building a store per URL would turn a free operation into an N+1.
    """
    from app.ingestion.storage import make_store_from_settings

    return make_store_from_settings()


def _split_s3_uri(uri: str) -> Optional[tuple[str, str]]:
    """``s3://bucket/key`` -> ``(bucket, key)``; None when it is not one."""
    if not uri.startswith(_S3_SCHEME):
        return None
    rest = uri[len(_S3_SCHEME):]
    bucket, sep, key = rest.partition("/")
    if not bucket or not sep or not key:
        return None
    return bucket, key


#: Set once the "cannot sign" warning has been emitted, so a response carrying
#: many URLs logs one line rather than one per field.
_warned_cannot_sign = False


def _warn_cannot_sign_once(key: str) -> None:
    global _warned_cannot_sign
    if _warned_cannot_sign:
        return
    _warned_cannot_sign = True
    logger.warning(
        "OBJECT SIGNING UNAVAILABLE - %s cannot presign, so confidential object "
        "URLs are being returned UNSIGNED (first was %r). In a deployment this "
        "means S3_ENDPOINT/S3_BUCKET are unset and make_store_from_settings fell "
        "back to LocalStore. Customers will get raw s3:// URIs that their browser "
        "cannot fetch.",
        type(_store()).__name__,
        key,
    )


def signing_status() -> tuple[bool, str]:
    """``(can_sign, store_class_name)`` - for the startup banner.

    Probes with a throwaway key rather than type-checking the store, so it
    reports what will ACTUALLY happen rather than what the class implies.
    """
    try:
        store = _store()
        probe = store.presigned_url("sites/__signing_probe__", expires_in=60)
        return bool(probe), type(store).__name__
    except Exception:  # noqa: BLE001
        logger.exception("object signing probe failed")
        return False, "unknown"


def sign_object_uri(uri: Optional[str]) -> Optional[str]:
    """Presign a stored object URI for browser use. Total function — never raises.

    Passes through unchanged, deliberately:

    * ``None`` / empty — nothing to sign;
    * anything that is not ``s3://`` — ``http(s)://`` values are already usable
      (and ``DocumentRow.download_url`` carries an ``/api/v1`` route when its
      ``kind`` is ``api_pdf``), and ``file://`` from ``LocalStore`` is not
      browser-fetchable at all, which the frontend already renders as a fallback;
    * keys under :data:`PUBLIC_KEY_PREFIXES` — world-readable by bucket policy.

    On any failure it returns the URI UNCHANGED rather than None or a raise. That
    is the deliberate trade: a response that 500s or silently blanks every image
    is a worse outcome than one that briefly renders the pre-existing behaviour,
    and the failure is logged. Note this makes the fallback FAIL OPEN — which is
    acceptable only because the object is unreachable anyway once the bucket
    policy is scoped, so the URL simply 403s in the browser instead of leaking.
    """
    if not uri:
        return uri

    parts = _split_s3_uri(uri)
    if parts is None:
        return uri
    _bucket, key = parts

    if key.startswith(PUBLIC_KEY_PREFIXES):
        return uri

    try:
        signed = _store().presigned_url(key, expires_in=SIGNED_URL_EXPIRY_SECONDS)
    except Exception:  # noqa: BLE001 - a signing failure must not 500 the response
        logger.exception("presigning failed for key %r; returning the raw URI", key)
        return uri

    if not signed:
        # 🔴 The store cannot sign. In dev that is LocalStore and unchanged is
        # correct — but in a deployment it means S3_ENDPOINT/S3_BUCKET are unset,
        # `make_store_from_settings` fell back to LocalStore, and EVERY
        # confidential URL is going out raw.
        #
        # This used to return silently, which cost a production diagnosis on
        # 2026-08-18: presigning shipped, customers still got raw s3:// URLs, and
        # nothing anywhere said so. An unsigned URL looks exactly like a signed
        # one until someone clicks it, so the only way this surfaces is if the
        # code says it out loud. Logged once per process, not per URL — a report
        # page can carry dozens and a flooded log is its own kind of silence.
        _warn_cannot_sign_once(key)
        return uri
    return signed


def sign_embedded_object_uris(value):
    """Recursively sign every ``s3://`` string inside an UNTYPED JSON payload.

    🔴 WHY THIS EXISTS. The ``*_url`` rule enforced by ``SignedObjectUrl`` is a
    rule about FIELD NAMES, and a URL does not have to live in a field to reach
    the browser. ``DefectRead.correlation_notes`` is a bare ``list`` of JSONB
    notes, and a field-tech photo is stored inside it as
    ``{"kind": "field_photo", "url": "s3://..."}``. Two frontend call sites
    (``defects/[id]/page.tsx``, ``field-bottom-sheet.tsx``) pull those URLs out
    and render them. A name-based guard walks straight past that, so the first
    version of this module shipped signing for defect images while leaving the
    field photos beside them unsigned.

    Applied to EVERY untyped container a response model exposes, rather than to
    the ones somebody has reasoned are safe: the walk is a no-op on a payload
    with no ``s3://`` string in it, so signing all of them costs nothing and
    removes the standing invitation to reason wrongly. It matches on the URI
    SCHEME, not on a key called ``url``, so a note that stores its object under
    any other key is covered too.
    """
    if isinstance(value, str):
        return sign_object_uri(value)
    if isinstance(value, list):
        return [sign_embedded_object_uris(v) for v in value]
    if isinstance(value, dict):
        return {k: sign_embedded_object_uris(v) for k, v in value.items()}
    return value


#: Field type for a URL that may point at a confidential object. Serialization —
#: NOT validation — so it can never rewrite an INBOUND value: `DefectBase` and
#: `InspectionBase` are shared by the Create/Update request bodies, and a
#: validator there would persist a signed, expiring URL into the database.
SignedObjectUrl = Annotated[str, PlainSerializer(sign_object_uri, return_type=str)]
OptionalSignedObjectUrl = Annotated[
    Optional[str], PlainSerializer(sign_object_uri, return_type=Optional[str])
]


#: Field types for the untyped JSON containers a response model exposes. Every
#: one of them can carry an object URI; see `sign_embedded_object_uris`.
SignedJsonList = Annotated[list, PlainSerializer(sign_embedded_object_uris, return_type=list)]
SignedJsonDict = Annotated[dict, PlainSerializer(sign_embedded_object_uris, return_type=dict)]
