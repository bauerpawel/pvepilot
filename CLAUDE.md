# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

pvepilot is an MCP server for Proxmox VE 9 (VE 8 is out of scope). It serves Streamable HTTP at `/mcp` behind a static bearer and talks to Proxmox through `proxmoxer` with API tokens. Python 3.13, `uv`, `mcp` 2.3.x, `proxmoxer` 2.3.x.

## Commands

These are the same checks CI runs (`.github/workflows/ci.yml`):

```bash
uv sync --all-groups            # CI uses --frozen
uv run ruff check .
uv run ruff format --check .    # drop --check to apply formatting
uv run mypy                     # strict mode, package pvepilot only
uv run pytest                   # addopts already excludes -m live
bash -n deploy/ct/pvepilot.sh deploy/install/pvepilot-install.sh deploy/install-lxc.sh
```

Single test: `uv run pytest tests/test_tools_write.py::test_confirm_must_match_before_reboot_is_sent`

Live tests against a real cluster (reads the Proxmox env vars from the shell): `PROXMOX_LIVE_TEST=true uv run pytest -m live`

Docker build as CI does it: `docker build -f deploy/Dockerfile .` (the build context is the repo root, not `deploy/`).

## Architecture

Startup in `cli.main`: `config.load_settings(os.environ)` → `log.configure_logging` → `proxmox.build_runtimes` → `proxmox.startup_check` (`GET /api2/json/` per server and per token) → `server.create_server` → `server.serve` (uvicorn). Configuration comes only from the environment, never from argv.

A request passes through four layers. Keep logic in the layer it belongs to:

1. **`tools_read.py` / `tools_write.py`**: thin `@mcp.tool` wrappers. Parameter types are `Annotated[..., Field(description=...)]` and the docstring becomes the tool description the model sees, so wording there is user-facing. `READ_TOOL_NAMES` / `WRITE_TOOL_NAMES` must list the tools in registration order (tests compare them to `list_tools()`).
2. **`service.py` (`ProxmoxService`)**: all validation (node name, VMID, kind, snapname), resolving which server to use, VMID → node/kind lookup through `/cluster/resources?type=vm`, the `confirm` gate for writes, and converting `ApiError` to `ToolError`. Responses are filtered through `_*_FIELDS` whitelist tuples by `_project()`, so a field Proxmox returns does not reach the client until it is added to the right tuple.
3. **`proxmox.py` (`ProxmoxClient`)**: wraps the synchronous proxmoxer calls in `anyio.to_thread.run_sync` behind a per-server `RateLimiter`. A GET is retried once after a `ConnectionError`. A POST is never retried. Every failure becomes an `ApiError` whose message must be safe to return to the MCP client.
4. **`ServerRuntime`**: one per configured server. It holds a `read` client and, when write is on, a `write` client with a separate token. Both share one limiter.

Invariants to preserve:

- **Write tools are all five or none**, registered only when `PROXMOX_ENABLE_WRITE=true`. They require explicit `node` and `kind` (no VMID lookup) and an exact `confirm` string (`{server}:{node}:{vmid}:{action}`, plus `:{snapname}` for snapshots). A wrong `confirm` must fail before any Proxmox call. Writes always use the write token and reads never do.
- **Server resolution**: `server` may be omitted only when exactly one server is configured. A single `PROXMOX_HOST` server is named `default`. With `PROXMOX_SERVERS=a,b`, each name maps to the prefix `PROXMOX_SERVER_<NAME>_`, where a hyphen becomes an underscore, so underscores in names are rejected.
- **Config errors**: `load_settings` collects every problem into one `ConfigError`. Each message names the variable and the rule, never the value.
- **Secrets never reach logs or tool output**: `log.SecretFilter` on the root logger scrubs configured secrets and `PVEAPIToken=` / `Bearer` headers. `redact.py` masks `sshkeys` and any key containing `password` in `get_guest_config` (controlled by `PROXMOX_REDACT_GUEST_CONFIG`). Tests assert that secret values are absent from results, so keep that coverage when adding outputs.
- **Auth** (`auth.py`) is a constant-time comparison against `MCP_AUTH_TOKEN`. The SDK requires `AuthSettings`, so the server publishes `/.well-known/oauth-protected-resource/mcp`, but there is no OAuth server behind it. `/healthz` is a public custom route that does not call Proxmox.
- **No stdio transport.** Streamable HTTP is the only deployed transport. `server.json` must not mention stdio, and `test_packaging.py` checks that. `mcp dev` over stdio is for local inspection only.
- **Scope**: no create, delete, migrate, reconfigure, rollback, or snapshot delete. `docs/PLAN.md` (in Polish) is the design spec. Section 16 records the owner's decisions behind these limits.

## Tests

Async tests run with `asyncio_mode = "auto"`. Two mocking styles are used:

- `responses` mocks the HTTP layer under `requests`. Tests build real runtimes with `build_runtimes(settings_from(...))` and assert the exact `/api2/json/...` path and `Authorization: PVEAPIToken=...` header. Use this to prove which token and URL a call uses. JSON fixtures are in `tests/fixtures/`.
- `tests/fakes.py` `FakeAPI` stands in for the proxmoxer object and records attribute paths. `service_for(handler, write_handler=...)` returns a service backed by it.

`settings_from(**overrides)` builds `Settings` from a baseline single-server env (startup check off). The HTTP layer is tested with `httpx.ASGITransport` against `create_server(...).streamable_http_app()`.

## Cross-file consistency

`tests/test_packaging.py` and the release workflow enforce these:

- The version (`1.0.0`) appears in `pyproject.toml`, `src/pvepilot/__init__.py`, `server.json` (OCI identifier tag and PyPI version), `deploy/docker-compose.yml`, the `ghcr.io/bauerpawel/pvepilot:` image tags in both READMEs, and `tests/test_packaging.py`. Change all of them together. `test_image_references_carry_the_project_version` compares the image tags in the READMEs and the Compose file to `pyproject.toml`. The release workflow fails if the `vX.Y.Z` tag differs from the `pyproject.toml` version.
- `.env.example` must be byte-identical to `deploy/pvepilot.env.example`.
- `README.md` keeps the `<!-- mcp-name: io.github.bauerpawel/pvepilot -->` marker.
- `README.md` is the PyPI description, so links in both READMEs are absolute (`https://github.com/bauerpawel/pvepilot/...`), never relative to the repo.
- `README.md` and `README.pl.md` are parallel English and Polish docs. When tools, env vars, or install steps change, update both, and also `_INSTRUCTIONS` in `server.py` if the model-facing summary is affected.

Pushing a `v*.*.*` tag publishes to PyPI, GHCR, and GitHub Releases. Do not create tags unless asked. Once a tag exists, `docker-refresh.yml` rebuilds the newest one every week from that tag's tree (fresh Debian packages through `apt-get upgrade` in both Dockerfile stages, Python deps from its `uv.lock`) and re-pushes its `X.Y.Z`, `X.Y`, and `latest` GHCR tags. A Dockerfile change therefore reaches GHCR only with the next release.
