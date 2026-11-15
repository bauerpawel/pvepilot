"""Write tools. Registered only when PROXMOX_ENABLE_WRITE=true, all five or none."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from pvepilot.service import ProxmoxService
from pvepilot.tools_read import GuestId, KindName, NodeName, ServerName

_POWER = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True)
_SNAPSHOT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True)

WRITE_TOOL_NAMES = (
    "guest_start",
    "guest_shutdown",
    "guest_stop",
    "guest_reboot",
    "guest_snapshot",
)


def register_write_tools(mcp: MCPServer, service: ProxmoxService) -> None:
    @mcp.tool(annotations=_POWER)
    async def guest_start(
        node: NodeName,
        vmid: GuestId,
        kind: KindName,
        confirm: Annotated[str, Field(description="Exactly {server}:{node}:{vmid}:start")],
        server: ServerName = None,
    ) -> dict[str, Any]:
        """Start one guest.

        Repeat the confirm string to the user and call this only after they agree.
        confirm must match {server}:{node}:{vmid}:start exactly.
        Returns a task id and does not wait.
        """

        return await service.guest_power("start", vmid=vmid, node=node, kind=kind, confirm=confirm, server=server)

    @mcp.tool(annotations=_POWER)
    async def guest_shutdown(
        node: NodeName,
        vmid: GuestId,
        kind: KindName,
        confirm: Annotated[str, Field(description="Exactly {server}:{node}:{vmid}:shutdown")],
        server: ServerName = None,
    ) -> dict[str, Any]:
        """Ask the guest operating system to shut down (ACPI on QEMU, a clean stop on LXC).

        Repeat the confirm string to the user and call this only after they agree.
        confirm must match {server}:{node}:{vmid}:shutdown exactly.
        Returns a task id and does not wait.
        """

        return await service.guest_power("shutdown", vmid=vmid, node=node, kind=kind, confirm=confirm, server=server)

    @mcp.tool(annotations=_POWER)
    async def guest_stop(
        node: NodeName,
        vmid: GuestId,
        kind: KindName,
        confirm: Annotated[str, Field(description="Exactly {server}:{node}:{vmid}:stop")],
        server: ServerName = None,
    ) -> dict[str, Any]:
        """Power the guest off immediately.

        On QEMU this stops the process at once, like pulling the plug, and can damage guest data.
        On LXC it kills processes in the container at once.
        Repeat the confirm string to the user and call this only after they agree.
        confirm must match {server}:{node}:{vmid}:stop exactly.
        Returns a task id and does not wait.
        """

        return await service.guest_power("stop", vmid=vmid, node=node, kind=kind, confirm=confirm, server=server)

    @mcp.tool(annotations=_POWER)
    async def guest_reboot(
        node: NodeName,
        vmid: GuestId,
        kind: KindName,
        confirm: Annotated[str, Field(description="Exactly {server}:{node}:{vmid}:reboot")],
        server: ServerName = None,
    ) -> dict[str, Any]:
        """Reboot one guest.

        Repeat the confirm string to the user and call this only after they agree.
        confirm must match {server}:{node}:{vmid}:reboot exactly.
        Returns a task id and does not wait.
        """

        return await service.guest_power("reboot", vmid=vmid, node=node, kind=kind, confirm=confirm, server=server)

    @mcp.tool(annotations=_SNAPSHOT)
    async def guest_snapshot(
        node: NodeName,
        vmid: GuestId,
        kind: KindName,
        snapname: Annotated[str, Field(description="Snapshot name. A letter, then letters, digits, '_' or '-'.")],
        confirm: Annotated[str, Field(description="Exactly {server}:{node}:{vmid}:snapshot:{snapname}")],
        server: ServerName = None,
    ) -> dict[str, Any]:
        """Create a snapshot of one guest. This does not roll a snapshot back and does not delete one.

        Repeat the confirm string to the user and call this only after they agree.
        confirm must match {server}:{node}:{vmid}:snapshot:{snapname} exactly.
        Returns a task id and does not wait.
        """

        return await service.guest_snapshot(
            vmid=vmid,
            node=node,
            kind=kind,
            snapname=snapname,
            confirm=confirm,
            server=server,
        )
