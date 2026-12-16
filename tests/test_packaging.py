from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/bauerpawel/pvepilot"


@pytest.mark.parametrize("name", ["README.md", "README.pl.md"])
def test_readme_links_are_absolute_because_pypi_renders_readme(name: str) -> None:
    readme = (ROOT / name).read_text(encoding="utf-8")
    assert f"[GitHub]({REPO})" in readme
    assert f"git clone {REPO}.git" in readme
    assert re.findall(r"\]\((?!https?://|#)[^)]*\)", readme) == []


@pytest.mark.parametrize("name", ["README.md", "README.pl.md", "deploy/docker-compose.yml"])
def test_image_references_carry_the_project_version(name: str) -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    text = (ROOT / name).read_text(encoding="utf-8")
    tags = re.findall(r"ghcr\.io/bauerpawel/pvepilot:([\w.-]+)", text)
    assert tags
    assert set(tags) == {version}


def test_server_json_is_streamable_http_and_named_for_the_registry() -> None:
    document = json.loads((ROOT / "server.json").read_text())
    assert document["name"] == "io.github.bauerpawel/pvepilot"
    assert document["version"] == "1.0.0"
    assert len(document["description"]) <= 100
    assert "remotes" not in document
    transports = [package["transport"]["type"] for package in document["packages"]]
    assert transports == ["streamable-http", "streamable-http"]
    assert "stdio" not in json.dumps(document)
    oci = document["packages"][0]
    pypi = document["packages"][1]
    assert oci["registryType"] == "oci"
    assert oci["identifier"] == "ghcr.io/bauerpawel/pvepilot:1.0.0"
    assert "version" not in oci
    assert pypi["registryType"] == "pypi"
    assert pypi["identifier"] == "pvepilot"
    assert pypi["version"] == "1.0.0"
    assert pypi["runtimeHint"] == "uvx"


def test_readme_and_image_carry_the_registry_name() -> None:
    readme = (ROOT / "README.md").read_text()
    dockerfile = (ROOT / "deploy" / "Dockerfile").read_text()
    example = (ROOT / "deploy" / "pvepilot.env.example").read_text()
    root_example = (ROOT / ".env.example").read_text()
    assert "mcp-name: io.github.bauerpawel/pvepilot" in readme
    assert "MCP_ALLOWED_HOSTS" in readme
    assert "MCP_ALLOWED_ORIGINS" in readme
    assert "MCPGuestControl" in readme
    assert 'io.modelcontextprotocol.server.name="io.github.bauerpawel/pvepilot"' in dockerfile
    assert "debian:13-slim" in dockerfile
    assert dockerfile.count("FROM debian:13-slim") == dockerfile.count("apt-get upgrade -y") == 2
    assert "USER pvepilot" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "/opt/pvepilot/venv" in dockerfile
    assert "MCP_ALLOWED_HOSTS" in example
    assert "MCP_ALLOWED_ORIGINS" in example
    assert example == root_example


def test_release_workflow_publishes_on_tags_and_not_on_pull_requests() -> None:
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    assert 'tags: ["v*.*.*"]' in workflow
    assert "pull_request:" not in workflow
    assert "PVEPILOT_REGISTRY_PUBLISH" in workflow
    assert "uv publish" in workflow
    assert "linux/amd64,linux/arm64" in workflow
    assert "ghcr.io" in workflow


def test_docker_refresh_rebuilds_weekly_and_pushes_only_a_release_tag() -> None:
    workflow = (ROOT / ".github/workflows/docker-refresh.yml").read_text()
    gate = "if: steps.release.outputs.push == 'true'"
    assert "schedule:" in workflow
    assert "workflow_dispatch:" in workflow
    assert "pull_request:" not in workflow
    assert "no-cache: true" in workflow
    assert "context: ." in workflow
    assert "linux/amd64,linux/arm64" in workflow
    assert f"- uses: docker/login-action@v4\n        {gate}" in workflow
    assert workflow.count("push: true") == 1
    push_step = workflow.split("- name: Push the rebuilt release\n", 1)[1]
    assert push_step.lstrip().startswith(gate)
