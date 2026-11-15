# Changelog

## Unreleased

- `list_resources` accepts `type=network` for SDN zones and keeps their `network` and `network-type` fields. Proxmox VE 9 lists zones as `network`, rejects that filter, and returns nothing for `type=sdn`, so both names are filtered locally.
- `list_snapshots` leaves out the `current` pseudo-snapshot and returns its parent as `current_parent`.
- Proxmox API errors include the message Proxmox sends in the HTTP reason phrase, for example `hostname lookup 'x' failed`. The response body is still left out.
- `MCP_PUBLIC_URL` sets the address advertised in the protected-resource metadata and the `401` challenge. Without it, a bind on `0.0.0.0` advertised `127.0.0.1`.

## 0.1.0

Initial implementation of the Proxmox VE 9 MCP server: read tools, the five write tools behind `PROXMOX_ENABLE_WRITE`, one or many API endpoints, Streamable HTTP with a static bearer, Docker and Debian 13 LXC packaging, and mocked API tests.

The first published release described in the plan uses tag `vX.Y.Z` for GHCR (`X.Y.Z`, `X.Y`, `latest`) and PyPI. This tree is `0.1.0` until that tag.
