"""Environment configuration.

Secrets are read from the process environment and kept on the settings object.
Error text names the variable and the rule. It never includes a secret value.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

_SERVER_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_TOKEN_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9.\-_]+$")
_USER = re.compile(r"^[^@\s]+@[^@\s]+$")
_HOST = re.compile(r"^[A-Za-z0-9._-]+$")
_IPV6 = re.compile(r"^\[[0-9A-Fa-f:.]+\]$")
_POSITIVE_INT = re.compile(r"^[1-9][0-9]*$")
_BOOL_TRUE = frozenset({"true", "1"})
_BOOL_FALSE = frozenset({"false", "0"})
_LOG_LEVELS = frozenset({"debug", "info", "warning", "error", "critical"})

_LIMIT_MAX = 10_000


class ConfigError(Exception):
    """One or more environment variables failed validation."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("\n".join(problems))


@dataclass(frozen=True)
class TokenAuth:
    user: str
    token_name: str
    token_secret: str


@dataclass(frozen=True)
class ServerConfig:
    name: str
    host: str
    port: int
    verify_ssl: bool
    ca_file: str | None
    timeout: int
    read: TokenAuth
    write: TokenAuth | None

    @property
    def tls_mode(self) -> str:
        if not self.verify_ssl:
            return "insecure"
        if self.ca_file is not None:
            return "ca-file"
        return "verify"


@dataclass(frozen=True)
class Settings:
    servers: tuple[ServerConfig, ...]
    mcp_host: str
    mcp_port: int
    auth_token: str | None
    auth_disabled: bool
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]
    enable_write: bool
    redact_guest_config: bool
    max_concurrency: int
    rps: int
    log_level: str
    startup_check: bool
    trust_proxy: bool
    public_url: str | None

    @property
    def server_argument_required(self) -> bool:
        return len(self.servers) > 1

    def secrets(self) -> tuple[str, ...]:
        found: list[str] = []
        if self.auth_token:
            found.append(self.auth_token)
        for server in self.servers:
            found.append(server.read.token_secret)
            if server.write is not None:
                found.append(server.write.token_secret)
        return tuple(found)


