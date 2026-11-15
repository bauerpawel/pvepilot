"""MCP tool registration. Write tools are added only when PROXMOX_ENABLE_WRITE is true."""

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
GuestId = Annotated[int, Field(description="Guest VMID.")]

_READ = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)
_POWER = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True,
)
_SNAPSHOT = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)

READ_TOOL_NAMES = (
    "list_nodes",
    "get_node_status",
    "get_node_version",
    "list_resources",
    "get_cluster_status",
    "list_tasks",
    "list_guests",
    "get_guest_status",
    "get_guest_config",
    "list_guest_snapshots",
)
WRITE_TOOL_NAMES = (
    "guest_start",
    "guest_shutdown",
    "guest_stop",
    "guest_reboot",
    "guest_snapshot",
)


def register_tools(mcp: MCPServer, service: ProxmoxService, *, enable_write: bool) -> None:
    @mcp.tool(annotations=_READ)
    async def list_nodes(server: ServerName = None) -> dict[str, Any]:
        """List nodes on a configured Proxmox cluster or standalone node."""

        return await service.list_nodes(server)

    @mcp.tool(annotations=_READ)
    async def get_node_status(node: NodeName, server: ServerName = None) -> dict[str, Any]:
        """Read current status for one Proxmox node."""

        return await service.get_node_status(node, server)

    @mcp.tool(annotations=_READ)
    async def get_node_version(node: NodeName, server: ServerName = None) -> dict[str, Any]:
        """Read the Proxmox VE version reported by one node."""

        return await service.get_node_version(node, server)

    @mcp.tool(annotations=_READ)
    async def list_resources(
        server: ServerName = None,
        resource_type: Annotated[
            str | None,
            Field(description="Optional filter: vm, storage, node, or sdn."),
        ] = None,
    ) -> dict[str, Any]:
        """List cluster resources. QEMU and LXC guests use resource_type vm."""

        return await service.list_resources(resource_type, server)

    @mcp.tool(annotations=_READ)
    async def get_cluster_status(server: ServerName = None) -> dict[str, Any]:
        """Read cluster membership and quorum. A standalone node still serves this path."""

        return await service.get_cluster_status(server)

    @mcp.tool(annotations=_READ)
    async def list_tasks(
        server: ServerName = None,
        limit: Annotated[int | None, Field(description="Maximum number of tasks to return.")] = None,
    ) -> dict[str, Any]:
        """List recent cluster tasks. The result is the API list, not a waited task."""

        return await service.list_tasks(limit, server)

    @mcp.tool(annotations=_READ)
    async def list_guests(
        server: ServerName = None,
        node: Annotated[str | None, Field(description="Optional node name filter.")] = None,
    ) -> dict[str, Any]:
        """List QEMU and LXC guests from cluster resources."""

        return await service.list_guests(node, server)

    @mcp.tool(annotations=_READ)
    async def get_guest_status(vmid: GuestId, server: ServerName = None) -> dict[str, Any]:
        """Read the current status of one QEMU or LXC guest."""

        return await service.get_guest_status(vmid, server)

    @mcp.tool(annotations=_READ)
    async def get_guest_config(vmid: GuestId, server: ServerName = None) -> dict[str, Any]:
        """Read one guest config. Secrets are masked when PROXMOX_REDACT_GUEST_CONFIG is true."""

        return await service.get_guest_config(vmid, server)

    @mcp.tool(annotations=_READ)
    async def list_guest_snapshots(vmid: GuestId, server: ServerName = None) -> dict[str, Any]:
        """List snapshots of one QEMU or LXC guest."""

        return await service.list_guest_snapshots(vmid, server)

    if not enable_write:
        return

    @mcp.tool(annotations=_POWER)
    async def guest_start(vmid: GuestId, server: ServerName = None) -> dict[str, Any]:
        """Start one guest. Returns the Proxmox task UPID and does not wait for it to finish."""

        return await service.guest_power("start", vmid, server)

    @mcp.tool(annotations=_POWER)
    async def guest_shutdown(vmid: GuestId, server: ServerName = None) -> dict[str, Any]:
        """Ask the guest operating system to shut down. Returns a UPID and does not wait."""

        return await service.guest_power("shutdown", vmid, server)

    @mcp.tool(annotations=_POWER)
    async def guest_stop(vmid: GuestId, server: ServerName = None) -> dict[str, Any]:
        """Power off one guest immediately. Returns a UPID and does not wait."""

        return await service.guest_power("stop", vmid, server)

    @mcp.tool(annotations=_POWER)
    async def guest_reboot(vmid: GuestId, server: ServerName = None) -> dict[str, Any]:
        """Reboot one guest. Returns a UPID and does not wait."""

        return await service.guest_power("reboot", vmid, server)

    @mcp.tool(annotations=_SNAPSHOT)
    async def guest_snapshot(
        vmid: GuestId,
        snapname: Annotated[
            str,
            Field(description="Snapshot name. A letter, then letters, digits, '_' or '-'."),
        ],
        server: ServerName = None,
        description: Annotated[str | None, Field(description="Optional snapshot description.")] = None,
    ) -> dict[str, Any]:
        """Create a snapshot of one guest. Returns a UPID and does not wait."""

        return await service.guest_snapshot(vmid, snapname, description, server)
