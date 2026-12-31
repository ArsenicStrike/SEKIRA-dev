"""Security domain: Leader session, CSRF, step-up re-auth (issue #26).

Import direction: adapters -> application -> domain -> contracts.
This package exposes only ports and pure domain objects; concrete stores
(especially Postgres-backed) live under `security/adapters/` and import
downward into this module.
"""

from sekira.platform.security.application import (
    LeaderIdentity,
    ReauthToken,
    SessionRecord,
    SessionStore,
)
from sekira.platform.security.domain import (
    CsrfGuard,
    LoginError,
    ReauthTokenStore,
    build_bearer_token,
    build_csrf_token,
    build_reauth_token,
    new_session_id,
    verify_leader_password,
)

__all__ = [
    "CsrfGuard",
    "LeaderIdentity",
    "LoginError",
    "ReauthToken",
    "ReauthTokenStore",
    "SessionRecord",
    "SessionStore",
    "build_bearer_token",
    "build_csrf_token",
    "build_reauth_token",
    "new_session_id",
    "verify_leader_password",
]
