"""Read and write operations behind the MCP tools."""

from __future__ import annotations

import re
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from pvepilot.config import Settings
from pvepilot.proxmox import ApiError, ProxmoxClient, ServerRuntime
from pvepilot.redact import redact_guest_config

_NODE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?$")
_SNAP = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
_RESOURCE_TYPES = frozenset({"vm", "storage", "node", "network", "sdn"})
# Proxmox VE 9 lists SDN zones as type "network", rejects the filter type=network, and returns
# no rows for type=sdn. Both names are filtered here from the unfiltered resource list.
_SDN_TYPES = frozenset({"network", "sdn"})
_GUEST_TYPES = frozenset({"qemu", "lxc"})
_POWER_ACTIONS = frozenset({"start", "shutdown", "stop", "reboot"})
_VMID_MAX = 999_999_999
_TASK_LIMIT_DEFAULT = 50
_TASK_LIMIT_MAX = 10_000

_NODE_FIELDS = ("node", "status", "cpu", "maxcpu", "mem", "maxmem", "disk", "maxdisk", "uptime", "type")
_NODE_STATUS_FIELDS = ("cpu", "wait", "memory", "loadavg", "rootfs", "uptime", "pveversion", "kversion", "idle")
_VERSION_FIELDS = ("version", "release", "repoid")
_CLUSTER_FIELDS = ("type", "name", "online", "local", "nodeid", "quorate", "ip", "level", "id", "nodes")
_RESOURCE_FIELDS = (
    "id",
    "type",
    "vmid",
    "name",
    "node",
    "status",
    "cpu",
    "maxcpu",
    "mem",
    "maxmem",
    "disk",
    "maxdisk",
    "uptime",
    "pool",
    "tags",
    "storage",
    "shared",
    "content",
    "used",
    "avail",
    "total",
    "sdn",
    "network",
    "network-type",
)
_TASK_FIELDS = ("upid", "node", "type", "id", "user", "status", "starttime", "endtime", "pid")
_GUEST_STATUS_FIELDS = (
    "status",
    "vmid",
    "name",
    "cpus",
    "maxmem",
    "mem",
    "disk",
    "maxdisk",
    "uptime",
    "pid",
    "qmpstatus",
    "ha",
    "agent",
)
_SNAPSHOT_FIELDS = ("name", "description", "snaptime", "vmstate", "parent")


