"""Mask secrets in a Proxmox guest config.

The mask is applied only to get_guest_config, and only when
PROXMOX_REDACT_GUEST_CONFIG is true (the default).
"""

from __future__ import annotations

import re
from typing import Any

_SECRET_KEY = re.compile(r"password|passwd|secret|token", re.IGNORECASE)
_SECRET_PARAM = re.compile(r"(?i)((?:password|passwd)\s*=\s*)([^,\s]+)")
_MASK = "***"


def redact_guest_config(value: Any) -> Any:
    """Return a copy of a guest config with secret fields and password= parameters masked."""

    if isinstance(value, dict):
        return {str(key): _redact_item(str(key), item) for key, item in value.items()}
    return value


def _redact_item(key: str, value: Any) -> Any:
    if _SECRET_KEY.search(key):
        return _MASK
    if isinstance(value, str):
        return _SECRET_PARAM.sub(rf"\1{_MASK}", value)
    if isinstance(value, dict):
        return {str(child): _redact_item(str(child), item) for child, item in value.items()}
    if isinstance(value, list):
        return [_redact_item(key, item) for item in value]
    return value
