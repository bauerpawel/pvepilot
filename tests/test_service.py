from __future__ import annotations

from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from proxmoxer import ResourceException

from pvepilot.limiter import RateLimiter
from pvepilot.proxmox import ProxmoxClient
from pvepilot.service import ProxmoxService
from tests.fakes import FakeAPI, service_for, settings_from

GUESTS = [
    {"vmid": 100, "type": "qemu", "node": "pve", "name": "vm100", "status": "running"},
    {"vmid": 200, "type": "lxc", "node": "pve", "name": "ct200", "status": "stopped"},
]


def _handler(method: str, path: tuple[str, ...], params: dict[str, Any]) -> Any:
    if path == ("nodes",):
        return [{"node": "pve", "status": "online"}]
    if path == ("nodes", "pve", "status"):
        return {"cpu": 0.1, "memory": {"used": 1}}
    if path == ("nodes", "pve", "version"):
        return {"version": "9.0.0", "release": "9.0", "repoid": "abc"}
    if path == ("cluster", "resources"):
        if params.get("type") == "vm":
            return GUESTS
        return [*GUESTS, {"type": "storage", "storage": "local"}]
    if path == ("cluster", "status"):
        return [{"type": "cluster", "name": "lab"}]
    if path == ("cluster", "tasks"):
        limit = params.get("limit")
        tasks = [{"upid": "UPID:pve:1", "status": "OK"}]
        return tasks if limit is None else tasks[: int(limit)]
    if path[-1] == "current":
        return {"status": "running", "vmid": int(path[3])}
    if path[-1] == "config":
        return {
            "name": "vm100",
            "cores": 2,
            "cipassword": "hunter2",
            "mp0": "backup=0,password=s3cret",
        }
    if path[-1] == "snapshot" and method == "GET":
        return [{"name": "current"}, {"name": "before"}]
    if method == "POST" and path[-2:] == ("status", "start"):
        return "UPID:pve:start"
    if method == "POST" and path[-1] == "snapshot":
        assert params["snapname"] == "before"
        return "UPID:pve:snap"
    raise AssertionError((method, path, params))


@pytest.mark.asyncio
async def test_read_tools_use_the_documented_paths() -> None:
    service, api, _write = service_for(_handler)
    nodes = await service.list_nodes(None)
    assert nodes["server"] == "default"
    assert nodes["nodes"][0]["node"] == "pve"
    status = await service.get_node_status("pve", None)
    assert status["status"]["cpu"] == 0.1
    version = await service.get_node_version("pve", None)
    assert version["version"]["release"] == "9.0"
    resources = await service.list_resources(None, None)
    assert any(item["type"] == "storage" for item in resources["resources"])
    cluster = await service.get_cluster_status(None)
    assert cluster["status"][0]["name"] == "lab"
    tasks = await service.list_tasks(1, None)
    assert tasks["tasks"][0]["upid"] == "UPID:pve:1"
    guests = await service.list_guests("pve", None)
    assert [guest["vmid"] for guest in guests["guests"]] == [100, 200]
    guest_status = await service.get_guest_status(200, None)
    assert guest_status["type"] == "lxc"
    assert guest_status["status"]["status"] == "running"
    config = await service.get_guest_config(100, None)
    assert config["config"]["cipassword"] == "***"
    assert "s3cret" not in config["config"]["mp0"]
    assert config["config"]["cores"] == 2
    snaps = await service.list_guest_snapshots(100, None)
    assert snaps["snapshots"][1]["name"] == "before"

    paths = [call[1] for call in api.calls]
    assert ("nodes",) in paths
    assert ("nodes", "pve", "status") in paths
    assert ("nodes", "pve", "version") in paths
    assert ("cluster", "resources") in paths
    assert ("cluster", "status") in paths
    assert ("cluster", "tasks") in paths
    assert ("nodes", "pve", "lxc", "200", "status", "current") in paths
    assert ("nodes", "pve", "qemu", "100", "config") in paths
    assert ("nodes", "pve", "qemu", "100", "snapshot") in paths


