"""In-memory Proxmox API stand-in. Records the path proxmoxer would request."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pvepilot.config import Settings, load_settings
from pvepilot.limiter import RateLimiter
from pvepilot.proxmox import ProxmoxClient, ServerRuntime
from pvepilot.service import ProxmoxService

Handler = Callable[[str, tuple[str, ...], dict[str, Any]], Any]


class FakeAPI:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, tuple[str, ...], dict[str, Any]]] = []

    def get(self, *_args: object, **params: Any) -> Any:
        return self._record("GET", (), params)

    def post(self, *_args: object, **params: Any) -> Any:
        return self._record("POST", (), params)

    def __getattr__(self, item: str) -> FakeResource:
        return FakeResource((item,), self)

    def _record(self, method: str, path: tuple[str, ...], params: dict[str, Any]) -> Any:
        self.calls.append((method, path, params))
        return self.handler(method, path, params)


class FakeResource:
    def __init__(self, path: tuple[str, ...], api: FakeAPI) -> None:
        self.path = path
        self.api = api

    def __getattr__(self, item: str) -> FakeResource:
        return FakeResource((*self.path, item), self.api)

    def __call__(self, resource_id: object = None) -> FakeResource:
        return FakeResource((*self.path, str(resource_id)), self.api)

    def get(self, *_args: object, **params: Any) -> Any:
        return self.api._record("GET", self.path, params)

    def post(self, *_args: object, **params: Any) -> Any:
        return self.api._record("POST", self.path, params)


def single_env(**overrides: str) -> dict[str, str]:
    env = {
        "PROXMOX_HOST": "pve.example",
        "PROXMOX_USER": "mcp@pve",
        "PROXMOX_TOKEN_NAME": "mcp-readonly",
        "PROXMOX_TOKEN_SECRET": "secret-read-value",
        "MCP_AUTH_TOKEN": "mcp-auth-token-value",
        "PROXMOX_STARTUP_CHECK": "false",
    }
    env.update(overrides)
    return env


def settings_from(**overrides: str) -> Settings:
    return load_settings(single_env(**overrides))


def service_for(
    handler: Handler,
    *,
    write_handler: Handler | None = None,
    settings: Settings | None = None,
) -> tuple[ProxmoxService, FakeAPI, FakeAPI | None]:
    settings = settings or settings_from()
    read_api = FakeAPI(handler)
    write_api = FakeAPI(write_handler) if write_handler is not None else None
    server = settings.servers[0]
    limiter = RateLimiter(settings.max_concurrency, 1000)
    runtime = ServerRuntime(
        config=server,
        read=ProxmoxClient(read_api, limiter),
        write=ProxmoxClient(write_api, limiter) if write_api is not None else None,
    )
    return ProxmoxService(settings, {server.name: runtime}), read_api, write_api
