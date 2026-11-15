# pvepilot

MCP server for Proxmox VE. Independent API client, not affiliated with Proxmox Server Solutions GmbH.

It reads a Proxmox VE 9 cluster or standalone node and, when you turn the flag on, can start, shut down, stop, reboot, or snapshot a guest. Clients connect over Streamable HTTP at `/mcp`. The same program runs in Docker or in a Debian 13 LXC.

<!-- mcp-name: io.github.bauerpawel/pvepilot -->

Supported target: Proxmox VE 9. Proxmox VE 8 is out of scope. The process speaks HTTP. Put TLS on a reverse proxy in front of it if the client is not on localhost.

## What you can ask it

Read tools are always registered. Each one takes an optional `server` argument. With one configured endpoint the name is `default` (or the single name in `PROXMOX_SERVERS`) and `server` may be omitted. With more than one endpoint, `server` is required.

| Tool | Proxmox call |
| --- | --- |
| `list_servers` | local configuration only (no token secret) |
| `get_node_version` | `GET /nodes/{node}/version` |
| `list_nodes` | `GET /nodes` |
| `get_node_status` | `GET /nodes/{node}/status` |
| `get_cluster_status` | `GET /cluster/status` |
| `list_resources` | `GET /cluster/resources` (`type`: `vm`, `storage`, `node`, `sdn`) |
| `list_guests` | `type=vm`, then optional `kind` (`qemu` or `lxc`), `node`, `status` |
| `get_guest_status` | `.../qemu/{vmid}/status/current` or `.../lxc/{vmid}/status/current` |
| `get_guest_config` | `.../config` for that kind |
| `list_snapshots` | `GET .../snapshot` |
| `list_storage` | `type=storage`, optional `node` |
| `list_tasks` | `GET /cluster/tasks`, then the first `limit` rows (default 50) |

Pass `node` and `kind` with a VMID, or pass only the VMID and the server looks the guest up in `GET /cluster/resources`. Two resources with the same VMID are an error. An empty guest list is a normal result when the read token cannot see any guest.

`get_guest_config` masks `sshkeys` and any key whose name contains `password` (including `cipassword`) when `PROXMOX_REDACT_GUEST_CONFIG` is true (the default). The mask is `**********`. `false` returns the API body. QEMU still masks `cipassword` on its side before that body is sent.

These tools exist only when `PROXMOX_ENABLE_WRITE=true`, all five or none. Each one takes `confirm`, which must match exactly. The tool text tells the model to repeat that string to you and to call only after you agree. A wrong `confirm` does not call Proxmox. They return a task id and do not wait.

| Tool | `confirm` |
| --- | --- |
| `guest_start` | `{server}:{node}:{vmid}:start` |
| `guest_shutdown` | `{server}:{node}:{vmid}:shutdown` |
| `guest_stop` | `{server}:{node}:{vmid}:stop` |
| `guest_reboot` | `{server}:{node}:{vmid}:reboot` |
| `guest_snapshot` | `{server}:{node}:{vmid}:snapshot:{snapname}` |

`guest_shutdown` asks the guest to power off (ACPI on QEMU). `guest_stop` powers it off immediately. On QEMU that is the same class of action as pulling the plug and can damage guest data. Snapshot create does not roll back or delete a snapshot.

API tokens cannot open a console. This server does not create, delete, migrate, or reconfigure guests, and it does not roll back or delete snapshots.

## Proxmox users and tokens

Use a dedicated user, not `root@pam`. Privilege separation on the token is the default. The token secret is shown once.

`PVEAuditor` is the read-only role (`VM.Audit`, `Sys.Audit`, `Datastore.Audit`, and the other `*.Audit` privileges on the node you check with `pveum role list`). Confirm that list on the VE 9 node. The role's contents can change between major releases.

```bash
pveum user add mcp@pve --comment "MCP read-only"
pveum acl modify / --users mcp@pve --roles PVEAuditor
pveum user token add mcp@pve mcp-readonly --privsep 1
pveum acl modify / --tokens 'mcp@pve!mcp-readonly' --roles PVEAuditor
```

Write access is a second user and a second token. The read user keeps only `PVEAuditor`. The write role is `MCPGuestControl` (`VM.PowerMgmt` and `VM.Snapshot`) on `/vms`, not on `/`. Reads never use the write token.

