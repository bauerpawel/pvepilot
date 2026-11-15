"""Mask secrets in a Proxmox guest config.

Applied only by get_guest_config, and only when PROXMOX_REDACT_GUEST_CONFIG is
true. The mask is the same ten asterisks Proxmox uses for cipassword.
"""

from __future__ import annotations

from typing import Any

_MASK = "**********"


def redact_guest_config(value: Any) -> Any:
    """Return a copy with `sshkeys` and any key containing `password` masked."""

    if isinstance(value, dict):
        return {str(key): _redact_item(str(key), item) for key, item in value.items()}
    return value


def _redact_item(key: str, value: Any) -> Any:
    lowered = key.lower()
    if lowered == "sshkeys" or "password" in lowered:
        return _MASK
    if isinstance(value, dict):
        return {str(child): _redact_item(str(child), item) for child, item in value.items()}
    if isinstance(value, list):
        return [_redact_item(key, item) for item in value]
    return value
