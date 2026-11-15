"""Logging that does not record secrets."""

from __future__ import annotations

import logging
import re
import sys

from pvepilot.config import Settings

_HEADER = re.compile(r"(?i)(PVEAPIToken=|Bearer\s+)(\S+)")
logger = logging.getLogger("pvepilot")


class SecretFilter(logging.Filter):
    """Replace known secret values and credential headers before a record is emitted."""

    def __init__(self, secrets: tuple[str, ...]) -> None:
        super().__init__()
        self._secrets = tuple(secret for secret in secrets if len(secret) >= 8)

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._scrub(record.msg)
        args = record.args
        if isinstance(args, dict):
            record.args = {key: self._scrub(value) if isinstance(value, str) else value for key, value in args.items()}
        elif isinstance(args, tuple):
            record.args = tuple(self._scrub(value) if isinstance(value, str) else value for value in args)
        return True

    def _scrub(self, value: object) -> str:
        text = value if isinstance(value, str) else str(value)
        for secret in self._secrets:
            if secret in text:
                text = text.replace(secret, "***")
        return _HEADER.sub(r"\1***", text)


def configure_logging(settings: Settings) -> None:
    root = logging.getLogger()
    root.setLevel(settings.log_level.upper())
    root.filters.clear()
    root.addFilter(SecretFilter(settings.secrets()))
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root.handlers.clear()
    root.addHandler(handler)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("proxmoxer").setLevel(logging.WARNING)


def log_configuration(settings: Settings) -> None:
    """Log the effective configuration. Token secrets are not included."""

    for server in settings.servers:
        logger.info(
            "proxmox server name=%s host=%s port=%s user=%s token=%s tls=%s",
            server.name,
            server.host,
            server.port,
            server.read.user,
            server.read.token_name,
            server.tls_mode,
        )
        if not server.verify_ssl:
            logger.warning(
                "TLS verification is disabled for Proxmox server %s. "
                "PROXMOX_VERIFY_SSL=false is a conscious weakening, not a production setting.",
                server.name,
            )
        if settings.enable_write and server.write is not None:
            logger.info(
                "proxmox write token server=%s user=%s token=%s",
                server.name,
                server.write.user,
                server.write.token_name,
            )
    logger.info(
        "mcp listen host=%s port=%s auth=%s write=%s redact_guest_config=%s",
        settings.mcp_host,
        settings.mcp_port,
        "disabled" if settings.auth_disabled else "bearer",
        settings.enable_write,
        settings.redact_guest_config,
    )
