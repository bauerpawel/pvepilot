"""Write tools: confirm gate, token selection, and registration."""

from __future__ import annotations

import json

import pytest
import requests
import responses
from mcp.server.mcpserver.exceptions import ToolError

from pvepilot.proxmox import build_runtimes
from pvepilot.server import create_server
from pvepilot.service import ProxmoxService
from pvepilot.tools_read import READ_TOOL_NAMES
from pvepilot.tools_write import WRITE_TOOL_NAMES
from tests.fakes import settings_from

BASE = "https://pve.example:8006/api2/json"
WRITE_TOKEN = "PVEAPIToken=mcp-write@pve!mcp-write=secret-write-value"


def _service() -> ProxmoxService:
    settings = settings_from(
        PROXMOX_ENABLE_WRITE="true",
        PROXMOX_WRITE_USER="mcp-write@pve",
        PROXMOX_WRITE_TOKEN_NAME="mcp-write",
        PROXMOX_WRITE_TOKEN_SECRET="secret-write-value",
    )
    return ProxmoxService(settings, build_runtimes(settings))


@responses.activate
@pytest.mark.asyncio
async def test_confirm_must_match_before_reboot_is_sent() -> None:
    def callback(request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        assert request.method == "POST"
        assert request.headers["Authorization"] == WRITE_TOKEN
        assert request.path_url == "/api2/json/nodes/pve/qemu/100/status/reboot"
        return 200, {}, json.dumps({"data": "UPID:pve:reboot"})

    responses.add_callback(responses.POST, f"{BASE}/nodes/pve/qemu/100/status/reboot", callback=callback)
    service = _service()
    with pytest.raises(ToolError, match="confirm must be exactly"):
        await service.guest_power(
            "reboot",
            vmid=100,
            node="pve",
            kind="qemu",
            confirm="default:pve:100:start",
            server=None,
        )
    assert len(responses.calls) == 0

    started = await service.guest_power(
        "reboot",
        vmid=100,
        node="pve",
        kind="qemu",
        confirm="default:pve:100:reboot",
        server=None,
    )
    assert started["upid"] == "UPID:pve:reboot"
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.asyncio
async def test_snapshot_confirm_and_no_retry_on_connection_error() -> None:
    calls = {"n": 0}

    def callback(request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        calls["n"] += 1
        assert request.headers["Authorization"] == WRITE_TOKEN
        raise requests.ConnectionError("reset")

    responses.add_callback(responses.POST, f"{BASE}/nodes/pve/lxc/200/snapshot", callback=callback)
    with pytest.raises(ToolError, match="ConnectionError"):
        await _service().guest_snapshot(
            vmid=200,
            node="pve",
            kind="lxc",
            snapname="before",
            confirm="default:pve:200:snapshot:before",
            server=None,
        )
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_write_tools_are_all_present_or_all_absent() -> None:
    read_only = create_server(settings_from(), {})
    names = [tool.name for tool in await read_only.list_tools()]
    assert names == list(READ_TOOL_NAMES)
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
    reboot = next(tool for tool in await writing.list_tools() if tool.name == "guest_reboot")
    assert reboot.description is not None
    assert "confirm" in reboot.description
    stop = next(tool for tool in await writing.list_tools() if tool.name == "guest_stop")
    assert stop.description is not None
    assert "plug" in stop.description
