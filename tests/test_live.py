"""Optional checks against a real Proxmox VE 9 node. CI does not run these."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.live


def _enabled() -> bool:
    return os.environ.get("PROXMOX_LIVE_TEST") == "true"


@pytest.mark.asyncio
async def test_live_index_nodes_and_guests() -> None:
    if not _enabled():
        pytest.skip("PROXMOX_LIVE_TEST is not true")
    from pvepilot.config import load_settings
    from pvepilot.proxmox import build_runtimes
    from pvepilot.service import ProxmoxService

    settings = load_settings(os.environ)
    service = ProxmoxService(settings, build_runtimes(settings))
    runtime = next(iter(service._runtimes.values()))
    await runtime.read.get_index()
    nodes = await service.list_nodes(None)
    assert isinstance(nodes["nodes"], list)
    guests = await service.list_guests(None, None, None, None)
    assert isinstance(guests["guests"], list)
