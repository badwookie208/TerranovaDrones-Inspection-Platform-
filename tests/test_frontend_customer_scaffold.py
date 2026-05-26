from __future__ import annotations

"""
Frontend customer-facing scaffold test suite.

Covers ``frontend.customer_view`` + ``frontend.auth`` per ADR-0031:
- CustomerViewPolicy + filter_detections_for_customer + is_detection_publishable_for_customer
- customer_view_summary
- AuthenticatedSession dataclass
- StubAuthenticator (allows anyone; warns)
- OidcAuthenticator scaffold (NotImplementedError)
- SamlAuthenticator scaffold (NotImplementedError)
"""

import warnings
from datetime import datetime, timedelta, timezone

import pytest

from frontend.auth import (
    AuthenticatedSession,
    Authenticator,
    OidcAuthenticator,
    SamlAuthenticator,
    StubAuthenticator,
)
from frontend.customer_view import (
    CustomerViewPolicy,
    customer_view_summary,
    filter_detections_for_customer,
    is_detection_publishable_for_customer,
)


# --------------------------------------------------------------------------- #
# Detection fixtures
# --------------------------------------------------------------------------- #


def _det(**overrides):
    base = {
        "tenant_id": "tenant_a",
        "model_version": "hotspot_unet-0.2.0-candidate",
        "nerc_cip_classification": "public",
        "severity_tier": "minor",
        "component_class": "hotspot",
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------------- #
# CustomerViewPolicy
# --------------------------------------------------------------------------- #


def test_customer_view_policy_defaults_are_strict() -> None:
    p = CustomerViewPolicy()
    assert p.exclude_scaffold is True
    assert p.exclude_diagnostic_artifacts is True
    assert p.nerc_cip_only_public is True
    assert p.tenant_isolation_required is True


def test_customer_view_policy_is_frozen() -> None:
    p = CustomerViewPolicy()
    with pytest.raises(Exception):  # FrozenInstanceError
        p.exclude_scaffold = False  # type: ignore[misc]


# --------------------------------------------------------------------------- #
# is_detection_publishable_for_customer
# --------------------------------------------------------------------------- #


def test_publishable_happy_path() -> None:
    d = _det()
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is True


def test_tenant_mismatch_blocked() -> None:
    d = _det(tenant_id="tenant_a")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_b") is False


def test_scaffold_model_version_blocked() -> None:
    d = _det(model_version="component_classifier-0.1.0-scaffold")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False


def test_diagnostic_model_version_blocked() -> None:
    """ADR-0021 5th honesty pattern: diagnostic artifacts refused customer delivery."""
    d = _det(model_version="hotspot_unet-0.3.0a-diagnostic")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False


def test_nerc_cip_bcsi_blocked() -> None:
    d = _det(nerc_cip_classification="BCSI")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False


def test_nerc_cip_ceii_blocked() -> None:
    d = _det(nerc_cip_classification="CEII")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False


def test_nerc_cip_unknown_blocked() -> None:
    d = _det(nerc_cip_classification="unknown")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False


def test_nerc_cip_none_passes() -> None:
    """Non-substation detections (no nerc_cip_classification key) pass the NERC gate."""
    d = _det()
    d.pop("nerc_cip_classification", None)
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is True


def test_policy_override_relaxes_scaffold_gate() -> None:
    d = _det(model_version="component_classifier-0.1.0-scaffold")
    p = CustomerViewPolicy(exclude_scaffold=False)
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a", policy=p) is True


def test_policy_override_relaxes_nerc_cip_gate() -> None:
    d = _det(nerc_cip_classification="BCSI")
    p = CustomerViewPolicy(nerc_cip_only_public=False)
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a", policy=p) is True


def test_refiner_combined_version_with_scaffold_originator_blocked() -> None:
    """The M1 solar reviewer fix: ``+refine:`` split + check originator stage."""
    d = _det(model_version="hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.2.0-candidate")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False


def test_refiner_combined_version_both_candidate_passes() -> None:
    d = _det(model_version="hotspot_unet-0.2.0-candidate+refine:pattern_classifier-0.2.0-candidate")
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is True


def test_tenant_id_trailing_whitespace_isolation_holds() -> None:
    """Per reviewer-agent 2026-06-30 m4: whitespace-corrupted tenant_id strips both sides."""
    d = _det(tenant_id="tenant_a ")  # trailing space — malformed JSON record
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is True
    # And the inverse — requesting tenant with whitespace also strips.
    d2 = _det(tenant_id="tenant_a")
    assert is_detection_publishable_for_customer(d2, tenant_id="  tenant_a  ") is True


def test_tenant_id_non_string_in_detection_rejected() -> None:
    """Per reviewer-agent 2026-06-30 m4: malformed detection with non-string tenant_id rejected."""
    d = _det()
    d["tenant_id"] = None  # type: ignore[assignment]
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False
    d["tenant_id"] = 42  # type: ignore[assignment]
    assert is_detection_publishable_for_customer(d, tenant_id="tenant_a") is False


# --------------------------------------------------------------------------- #
# filter_detections_for_customer
# --------------------------------------------------------------------------- #


def test_filter_returns_list_of_pass_through() -> None:
    detections = [
        _det(),
        _det(tenant_id="tenant_b"),  # blocked
        _det(model_version="component_classifier-0.1.0-scaffold"),  # blocked
        _det(nerc_cip_classification="BCSI"),  # blocked
        _det(severity_tier="major"),  # passes
    ]
    out = filter_detections_for_customer(detections, tenant_id="tenant_a")
    assert len(out) == 2  # only the first + the last


def test_filter_empty_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        filter_detections_for_customer([_det()], tenant_id="")


def test_filter_whitespace_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        filter_detections_for_customer([_det()], tenant_id="   ")


def test_filter_empty_input_returns_empty() -> None:
    assert filter_detections_for_customer([], tenant_id="tenant_a") == []


# --------------------------------------------------------------------------- #
# customer_view_summary
# --------------------------------------------------------------------------- #


def test_summary_basic_counts() -> None:
    detections = [_det(severity_tier="minor"), _det(severity_tier="major"),
                  _det(severity_tier="minor")]
    s = customer_view_summary(detections, tenant_id="tenant_a")
    assert s["detection_count"] == 3
    assert s["severity_counts"]["minor"] == 2
    assert s["severity_counts"]["major"] == 1
    assert s["tenant_id"] == "tenant_a"


def test_summary_does_not_expose_model_version() -> None:
    """Customer summary should NOT leak internal model version details."""
    detections = [_det()]
    s = customer_view_summary(detections, tenant_id="tenant_a")
    assert "model_version" not in s
    # Verify nothing in the summary string mentions the model version.
    assert "hotspot_unet" not in str(s)


def test_summary_empty_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        customer_view_summary([_det()], tenant_id="")


def test_summary_class_counts() -> None:
    detections = [_det(component_class="hotspot"), _det(component_class="hotspot"),
                  _det(component_class="soiling")]
    s = customer_view_summary(detections, tenant_id="tenant_a")
    assert s["by_class"]["hotspot"] == 2
    assert s["by_class"]["soiling"] == 1


# --------------------------------------------------------------------------- #
# AuthenticatedSession
# --------------------------------------------------------------------------- #


def _valid_session(**overrides) -> AuthenticatedSession:
    now = datetime.now(timezone.utc)
    base = dict(
        user_id="u1",
        tenant_id="tenant_a",
        roles=("viewer",),
        issued_at_utc=now,
        expires_at_utc=now + timedelta(hours=1),
        authenticator_kind="stub",
    )
    base.update(overrides)
    return AuthenticatedSession(**base)


def test_session_construction_happy_path() -> None:
    s = _valid_session()
    assert s.user_id == "u1"
    assert s.is_expired is False


def test_session_empty_user_rejected() -> None:
    with pytest.raises(ValueError, match="user_id"):
        _valid_session(user_id="")


def test_session_empty_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_session(tenant_id="")


def test_session_expired_before_issued_rejected() -> None:
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError, match="expires_at_utc"):
        AuthenticatedSession(
            user_id="u1", tenant_id="t1", roles=(),
            issued_at_utc=now, expires_at_utc=now - timedelta(hours=1),
            authenticator_kind="stub",
        )


