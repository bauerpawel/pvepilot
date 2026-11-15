"""Assemble the MCP server. Streamable HTTP is the only deployed transport."""

from __future__ import annotations

from typing import Literal, cast

from mcp.server import MCPServer
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from pvepilot import __version__
from pvepilot.auth import StaticBearerVerifier
from pvepilot.config import Settings
from pvepilot.proxmox import ServerRuntime
from pvepilot.service import ProxmoxService
from pvepilot.tools import register_tools

_INSTRUCTIONS = (
    "pvepilot reads Proxmox VE 9. Each configured server is one cluster or one standalone node. "
    "Pass server when more than one is configured; a single PROXMOX_HOST entry is named default "
    "and server may be omitted. guest_start, guest_shutdown, guest_stop, guest_reboot, and "
    "guest_snapshot exist only when write access is enabled. guest_shutdown asks the guest to "
    "power off. guest_stop powers it off immediately. Power and snapshot tools return a task "
    "UPID and do not wait. Guest config secrets are masked by default."
)

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def create_server(settings: Settings, runtimes: dict[str, ServerRuntime]) -> MCPServer:
    log_level = cast(LogLevel, settings.log_level.upper())
    if settings.auth_disabled:
        mcp = MCPServer(
            "pvepilot",
            title="pvepilot",
            instructions=_INSTRUCTIONS,
            version=__version__,
            log_level=log_level,
        )
    else:
        if not settings.auth_token:
            raise RuntimeError("MCP_AUTH_TOKEN is required")
        mcp = MCPServer(
            "pvepilot",
            title="pvepilot",
            instructions=_INSTRUCTIONS,
            version=__version__,
            log_level=log_level,
            token_verifier=StaticBearerVerifier(settings.auth_token),
            auth=AuthSettings(
                issuer_url=AnyHttpUrl(_origin(settings)),
                resource_server_url=AnyHttpUrl(_resource_url(settings)),
                required_scopes=["pvepilot"],
                validate_token_resource=False,
            ),
        )
    register_tools(mcp, ProxmoxService(settings, runtimes), enable_write=settings.enable_write)
    _register_health(mcp)
    return mcp


def transport_security(settings: Settings) -> TransportSecuritySettings | None:
    """Use the SDK default unless the operator set both allow-lists."""

    if not settings.allowed_hosts and not settings.allowed_origins:
        return None
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(settings.allowed_hosts),
        allowed_origins=list(settings.allowed_origins),
    )


def _register_health(mcp: MCPServer) -> None:
    @mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)  # type: ignore[untyped-decorator]
    async def healthz(_request: Request) -> Response:
        return PlainTextResponse("ok")


def _origin(settings: Settings) -> str:
    return f"http://{_public_host(settings.mcp_host)}:{settings.mcp_port}"


def _resource_url(settings: Settings) -> str:
    return f"{_origin(settings)}/mcp"


def _public_host(host: str) -> str:
    if host in {"0.0.0.0", "::", "[::]"}:
        return "127.0.0.1"
    if ":" in host and not host.startswith("["):
        return f"[{host}]"
    return host


def run_kwargs(settings: Settings) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "transport": "streamable-http",
        "host": settings.mcp_host,
        "port": settings.mcp_port,
    }
    security = transport_security(settings)
    if security is not None:
        kwargs["transport_security"] = security
    return kwargs


def serve(server: MCPServer, settings: Settings) -> None:
    security = transport_security(settings)
    if security is None:
        server.run("streamable-http", host=settings.mcp_host, port=settings.mcp_port)
        return
    server.run(
        "streamable-http",
        host=settings.mcp_host,
        port=settings.mcp_port,
        transport_security=security,
    )