def load_settings(env: Mapping[str, str]) -> Settings:
    """Parse and validate process environment. Raises ConfigError on any problem."""

    problems: list[str] = []
    log_level = _parse_log_level(env, problems)
    mcp_host = _optional(env, "MCP_HOST") or "127.0.0.1"
    if any(char.isspace() for char in mcp_host):
        problems.append("MCP_HOST: must not contain whitespace")
    mcp_port = _parse_int(env, "MCP_PORT", default=8000, maximum=65535, problems=problems)
    auth_disabled = _parse_bool(env, "MCP_AUTH_DISABLED", default=False, problems=problems)
    auth_token = _optional(env, "MCP_AUTH_TOKEN")
    if auth_disabled:
        if mcp_host != "127.0.0.1":
            problems.append("MCP_AUTH_DISABLED: allowed only when MCP_HOST is 127.0.0.1")
    elif not auth_token:
        problems.append("MCP_AUTH_TOKEN: required (set MCP_AUTH_DISABLED=true only together with MCP_HOST=127.0.0.1)")
    allowed_hosts = _csv(env, "MCP_ALLOWED_HOSTS")
    allowed_origins = _csv(env, "MCP_ALLOWED_ORIGINS")
    if bool(allowed_hosts) != bool(allowed_origins):
        problems.append("MCP_ALLOWED_HOSTS and MCP_ALLOWED_ORIGINS: set both, or leave both empty")
    enable_write = _parse_bool(env, "PROXMOX_ENABLE_WRITE", default=False, problems=problems)
    redact = _parse_bool(env, "PROXMOX_REDACT_GUEST_CONFIG", default=True, problems=problems)
    max_concurrency = _parse_int(
        env,
        "PROXMOX_MAX_CONCURRENCY",
        default=4,
        maximum=_LIMIT_MAX,
        problems=problems,
    )
    rps = _parse_int(env, "PROXMOX_RPS", default=5, maximum=_LIMIT_MAX, problems=problems)
    startup_check = _parse_bool(env, "PROXMOX_STARTUP_CHECK", default=True, problems=problems)
    trust_proxy = _parse_bool(env, "MCP_TRUST_PROXY", default=False, problems=problems)
    public_url = _parse_public_url(env, problems)

    host = _optional(env, "PROXMOX_HOST")
    servers_raw = _optional(env, "PROXMOX_SERVERS")
    if host and servers_raw:
        problems.append("PROXMOX_HOST and PROXMOX_SERVERS: set only one of them")
    if not host and not servers_raw:
        problems.append("PROXMOX_HOST: required unless PROXMOX_SERVERS is set")

    servers: list[ServerConfig] = []
    if host and not servers_raw:
        loaded = _load_server(
            env,
            prefix="PROXMOX_",
            name="default",
            enable_write=enable_write,
            problems=problems,
        )
        if loaded is not None:
            servers.append(loaded)
    elif servers_raw and not host:
        names = [part.strip() for part in servers_raw.split(",")]
        if any(not name for name in names):
            problems.append("PROXMOX_SERVERS: must be a comma-separated list of names, without blanks")
        seen: set[str] = set()
        for name in names:
            if not name:
                continue
            if name in seen:
                problems.append(f"PROXMOX_SERVERS: duplicate name {name!r}")
                continue
            seen.add(name)
            if _SERVER_NAME.fullmatch(name) is None:
                problems.append(
                    "PROXMOX_SERVERS: "
                    f"{name!r} must match ^[a-z][a-z0-9-]{{0,31}}$ "
                    "(lowercase; a hyphen is allowed, an underscore is not)"
                )
                continue
            loaded = _load_server(
                env,
                prefix=f"PROXMOX_SERVER_{name.replace('-', '_').upper()}_",
                name=name,
                enable_write=enable_write,
                problems=problems,
            )
            if loaded is not None:
                servers.append(loaded)

    if problems:
        raise ConfigError(problems)
    if not servers:
        raise ConfigError(["PROXMOX_HOST: required unless PROXMOX_SERVERS is set"])
    return Settings(
        servers=tuple(servers),
        mcp_host=mcp_host,
        mcp_port=mcp_port,
        auth_token=auth_token,
        auth_disabled=auth_disabled,
        allowed_hosts=tuple(allowed_hosts),
        allowed_origins=tuple(allowed_origins),
        enable_write=enable_write,
        redact_guest_config=redact,
        max_concurrency=max_concurrency,
        rps=rps,
        log_level=log_level,
        startup_check=startup_check,
        trust_proxy=trust_proxy,
        public_url=public_url,
    )


def _load_server(
    env: Mapping[str, str],
    *,
    prefix: str,
    name: str,
    enable_write: bool,
    problems: list[str],
) -> ServerConfig | None:
    host_key = f"{prefix}HOST"
    host = _optional(env, host_key)
    if host is None:
        problems.append(f"{host_key}: required (Proxmox API host, without a scheme or path)")
        host_ok = False
    else:
        host_ok = _validate_host(host_key, host, problems)
    port = _parse_int(env, f"{prefix}PORT", default=8006, maximum=65535, problems=problems)
    verify_ssl = _parse_bool(env, f"{prefix}VERIFY_SSL", default=True, problems=problems)
    timeout = _parse_int(env, f"{prefix}TIMEOUT", default=30, maximum=None, problems=problems)
    ca_file = _optional(env, f"{prefix}CA_FILE")
    if ca_file is not None:
        _validate_ca_file(f"{prefix}CA_FILE", ca_file, problems)
    read = _load_token(env, prefix, write=False, problems=problems)
    write: TokenAuth | None = None
    if enable_write:
        write = _load_token(env, prefix, write=True, problems=problems)
    if not host_ok or host is None or read is None or (enable_write and write is None):
        return None
    return ServerConfig(
        name=name,
        host=host,
        port=port,
        verify_ssl=verify_ssl,
        ca_file=ca_file,
        timeout=timeout,
        read=read,
        write=write,
    )


