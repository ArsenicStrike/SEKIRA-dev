"""HTTP response redaction middleware (issue #36).

Applies secret redaction and sensitivity masking to JSON responses. Credential
issuance endpoints (`/auth/session`, `/auth/reauth`) are exempt because their
contract explicitly returns the newly issued token to the caller.
"""

from __future__ import annotations

import json
from typing import Any, cast

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from sekira.platform.security.redaction import (
    apply_sensitivity_masking,
    redact_sensitive_data,
)

_CREDENTIAL_ISSUANCE_PATHS = frozenset({"/auth/session", "/auth/reauth"})


class ResponseRedactionMiddleware(BaseHTTPMiddleware):
    """Redact JSON API responses server-side; never expose raw secrets."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        if request.url.path in _CREDENTIAL_ISSUANCE_PATHS:
            return response
        content_type = response.headers.get("content-type", "")
        if "application/json" not in content_type:
            return response

        chunks: list[bytes] = []
        stream = cast(Any, response)
        async for chunk in stream.body_iterator:
            chunks.append(chunk if isinstance(chunk, bytes) else str(chunk).encode())
        raw = b"".join(chunks)
        if not raw:
            return Response(
                content=raw,
                status_code=response.status_code,
                headers={
                    key: value
                    for key, value in response.headers.items()
                    if key.lower() != "content-length"
                },
                media_type=response.media_type,
                background=response.background,
            )
        try:
            parsed: Any = json.loads(raw)
        except (ValueError, TypeError):
            return Response(
                content=raw,
                status_code=response.status_code,
                headers={
                    key: value
                    for key, value in response.headers.items()
                    if key.lower() != "content-length"
                },
                media_type=response.media_type,
                background=response.background,
            )

        record = getattr(request.state, "session_record", None)
        role = "leader" if record is not None else "anonymous"
        redacted = apply_sensitivity_masking(redact_sensitive_data(parsed), role=role)
        body = json.dumps(redacted, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers = {
            key: value
            for key, value in response.headers.items()
            if key.lower() not in {"content-length", "content-type"}
        }
        return Response(
            content=body,
            status_code=response.status_code,
            headers=headers,
            media_type="application/json",
            background=response.background,
        )