def test_session_is_expired_property_when_past() -> None:
    now = datetime.now(timezone.utc)
    # Constructor enforces expires > issued, so create a session whose expiry
    # is in the past relative to "now()" by using a back-dated issuance.
    past = now - timedelta(hours=2)
    s = AuthenticatedSession(
        user_id="u1", tenant_id="t1", roles=(),
        issued_at_utc=past, expires_at_utc=past + timedelta(minutes=1),
        authenticator_kind="stub",
    )
    assert s.is_expired is True


# --------------------------------------------------------------------------- #
# StubAuthenticator
# --------------------------------------------------------------------------- #


def test_stub_requires_allow_local_dev() -> None:
    with pytest.raises(ValueError, match="allow_local_dev"):
        StubAuthenticator(allow_local_dev=False)


def test_stub_emits_runtime_warning() -> None:
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        StubAuthenticator(allow_local_dev=True)
        assert any(issubclass(w.category, RuntimeWarning) for w in captured)


def test_stub_authenticate_returns_session() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        a = StubAuthenticator(allow_local_dev=True)
    s = a.authenticate(user_id="dev1", tenant_id="tenant_a")
    assert isinstance(s, AuthenticatedSession)
    assert s.tenant_id == "tenant_a"
    assert s.authenticator_kind == "stub"


