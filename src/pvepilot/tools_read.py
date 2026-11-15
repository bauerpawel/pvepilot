"""Read-only MCP tools. These are always registered."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from pvepilot.service import ProxmoxService

ServerName = Annotated[
    str | None,
    Field(description="Configured server name. Omit only when one server is configured."),
]
NodeName = Annotated[str, Field(description="Proxmox node name.")]
OptionalNode = Annotated[str | None, Field(description="Optional Proxmox node name.")]
GuestId = Annotated[int, Field(description="Guest VMID.")]
OptionalKind = Annotated[str | None, Field(description="qemu or lxc. Omit to resolve it from the VMID.")]
KindName = Annotated[str, Field(description="qemu or lxc.")]

_READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)

READ_TOOL_NAMES = (
    "list_servers",
    "get_node_version",
    "list_nodes",
    "get_node_status",
    "get_cluster_status",
    "list_resources",
    "list_guests",
    "get_guest_status",
    "get_guest_config",
    "list_snapshots",
    "list_storage",
    "list_tasks",
)


def register_read_tools(mcp: MCPServer, service: ProxmoxService) -> None:
    @mcp.tool(annotations=_READ)
    async def list_servers() -> dict[str, Any]:
        """List configured Proxmox endpoints. Does not call Proxmox and does not return token secrets."""

        return service.list_servers()

    @mcp.tool(annotations=_READ)
    async def get_node_version(node: NodeName, server: ServerName = None) -> dict[str, Any]:
        """Read the Proxmox VE version reported by one node."""

        return await service.get_node_version(node, server)

    @mcp.tool(annotations=_READ)
    async def list_nodes(server: ServerName = None) -> dict[str, Any]:
        """List nodes on a configured Proxmox cluster or standalone node."""

        return await service.list_nodes(server)

    @mcp.tool(annotations=_READ)
    async def get_node_status(node: NodeName, server: ServerName = None) -> dict[str, Any]:
        """Read current status for one Proxmox node."""

        return await service.get_node_status(node, server)

    @mcp.tool(annotations=_READ)
    async def get_cluster_status(server: ServerName = None) -> dict[str, Any]:
        """Read cluster membership and quorum. A standalone node still serves this path."""

        return await service.get_cluster_status(server)

    @mcp.tool(annotations=_READ)
    async def list_resources(
        server: ServerName = None,
        type: Annotated[
            str | None,
            Field(description="Optional filter: vm, storage, node, or network (SDN zones; sdn means the same)."),
        ] = None,
    ) -> dict[str, Any]:
        """List cluster resources. QEMU and LXC guests use type vm. SDN zones have type network."""

        return await service.list_resources(type, server)

    @mcp.tool(annotations=_READ)
    async def list_guests(
        server: ServerName = None,
        kind: OptionalKind = None,
        node: OptionalNode = None,
        status: Annotated[
            str | None, Field(description="Optional guest status, for example running or stopped.")
        ] = None,
    ) -> dict[str, Any]:
        """List QEMU and LXC guests. An empty list means none are visible to the read token."""

        return await service.list_guests(kind, node, status, server)

    @mcp.tool(annotations=_READ)
    async def get_guest_status(
        vmid: GuestId,
        node: OptionalNode = None,
        kind: OptionalKind = None,
        server: ServerName = None,
    ) -> dict[str, Any]:
        """Read current status of one guest. With only a VMID, the node and kind come from cluster resources."""

        return await service.get_guest_status(vmid, node, kind, server)

    @mcp.tool(annotations=_READ)
    async def get_guest_config(
        vmid: GuestId,
        node: OptionalNode = None,
        kind: OptionalKind = None,
        server: ServerName = None,
    ) -> dict[str, Any]:
        """Read one guest config. sshkeys and password fields are masked when redaction is on."""

        return await service.get_guest_config(vmid, node, kind, server)

    @mcp.tool(annotations=_READ)
    async def list_snapshots(
        vmid: GuestId,
        node: OptionalNode = None,
        kind: OptionalKind = None,
        server: ServerName = None,
    ) -> dict[str, Any]:
        """List snapshots of one QEMU or LXC guest.

        The live state is not a snapshot and is not listed. current_parent names the snapshot
        the live state descends from, or is null when the guest has no snapshots.
        """

        return await service.list_snapshots(vmid, node, kind, server)

    @mcp.tool(annotations=_READ)
    async def list_storage(server: ServerName = None, node: OptionalNode = None) -> dict[str, Any]:
        """List storage from cluster resources."""

        return await service.list_storage(node, server)

    @mcp.tool(annotations=_READ)
    async def list_tasks(
        server: ServerName = None,
        limit: Annotated[int | None, Field(description="How many tasks to return. Default 50, applied here.")] = None,
    ) -> dict[str, Any]:
        """List recent cluster tasks. The limit is applied by pvepilot, not by the Proxmox API."""

        return await service.list_tasks(limit, server)
