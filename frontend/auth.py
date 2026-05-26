"""
Authentication scaffold for the customer-facing review UI.

Per ADR-0031, three authenticator classes:

- ``StubAuthenticator`` — local-dev only; allows anyone. Emits a
  RuntimeWarning at construction time.
- ``OidcAuthenticator`` — OpenID Connect SSO; SCAFFOLD; raises
  NotImplementedError. Candidate-stage advancement requires per-tenant
  IdP issuer URL + client_id + client_secret negotiation (see NERC CIP
  customer playbook §4.2 + solar onboarding playbook §4.5 for the
  per-tenant DPA fields that authorize this integration).
- ``SamlAuthenticator`` — SAML 2.0 SSO; SCAFFOLD; raises
  NotImplementedError. Same candidate-stage gates.

The ``AuthenticatedSession`` frozen dataclass is the canonical session
object that customer-view utilities consume:

  session = authenticator.authenticate(...)
  detections = filter_detections_for_customer(
      raw_detections, tenant_id=session.tenant_id
  )

Authentication is OUT OF SCOPE for the existing operator-facing
``frontend/app.py`` (per its README: "single-tenant local-laptop tool").
This module provides the discipline layer that future customer-facing
Streamlit pages consume.
"""

from __future__ import annotations

import warnings
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional


# --------------------------------------------------------------------------- #
# Session
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AuthenticatedSession:
    """A successfully-authenticated user session.

    Used as the input to ``authorize_tenant_access`` + as the source of
    truth for ``tenant_id`` in customer-view filtering.
    """

    user_id: str
    tenant_id: str
    roles: tuple[str, ...]
    issued_at_utc: datetime
    expires_at_utc: datetime
    authenticator_kind: str  # "stub" / "oidc" / "saml" — for audit

    def __post_init__(self) -> None:
        if not self.user_id or not self.user_id.strip():
            raise ValueError("AuthenticatedSession.user_id must be non-empty")
        if not self.tenant_id or not self.tenant_id.strip():
            raise ValueError("AuthenticatedSession.tenant_id must be non-empty")
        if self.expires_at_utc <= self.issued_at_utc:
            raise ValueError(
                f"AuthenticatedSession.expires_at_utc={self.expires_at_utc} "
                f"must be > issued_at_utc={self.issued_at_utc}"
            )

    @property
    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.expires_at_utc


# --------------------------------------------------------------------------- #
# Authenticator base
# --------------------------------------------------------------------------- #


class Authenticator(ABC):
    """Abstract base for authentication backends.

    Implementations return an AuthenticatedSession on successful auth +
    a domain-specific failure mechanism (exception type) on failure.
    """

    KIND: str = "abstract"

    @abstractmethod
    def authenticate(self, **kwargs: Any) -> AuthenticatedSession:
        """Authenticate a user; return their AuthenticatedSession."""

    @abstractmethod
    def authorize_tenant_access(
        self, session: AuthenticatedSession, tenant_id: str
    ) -> bool:
        """Check whether a session is authorized to access tenant_id's data."""


# --------------------------------------------------------------------------- #
# Stub (local-dev only)
# --------------------------------------------------------------------------- #


class StubAuthenticator(Authenticator):
    """Allows-anyone authenticator for local dev. NEVER deploy in production.

    Emits a RuntimeWarning at construction time. Future runtime
    self-checks (e.g. in ``tnv/flight_ops.py`` publishability gate) will
    refuse to operate against a StubAuthenticator-issued session except
    in explicit local-dev mode.

    Parameters
    ----------
    allow_local_dev
        Must be ``True``. Defensive against accidental production
        instantiation.
    """

    KIND: str = "stub"

    def __init__(self, *, allow_local_dev: bool) -> None:
        if not allow_local_dev:
            raise ValueError(
                "StubAuthenticator requires allow_local_dev=True (defensive "
                "against accidental production instantiation)"
            )
        warnings.warn(
            "StubAuthenticator allows anyone — never use in production",
            RuntimeWarning,
            stacklevel=2,
        )

    def authenticate(self, **kwargs: Any) -> AuthenticatedSession:
        tenant_id = kwargs.get("tenant_id", "local_dev_tenant")
        user_id = kwargs.get("user_id", "local_dev_user")
        now = datetime.now(timezone.utc)
        return AuthenticatedSession(
            user_id=user_id,
            tenant_id=tenant_id,
            roles=("local_dev",),
            issued_at_utc=now,
            expires_at_utc=now + timedelta(days=1),
            authenticator_kind=self.KIND,
        )

    def authorize_tenant_access(
        self, session: AuthenticatedSession, tenant_id: str
    ) -> bool:
        return session.tenant_id == tenant_id