def test_stub_authorize_tenant_access_match() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        a = StubAuthenticator(allow_local_dev=True)
    s = a.authenticate(tenant_id="tenant_a")
    assert a.authorize_tenant_access(s, "tenant_a") is True
    assert a.authorize_tenant_access(s, "tenant_b") is False


# --------------------------------------------------------------------------- #
# OidcAuthenticator scaffold
# --------------------------------------------------------------------------- #


def test_oidc_empty_issuer_rejected() -> None:
    with pytest.raises(ValueError, match="idp_issuer_url"):
        OidcAuthenticator(idp_issuer_url="", client_id="c1")


def test_oidc_empty_client_id_rejected() -> None:
    with pytest.raises(ValueError, match="client_id"):
        OidcAuthenticator(idp_issuer_url="https://idp.example.com", client_id="")


def test_oidc_authenticate_raises_at_scaffold() -> None:
    a = OidcAuthenticator(idp_issuer_url="https://idp.example.com", client_id="c1")
    with pytest.raises(NotImplementedError, match="ADR-0031"):
        a.authenticate()


def test_oidc_authorize_raises_at_scaffold() -> None:
    a = OidcAuthenticator(idp_issuer_url="https://idp.example.com", client_id="c1")
    s = _valid_session(authenticator_kind="oidc")
    with pytest.raises(NotImplementedError, match="ADR-0031"):
        a.authorize_tenant_access(s, "tenant_a")


# --------------------------------------------------------------------------- #
# SamlAuthenticator scaffold
# --------------------------------------------------------------------------- #


def test_saml_empty_metadata_url_rejected() -> None:
    with pytest.raises(ValueError, match="idp_metadata_url"):
        SamlAuthenticator(idp_metadata_url="", sp_entity_id="sp1")


def test_saml_empty_entity_id_rejected() -> None:
    with pytest.raises(ValueError, match="sp_entity_id"):
        SamlAuthenticator(idp_metadata_url="https://idp.example.com/saml/metadata", sp_entity_id="")


def test_saml_authenticate_raises_at_scaffold() -> None:
    a = SamlAuthenticator(idp_metadata_url="https://idp.example.com/saml/metadata", sp_entity_id="sp1")
    with pytest.raises(NotImplementedError, match="ADR-0031"):
        a.authenticate()


def test_saml_authorize_raises_at_scaffold() -> None:
    a = SamlAuthenticator(idp_metadata_url="https://idp.example.com/saml/metadata", sp_entity_id="sp1")
    s = _valid_session(authenticator_kind="saml")
    with pytest.raises(NotImplementedError, match="ADR-0031"):
        a.authorize_tenant_access(s, "tenant_a")
