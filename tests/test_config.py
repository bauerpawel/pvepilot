from __future__ import annotations

from pathlib import Path

import pytest

from pvepilot.config import ConfigError, load_settings
from tests.fakes import single_env


def test_single_server_defaults() -> None:
    settings = load_settings(single_env())
    assert settings.mcp_host == "127.0.0.1"
    assert settings.mcp_port == 8000
    assert settings.auth_token == "mcp-auth-token-value"
    assert settings.auth_disabled is False
    assert settings.enable_write is False
    assert settings.redact_guest_config is True
    assert settings.max_concurrency == 4
    assert settings.rps == 5
    assert settings.startup_check is False
    assert settings.log_level == "info"
    assert settings.server_argument_required is False
    server = settings.servers[0]
    assert server.name == "default"
    assert server.host == "pve.example"
    assert server.port == 8006
    assert server.verify_ssl is True
    assert server.ca_file is None
    assert server.timeout == 30
    assert server.read.user == "mcp@pve"
    assert server.read.token_name == "mcp-readonly"
    assert server.write is None
    assert server.tls_mode == "verify"


def test_invalid_write_credentials_are_ignored_when_write_is_off() -> None:
    settings = load_settings(
        single_env(
            PROXMOX_WRITE_USER="not a user",
            PROXMOX_WRITE_TOKEN_NAME="1bad",
            PROXMOX_WRITE_TOKEN_SECRET="bad secret!",
        )
    )
    assert settings.enable_write is False
    assert settings.servers[0].write is None
    assert "bad secret!" not in settings.secrets()


def test_write_credentials_are_required_when_write_is_on() -> None:
    with pytest.raises(ConfigError) as caught:
        load_settings(single_env(PROXMOX_ENABLE_WRITE="true"))
    text = str(caught.value)
    assert "PROXMOX_WRITE_USER" in text
    assert "PROXMOX_WRITE_TOKEN_NAME" in text
    assert "PROXMOX_WRITE_TOKEN_SECRET" in text


def test_write_token_is_loaded_and_secret_is_kept_out_of_the_error() -> None:
    secret = "write-secret-value"
    settings = load_settings(
        single_env(
            PROXMOX_ENABLE_WRITE="1",
            PROXMOX_WRITE_USER="mcp-write@pve",
            PROXMOX_WRITE_TOKEN_NAME="mcp-write",
            PROXMOX_WRITE_TOKEN_SECRET=secret,
        )
    )
    write = settings.servers[0].write
    assert write is not None
    assert write.user == "mcp-write@pve"
    assert write.token_name == "mcp-write"
    assert secret in settings.secrets()

    with pytest.raises(ConfigError) as caught:
        load_settings(
            single_env(
                PROXMOX_TOKEN_SECRET="aaaa=bbbb-secret",
                PROXMOX_ENABLE_WRITE="true",
                PROXMOX_WRITE_TOKEN_SECRET="has space",
            )
        )
    text = str(caught.value)
    assert "PROXMOX_TOKEN_SECRET" in text
    assert "aaaa=bbbb-secret" not in text
    assert "has space" not in text
    assert "whitespace" in text


def test_host_and_servers_cannot_both_be_set() -> None:
    with pytest.raises(ConfigError) as caught:
        load_settings(single_env(PROXMOX_SERVERS="home"))
    assert "PROXMOX_HOST and PROXMOX_SERVERS" in str(caught.value)


