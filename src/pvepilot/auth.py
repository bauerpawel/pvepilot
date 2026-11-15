"""Static bearer check for the MCP endpoint.

This is not an authorization server. The SDK still requires AuthSettings, so the
process advertises protected-resource metadata and compares the bearer to
MCP_AUTH_TOKEN. Clients send the header directly.
"""

from __future__ import annotations

import secrets

from mcp.server.auth.provider import AccessToken, TokenVerifier

_SCOPE = "pvepilot"


class StaticBearerVerifier(TokenVerifier):
    """Accept the one configured bearer. Comparison does not leak the secret through logs."""

    def __init__(self, expected: str) -> None:
        self._expected = expected.encode()

    async def verify_token(self, token: str) -> AccessToken | None:
        presented = token.encode()
        if len(presented) != len(self._expected):
            secrets.compare_digest(self._expected, self._expected)
            return None
        if not secrets.compare_digest(presented, self._expected):
            return None
        return AccessToken(token="accepted", client_id="pvepilot", scopes=[_SCOPE])
