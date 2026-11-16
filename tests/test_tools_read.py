"""Read tools against a mocked Proxmox HTTP API."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import requests
import responses
from mcp.server.mcpserver.exceptions import ToolError
from proxmoxer import ResourceException

from pvepilot.proxmox import build_runtimes
from pvepilot.service import ProxmoxService
from tests.fakes import service_for, settings_from

FIXTURES = Path(__file__).parent / "fixtures"
BASE = "https://pve.example:8006/api2/json"
READ_TOKEN = "PVEAPIToken=mcp@pve!mcp-readonly=secret-read-value"


def _load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def _service(**overrides: str) -> ProxmoxService:
    settings = settings_from(**overrides)
    return ProxmoxService(settings, build_runtimes(settings))


@responses.activate
@pytest.mark.asyncio
async def test_list_resources_type_vm_and_authorization() -> None:
    seen: list[str] = []

    def callback(request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        seen.append(request.headers["Authorization"])
        assert request.method == "GET"
        assert request.path_url.startswith("/api2/json/cluster/resources")
        assert "type=vm" in request.path_url
        return 200, {}, json.dumps(_load("resources_vm.json"))

    responses.add_callback(responses.GET, f"{BASE}/cluster/resources", callback=callback)
    result = await _service().list_resources("vm", None)
    assert seen == [READ_TOKEN]
    assert [item["vmid"] for item in result["resources"]] == [100, 200]
    assert "secret-read-value" not in json.dumps({key: value for key, value in result.items() if key != "resources"})


@responses.activate
@pytest.mark.asyncio
async def test_missing_guest_audit_is_an_empty_list() -> None:
    responses.add(responses.GET, f"{BASE}/cluster/resources", json={"data": []}, status=200)
    result = await _service().list_guests(None, None, None, None)
    assert result["guests"] == []


@responses.activate
@pytest.mark.asyncio
async def test_get_guest_config_redacts_and_can_be_disabled() -> None:
    responses.add(responses.GET, f"{BASE}/cluster/resources", json=_load("resources_vm.json"), status=200)
    responses.add(responses.GET, f"{BASE}/nodes/pve/qemu/100/config", json=_load("guest_config.json"), status=200)
    masked = await _service().get_guest_config(100, None, None, None)
    assert masked["config"]["cipassword"] == "**********"
    assert masked["config"]["sshkeys"] == "**********"
    assert masked["config"]["net0"] == "virtio,bridge=vmbr0"
    assert masked["node"] == "pve"
    assert masked["type"] == "qemu"

    responses.add(responses.GET, f"{BASE}/cluster/resources", json=_load("resources_vm.json"), status=200)
    responses.add(responses.GET, f"{BASE}/nodes/pve/qemu/100/config", json=_load("guest_config.json"), status=200)
    raw = await _service(PROXMOX_REDACT_GUEST_CONFIG="false").get_guest_config(100, None, None, None)
    assert raw["config"]["cipassword"] == "hunter2"
    assert raw["config"]["sshkeys"] == "ssh-ed25519%20AAAA"


@responses.activate
@pytest.mark.asyncio
async def test_duplicate_vmid_is_an_error() -> None:
    body = {
        "data": [
            {"vmid": 100, "type": "qemu", "node": "pve", "status": "running"},
            {"vmid": 100, "type": "qemu", "node": "pve2", "status": "stopped"},
        ]
    }
    responses.add(responses.GET, f"{BASE}/cluster/resources", json=body, status=200)
    with pytest.raises(ToolError, match="more than one"):
        await _service().get_guest_status(100, None, None, None)


@responses.activate
@pytest.mark.asyncio
async def test_forbidden_omits_the_response_body() -> None:
    responses.add(
        responses.GET,
        f"{BASE}/nodes",
        json={"message": "ECHO-SECRET-BODY"},
        status=403,
    )
    with pytest.raises(ToolError, match="403") as caught:
        await _service().list_nodes(None)
    assert "ECHO-SECRET-BODY" not in str(caught.value)


@responses.activate
@pytest.mark.asyncio
async def test_timeout_and_tls_errors_are_tool_errors() -> None:
    def timeout(_request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        raise requests.Timeout("timed out")

    responses.add_callback(responses.GET, f"{BASE}/nodes", callback=timeout)
    with pytest.raises(ToolError, match="Timeout"):
        await _service().list_nodes(None)

    def tls(_request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        raise requests.exceptions.SSLError("certificate verify failed")

    responses.add_callback(responses.GET, f"{BASE}/nodes", callback=tls)
    with pytest.raises(ToolError, match="SSLError"):
        await _service().list_nodes(None)


@responses.activate
@pytest.mark.asyncio
async def test_get_retries_one_connection_error() -> None:
    calls = {"n": 0}

    def callback(_request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.ConnectionError("reset")
        return 200, {}, json.dumps(_load("nodes.json"))

    responses.add_callback(responses.GET, f"{BASE}/nodes", callback=callback)
    result = await _service().list_nodes(None)
    assert calls["n"] == 2
    assert result["nodes"][0]["node"] == "pve"


@responses.activate
@pytest.mark.asyncio
async def test_list_tasks_is_sliced_locally() -> None:
    def callback(request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        assert "limit=" not in (request.path_url or "")
        return 200, {}, json.dumps(_load("tasks.json"))

    responses.add_callback(responses.GET, f"{BASE}/cluster/tasks", callback=callback)
    result = await _service().list_tasks(None, None)
    assert len(result["tasks"]) == 2
    assert result["tasks"][0]["upid"].startswith("UPID:")

    responses.add_callback(responses.GET, f"{BASE}/cluster/tasks", callback=callback)
    limited = await _service().list_tasks(1, None)
    assert len(limited["tasks"]) == 1


ZONE_PVE2 = {
    "id": "network/pve2/zone/localnetwork",
    "type": "network",
    "node": "pve2",
    "status": "ok",
    "network": "localnetwork",
    "network-type": "zone",
}
ZONE_PVE = {
    "id": "network/pve/zone/localnetwork",
    "type": "network",
    "node": "pve",
    "status": "ok",
    "network": "localnetwork",
    "network-type": "zone",
}


@responses.activate
@pytest.mark.asyncio
async def test_unfiltered_resources_keep_sdn_zone_fields() -> None:
    responses.add(responses.GET, f"{BASE}/cluster/resources", json=_load("resources_all.json"), status=200)
    result = await _service().list_resources(None, None)
    zones = [item for item in result["resources"] if item["type"] == "network"]
    assert zones == [ZONE_PVE2, ZONE_PVE]


@responses.activate
@pytest.mark.asyncio
@pytest.mark.parametrize("resource_type", ["network", "sdn"])
async def test_sdn_zones_are_filtered_here_because_ve9_rejects_type_network(resource_type: str) -> None:
    # Proxmox VE 9.2 returns SDN zones as type "network", answers type=sdn with no rows,
    # and rejects type=network with 400, so pvepilot asks for everything and filters locally.
    def callback(request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        assert "type=" not in (request.path_url or "")
        return 200, {}, json.dumps(_load("resources_all.json"))

    responses.add_callback(responses.GET, f"{BASE}/cluster/resources", callback=callback)
    result = await _service().list_resources(resource_type, None)
    assert result["resources"] == [ZONE_PVE2, ZONE_PVE]


@responses.activate
@pytest.mark.asyncio
async def test_list_snapshots_drops_the_current_pseudo_entry_and_keeps_its_parent() -> None:
    responses.add(responses.GET, f"{BASE}/nodes/pve/qemu/100/snapshot", json=_load("snapshots.json"), status=200)
    result = await _service().list_snapshots(100, "pve", "qemu", None)
    assert result["snapshots"] == [
        {"name": "before-upgrade", "description": "", "snaptime": 1762000000, "vmstate": 0},
        {
            "name": "after-upgrade",
            "description": "kernel 6.14",
            "snaptime": 1762100000,
            "vmstate": 1,
            "parent": "before-upgrade",
        },
    ]
    assert result["current_parent"] == "after-upgrade"


@responses.activate
@pytest.mark.asyncio
async def test_guest_without_snapshots_lists_none() -> None:
    body = {
        "data": [
            {
                "digest": "dec6f481af1174c510b8b498ca0a44c18b15020a",
                "running": 1,
                "name": "current",
                "description": "You are here!",
            }
        ]
    }
    responses.add(responses.GET, f"{BASE}/nodes/pve/qemu/100/snapshot", json=body, status=200)
    result = await _service().list_snapshots(100, "pve", "qemu", None)
    assert result["snapshots"] == []
    assert result["current_parent"] is None


def _raising(exc: Exception) -> Any:
    def handler(_method: str, _path: tuple[str, ...], _params: dict[str, Any]) -> Any:
        raise exc

    return handler


@pytest.mark.asyncio
async def test_api_error_carries_the_proxmox_reason() -> None:
    # proxmoxer's https backend puts the HTTP reason phrase, where Proxmox writes its message, in `content`.
    reason = (
        "hostname lookup 'nosuchnode' failed - failed to get address info for: nosuchnode: Name or service not known"
    )
    service, _, _ = service_for(_raising(ResourceException(500, "Internal Server Error", reason, errors=None)))
    with pytest.raises(ToolError) as caught:
        await service.get_node_status("nosuchnode", None)
    assert str(caught.value) == f"default: Proxmox API 500 Internal Server Error: {reason}"


@pytest.mark.asyncio
async def test_api_error_reason_hides_a_token_header() -> None:
    reason = "bad header PVEAPIToken=mcp@pve!mcp-readonly=secret-read-value"
    service, _, _ = service_for(_raising(ResourceException(401, "Unauthorized", reason, errors=None)))
    with pytest.raises(ToolError) as caught:
        await service.list_nodes(None)
    assert str(caught.value) == "default: Proxmox API 401 Unauthorized: bad header PVEAPIToken=***"


@pytest.mark.asyncio
async def test_api_error_leaves_out_parameter_errors_that_echo_the_request() -> None:
    errors = {"type": "value 'ECHOED-ARGUMENT' does not have a value in the enumeration 'vm, storage, node, sdn'"}
    exc = ResourceException(400, "Bad Request", "Parameter verification failed.", errors=errors)
    service, _, _ = service_for(_raising(exc))
    with pytest.raises(ToolError) as caught:
        await service.list_nodes(None)
    assert str(caught.value) == "default: Proxmox API 400 Bad Request: Parameter verification failed."


def test_list_servers_hides_secrets() -> None:
    service = _service()
    payload = service.list_servers()
    text = json.dumps(payload)
    assert payload["servers"][0]["name"] == "default"
    assert payload["servers"][0]["token_name"] == "mcp-readonly"
    assert payload["servers"][0]["verify_ssl"] is True
    assert "secret-read-value" not in text
    assert "mcp-auth-token-value" not in text
