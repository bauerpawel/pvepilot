from __future__ import annotations

import logging
from pathlib import Path

from pvepilot.log import SecretFilter, log_configuration
from pvepilot.proxmox import build_api
from tests.fakes import settings_from


def test_ca_path_is_passed_to_proxmoxer_without_becoming_a_bool(tmp_path: Path) -> None:
    ca = tmp_path / "pve-root-ca.pem"
    ca.write_text("not a certificate\n")
    settings = settings_from(PROXMOX_CA_FILE=str(ca), PROXMOX_TIMEOUT="30")
    api = build_api(settings.servers[0], settings.servers[0].read)
    verify = api._backend.auth.verify_ssl
    assert verify == str(ca)
    assert isinstance(verify, str)
    assert api._backend.auth.timeout == 30


def test_verify_ssl_false_stays_false() -> None:
    settings = settings_from(PROXMOX_VERIFY_SSL="false")
    api = build_api(settings.servers[0], settings.servers[0].read)
    assert api._backend.auth.verify_ssl is False


def test_bracketed_ipv6_keeps_the_proxmoxer_url() -> None:
    settings = settings_from(PROXMOX_HOST="[2001:db8::1]", PROXMOX_PORT="8006")
    api = build_api(settings.servers[0], settings.servers[0].read)
    assert api._backend.get_base_url() == "https://[2001:db8::1]:8006/api2/json"


def test_insecure_startup_warning_names_the_server_and_not_the_secret() -> None:
    settings = settings_from(PROXMOX_VERIFY_SSL="false")
    records: list[logging.LogRecord] = []

    class Grab(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    log = logging.getLogger("pvepilot")
    handler = Grab()
    secret_filter = SecretFilter(settings.secrets())
    log.addFilter(secret_filter)
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        log_configuration(settings)
    finally:
        log.removeHandler(handler)
        log.removeFilter(secret_filter)
    text = " ".join(record.getMessage() for record in records)
    assert "TLS verification is disabled for Proxmox server default" in text
    assert "secret-read-value" not in text
    assert "mcp-auth-token-value" not in text
    assert "user=mcp@pve" in text
    assert "token=mcp-readonly" in text
    assert "tls=insecure" in text
