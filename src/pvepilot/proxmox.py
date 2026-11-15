"""proxmoxer client. Calls run in a worker thread and share a per-server limiter."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import anyio
import requests
from proxmoxer import ProxmoxAPI, ResourceException

from pvepilot.config import ServerConfig, Settings, TokenAuth
from pvepilot.limiter import RateLimiter

logger = logging.getLogger("pvepilot")

_SECRET_HEADER = re.compile(r"(?i)(PVEAPIToken=|Bearer\s+)\S+")


class ApiError(Exception):
    """A Proxmox call failed. The message is safe to show to the MCP client."""


class StartupError(Exception):
    """A startup API check failed and PROXMOX_STARTUP_CHECK is on."""


@dataclass(frozen=True)
class ServerRuntime:
    config: ServerConfig
    read: ProxmoxClient
    write: ProxmoxClient | None


class ProxmoxClient:
    def __init__(self, api: Any, limiter: RateLimiter) -> None:
        self._api = api
        self._limiter = limiter

    async def call(self, fn: Callable[[], Any]) -> Any:
        def _run() -> Any:
            try:
                return fn()
            except ResourceException as exc:
                raise ApiError(_api_error(exc)) from None
            except requests.RequestException as exc:
                raise ApiError(f"Proxmox request failed: {type(exc).__name__}") from None

        async with self._limiter:
            return await anyio.to_thread.run_sync(_run)

    async def get_index(self) -> Any:
        return await self.call(lambda: self._api.get())

    async def list_nodes(self) -> Any:
        return await self.call(lambda: self._api.nodes.get())

    async def node_status(self, node: str) -> Any:
        return await self.call(lambda: self._api.nodes(node).status.get())

    async def node_version(self, node: str) -> Any:
        return await self.call(lambda: self._api.nodes(node).version.get())

    async def cluster_resources(self, resource_type: str | None = None) -> Any:
        def _run() -> Any:
            if resource_type is None:
                return self._api.cluster.resources.get()
            return self._api.cluster.resources.get(type=resource_type)

        return await self.call(_run)

    async def cluster_status(self) -> Any:
        return await self.call(lambda: self._api.cluster.status.get())

    async def cluster_tasks(self, limit: int | None = None) -> Any:
        def _run() -> Any:
            if limit is None:
                return self._api.cluster.tasks.get()
            return self._api.cluster.tasks.get(limit=limit)

        return await self.call(_run)

    async def guest_status(self, node: str, guest_type: str, vmid: int) -> Any:
        return await self.call(lambda: getattr(self._api.nodes(node), guest_type)(vmid).status.current.get())

    async def guest_config(self, node: str, guest_type: str, vmid: int) -> Any:
        return await self.call(lambda: getattr(self._api.nodes(node), guest_type)(vmid).config.get())

    async def guest_snapshots(self, node: str, guest_type: str, vmid: int) -> Any:
        return await self.call(lambda: getattr(self._api.nodes(node), guest_type)(vmid).snapshot.get())

    async def guest_power(self, node: str, guest_type: str, vmid: int, action: str) -> Any:
        return await self.call(lambda: getattr(getattr(self._api.nodes(node), guest_type)(vmid).status, action).post())

    async def create_snapshot(
        self,
        node: str,
        guest_type: str,
        vmid: int,
        snapname: str,
        description: str | None,
    ) -> Any:
        def _run() -> Any:
            params: dict[str, str] = {"snapname": snapname}
            if description is not None:
                params["description"] = description
            return getattr(self._api.nodes(node), guest_type)(vmid).snapshot.post(**params)

        return await self.call(_run)


def build_api(server: ServerConfig, auth: TokenAuth) -> ProxmoxAPI:
    """Build a proxmoxer client. A CA path is passed through as verify_ssl, not coerced to bool."""

    verify: bool | str
    if not server.verify_ssl:
        verify = False
    elif server.ca_file is not None:
        verify = server.ca_file
    else:
        verify = True
    return ProxmoxAPI(
        server.host,
        user=auth.user,
        token_name=auth.token_name,
        token_value=auth.token_secret,
        verify_ssl=verify,
        port=server.port,
        timeout=server.timeout,
    )


def build_runtimes(settings: Settings) -> dict[str, ServerRuntime]:
    runtimes: dict[str, ServerRuntime] = {}
    for server in settings.servers:
        limiter = RateLimiter(settings.max_concurrency, settings.rps)
        write: ProxmoxClient | None = None
        if server.write is not None:
            write = ProxmoxClient(build_api(server, server.write), limiter)
        runtimes[server.name] = ServerRuntime(
            config=server,
            read=ProxmoxClient(build_api(server, server.read), limiter),
            write=write,
        )
    return runtimes


async def startup_check(settings: Settings, runtimes: dict[str, ServerRuntime]) -> None:
    """GET /api2/json/ on every server. A failure aborts startup unless the check is disabled."""

    for runtime in runtimes.values():
        await _probe(settings, runtime.config, runtime.read, "read")
        if runtime.write is not None:
            await _probe(settings, runtime.config, runtime.write, "write")


async def _probe(settings: Settings, server: ServerConfig, client: ProxmoxClient, role: str) -> None:
    try:
        await client.get_index()
    except ApiError as exc:
        message = f"startup check failed for server {server.name} ({role}): {exc}"
        if settings.startup_check:
            raise StartupError(message) from None
        logger.warning("%s", message)
        return
    logger.info("startup check ok server=%s role=%s", server.name, role)


def _api_error(exc: ResourceException) -> str:
    content = exc.content if isinstance(exc.content, str) else str(exc.content)
    content = _SECRET_HEADER.sub(r"\1***", content)
    if len(content) > 300:
        content = content[:300]
    return f"Proxmox API {exc.status_code} {exc.status_message}: {content}"