def test_multi_server_translates_hyphen_and_requires_each_host(tmp_path: Path) -> None:
    ca = tmp_path / "home-ca.pem"
    ca.write_text("ca\n")
    settings = load_settings(
        {
            "PROXMOX_SERVERS": "home-lab,office",
            "PROXMOX_SERVER_HOME_LAB_HOST": "[2001:db8::10]",
            "PROXMOX_SERVER_HOME_LAB_USER": "mcp@pve",
            "PROXMOX_SERVER_HOME_LAB_TOKEN_NAME": "mcp-readonly",
            "PROXMOX_SERVER_HOME_LAB_TOKEN_SECRET": "secret-home-value",
            "PROXMOX_SERVER_HOME_LAB_CA_FILE": str(ca),
            "PROXMOX_SERVER_HOME_LAB_TIMEOUT": "45",
            "PROXMOX_SERVER_OFFICE_HOST": "pve.office.example",
            "PROXMOX_SERVER_OFFICE_USER": "mcp@pam",
            "PROXMOX_SERVER_OFFICE_TOKEN_NAME": "mcp.readonly",
            "PROXMOX_SERVER_OFFICE_TOKEN_SECRET": "secret-office-value",
            "PROXMOX_SERVER_OFFICE_PORT": "8006",
            "MCP_AUTH_TOKEN": "mcp-auth-token-value",
            "PROXMOX_ENABLE_WRITE": "true",
            "PROXMOX_SERVER_HOME_LAB_WRITE_USER": "mcp-write@pve",
            "PROXMOX_SERVER_HOME_LAB_WRITE_TOKEN_NAME": "mcp-write",
            "PROXMOX_SERVER_HOME_LAB_WRITE_TOKEN_SECRET": "secret-home-write",
            "PROXMOX_SERVER_OFFICE_WRITE_USER": "mcp-write@pam",
            "PROXMOX_SERVER_OFFICE_WRITE_TOKEN_NAME": "mcp-write",
            "PROXMOX_SERVER_OFFICE_WRITE_TOKEN_SECRET": "secret-office-write",
        }
    )
    assert settings.server_argument_required is True
    assert [server.name for server in settings.servers] == ["home-lab", "office"]
    home, office = settings.servers
    assert home.host == "[2001:db8::10]"
    assert home.ca_file == str(ca)
    assert home.timeout == 45
    assert home.tls_mode == "ca-file"
    assert home.write is not None and home.write.token_secret == "secret-home-write"
    assert office.port == 8006
    assert office.verify_ssl is True


def test_server_list_rejects_duplicates_underscores_and_blanks() -> None:
    with pytest.raises(ConfigError) as caught:
        load_settings(
            {
                "PROXMOX_SERVERS": "home,home_lab,home,",
                "MCP_AUTH_TOKEN": "mcp-auth-token-value",
            }
        )
    text = str(caught.value)
    assert "duplicate" in text
    assert "underscore" in text
    assert "without blanks" in text


def test_one_name_in_the_list_keeps_the_server_argument_optional() -> None:
    settings = load_settings(
        {
            "PROXMOX_SERVERS": "home",
            "PROXMOX_SERVER_HOME_HOST": "10.0.0.11",
            "PROXMOX_SERVER_HOME_USER": "mcp@pve",
            "PROXMOX_SERVER_HOME_TOKEN_NAME": "mcp-readonly",
            "PROXMOX_SERVER_HOME_TOKEN_SECRET": "secret-home-value",
            "MCP_AUTH_TOKEN": "mcp-auth-token-value",
        }
    )
    assert settings.server_argument_required is False
    assert settings.servers[0].name == "home"


def test_auth_disabled_only_on_localhost() -> None:
    settings = load_settings(single_env(MCP_AUTH_DISABLED="true", MCP_HOST="127.0.0.1", MCP_AUTH_TOKEN=""))
    assert settings.auth_disabled is True
    assert settings.auth_token is None

    with pytest.raises(ConfigError) as caught:
        load_settings(single_env(MCP_AUTH_DISABLED="true", MCP_HOST="0.0.0.0"))
    assert "MCP_AUTH_DISABLED" in str(caught.value)

    with pytest.raises(ConfigError) as caught:
        load_settings({"PROXMOX_HOST": "pve.example"})
    assert "MCP_AUTH_TOKEN" in str(caught.value)