`VM.Snapshot` is also accepted by the Proxmox rollback endpoint as an alternative to `VM.Snapshot.Rollback`. This server does not call rollback. A token that holds `VM.Snapshot` can still roll a snapshot back if something else calls that API.

```bash
pveum role add MCPGuestControl --privs "VM.PowerMgmt VM.Snapshot"
pveum user add mcp-write@pve --comment "MCP write"
pveum acl modify /vms --users mcp-write@pve --roles MCPGuestControl
pveum user token add mcp-write@pve mcp-write --privsep 1
pveum acl modify /vms --tokens 'mcp-write@pve!mcp-write' --roles MCPGuestControl
```

Check the privilege names on the target node (`pveum role list` and the API viewer). Paths in this project follow [docs/PLAN.md](docs/PLAN.md).

## TLS to Proxmox

The node certificate is signed by the cluster CA at `/etc/pve/pve-root-ca.pem`. There is no API to download that file. Copy it out of band (`scp` or an existing SSH session).

1. Publicly trusted certificate (ACME or a commercial CA): `PROXMOX_VERIFY_SSL=true` and no `PROXMOX_CA_FILE`.
2. Default cluster CA: `PROXMOX_VERIFY_SSL=true` and `PROXMOX_CA_FILE` pointing at your copy of `pve-root-ca.pem`. The path is passed to `proxmoxer` as `verify_ssl`.
3. `PROXMOX_VERIFY_SSL=false` turns verification off. Startup logs one warning per server, with the server name and without the certificate or the secret. Use this only when you already trust the network. It is not the production setting.

## Host and Origin allow-lists

`MCP_ALLOWED_HOSTS` and `MCP_ALLOWED_ORIGINS` are comma-separated lists checked on `/mcp`.

- Set both, or leave both empty. One without the other is a startup error, because an empty host list with protection turned on would reject every request.
- Empty lists on `MCP_HOST=127.0.0.1` keep the SDK default (`127.0.0.1`, `localhost`, `[::1]`).
- A request whose `Origin` is not allowed gets **403**. A `Host` that is not allowed is rejected before a tool runs.
- The Docker image sets `MCP_HOST=0.0.0.0`. The SDK does not arm the localhost default for that bind. Compose publishes only `127.0.0.1:8000`, which is enough for a client on the same machine. If a browser or another host name will call the server, set both lists, for example `MCP_ALLOWED_HOSTS=127.0.0.1:*,localhost:*` and `MCP_ALLOWED_ORIGINS=http://127.0.0.1:*,http://localhost:*`.

`MCP_TRUST_PROXY` defaults to `false`. `X-Forwarded-For` is ignored unless you set it to `true` (the process is behind a reverse proxy you trust).

The same comments are at the top of [deploy/pvepilot.env.example](deploy/pvepilot.env.example) and [.env.example](.env.example).

## Configuration

Secrets are environment variables. An empty value and a missing value are the same error. Startup errors name the variable and the rule. They do not print the secret. Secrets are not written to the log.

`GET /healthz` returns `ok` when the process is up. It does not call Proxmox and it does not require the bearer. The MCP endpoint does require `Authorization: Bearer <MCP_AUTH_TOKEN>`, unless `MCP_AUTH_DISABLED=true` and `MCP_HOST=127.0.0.1` together. Docker, the systemd unit, and the LXC helper do not set that exception.

`MCP_AUTH_DISABLED` is a local experiment only. One process uses one Proxmox privilege set. Different privileges mean a different process and a different bearer.

### One server

The tool name for this entry is `default`.

```bash
MCP_AUTH_TOKEN=replace-with-a-long-random-string
PROXMOX_HOST=pve.example.com
PROXMOX_PORT=8006
PROXMOX_USER=mcp@pve
PROXMOX_TOKEN_NAME=mcp-readonly
PROXMOX_TOKEN_SECRET=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
PROXMOX_VERIFY_SSL=true
PROXMOX_CA_FILE=/etc/pvepilot/pve-root-ca.pem
PROXMOX_TIMEOUT=30
PROXMOX_ENABLE_WRITE=false
```

`PROXMOX_PORT` defaults to 8006. `PROXMOX_VERIFY_SSL` defaults to true. `PROXMOX_TIMEOUT` defaults to 30 seconds. `PROXMOX_CA_FILE` is optional.

When `PROXMOX_ENABLE_WRITE=true`, add the second token on the same host:

```bash
PROXMOX_ENABLE_WRITE=true
PROXMOX_WRITE_USER=mcp-write@pve
PROXMOX_WRITE_TOKEN_NAME=mcp-write
PROXMOX_WRITE_TOKEN_SECRET=yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy
```

With write left off, those three variables are ignored and are not logged.

### Several servers

Each name is one API endpoint: a cluster, or a standalone node. Do not add a separate entry for every node of a cluster. The API returns the whole cluster and proxies a guest call to the node that holds it. A standalone node still serves `/cluster/...`.

`PROXMOX_HOST` and `PROXMOX_SERVERS` cannot both be set. A hyphen in a name becomes an underscore in the variable: `home-lab` uses the prefix `PROXMOX_SERVER_HOME_LAB_`. Underscores are not allowed in names, because `home-lab` and `home_lab` would collide.

```bash
MCP_AUTH_TOKEN=replace-with-a-long-random-string
PROXMOX_SERVERS=home,office

PROXMOX_SERVER_HOME_HOST=10.0.0.11
PROXMOX_SERVER_HOME_PORT=8006
PROXMOX_SERVER_HOME_USER=mcp@pve
PROXMOX_SERVER_HOME_TOKEN_NAME=mcp-readonly
PROXMOX_SERVER_HOME_TOKEN_SECRET=secret-home
PROXMOX_SERVER_HOME_VERIFY_SSL=true
PROXMOX_SERVER_HOME_CA_FILE=/etc/pvepilot/home-ca.pem
PROXMOX_SERVER_HOME_TIMEOUT=30

PROXMOX_SERVER_OFFICE_HOST=pve.office.example
PROXMOX_SERVER_OFFICE_USER=mcp@pve
PROXMOX_SERVER_OFFICE_TOKEN_NAME=mcp-readonly
PROXMOX_SERVER_OFFICE_TOKEN_SECRET=secret-office
PROXMOX_SERVER_OFFICE_VERIFY_SSL=true

PROXMOX_ENABLE_WRITE=true
PROXMOX_SERVER_HOME_WRITE_USER=mcp-write@pve
PROXMOX_SERVER_HOME_WRITE_TOKEN_NAME=mcp-write
PROXMOX_SERVER_HOME_WRITE_TOKEN_SECRET=secret-home-write
PROXMOX_SERVER_OFFICE_WRITE_USER=mcp-write@pve
PROXMOX_SERVER_OFFICE_WRITE_TOKEN_NAME=mcp-write
PROXMOX_SERVER_OFFICE_WRITE_TOKEN_SECRET=secret-office-write
```

IPv6 addresses are written in brackets, for example `PROXMOX_HOST=[2001:db8::1]`.

Other variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `MCP_HOST` | `127.0.0.1` | HTTP bind address. The Docker image sets `0.0.0.0`. |
| `MCP_PORT` | `8000` | HTTP port |
| `MCP_AUTH_TOKEN` | empty, startup fails | Bearer for `/mcp` |
| `MCP_AUTH_DISABLED` | `false` | Allowed only with `MCP_HOST=127.0.0.1` |
| `MCP_ALLOWED_HOSTS` | empty | `Host` allow-list. Set together with origins, or leave both empty. |
| `MCP_ALLOWED_ORIGINS` | empty | `Origin` allow-list. A bad `Origin` is rejected with 403. |
| `PROXMOX_ENABLE_WRITE` | `false` | Register the five write tools |
| `PROXMOX_REDACT_GUEST_CONFIG` | `true` | Mask `sshkeys` and `*password*` keys in `get_guest_config` |
| `PROXMOX_STARTUP_CHECK` | `true` | `GET /api2/json/` at startup must succeed |
| `PROXMOX_MAX_CONCURRENCY` | `4` | In-flight Proxmox calls per server |
| `PROXMOX_RPS` | `5` | Started Proxmox calls per second per server |
| `PROXMOX_TIMEOUT` | `30` | Per-request timeout, seconds. GET is retried once on a connection error. POST is not retried. |
| `MCP_TRUST_PROXY` | `false` | Trust `X-Forwarded-For` only when true |
| `LOG_LEVEL` | `info` | `debug` still does not log secrets |

On startup the process calls `GET /api2/json/` with the read token and, when write is enabled, with the write token. `PROXMOX_STARTUP_CHECK=false` turns a failure into a warning so the process can come up while Proxmox is briefly down.

A full template is in [deploy/pvepilot.env.example](deploy/pvepilot.env.example) and [.env.example](.env.example). They are the same file.

