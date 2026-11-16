from __future__ import annotations

import warnings

import httpx
import pytest

from pvepilot.server import create_server, run_kwargs, transport_security
from pvepilot.tools_read import READ_TOOL_NAMES
from pvepilot.tools_write import WRITE_TOOL_NAMES
from tests.fakes import settings_from


@pytest.mark.asyncio
async def test_healthz_is_public_and_mcp_requires_the_bearer() -> None:
    settings = settings_from()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        server = create_server(settings, {})
    app = server.streamable_http_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        health = await client.get("/healthz")
        assert health.status_code == 200
        assert health.text == "ok"
        assert "pve" not in health.text

        missing = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert missing.status_code == 401

        wrong = await client.post(
            "/mcp",
            headers={"Authorization": "Bearer not-the-token"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert wrong.status_code == 401

        metadata = await client.get("/.well-known/oauth-protected-resource/mcp")
        assert metadata.status_code == 200
        body = metadata.json()
        assert body["bearer_methods_supported"] == ["header"]
        assert "mcp-auth-token-value" not in metadata.text


@pytest.mark.asyncio
async def test_list_nodes_tool_returns_the_mocked_api() -> None:
    from pvepilot.limiter import RateLimiter
    from pvepilot.proxmox import ProxmoxClient, ServerRuntime
    from tests.fakes import FakeAPI

    settings = settings_from()

    def handler(_method: str, path: tuple[str, ...], _params: dict[str, object]) -> object:
        assert path == ("nodes",)
        return [{"node": "pve", "status": "online"}]

    limiter = RateLimiter(2, 1000)
    runtime = ServerRuntime(
        config=settings.servers[0],
        read=ProxmoxClient(FakeAPI(handler), limiter),
        write=None,
    )
    server = create_server(settings, {"default": runtime})
    result = await server.call_tool("list_nodes", {})
    assert result.is_error is False
    text = result.content[0].text
    assert "pve" in text
    assert "secret-read-value" not in text


@pytest.mark.asyncio
async def test_tool_list_hides_writes_until_enabled() -> None:
    read_only = create_server(settings_from(), {})
    names = [tool.name for tool in await read_only.list_tools()]
    assert tuple(names) == READ_TOOL_NAMES
    for name in WRITE_TOOL_NAMES:
        assert name not in names

    enabled = settings_from(
        PROXMOX_ENABLE_WRITE="true",
        PROXMOX_WRITE_USER="mcp-write@pve",
        PROXMOX_WRITE_TOKEN_NAME="mcp-write",
        PROXMOX_WRITE_TOKEN_SECRET="secret-write-value",
    )
    writing = create_server(enabled, {})
    write_names = [tool.name for tool in await writing.list_tools()]
    assert write_names == [*READ_TOOL_NAMES, *WRITE_TOOL_NAMES]


def test_run_options_leave_json_response_off_and_keep_sdk_host_defaults() -> None:
    settings = settings_from()
    options = run_kwargs(settings)
    assert options["transport"] == "streamable-http"
    assert options["host"] == "127.0.0.1"
    assert options["port"] == 8000
    assert "json_response" not in options
    assert transport_security(settings) is None

    custom = settings_from(
        MCP_ALLOWED_HOSTS="mcp.example:*,127.0.0.1:*",
        MCP_ALLOWED_ORIGINS="https://mcp.example,http://127.0.0.1:*",
        MCP_HOST="0.0.0.0",
    )
    security = transport_security(custom)
    assert security is not None
    assert security.allowed_hosts == ["mcp.example:*", "127.0.0.1:*"]
    options = run_kwargs(custom)
    assert options["host"] == "0.0.0.0"
    assert options["transport_security"] == security


def test_public_url_replaces_wildcard_bind() -> None:
    from pvepilot.server import _resource_url

    settings = settings_from(MCP_HOST="0.0.0.0", MCP_PORT="8000")
    assert _resource_url(settings) == "http://127.0.0.1:8000/mcp"


@pytest.mark.asyncio
async def test_public_url_is_what_clients_are_sent_to_for_metadata() -> None:
    settings = settings_from(MCP_HOST="0.0.0.0", MCP_PUBLIC_URL="http://192.168.70.77:8000")
    app = create_server(settings, {}).streamable_http_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://192.168.70.77:8000") as client:
        metadata = await client.get("/.well-known/oauth-protected-resource/mcp")
        assert metadata.status_code == 200
        assert metadata.json()["resource"] == "http://192.168.70.77:8000/mcp"
        assert metadata.json()["authorization_servers"] == ["http://192.168.70.77:8000/"]

        missing = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert missing.status_code == 401
        challenge = missing.headers["www-authenticate"]
        assert 'resource_metadata="http://192.168.70.77:8000/.well-known/oauth-protected-resource/mcp"' in challenge
