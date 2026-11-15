from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_server_json_is_streamable_http_and_named_for_the_registry() -> None:
    document = json.loads((ROOT / "server.json").read_text())
    assert document["name"] == "io.github.bauerpawel/pvepilot"
    assert document["version"] == "0.1.0"
    assert len(document["description"]) <= 100
    transports = [package["transport"]["type"] for package in document["packages"]]
    assert transports == ["streamable-http", "streamable-http"]
    assert "stdio" not in json.dumps(document)
    identifiers = {package["registryType"]: package["identifier"] for package in document["packages"]}
    assert identifiers["pypi"] == "pvepilot"
    assert identifiers["oci"] == "ghcr.io/bauerpawel/pvepilot:0.1.0"


def test_readme_and_image_carry_the_registry_name() -> None:
    readme = (ROOT / "README.md").read_text()
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "mcp-name: io.github.bauerpawel/pvepilot" in readme
    assert 'io.modelcontextprotocol.server.name="io.github.bauerpawel/pvepilot"' in dockerfile
    assert "debian:13-slim" in dockerfile
    assert "USER pvepilot" in dockerfile
    assert "HEALTHCHECK" in dockerfile


def test_release_workflow_does_not_publish_on_push() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    assert "on:\n  workflow_dispatch:" in workflow
    assert "pull_request:" not in workflow
    assert "PVEPILOT_RELEASE_ENABLED" in workflow
    assert "uv publish" in workflow
    assert "ghcr.io" in workflow
