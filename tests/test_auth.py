import pytest

from pvepilot.auth import StaticBearerVerifier


@pytest.mark.asyncio
async def test_verifier_accepts_only_the_configured_bearer() -> None:
    verifier = StaticBearerVerifier("mcp-auth-token-value")
    accepted = await verifier.verify_token("mcp-auth-token-value")
    assert accepted is not None
    assert accepted.token == "accepted"
    assert accepted.scopes == ["pvepilot"]
    assert await verifier.verify_token("mcp-auth-token-valuE") is None
    assert await verifier.verify_token("other-token-value") is None
    assert await verifier.verify_token("") is None