# --------------------------------------------------------------------------- #
# OIDC (SCAFFOLD)
# --------------------------------------------------------------------------- #


class OidcAuthenticator(Authenticator):
    """OpenID Connect SSO authenticator. SCAFFOLD per ADR-0031.

    Candidate-stage advancement requires:
    - Per-tenant IdP issuer URL + client_id + client_secret negotiated in
      DPA addendum (see NERC CIP customer playbook §4.2 + solar onboarding
      playbook §4.5).
    - Real OIDC library integration (authlib OR python-keycloak OR
      similar; per-tenant choice).
    - Token validation + tenant_id extraction from claims.
    """

    KIND: str = "oidc"

    def __init__(self, *, idp_issuer_url: str, client_id: str) -> None:
        if not idp_issuer_url or not idp_issuer_url.strip():
            raise ValueError("OidcAuthenticator.idp_issuer_url must be non-empty")
        if not client_id or not client_id.strip():
            raise ValueError("OidcAuthenticator.client_id must be non-empty")
        self.idp_issuer_url = idp_issuer_url
        self.client_id = client_id

    def authenticate(self, **kwargs: Any) -> AuthenticatedSession:
        raise NotImplementedError(
            "OidcAuthenticator.authenticate() is not implemented at the "
            "scaffold stage. Per ADR-0031, candidate-stage advancement "
            "requires per-tenant IdP issuer URL + client_id + client_secret "
            "negotiation in the DPA addendum. See "
            "docs/adr/ADR-0031-customer-facing-review-ui-scaffold.md "
            "§'Forward work'."
        )

    def authorize_tenant_access(
        self, session: AuthenticatedSession, tenant_id: str
    ) -> bool:
        raise NotImplementedError(
            "OidcAuthenticator.authorize_tenant_access() is not implemented "
            "at the scaffold stage. Per ADR-0031, tenant_id extraction from "
            "OIDC claims requires per-tenant IdP integration."
        )


# --------------------------------------------------------------------------- #
# SAML (SCAFFOLD)
# --------------------------------------------------------------------------- #


class SamlAuthenticator(Authenticator):
    """SAML 2.0 SSO authenticator. SCAFFOLD per ADR-0031.

    Candidate-stage advancement requires:
    - Per-tenant IdP metadata URL + SP entity_id + signing certificates
      negotiated in DPA addendum.
    - Real SAML library integration (python3-saml OR pysaml2; per-tenant
      choice).
    - Assertion validation + tenant_id extraction from attributes.

    Most large utilities (NERC CIP applicable) prefer SAML over OIDC for
    legacy IdP compatibility. Solar lender / insurer / warranty processor
    integrations more commonly prefer OIDC.
    """

    KIND: str = "saml"

    def __init__(self, *, idp_metadata_url: str, sp_entity_id: str) -> None:
        if not idp_metadata_url or not idp_metadata_url.strip():
            raise ValueError("SamlAuthenticator.idp_metadata_url must be non-empty")
        if not sp_entity_id or not sp_entity_id.strip():
            raise ValueError("SamlAuthenticator.sp_entity_id must be non-empty")
        self.idp_metadata_url = idp_metadata_url
        self.sp_entity_id = sp_entity_id

    def authenticate(self, **kwargs: Any) -> AuthenticatedSession:
        raise NotImplementedError(
            "SamlAuthenticator.authenticate() is not implemented at the "
            "scaffold stage. Per ADR-0031, candidate-stage advancement "
            "requires per-tenant IdP metadata URL + SP entity_id + signing "
            "certificate negotiation in the DPA addendum."
        )

    def authorize_tenant_access(
        self, session: AuthenticatedSession, tenant_id: str
    ) -> bool:
        raise NotImplementedError(
            "SamlAuthenticator.authorize_tenant_access() is not implemented "
            "at the scaffold stage. Per ADR-0031, tenant_id extraction from "
            "SAML assertion attributes requires per-tenant IdP integration."
        )


__all__ = [
    "AuthenticatedSession",
    "Authenticator",
    "StubAuthenticator",
    "OidcAuthenticator",
    "SamlAuthenticator",
]