## Docker

The image is `debian:13-slim`, runs as the unprivileged user `pvepilot`, includes `ca-certificates`, and checks `GET /healthz`. Inside the container the server listens on `0.0.0.0`. Compose publishes that port on the host loopback only.

```bash
cp deploy/pvepilot.env.example deploy/pvepilot.env
# edit deploy/pvepilot.env — set MCP_AUTH_TOKEN and the Proxmox token
docker compose -f deploy/docker-compose.yml up --build -d
curl -fsS http://127.0.0.1:8000/healthz
```

Do not set `MCP_HOST=127.0.0.1` in `pvepilot.env` when you use this image. That would bind only inside the container's loopback and the published port would not connect. The image already sets `MCP_HOST=0.0.0.0`.

The Compose file mounts `deploy/ca` read-only at `/etc/pvepilot/ca`. Put a copy of `pve-root-ca.pem` there and set `PROXMOX_CA_FILE=/etc/pvepilot/ca/pve-root-ca.pem`. The container filesystem is read-only, all capabilities are dropped, and `/tmp` is a tmpfs.

Point the MCP client at `http://127.0.0.1:8000/mcp` with header `Authorization: Bearer <MCP_AUTH_TOKEN>`.

CI builds the image and checks `/healthz`. It does not push it. A `vX.Y.Z` tag runs `.github/workflows/release.yml`, which publishes GHCR (`X.Y.Z`, `X.Y`, `latest`, `linux/amd64` and `linux/arm64`) and the PyPI package. Registry publication is a separate manual `mcp-publisher publish` after that image is public.

## LXC on Debian 13

On a Proxmox VE host, as root, from a checkout of this repository:

```bash
bash deploy/ct/pvepilot.sh
```

That helper loads the community-scripts engine from a pinned commit and creates an unprivileged Debian 13 container (1 core, 512 MiB, 4 GiB, `arm64` allowed). It is not submitted upstream. To install your secrets with the container, point `ENV_FILE` at a file on the host. The file is copied with `pct push` and stored mode `0600`. The secret is not placed on the command line.

```bash
ENV_FILE=/root/pvepilot.env bash deploy/ct/pvepilot.sh
```

Without `ENV_FILE`, the example is left at `/etc/pvepilot.env` and the service is not started.

Inside an existing Debian 13 container, as root:

```bash
bash deploy/install-lxc.sh
```

The installer uses `python3` and `python3-venv` from Debian, creates the system user `pvepilot`, a virtualenv at `/opt/pvepilot/venv`, and `pvepilot.service`. If `/etc/pvepilot.env` is missing it installs the example at mode `0600`, owned by `pvepilot`, and does not start the service. An existing env file is kept and the service is enabled and started. Edit the new file, then:

```bash
systemctl start pvepilot
curl -fsS http://127.0.0.1:8000/healthz
```

`update` inside a container created by the helper replaces the venv from the GitHub release (or the default-branch archive before the first release) and leaves `/etc/pvepilot.env` alone.

## Client

The MCP URL is `http://127.0.0.1:8000/mcp`. Send the static bearer on every request. The process also publishes `/.well-known/oauth-protected-resource/mcp` because the Python SDK requires `AuthSettings` for a bearer check. There is no authorization server behind that document. Configure the client with the URL and the `Authorization` header. Do not send clients through an OAuth login for this token.

Example shape:

```json
{
  "mcpServers": {
    "pvepilot": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer replace-with-a-long-random-string"
      }
    }
  }
}
```

## Development

Python 3.13, [`uv`](https://docs.astral.sh/uv/), `mcp` 2.3.x, and `proxmoxer` 2.3.x. Tests mock the Proxmox API. They do not need a live node.

```bash
uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

`pytest` skips tests marked `live`. `PROXMOX_LIVE_TEST=true pytest -m live` runs `GET /api2/json/`, `list_nodes`, and `list_guests` against the cluster in the environment. CI does not set that variable and does not run write tools against a live node.

`mcp dev` can still attach to the server object over stdio while you are editing, because that is how the SDK inspector works. stdio is not a deployment transport: the CLI, the image, the systemd unit, the LXC helper, and `server.json` do not expose it.

The registry manifest is [server.json](server.json) (`io.github.bauerpawel/pvepilot`). It has no `remotes` entry. Nothing in a normal push publishes that manifest, the GHCR image, or the PyPI package.
