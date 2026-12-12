# Changelog

## 1.0.0

First published release: the GHCR image, the PyPI package and the GitHub release. Changes since the 0.1.0 tree:

- `list_resources` accepts `type=network` for SDN zones and keeps their `network` and `network-type` fields. Proxmox VE 9 lists zones as `network`, rejects that filter, and returns nothing for `type=sdn`, so both names are filtered locally.
- `list_snapshots` leaves out the `current` pseudo-snapshot and returns its parent as `current_parent`.
- Proxmox API errors include the message Proxmox sends in the HTTP reason phrase, for example `hostname lookup 'x' failed`. The response body is still left out.
- `MCP_PUBLIC_URL` sets the address advertised in the protected-resource metadata and the `401` challenge. Without it, a bind on `0.0.0.0` advertised `127.0.0.1`.
- `requests` must be 2.33 or newer, so a pip install of the wheel cannot pick a release affected by CVE-2024-47081 or CVE-2026-25645. The Docker build uses uv 0.13.14 (fixes GHSA-vjvj-3m3f-fgmm in 0.13.8), and the lockfile is refreshed to current releases.
- Both Docker build stages run `apt-get upgrade` on `debian:13-slim` (Debian 13, the newest release), so a build carries the Debian security updates published since the base image. The new `Docker refresh` workflow rebuilds the newest release tag every week without cache, checks `/healthz`, and pushes `X.Y.Z`, `X.Y`, and `latest` to GHCR again. Before the first tag it only builds.
- The READMEs link to https://github.com/bauerpawel/pvepilot with absolute URLs, so the links also work on PyPI, and the package metadata lists the repository, issues and changelog.

## 0.1.0

Initial implementation of the Proxmox VE 9 MCP server: read tools, the five write tools behind `PROXMOX_ENABLE_WRITE`, one or many API endpoints, Streamable HTTP with a static bearer, Docker and Debian 13 LXC packaging, and mocked API tests.

0.1.0 was not tagged or published.