@pytest.mark.asyncio
async def test_redaction_can_be_disabled() -> None:
    settings = settings_from(PROXMOX_REDACT_GUEST_CONFIG="false")
    service, _api, _write = service_for(_handler, settings=settings)
    config = await service.get_guest_config(100, None)
    assert config["config"]["cipassword"] == "hunter2"


@pytest.mark.asyncio
async def test_write_tools_use_the_write_client_and_read_lookup() -> None:
    settings = settings_from(
        PROXMOX_ENABLE_WRITE="true",
        PROXMOX_WRITE_USER="mcp-write@pve",
        PROXMOX_WRITE_TOKEN_NAME="mcp-write",
        PROXMOX_WRITE_TOKEN_SECRET="secret-write-value",
    )
    service, read_api, write_api = service_for(_handler, write_handler=_handler, settings=settings)
    assert write_api is not None
    started = await service.guest_power("start", 100, None)
    assert started["upid"] == "UPID:pve:start"
    assert started["type"] == "qemu"
    assert started["action"] == "start"
    snap = await service.guest_snapshot(100, "before", "nightly", None)
    assert snap["upid"] == "UPID:pve:snap"
    assert snap["snapname"] == "before"
    assert any(call[1] == ("cluster", "resources") for call in read_api.calls)
    assert ("nodes", "pve", "qemu", "100", "status", "start") in [call[1] for call in write_api.calls]
    assert ("nodes", "pve", "qemu", "100", "snapshot") in [call[1] for call in write_api.calls]
    posted = [call for call in write_api.calls if call[0] == "POST" and call[1][-1] == "snapshot"]
    assert posted[0][2]["description"] == "nightly"


@pytest.mark.asyncio
async def test_missing_guest_and_unknown_server_and_bad_names() -> None:
    service, _api, _write = service_for(_handler)
    with pytest.raises(ToolError, match="was not found"):
        await service.get_guest_status(999, None)
    with pytest.raises(ToolError, match="unknown server"):
        await service.list_nodes("office")
    with pytest.raises(ToolError, match="node must"):
        await service.get_node_status("../pve", None)
    with pytest.raises(ToolError, match="resource_type"):
        await service.list_resources("pool", None)
    with pytest.raises(ToolError, match="snapname"):
        await service.guest_snapshot(100, "current", None, None)


@pytest.mark.asyncio
async def test_server_argument_is_required_for_multiple_servers() -> None:
    from dataclasses import replace

    from pvepilot.proxmox import ServerRuntime

    settings = settings_from()
    limiter = RateLimiter(2, 1000)
    home = settings.servers[0]
    office = replace(home, name="office", host="office.example")
    service = ProxmoxService(
        settings,
        {
            "home": ServerRuntime(
                config=replace(home, name="home"),
                read=ProxmoxClient(FakeAPI(_handler), limiter),
                write=None,
            ),
            "office": ServerRuntime(
                config=office,
                read=ProxmoxClient(FakeAPI(_handler), limiter),
                write=None,
            ),
        },
    )
    with pytest.raises(ToolError, match="server is required"):
        await service.list_nodes(None)
    listed = await service.list_nodes("office")
    assert listed["server"] == "office"


@pytest.mark.asyncio
async def test_api_errors_are_tool_errors_without_the_token() -> None:
    def explode(_method: str, _path: tuple[str, ...], _params: dict[str, Any]) -> Any:
        raise ResourceException(401, "authentication failure", "PVEAPIToken=mcp@pve!tok=secret-read-value")

    service, _api, _write = service_for(explode)
    with pytest.raises(ToolError, match="Proxmox API 401") as caught:
        await service.list_nodes(None)
    assert "secret-read-value" not in str(caught.value)
    assert "PVEAPIToken=***" in str(caught.value)
