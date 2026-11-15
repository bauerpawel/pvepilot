from __future__ import annotations

import pytest

from pvepilot.cli import main
from pvepilot.proxmox import ApiError, StartupError, startup_check
from tests.fakes import settings_from


def test_main_reports_configuration_errors(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("pvepilot.cli.os.environ", {"LOG_LEVEL": "info"})
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 1
    error = capsys.readouterr().err
    assert "PROXMOX_HOST" in error
    assert "MCP_AUTH_TOKEN" in error


def test_main_starts_streamable_http_without_json_only_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.fakes import single_env

    monkeypatch.setattr("pvepilot.cli.os.environ", single_env())

    async def _ok(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr("pvepilot.cli.startup_check", _ok)
    captured: dict[str, object] = {}

    def fake_run(self: object, transport: str = "stdio", **kwargs: object) -> None:
        captured["transport"] = transport
        captured.update(kwargs)

    monkeypatch.setattr("mcp.server.MCPServer.run", fake_run)
    main()
    assert captured["transport"] == "streamable-http"
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8000
    assert "json_response" not in captured


def test_startup_failure_stops_the_process(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from tests.fakes import single_env

    monkeypatch.setattr("pvepilot.cli.os.environ", single_env(PROXMOX_STARTUP_CHECK="true"))

    async def _fail(*_args: object, **_kwargs: object) -> None:
        raise StartupError("startup check failed for server default (read): Proxmox API 503")

    monkeypatch.setattr("pvepilot.cli.startup_check", _fail)
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 1
    assert "secret-read-value" not in capsys.readouterr().err


@pytest.mark.asyncio
async def test_disabled_startup_check_warns(caplog: pytest.LogCaptureFixture) -> None:
    settings = settings_from(PROXMOX_STARTUP_CHECK="false")

    class Boom:
        async def get_index(self) -> None:
            raise ApiError("Proxmox request failed: ConnectionError")

    from pvepilot.proxmox import ServerRuntime

    runtime = ServerRuntime(config=settings.servers[0], read=Boom(), write=None)  # type: ignore[arg-type]
    with caplog.at_level("WARNING"):
        await startup_check(settings, {"default": runtime})
    assert "startup check failed for server default" in caplog.text
    assert "secret-read-value" not in caplog.text