class ProxmoxService:
    def __init__(self, settings: Settings, runtimes: dict[str, ServerRuntime]) -> None:
        self._settings = settings
        self._runtimes = runtimes

    def list_servers(self) -> dict[str, Any]:
        return {
            "servers": [
                {
                    "name": server.name,
                    "host": server.host,
                    "port": server.port,
                    "verify_ssl": server.verify_ssl,
                    "user": server.read.user,
                    "token_name": server.read.token_name,
                }
                for server in self._settings.servers
            ]
        }

    async def list_nodes(self, server: str | None) -> dict[str, Any]:
        runtime = self._resolve(server)
        data = await self._read(runtime, runtime.read.list_nodes())
        return {"server": runtime.config.name, "nodes": _project(data, _NODE_FIELDS)}

    async def get_node_status(self, node: str, server: str | None) -> dict[str, Any]:
        runtime = self._resolve(server)
        node = _node(node)
        data = await self._read(runtime, runtime.read.node_status(node))
        return {"server": runtime.config.name, "node": node, "status": _project(data, _NODE_STATUS_FIELDS)}

    async def get_node_version(self, node: str, server: str | None) -> dict[str, Any]:
        runtime = self._resolve(server)
        node = _node(node)
        data = await self._read(runtime, runtime.read.node_version(node))
        return {"server": runtime.config.name, "node": node, "version": _project(data, _VERSION_FIELDS)}

    async def list_resources(self, resource_type: str | None, server: str | None) -> dict[str, Any]:
        runtime = self._resolve(server)
        if resource_type is not None and resource_type not in _RESOURCE_TYPES:
            raise ToolError("type must be vm, storage, node, network, or sdn")
        if resource_type in _SDN_TYPES:
            rows = _as_list(await self._read(runtime, runtime.read.cluster_resources()))
            data: Any = [item for item in rows if isinstance(item, dict) and item.get("type") in _SDN_TYPES]
        else:
            data = await self._read(runtime, runtime.read.cluster_resources(resource_type))
        return {"server": runtime.config.name, "resources": _project(data, _RESOURCE_FIELDS)}

    async def get_cluster_status(self, server: str | None) -> dict[str, Any]:
        runtime = self._resolve(server)
        data = await self._read(runtime, runtime.read.cluster_status())
        return {"server": runtime.config.name, "status": _project(data, _CLUSTER_FIELDS)}

    async def list_guests(
        self,
        kind: str | None,
        node: str | None,
        status: str | None,
        server: str | None,
    ) -> dict[str, Any]:
        runtime = self._resolve(server)
        if kind is not None:
            kind = _kind(kind)
        if node is not None:
            node = _node(node)
        data = _as_list(await self._read(runtime, runtime.read.cluster_resources("vm")))
        guests = [item for item in data if isinstance(item, dict) and item.get("type") in _GUEST_TYPES]
        if kind is not None:
            guests = [item for item in guests if item.get("type") == kind]
        if node is not None:
            guests = [item for item in guests if item.get("node") == node]
        if status is not None:
            guests = [item for item in guests if item.get("status") == status]
        return {"server": runtime.config.name, "guests": _project(guests, _RESOURCE_FIELDS)}

    async def list_storage(self, node: str | None, server: str | None) -> dict[str, Any]:
        runtime = self._resolve(server)
        if node is not None:
            node = _node(node)
        data = _as_list(await self._read(runtime, runtime.read.cluster_resources("storage")))
        if node is not None:
            data = [item for item in data if isinstance(item, dict) and item.get("node") == node]
        return {"server": runtime.config.name, "storage": _project(data, _RESOURCE_FIELDS)}

    async def list_tasks(self, limit: int | None, server: str | None) -> dict[str, Any]:
        runtime = self._resolve(server)
        if limit is None:
            limit = _TASK_LIMIT_DEFAULT
        if limit < 1 or limit > _TASK_LIMIT_MAX:
            raise ToolError(f"limit must be an integer from 1 to {_TASK_LIMIT_MAX}")
        data = _as_list(await self._read(runtime, runtime.read.cluster_tasks()))
        return {"server": runtime.config.name, "tasks": _project(data, _TASK_FIELDS)[:limit]}

    async def get_guest_status(
        self,
        vmid: int,
        node: str | None,
        kind: str | None,
        server: str | None,
    ) -> dict[str, Any]:
        runtime = self._resolve(server)
        guest = await self._guest(runtime, vmid, node, kind)
        data = await self._read(runtime, runtime.read.guest_status(guest["node"], guest["type"], guest["vmid"]))
        return {**guest, "status": _project(data, _GUEST_STATUS_FIELDS)}

    async def get_guest_config(
        self,
        vmid: int,
        node: str | None,
        kind: str | None,
        server: str | None,
    ) -> dict[str, Any]:
        runtime = self._resolve(server)
        guest = await self._guest(runtime, vmid, node, kind)
        data = _as_dict(
            await self._read(runtime, runtime.read.guest_config(guest["node"], guest["type"], guest["vmid"]))
        )
        if self._settings.redact_guest_config:
            data = redact_guest_config(data)
        return {**guest, "config": data}

    async def list_snapshots(
        self,
        vmid: int,
        node: str | None,
        kind: str | None,
        server: str | None,
    ) -> dict[str, Any]:
        runtime = self._resolve(server)
        guest = await self._guest(runtime, vmid, node, kind)
        data = _as_list(
            await self._read(runtime, runtime.read.guest_snapshots(guest["node"], guest["type"], guest["vmid"]))
        )
        # Proxmox appends a pseudo-snapshot named "current" ("You are here!") for the live state.
        # It is not a snapshot; its parent says which snapshot the live state descends from.
        current = next((item for item in data if isinstance(item, dict) and item.get("name") == "current"), None)
        snapshots = [item for item in data if item is not current]
        return {
            **guest,
            "snapshots": _project(snapshots, _SNAPSHOT_FIELDS),
            "current_parent": current.get("parent") if current is not None else None,
        }

    async def guest_power(
        self,
        action: str,
        *,
        vmid: int,
        node: str,
        kind: str,
        confirm: str,
        server: str | None,
    ) -> dict[str, Any]:
        if action not in _POWER_ACTIONS:
            raise ToolError("unsupported power action")
        runtime = self._resolve(server)
        located = _explicit_guest(runtime.config.name, vmid, node, kind)
        expected = f"{located['server']}:{located['node']}:{located['vmid']}:{action}"
        if confirm != expected:
            raise ToolError(f"confirm must be exactly {expected}")
        client = self._write_client(runtime)
        result = await self._read(
            runtime,
            client.guest_power(located["node"], located["type"], located["vmid"], action),
        )
        return {**located, "action": action, "upid": _upid(result)}

    async def guest_snapshot(
        self,
        *,
        vmid: int,
        node: str,
        kind: str,
        snapname: str,
        confirm: str,
        server: str | None,
    ) -> dict[str, Any]:
        runtime = self._resolve(server)
        located = _explicit_guest(runtime.config.name, vmid, node, kind)
        snapname = _snapname(snapname)
        expected = f"{located['server']}:{located['node']}:{located['vmid']}:snapshot:{snapname}"
        if confirm != expected:
            raise ToolError(f"confirm must be exactly {expected}")
        client = self._write_client(runtime)
        result = await self._read(
            runtime,
            client.create_snapshot(located["node"], located["type"], located["vmid"], snapname, None),
        )
        return {**located, "action": "snapshot", "snapname": snapname, "upid": _upid(result)}

    def _resolve(self, name: str | None) -> ServerRuntime:
        if name is None:
            if len(self._runtimes) == 1:
                return next(iter(self._runtimes.values()))
            known = ", ".join(self._runtimes)
            raise ToolError(f"server is required when more than one Proxmox server is configured ({known})")
        if name not in self._runtimes:
            known = ", ".join(self._runtimes)
            raise ToolError(f"unknown server {name!r}; configured servers: {known}")
        return self._runtimes[name]

    def _write_client(self, runtime: ServerRuntime) -> ProxmoxClient:
        if runtime.write is None:
            raise ToolError("write tools are not enabled (PROXMOX_ENABLE_WRITE is false)")
        return runtime.write

    async def _guest(
        self,
        runtime: ServerRuntime,
        vmid: int,
        node: str | None,
        kind: str | None,
    ) -> dict[str, Any]:
        vmid = _vmid(vmid)
        if node is not None and kind is not None:
            return _explicit_guest(runtime.config.name, vmid, node, kind)
        if node is not None:
            node = _node(node)
        if kind is not None:
            kind = _kind(kind)
        data = _as_list(await self._read(runtime, runtime.read.cluster_resources("vm")))
        matches: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict) or item.get("type") not in _GUEST_TYPES:
                continue
            raw_vmid = item.get("vmid")
            if isinstance(raw_vmid, bool) or not isinstance(raw_vmid, int | str):
                continue
            try:
                item_vmid = int(raw_vmid)
            except ValueError:
                continue
            if item_vmid != vmid:
                continue
            item_node = item.get("node")
            item_kind = item.get("type")
            if not isinstance(item_node, str) or not isinstance(item_kind, str):
                continue
            if node is not None and item_node != node:
                continue
            if kind is not None and item_kind != kind:
                continue
            matches.append(item)
        if not matches:
            raise ToolError(f"guest {vmid} was not found on server {runtime.config.name}")
        if len(matches) > 1:
            raise ToolError(f"guest {vmid} matched more than one resource on server {runtime.config.name}")
        found = matches[0]
        found_node = found.get("node")
        found_kind = found.get("type")
        if not isinstance(found_node, str) or _NODE.fullmatch(found_node) is None:
            raise ToolError(f"guest {vmid} has no usable node name on server {runtime.config.name}")
        if found_kind not in _GUEST_TYPES:
            raise ToolError(f"guest {vmid} has an unsupported type on server {runtime.config.name}")
        return {"server": runtime.config.name, "node": found_node, "vmid": vmid, "type": found_kind}

    async def _read(self, runtime: ServerRuntime, awaitable: Any) -> Any:
        try:
            return await awaitable
        except ApiError as exc:
            raise ToolError(f"{runtime.config.name}: {exc}") from None


