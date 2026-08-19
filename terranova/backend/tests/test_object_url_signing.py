"""Presigned object URLs: the helper, the serializer wiring, and the guard.

The guard (`test_every_returned_url_field_is_signed`) is the point of this file.
A URL field that is accidentally left unsigned FAILS OPEN and does so INVISIBLY:
it renders perfectly today, and only becomes a confidential-object leak once the
bucket policy is scoped to `/orgs/*` as the runbook requires. Nothing else in the
suite would go red. So the guard enumerates what the API actually RETURNS rather
than trusting anyone to remember.
"""
from __future__ import annotations

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel, PlainSerializer

import app.core.object_urls as ou
from app.core.object_urls import (
    PUBLIC_KEY_PREFIXES,
    SIGNED_URL_EXPIRY_SECONDS,
    sign_embedded_object_uris,
    sign_object_uri,
)
from app.main import create_app


class _FakeStore:
    """Signs deterministically so assertions can name the exact output."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def presigned_url(self, key: str, *, expires_in: int) -> str | None:
        self.calls.append((key, expires_in))
        return f"https://s3.example/{key}?X-Amz-Expires={expires_in}&sig=deadbeef"


@pytest.fixture(autouse=True)
def _reset_warn_latch():
    """`_warned_cannot_sign` is process-global so the warning fires once per
    process. Reset it around every test, or whichever test ran first would
    silently absorb the warning the others assert on."""
    ou._warned_cannot_sign = False
    yield
    ou._warned_cannot_sign = False


@pytest.fixture
def fake_store(monkeypatch):
    store = _FakeStore()
    monkeypatch.setattr(ou, "_store", lambda: store)
    return store


# --------------------------------------------------------------------------- #
# sign_object_uri
# --------------------------------------------------------------------------- #

def test_confidential_key_is_signed(fake_store):
    out = sign_object_uri("s3://bucket/sites/permian/report.pdf")

    assert out == (
        "https://s3.example/sites/permian/report.pdf"
        f"?X-Amz-Expires={SIGNED_URL_EXPIRY_SECONDS}&sig=deadbeef"
    )
    assert fake_store.calls == [("sites/permian/report.pdf", SIGNED_URL_EXPIRY_SECONDS)]


def test_org_logo_is_left_unsigned(fake_store):
    """orgs/* is world-readable by bucket policy; signing it would only churn."""
    uri = "s3://bucket/orgs/abc-123/logo.png"

    assert sign_object_uri(uri) == uri
    assert fake_store.calls == []


@pytest.mark.parametrize("prefix", PUBLIC_KEY_PREFIXES)
def test_every_declared_public_prefix_is_left_unsigned(fake_store, prefix):
    uri = f"s3://bucket/{prefix}thing.png"
    assert sign_object_uri(uri) == uri


@pytest.mark.parametrize(
    "uri",
    [
        None,
        "",
        "https://cdn.example/already-a-url.png",
        "http://localhost:9000/bucket/key.png",
        "/api/v1/documents/3/pdf",
        "file:///tmp/uploads/x.png",
        "s3://bucket-only-no-key",
        "s3://",
    ],
)
def test_non_s3_and_malformed_pass_through_untouched(fake_store, uri):
    assert sign_object_uri(uri) == uri
    assert fake_store.calls == []


def test_signing_failure_returns_the_raw_uri_rather_than_500ing(monkeypatch, caplog):
    class Exploding:
        def presigned_url(self, key, *, expires_in):
            raise RuntimeError("credentials expired")

    monkeypatch.setattr(ou, "_store", lambda: Exploding())
    uri = "s3://bucket/sites/x/report.pdf"

    with caplog.at_level("ERROR"):
        assert sign_object_uri(uri) == uri
    assert "presigning failed" in caplog.text


def test_store_that_cannot_sign_leaves_the_uri_alone(monkeypatch):
    """LocalStore returns None. Dev and tests must behave exactly as before."""

    class NoSign:
        def presigned_url(self, key, *, expires_in):
            return None

    monkeypatch.setattr(ou, "_store", lambda: NoSign())
    uri = "s3://bucket/sites/x/report.pdf"
    assert sign_object_uri(uri) == uri


# --------------------------------------------------------------------------- #
# serializer wiring - signs on the way OUT, never on the way IN
# --------------------------------------------------------------------------- #

def test_report_read_signs_on_dump(fake_store):
    from app.schemas.report import ReportRead

    dumped = ReportRead.model_construct(pdf_url="s3://b/sites/x/r.pdf").model_dump()
    assert dumped["pdf_url"].startswith("https://s3.example/sites/x/r.pdf?")


def test_defect_read_signs_both_image_urls(fake_store):
    from app.schemas.defect import DefectRead

    dumped = DefectRead.model_construct(
        thermal_image_url="s3://b/sites/x/t.png",
        rgb_image_url="s3://b/sites/x/rgb.png",
    ).model_dump()

    assert dumped["thermal_image_url"].startswith("https://s3.example/")
    assert dumped["rgb_image_url"].startswith("https://s3.example/")


def test_inspection_read_signs_all_three(fake_store):
    from app.schemas.inspection import InspectionRead

    dumped = InspectionRead.model_construct(
        orthomosaic_thermal_url="s3://b/sites/x/t.tif",
        orthomosaic_rgb_url="s3://b/sites/x/rgb.tif",
        raw_imagery_url="s3://b/sites/x/raw.zip",
    ).model_dump()

    for k in ("orthomosaic_thermal_url", "orthomosaic_rgb_url", "raw_imagery_url"):
        assert dumped[k].startswith("https://s3.example/"), k


def test_request_schemas_do_NOT_sign(fake_store):
    """The corruption guard. DefectBase and InspectionBase are shared by the
    Create/Update request bodies; a service that does `payload.model_dump()` to
    write to the database must get the RAW value, not an expiring signed URL."""
    from app.schemas.defect import DefectCreate
    from app.schemas.inspection import InspectionUpdate

    raw = "s3://b/sites/x/t.png"

    d = DefectCreate.model_construct(thermal_image_url=raw).model_dump()
    i = InspectionUpdate.model_construct(orthomosaic_thermal_url=raw).model_dump()

    assert d["thermal_image_url"] == raw
    assert i["orthomosaic_thermal_url"] == raw
    assert fake_store.calls == [], "a request body must never be signed"


# --------------------------------------------------------------------------- #
# the guard
# --------------------------------------------------------------------------- #

#: Fields the API returns UNSIGNED on purpose. Each entry is a security decision:
#: the object is world-readable by bucket policy, or the value is not an object
#: URL at all.
PUBLIC_URL_FIELDS: frozenset[str] = frozenset(
    {
        # Org logos live under orgs/*, which the bucket policy makes world
        # readable; sign_object_uri skips that prefix at runtime too. This is
        # the ONLY URL the API returns unsigned - the other eight are signed.
        "OrganizationRead.logo_url",
    }
)


def _is_signed(field) -> bool:
    return any(
        isinstance(m, PlainSerializer) and m.func is sign_object_uri
        for m in field.metadata
    )


def _referenced_models(annotation, seen: set) -> list:
    """Every BaseModel reachable from a type annotation (list[X], X | None, ...)."""
    import typing

    out: list = []
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if annotation not in seen:
            seen.add(annotation)
            out.append(annotation)
        return out
    for arg in typing.get_args(annotation):
        out.extend(_referenced_models(arg, seen))
    return out


def _all_response_models() -> list:
    app = create_app()

    def walk_routes(routes):
        for r in routes:
            if isinstance(r, APIRoute):
                yield r
            sub = getattr(r, "routes", None)
            if sub:
                yield from walk_routes(sub)
            # FastAPI >= 0.140 wraps an included router instead of flattening it.
            orig = getattr(r, "original_router", None)
            if orig is not None:
                yield from walk_routes(orig.routes)

    seen: set = set()
    models: list = []
    queue: list = []
    for route in walk_routes(app.routes):
        if route.response_model is not None:
            queue.extend(_referenced_models(route.response_model, seen))
    while queue:
        m = queue.pop()
        models.append(m)
        for f in m.model_fields.values():
            queue.extend(_referenced_models(f.annotation, seen))
    return models


def test_the_guard_can_actually_see_the_api():
    """The guard is worthless if its enumeration comes back empty - it would pass
    on an API with every URL unsigned. Pin that it sees a real surface."""
    models = _all_response_models()
    assert len(models) > 40, f"only found {len(models)} response models"

    url_fields = [(m, n) for m in models for n in m.model_fields if n.endswith("_url")]
    assert len(url_fields) >= 8, f"only found {len(url_fields)} *_url fields"


def test_every_returned_url_field_is_signed():
    """Every `*_url` the API RETURNS must be signed, or listed as public.

    A new confidential URL field fails here the moment it is added, which is the
    only reliable moment - once shipped it looks correct until the bucket is
    locked down.
    """
    unsigned: list = []
    for model in _all_response_models():
        for name, field in model.model_fields.items():
            if not name.endswith("_url"):
                continue
            qualified = f"{model.__name__}.{name}"
            if qualified in PUBLIC_URL_FIELDS or _is_signed(field):
                continue
            unsigned.append(qualified)

    assert not unsigned, (
        "These URL fields are returned by the API unsigned. Annotate them with "
        "SignedObjectUrl / OptionalSignedObjectUrl, or add them to "
        "PUBLIC_URL_FIELDS if the object is world-readable by policy:\n  "
        + "\n  ".join(sorted(set(unsigned)))
    )


def test_public_allowlist_has_no_dead_entries():
    """A stale allowlist entry is a field someone could later add back unsigned
    and never notice, because the allowlist would silently absolve it."""
    live = {
        f"{m.__name__}.{n}"
        for m in _all_response_models()
        for n in m.model_fields
        if n.endswith("_url")
    }
    assert not (PUBLIC_URL_FIELDS - live), (
        f"allowlist entries no longer exist: {sorted(PUBLIC_URL_FIELDS - live)}"
    )


# --------------------------------------------------------------------------- #
# URLs hidden inside untyped JSON
#
# The *_url rule is a rule about FIELD NAMES. A field-tech photo reaches the
# browser through DefectRead.correlation_notes - a bare `list` of JSONB notes
# shaped {"kind": "field_photo", "url": "s3://..."} - which a name-based guard
# walks straight past. The first cut of this module signed defect images and
# left the field photos beside them unsigned.
# --------------------------------------------------------------------------- #

def test_field_photo_url_inside_correlation_notes_is_signed(fake_store):
    """The exact shape defect_service.upload_defect_photo writes."""
    from app.schemas.defect import DefectRead

    dumped = DefectRead.model_construct(
        correlation_notes=[
            {"kind": "operator", "text": "checked on site"},
            {
                "kind": "field_photo",
                "url": "s3://b/sites/s1/inspections/i1/defects/d1/photos/1.jpg",
                "uploaded_at": "2026-08-18T00:00:00Z",
            },
        ]
    ).model_dump()

    photo = dumped["correlation_notes"][1]
    assert photo["url"].startswith("https://s3.example/sites/s1/"), photo["url"]
    # Non-URL content must survive untouched.
    assert dumped["correlation_notes"][0] == {"kind": "operator", "text": "checked on site"}
    assert photo["uploaded_at"] == "2026-08-18T00:00:00Z"


def test_embedded_signing_matches_on_scheme_not_on_a_key_named_url(fake_store):
    """A note storing its object under any other key is still covered."""
    out = sign_embedded_object_uris(
        {"attachment": "s3://b/sites/x/a.png", "note": "no url here"}
    )
    assert out["attachment"].startswith("https://s3.example/")
    assert out["note"] == "no url here"


def test_embedded_signing_walks_nested_structures(fake_store):
    out = sign_embedded_object_uris(
        {"a": [{"b": [{"c": "s3://bucket/sites/deep/x.png"}]}]}
    )
    assert out["a"][0]["b"][0]["c"].startswith("https://s3.example/sites/deep/")


def test_embedded_signing_leaves_non_string_scalars_alone(fake_store):
    payload = {"n": 3, "f": 1.5, "b": True, "nil": None, "s": "plain"}
    assert sign_embedded_object_uris(payload) == payload
    assert fake_store.calls == []


def test_embedded_signing_is_a_noop_without_object_uris(fake_store):
    """It is applied to EVERY untyped container, so it must not disturb the ones
    that carry no objects at all - processing_log, audit extra, org settings."""
    payload = {"stage": "detect", "counts": [1, 2, 3], "ok": True}
    assert sign_embedded_object_uris(payload) == payload
    assert fake_store.calls == []


def _untyped_container_fields():
    """Response-model fields typed as a bare `list`/`dict` - anything at all can
    be inside them, including an object URI."""
    out = []
    for model in _all_response_models():
        for name, field in model.model_fields.items():
            if field.annotation in (list, dict):
                out.append((model, name, field))
    return out


def test_the_untyped_container_guard_can_see_something():
    """Non-empty assertion: if the enumeration breaks, the guard below would pass
    on an API that signs nothing."""
    found = _untyped_container_fields()
    assert len(found) >= 6, f"only found {len(found)} untyped containers"


def test_every_untyped_container_signs_embedded_uris():
    """Every bare list/dict a response model exposes must run the recursive
    signer. Signing one that holds no URI is free; missing one that does is the
    bug this file was written for, and it is invisible until the bucket locks."""
    unsigned = []
    for model, name, field in _untyped_container_fields():
        signed = any(
            isinstance(m, PlainSerializer) and m.func is sign_embedded_object_uris
            for m in field.metadata
        )
        if not signed:
            unsigned.append(f"{model.__name__}.{name}")

    assert not unsigned, (
        "These untyped JSON containers are returned without signing embedded "
        "object URIs. Annotate them SignedJsonList / SignedJsonDict:\n  "
        + "\n  ".join(sorted(set(unsigned)))
    )


# --------------------------------------------------------------------------- #
# the symmetric guard: request bodies must NEVER sign
#
# Signing an INBOUND value is not a missed protection, it is data corruption: a
# service that does `payload.model_dump()` to write a row would persist a signed,
# EXPIRING URL as if it were the object's identity. This guard exists because the
# author of this file made exactly that mistake while writing it - a regex meant
# for FeedbackRead.context matched FeedbackCreate.context instead, signing the
# request model and leaving the response one bare.
# --------------------------------------------------------------------------- #

_SIGNERS = (sign_object_uri, sign_embedded_object_uris)


def _request_body_models() -> list:
    app = create_app()

    def walk_routes(routes):
        for r in routes:
            if isinstance(r, APIRoute):
                yield r
            sub = getattr(r, "routes", None)
            if sub:
                yield from walk_routes(sub)
            orig = getattr(r, "original_router", None)
            if orig is not None:
                yield from walk_routes(orig.routes)

    seen: set = set()
    models: list = []
    queue: list = []
    for route in walk_routes(app.routes):
        body = getattr(route, "body_field", None)
        if body is None:
            continue
        queue.extend(_referenced_models(body.field_info.annotation, seen))
    while queue:
        m = queue.pop()
        models.append(m)
        for f in m.model_fields.values():
            queue.extend(_referenced_models(f.annotation, seen))
    return models


def test_the_request_guard_can_see_something():
    models = _request_body_models()
    assert len(models) >= 10, f"only found {len(models)} request body models"


def test_no_request_body_field_carries_a_signing_serializer():
    signed = []
    for model in _request_body_models():
        for name, field in model.model_fields.items():
            if any(
                isinstance(m, PlainSerializer) and m.func in _SIGNERS
                for m in field.metadata
            ):
                signed.append(f"{model.__name__}.{name}")

    assert not signed, (
        "These REQUEST body fields would be signed on model_dump(), which writes "
        "an expiring URL into the database. Sign the matching *Read schema "
        "instead:\n  " + "\n  ".join(sorted(set(signed)))
    )


# --------------------------------------------------------------------------- #
# the no-signature path must be LOUD
#
# Shipped silent on 2026-08-18: presigning went to prod, customers still got raw
# s3:// URLs, and nothing anywhere said so. An unsigned URL is indistinguishable
# from a signed one until someone clicks it, so this only surfaces if the code
# says it out loud.
# --------------------------------------------------------------------------- #

class _CannotSign:
    def presigned_url(self, key, *, expires_in):
        return None


def test_unsignable_store_warns_loudly(monkeypatch, caplog):
    monkeypatch.setattr(ou, "_store", lambda: _CannotSign())

    with caplog.at_level("WARNING"):
        out = sign_object_uri("s3://bucket/sites/x/report.pdf")

    assert out == "s3://bucket/sites/x/report.pdf"
    assert "OBJECT SIGNING UNAVAILABLE" in caplog.text
    assert "_CannotSign" in caplog.text
    assert "sites/x/report.pdf" in caplog.text


def test_the_warning_fires_once_not_per_url(monkeypatch, caplog):
    """A report page carries dozens of URLs. One line per field would flood the
    log, and a flooded log is its own kind of silence."""
    monkeypatch.setattr(ou, "_store", lambda: _CannotSign())

    with caplog.at_level("WARNING"):
        for i in range(25):
            sign_object_uri(f"s3://bucket/sites/x/{i}.png")

    assert caplog.text.count("OBJECT SIGNING UNAVAILABLE") == 1


def test_public_prefix_does_not_trip_the_warning(monkeypatch, caplog):
    """orgs/* is meant to be unsigned; warning about it would cry wolf."""
    monkeypatch.setattr(ou, "_store", lambda: _CannotSign())

    with caplog.at_level("WARNING"):
        sign_object_uri("s3://bucket/orgs/1/logo.png")

    assert "OBJECT SIGNING UNAVAILABLE" not in caplog.text


def test_signing_status_reports_true_when_the_store_can_sign(fake_store):
    can_sign, name = ou.signing_status()
    assert can_sign is True
    assert name == "_FakeStore"


def test_signing_status_reports_false_when_it_cannot(monkeypatch):
    monkeypatch.setattr(ou, "_store", lambda: _CannotSign())
    can_sign, name = ou.signing_status()
    assert can_sign is False
    assert name == "_CannotSign"


def test_signing_status_survives_a_broken_store(monkeypatch):
    """The startup banner must never gate boot."""
    class Exploding:
        def presigned_url(self, key, *, expires_in):
            raise RuntimeError("no credentials")

    monkeypatch.setattr(ou, "_store", lambda: Exploding())
    can_sign, name = ou.signing_status()
    assert can_sign is False
    assert name == "unknown"