def _load_token(
    env: Mapping[str, str],
    prefix: str,
    *,
    write: bool,
    problems: list[str],
) -> TokenAuth | None:
    label = "WRITE_" if write else ""
    user_key = f"{prefix}{label}USER"
    name_key = f"{prefix}{label}TOKEN_NAME"
    secret_key = f"{prefix}{label}TOKEN_SECRET"
    user = _optional(env, user_key)
    token_name = _optional(env, name_key)
    secret = _optional(env, secret_key)
    ok = True
    if user is None:
        problems.append(f"{user_key}: required (form user@realm, for example mcp@pve)")
        ok = False
    elif _USER.fullmatch(user) is None:
        problems.append(f"{user_key}: must contain exactly one @ and no whitespace (user@realm)")
        ok = False
    if token_name is None:
        problems.append(f"{name_key}: required (must match [A-Za-z][A-Za-z0-9.\\-_]+, the pveum token id rule)")
        ok = False
    elif _TOKEN_NAME.fullmatch(token_name) is None:
        problems.append(f"{name_key}: must match [A-Za-z][A-Za-z0-9.\\-_]+")
        ok = False
    if secret is None:
        problems.append(f"{secret_key}: required (the token secret shown once by pveum)")
        ok = False
    elif any(char.isspace() for char in secret) or "!" in secret or "=" in secret:
        problems.append(f"{secret_key}: must not contain whitespace, '!', or '='")
        ok = False
    if not ok or user is None or token_name is None or secret is None:
        return None
    return TokenAuth(user=user, token_name=token_name, token_secret=secret)


def _validate_host(key: str, value: str, problems: list[str]) -> bool:
    rule = (
        f"{key}: must be a hostname or IPv4 address, or an IPv6 address in brackets "
        "(for example [2001:db8::1]), without a scheme, path, or space"
    )
    if any(char.isspace() for char in value) or any(token in value for token in ("://", "/", "\\", "?", "#", "@")):
        problems.append(rule)
        return False
    if value.startswith("["):
        inner = value[1:-1] if value.endswith("]") else ""
        if _IPV6.fullmatch(value) is None or ":" not in inner:
            problems.append(rule)
            return False
        return True
    if ":" in value or _HOST.fullmatch(value) is None:
        problems.append(rule)
        return False
    return True


def _validate_ca_file(key: str, value: str, problems: list[str]) -> None:
    from pathlib import Path

    path = Path(value)
    if not path.is_file():
        problems.append(f"{key}: must be an existing regular file")


def _parse_public_url(env: Mapping[str, str], problems: list[str]) -> str | None:
    """Origin clients use to reach /mcp, for the protected-resource metadata. No path."""

    raw = _optional(env, "MCP_PUBLIC_URL")
    if raw is None:
        return None
    rule = (
        "MCP_PUBLIC_URL: must be http:// or https:// with a host and an optional port, "
        "for example http://192.168.1.20:8000, without a path, query, user, or space"
    )
    if any(char.isspace() or char in "?#@" for char in raw):
        problems.append(rule)
        return None
    parts = urlsplit(raw)
    try:
        port = parts.port
    except ValueError:
        problems.append(rule)
        return None
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.path not in {"", "/"} or port == 0:
        problems.append(rule)
        return None
    return f"{parts.scheme}://{parts.netloc}"


def _parse_log_level(env: Mapping[str, str], problems: list[str]) -> str:
    raw = _optional(env, "LOG_LEVEL")
    if raw is None:
        return "info"
    level = raw.lower()
    if level not in _LOG_LEVELS:
        problems.append("LOG_LEVEL: must be debug, info, warning, error, or critical")
        return "info"
    return level


def _parse_bool(env: Mapping[str, str], key: str, *, default: bool, problems: list[str]) -> bool:
    raw = _optional(env, key)
    if raw is None:
        return default
    value = raw.lower()
    if value in _BOOL_TRUE:
        return True
    if value in _BOOL_FALSE:
        return False
    problems.append(f"{key}: must be true, false, 1, or 0")
    return default


def _parse_int(
    env: Mapping[str, str],
    key: str,
    *,
    default: int,
    maximum: int | None,
    problems: list[str],
) -> int:
    raw = _optional(env, key)
    if raw is None:
        return default
    if _POSITIVE_INT.fullmatch(raw) is None:
        problems.append(_int_rule(key, maximum))
        return default
    number = int(raw)
    if maximum is not None and number > maximum:
        problems.append(_int_rule(key, maximum))
        return default
    return number


def _int_rule(key: str, maximum: int | None) -> str:
    if maximum is None:
        return f"{key}: must be a positive integer"
    return f"{key}: must be an integer from 1 to {maximum}"


def _optional(env: Mapping[str, str], key: str) -> str | None:
    raw = env.get(key)
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        return None
    return value


def _csv(env: Mapping[str, str], key: str) -> list[str]:
    raw = _optional(env, key)
    if raw is None:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]
