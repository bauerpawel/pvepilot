import logging

from pvepilot.log import SecretFilter


def test_filter_removes_secret_values_and_credential_headers() -> None:
    scrub = SecretFilter(("secret-read-value", "mcp-auth-token-value"))
    record = logging.LogRecord(
        name="pvepilot",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="saw %s and Authorization PVEAPIToken=mcp@pve!name=secret-read-value",
        args=("mcp-auth-token-value",),
        exc_info=None,
    )
    assert scrub.filter(record) is True
    message = record.getMessage()
    assert "secret-read-value" not in message
    assert "mcp-auth-token-value" not in message
    assert "PVEAPIToken=***" in message
