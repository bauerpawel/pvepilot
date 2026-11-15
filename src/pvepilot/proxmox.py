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
from pvepilot.limiter import LimitExceeded, RateLimiter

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

    async def call(self, fn: Callable[[], Any], *, retry_get: bool = False) -> Any:
        def _run() -> Any:
            try:
                return _invoke(fn)
            except requests.ConnectionError:
                # SSLError is a ConnectionError, and _invoke already turned it into ApiError.
                if not retry_get:
                    raise ApiError("Proxmox request failed: ConnectionError") from None
                try:
                    return _invoke(fn)
                except requests.ConnectionError:
                    raise ApiError("Proxmox request failed: ConnectionError") from None

        try:
            async with self._limiter:
                return await anyio.to_thread.run_sync(_run)
        except LimitExceeded as exc:
            raise ApiError(str(exc)) from None

    async def get_index(self) -> Any:
        return await self.call(lambda: self._api.get(), retry_get=True)

    async def list_nodes(self) -> Any:
        return await self.call(lambda: self._api.nodes.get(), retry_get=True)

    async def node_status(self, node: str) -> Any:
        return await self.call(lambda: self._api.nodes(node).status.get(), retry_get=True)

    async def node_version(self, node: str) -> Any:
        return await self.call(lambda: self._api.nodes(node).version.get(), retry_get=True)

    async def cluster_resources(self, resource_type: str | None = None) -> Any:
        def _run() -> Any:
            if resource_type is None:
                return self._api.cluster.resources.get()
            return self._api.cluster.resources.get(type=resource_type)

        return await self.call(_run, retry_get=True)

    async def cluster_status(self) -> Any:
        return await self.call(lambda: self._api.cluster.status.get(), retry_get=True)

    async def cluster_tasks(self) -> Any:
        return await self.call(lambda: self._api.cluster.tasks.get(), retry_get=True)

    async def guest_status(self, node: str, guest_type: str, vmid: int) -> Any:
        return await self.call(
            lambda: getattr(self._api.nodes(node), guest_type)(vmid).status.current.get(),
            retry_get=True,
        )

    async def guest_config(self, node: str, guest_type: str, vmid: int) -> Any:
        return await self.call(
            lambda: getattr(self._api.nodes(node), guest_type)(vmid).config.get(),
            retry_get=True,
        )

    async def guest_snapshots(self, node: str, guest_type: str, vmid: int) -> Any:
        return await self.call(
            lambda: getattr(self._api.nodes(node), guest_type)(vmid).snapshot.get(),
            retry_get=True,
        )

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


def _invoke(fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except ResourceException as exc:
        raise ApiError(_api_error(exc)) from None
    except requests.exceptions.SSLError:
        raise ApiError("Proxmox request failed: SSLError") from None
    except requests.ConnectionError:
        raise
    except requests.RequestException as exc:
        raise ApiError(f"Proxmox request failed: {type(exc).__name__}") from None


def _api_error(exc: ResourceException) -> str:
    """Status code, status text, and the Proxmox message. The response body is left out.

    The https backend stores the HTTP reason phrase in `content`; Proxmox writes its error
    message there (for example "hostname lookup 'x' failed"). `errors` comes from the body
    and can echo request parameters, so it is not included.
    """

    message = f"Proxmox API {exc.status_code} {exc.status_message}".strip()
    reason = str(exc.content or "").strip()
    if reason and reason != exc.status_message:
        message = f"{message}: {reason}"
    return _SECRET_HEADER.sub(r"\1***", message)
