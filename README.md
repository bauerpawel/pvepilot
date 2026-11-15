# pvepilot

MCP server for Proxmox VE 9. It reads cluster state and, when you turn the flag on, can start, shut down, stop, reboot, or snapshot a guest. Clients connect over Streamable HTTP at `/mcp`. The same program runs in Docker or in a Debian 13 LXC.

<!-- mcp-name: io.github.bauerpawel/pvepilot -->

Supported target: Proxmox VE 9. Proxmox VE 8 is out of scope. The process speaks HTTP. Put TLS on a reverse proxy in front of it if the client is not on localhost.

## What you can ask it

Read tools are always registered. Each one takes an optional `server` argument. With one configured endpoint the name is `default` (or the single name in `PROXMOX_SERVERS`) and `server` may be omitted. With more than one endpoint, `server` is required.

| Tool | Proxmox call |
| --- | --- |
| `list_nodes` | `GET /nodes` |
| `get_node_status` | `GET /nodes/{node}/status` |
| `get_node_version` | `GET /nodes/{node}/version` |
| `list_resources` | `GET /cluster/resources` (`resource_type`: `vm`, `storage`, `node`, `sdn`) |
| `get_cluster_status` | `GET /cluster/status` |
| `list_tasks` | `GET /cluster/tasks` |
| `list_guests` | `GET /cluster/resources?type=vm` (QEMU and LXC) |
| `get_guest_status` | `GET /nodes/{node}/qemu\|lxc/{vmid}/status/current` |
| `get_guest_config` | `GET /nodes/{node}/qemu\|lxc/{vmid}/config` |
| `list_guest_snapshots` | `GET /nodes/{node}/qemu\|lxc/{vmid}/snapshot` |

`get_guest_config` masks password fields and `password=` parameters when `PROXMOX_REDACT_GUEST_CONFIG` is true (the default).

These tools exist only when `PROXMOX_ENABLE_WRITE=true`. They return a Proxmox task id (`UPID`) and do not wait for the task to finish.

| Tool | Effect |
| --- | --- |
| `guest_start` | Start the guest |
| `guest_shutdown` | Ask the guest operating system to power off |
| `guest_stop` | Power the guest off immediately |
| `guest_reboot` | Reboot the guest |
| `guest_snapshot` | Create a snapshot |

API tokens cannot open a console. This server does not create, delete, migrate, or reconfigure guests.

## Proxmox users and tokens

Use a dedicated user, not `root@pam`. Privilege separation on the token is the default. The token secret is shown once.

`PVEAuditor` is the read-only role (`VM.Audit`, `Sys.Audit`, `Datastore.Audit`, and the other `*.Audit` privileges on the node you check with `pveum role list`). Confirm that list on the VE 9 node. The role's contents can change between major releases.

```bash
pveum user add mcp@pve --comment "MCP read-only"
pveum acl modify / --users mcp@pve --roles PVEAuditor
pveum user token add mcp@pve mcp-readonly --privsep 1
pveum acl modify / --tokens 'mcp@pve!mcp-readonly' --roles PVEAuditor
```

Write access is a second user and a second token. The read token stays read-only. The custom role below is the smallest set that matches the write tools: `VM.PowerMgmt` for power actions and `VM.Snapshot` for snapshots. Guest lookup still uses the read token.

```bash
pveum role add MCPGuestOps --privs "VM.PowerMgmt,VM.Snapshot"
pveum user add mcp-write@pve --comment "MCP guest power and snapshot"
pveum acl modify / --users mcp-write@pve --roles MCPGuestOps
pveum user token add mcp-write@pve mcp-write --privsep 1
pveum acl modify / --tokens 'mcp-write@pve!mcp-write' --roles MCPGuestOps
```

Check the privilege names on the target node (`pveum role list` and the API viewer) before relying on this role. Paths in this project were taken from the Proxmox VE 9 sources described in [docs/PLAN.md](docs/PLAN.md).

## TLS to Proxmox

The node certificate is signed by the cluster CA at `/etc/pve/pve-root-ca.pem`. There is no API to download that file. Copy it out of band (`scp` or an existing SSH session).