def _explicit_guest(server: str, vmid: int, node: str, kind: str) -> dict[str, Any]:
    return {"server": server, "node": _node(node), "vmid": _vmid(vmid), "type": _kind(kind)}


def _node(node: str) -> str:
    if _NODE.fullmatch(node) is None:
        raise ToolError("node must be a Proxmox node name")
    return node


def _kind(kind: str) -> str:
    if kind not in _GUEST_TYPES:
        raise ToolError("kind must be qemu or lxc")
    return kind


def _vmid(vmid: int) -> int:
    if isinstance(vmid, bool) or not isinstance(vmid, int) or vmid < 1 or vmid > _VMID_MAX:
        raise ToolError(f"vmid must be an integer from 1 to {_VMID_MAX}")
    return vmid


def _snapname(snapname: str) -> str:
    if snapname.lower() == "current" or _SNAP.fullmatch(snapname) is None:
        raise ToolError(
            "snapname must start with a letter and contain only letters, digits, '_' or '-', and must not be 'current'"
        )
    return snapname


def _project(data: Any, fields: tuple[str, ...]) -> Any:
    if isinstance(data, list):
        return [_project(item, fields) for item in data]
    if isinstance(data, dict):
        return {key: data[key] for key in fields if key in data}
    raise ToolError("unexpected Proxmox response")


def _as_list(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    raise ToolError("unexpected Proxmox response")


def _as_dict(data: Any) -> dict[str, Any]:
    if isinstance(data, dict):
        return data
    raise ToolError("unexpected Proxmox response")


def _upid(data: Any) -> str:
    if isinstance(data, str) and data:
        return data
    if isinstance(data, dict) and data.get("upid"):
        return str(data["upid"])
    raise ToolError("unexpected Proxmox response")