def test_rejects_bad_host_user_token_port_timeout_and_tls(tmp_path: Path) -> None:
    missing = tmp_path / "missing.pem"
    with pytest.raises(ConfigError) as caught:
        load_settings(
            single_env(
                PROXMOX_HOST="https://pve.example/api2",
                PROXMOX_USER="root",
                PROXMOX_TOKEN_NAME="1bad",
                PROXMOX_TOKEN_SECRET="has=equals",
                PROXMOX_PORT="0",
                PROXMOX_TIMEOUT="30.5",
                PROXMOX_VERIFY_SSL="yes",
                PROXMOX_CA_FILE=str(missing),
                PROXMOX_REDACT_GUEST_CONFIG="maybe",
                LOG_LEVEL="verbose",
            )
        )
    text = str(caught.value)
    for key in (
        "PROXMOX_HOST",
        "PROXMOX_USER",
        "PROXMOX_TOKEN_NAME",
        "PROXMOX_TOKEN_SECRET",
        "PROXMOX_PORT",
        "PROXMOX_TIMEOUT",
        "PROXMOX_VERIFY_SSL",
        "PROXMOX_CA_FILE",
        "PROXMOX_REDACT_GUEST_CONFIG",
        "LOG_LEVEL",
    ):
        assert key in text
    assert "has=equals" not in text
    assert "https://pve.example/api2" not in text


def test_unbracketed_ipv6_is_rejected_and_bracketed_ipv6_is_accepted() -> None:
    with pytest.raises(ConfigError) as caught:
        load_settings(single_env(PROXMOX_HOST="2001:db8::1"))
    assert "brackets" in str(caught.value)
    settings = load_settings(single_env(PROXMOX_HOST="[2001:db8::1]"))
    assert settings.servers[0].host == "[2001:db8::1]"


def test_insecure_tls_is_allowed(tmp_path: Path) -> None:
    ca = tmp_path / "ca.pem"
    ca.write_text("ca\n")
    settings = load_settings(single_env(PROXMOX_VERIFY_SSL="false", PROXMOX_CA_FILE=str(ca)))
    server = settings.servers[0]
    assert server.verify_ssl is False
    assert server.tls_mode == "insecure"
    assert server.ca_file == str(ca)


def test_allow_lists_must_be_paired() -> None:
    with pytest.raises(ConfigError) as caught:
        load_settings(single_env(MCP_ALLOWED_HOSTS="127.0.0.1:*"))
    assert "MCP_ALLOWED_HOSTS" in str(caught.value)
    settings = load_settings(
        single_env(
            MCP_ALLOWED_HOSTS="127.0.0.1:*,localhost:*",
            MCP_ALLOWED_ORIGINS="http://127.0.0.1:*,http://localhost:*",
        )
    )
    assert settings.allowed_hosts == ("127.0.0.1:*", "localhost:*")
    assert settings.allowed_origins[0] == "http://127.0.0.1:*"


def test_public_url_is_unset_by_default_and_loses_a_trailing_slash() -> None:
    assert load_settings(single_env()).public_url is None
    settings = load_settings(single_env(MCP_PUBLIC_URL="http://192.168.70.77:8000/"))
    assert settings.public_url == "http://192.168.70.77:8000"
    assert load_settings(single_env(MCP_PUBLIC_URL="https://mcp.example")).public_url == "https://mcp.example"


@pytest.mark.parametrize(
    "value",
    [
        "192.168.70.77:8000",
        "ftp://mcp.example",
        "http://",
        "http://mcp.example/mcp",
        "http://mcp.example?x=1",
        "http://mcp.example#top",
        "http://user@mcp.example",
        "http://mcp.example:99999",
        "http://mcp example",
    ],
)
def test_public_url_must_be_a_bare_http_origin(value: str) -> None:
    with pytest.raises(ConfigError) as caught:
        load_settings(single_env(MCP_PUBLIC_URL=value))
    assert "MCP_PUBLIC_URL" in str(caught.value)