1. Publicly trusted certificate (ACME or a commercial CA): `PROXMOX_VERIFY_SSL=true` and no `PROXMOX_CA_FILE`.
2. Default cluster CA: `PROXMOX_VERIFY_SSL=true` and `PROXMOX_CA_FILE` pointing at your copy of `pve-root-ca.pem`. The path is passed to `proxmoxer` as `verify_ssl`.
3. `PROXMOX_VERIFY_SSL=false` turns verification off. Startup logs one warning per server, with the server name and without the certificate or the secret. Use this only when you already trust the network. It is not the production setting.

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
| `PROXMOX_REDACT_GUEST_CONFIG` | `true` | Mask secrets in `get_guest_config` |
| `PROXMOX_STARTUP_CHECK` | `true` | `GET /api2/json/` at startup must succeed |
| `PROXMOX_MAX_CONCURRENCY` | `4` | In-flight Proxmox calls per server |
| `PROXMOX_RPS` | `5` | Started Proxmox calls per second per server |
| `PROXMOX_TIMEOUT` | `30` | Per-request timeout, seconds (1–3600) |
| `LOG_LEVEL` | `info` | `debug` still does not log secrets |

On startup the process calls `GET /api2/json/` with the read token and, when write is enabled, with the write token. `PROXMOX_STARTUP_CHECK=false` turns a failure into a warning so the process can come up while Proxmox is briefly down.

A full template is in [.env.example](.env.example).

## Docker

The image is `debian:13-slim`, runs as the unprivileged user `pvepilot`, includes `ca-certificates`, and checks `GET /healthz`. Inside the container the server listens on `0.0.0.0`. Compose publishes that port on the host loopback only.

```bash
cp .env.example .env
# edit .env — set MCP_AUTH_TOKEN and the Proxmox token
docker compose up --build -d
curl -fsS http://127.0.0.1:8000/healthz
```

Do not set `MCP_HOST=127.0.0.1` in `.env` when you use this image. That would bind only inside the container's loopback and the published port would not connect. The image already sets `MCP_HOST=0.0.0.0`.

Mount the cluster CA read-only when you need it. Uncomment the volume in [docker-compose.yml](docker-compose.yml):

```yaml
volumes:
  - ./pve-root-ca.pem:/etc/pvepilot/pve-root-ca.pem:ro
```

and set `PROXMOX_CA_FILE=/etc/pvepilot/pve-root-ca.pem`.

Point the MCP client at `http://127.0.0.1:8000/mcp` with header `Authorization: Bearer <MCP_AUTH_TOKEN>`.

The image is not published by CI. `.github/workflows/release.yml` is a draft for GHCR and PyPI and does not publish unless you explicitly enable it.

## LXC on Debian 13

On a Proxmox VE host, as root, from a checkout of this repository:

```bash
bash ct/pvepilot.sh
```

The helper creates an unprivileged Debian 13 container (1 core, 512 MiB, 4 GiB by default) and runs the installer inside it. It prints the container root password once. Override `CTID`, `PVEPILOT_BRIDGE`, `PVEPILOT_STORAGE`, `PVEPILOT_DISK`, `PVEPILOT_CORES`, and `PVEPILOT_MEMORY` when the defaults do not fit.

Inside an existing Debian 13 container, as root:

```bash
bash install/pvepilot-install.sh
```

The installer creates the system user `pvepilot`, a virtualenv at `/opt/pvepilot`, the unit `pvepilot.service`, and, if it is missing, `/etc/pvepilot/pvepilot.env` from `.env.example` (mode `0640`, group `pvepilot`). It enables the unit and does not start it on a fresh template. Edit the env file, then:

```bash
systemctl restart pvepilot
curl -fsS http://127.0.0.1:8000/healthz
```

`bash ct/pvepilot.sh update` inside the container reinstalls from the source tree, or from the GitHub repository when you run it from a copy that has no checkout.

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

`mcp dev` can still attach to the server object over stdio while you are editing, because that is how the SDK inspector works. stdio is not a deployment transport: the CLI, the image, the systemd unit, the LXC helper, and `server.json` do not expose it.

The registry manifest is [server.json](server.json) (`io.github.bauerpawel/pvepilot`). Nothing in this repository publishes that manifest, the GHCR image, or the PyPI package.
