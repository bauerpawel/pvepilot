# pvepilot

[Polski](https://github.com/bauerpawel/pvepilot/blob/main/README.pl.md) · [GitHub](https://github.com/bauerpawel/pvepilot)

MCP server for Proxmox VE. Independent API client, not affiliated with Proxmox Server Solutions GmbH.

It reads a Proxmox VE 9 cluster or a standalone node and, when you turn a flag on, can start, shut down, stop, reboot, or snapshot a guest. Clients use Streamable HTTP at `/mcp`. The same program runs in Docker or in a Debian 13 LXC.

<!-- mcp-name: io.github.bauerpawel/pvepilot -->

Proxmox VE 8 is out of scope. The process speaks HTTP. Put TLS on a reverse proxy when the client is not on the same machine.

## Security

- Put the MCP endpoint behind HTTPS if anything other than a process on the same host connects to it. pvepilot itself does not terminate TLS.
- Keep `MCP_AUTH_TOKEN` and the Proxmox token secrets out of git, shell history, screenshots, and chat. Prefer a client's environment variable or secret prompt when it has one.
- `PROXMOX_VERIFY_SSL=false` disables certificate checks. Startup logs a warning. Do not use it on a network you do not already trust.
- The write token can power guests off and create snapshots. The `confirm` string stops a mistaken tool call. It does not stop a client that sends the right string.
- Compose publishes `127.0.0.1:8000` only. Do not publish `0.0.0.0:8000` unless a proxy or firewall is in front of it.

## Install

Steps 2 to 4 use files from the repository (`docker run` in step 2 does not):

```bash
git clone https://github.com/bauerpawel/pvepilot.git
cd pvepilot
```

### 1. Proxmox API token and role

Use a dedicated user, not `root@pam`. The token secret is shown once. Privilege separation (`--privsep 1`) is the default for new tokens. Set it on both the user and the token, as below.

The read role is `PVEAuditor` on `/`. On a current VE 9 node that role is the `*.Audit` privileges (`VM.Audit`, `Sys.Audit`, `Datastore.Audit`, and the others `pveum role list` prints). Confirm the list on your node. It can change between major releases.

```bash
pveum user add mcp@pve --comment "MCP read-only"
pveum acl modify / --users mcp@pve --roles PVEAuditor
pveum user token add mcp@pve mcp-readonly --privsep 1
pveum acl modify / --tokens 'mcp@pve!mcp-readonly' --roles PVEAuditor
```

Write access is a second user and a second token. The read user keeps only `PVEAuditor`. The write role is `MCPGuestControl` (`VM.PowerMgmt` and `VM.Snapshot`) on `/vms`. Reads never use the write token.

`VM.Snapshot` is also accepted by the Proxmox rollback API as an alternative to `VM.Snapshot.Rollback`. This server does not call rollback. Anything else that holds this token can.

```bash
pveum role add MCPGuestControl --privs "VM.PowerMgmt VM.Snapshot"
pveum user add mcp-write@pve --comment "MCP write"
pveum acl modify /vms --users mcp-write@pve --roles MCPGuestControl
pveum user token add mcp-write@pve mcp-write --privsep 1
pveum acl modify /vms --tokens 'mcp-write@pve!mcp-write' --roles MCPGuestControl
```

API tokens cannot open a console.

Copy the cluster CA out of band. There is no API for `/etc/pve/pve-root-ca.pem`.

```bash
scp root@pve.example:/etc/pve/pve-root-ca.pem ./pve-root-ca.pem
```

Skip that file when the node certificate is publicly trusted (ACME or a commercial CA).

### 2. Docker

Each release publishes the image `ghcr.io/bauerpawel/pvepilot` on GitHub Container Registry for `linux/amd64` and `linux/arm64`, tagged `X.Y.Z`, `X.Y`, and `latest`. Pulling it needs no login. The image is `debian:13-slim`, runs as the user `pvepilot`, and listens on `0.0.0.0` inside the container. Every Monday the newest release is rebuilt with current Debian packages and pushed under the same tags. Pulling the same tag again brings the Debian security updates and leaves pvepilot itself unchanged.

**Compose with the published image.** `deploy/docker-compose.yml` names `ghcr.io/bauerpawel/pvepilot:1.0.0`, so Compose pulls it and builds nothing:

```bash
cp deploy/pvepilot.env.example deploy/pvepilot.env
# edit deploy/pvepilot.env — set MCP_AUTH_TOKEN and the Proxmox token
docker compose -f deploy/docker-compose.yml pull
docker compose -f deploy/docker-compose.yml up -d
```

Run the same `pull` and `up -d` again to pick up the weekly rebuild. The Compose file pins the version, so a newer pvepilot comes with `git pull`.

**`docker run` without a checkout.** You need an env file, made from [deploy/pvepilot.env.example](https://github.com/bauerpawel/pvepilot/blob/main/deploy/pvepilot.env.example), and a `ca` directory next to it. The flags match the Compose file:

```bash
mkdir -p ca
docker run -d --name pvepilot --restart unless-stopped \
  --env-file pvepilot.env \
  -p 127.0.0.1:8000:8000 \
  -v "$PWD/ca:/etc/pvepilot/ca:ro" \
  --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true \
  ghcr.io/bauerpawel/pvepilot:1.0.0
```

To update, run `docker pull ghcr.io/bauerpawel/pvepilot:1.0.0`, remove the container with `docker rm -f pvepilot`, and run the same command again.

**Build from source.** The build runs `apt-get upgrade`, so it carries the Debian security updates available when it runs:

```bash
docker compose -f deploy/docker-compose.yml up --build -d
```

`--build` reuses cached layers, so to pick up newer packages later, rebuild with `docker compose -f deploy/docker-compose.yml build --pull --no-cache`. The local build takes the same tag as the published image, so a later `docker compose pull` replaces it with the published one.

Do not set `MCP_HOST=127.0.0.1` in `pvepilot.env`. That binds only inside the container, and the published port stops working. The image already sets `MCP_HOST=0.0.0.0`.

Both Compose and the `docker run` command above publish the port on the host loopback only, mount the CA directory read-only at `/etc/pvepilot/ca`, keep the root filesystem read-only, drop all capabilities, set `no-new-privileges`, and use a tmpfs for `/tmp`. For the cluster CA with Compose:

```bash
cp pve-root-ca.pem deploy/ca/pve-root-ca.pem
```

With `docker run`, copy the file to `ca/` instead. In both cases set `PROXMOX_CA_FILE=/etc/pvepilot/ca/pve-root-ca.pem`.

### 3. LXC helper

On a Proxmox VE 9 host, as root, from a checkout of this repository:

```bash
bash deploy/ct/pvepilot.sh
```

The helper follows the community-scripts container layout and loads that engine from a pinned commit. It is not part of the upstream catalog. It creates an unprivileged Debian 13 container (1 CPU, 512 MiB RAM, 4 GiB disk, `arm64` allowed).

To install secrets with the container, point `ENV_FILE` at a file on the host. `pct push` copies the file. The secret is not a command-line argument. The file in the container is mode `0600` and owned by `pvepilot`.

```bash
ENV_FILE=/root/pvepilot.env bash deploy/ct/pvepilot.sh
```

Without `ENV_FILE`, the example is left at `/etc/pvepilot.env` and the service is not started. Edit it inside the container, then `systemctl start pvepilot`.

`update` inside that container replaces the virtualenv from a [GitHub release](https://github.com/bauerpawel/pvepilot/releases) and leaves `/etc/pvepilot.env` alone. Before the first release exists, it falls back to the default-branch archive.

### 4. Manual install on Debian 13

Inside a Debian 13 container or VM, as root, from a checkout or a source archive from [Releases](https://github.com/bauerpawel/pvepilot/releases):

```bash
bash deploy/install-lxc.sh
```

This installs `python3`, `python3-venv`, and `ca-certificates`, creates the system user `pvepilot`, a virtualenv at `/opt/pvepilot/venv`, and `pvepilot.service` (`ExecStart=/opt/pvepilot/venv/bin/pvepilot`, `EnvironmentFile=/etc/pvepilot.env`).

If `/etc/pvepilot.env` is missing, the installer copies the example, mode `0600`, owner `pvepilot`, and does not start the service. An existing env file is kept, and the service is enabled and started.

```bash
install -o pvepilot -g pvepilot -m 0600 deploy/pvepilot.env.example /etc/pvepilot.env
# edit /etc/pvepilot.env
systemctl enable --now pvepilot
```

A wheel works too: `bash deploy/install-lxc.sh --wheel /path/pvepilot.whl`.

### 5. Check that it is up

`/healthz` does not call Proxmox and does not need the bearer. The body is `ok`.

```bash
curl -fsS http://127.0.0.1:8000/healthz
```

`/mcp` without a bearer answers 401:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8000/mcp \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize"}'
```

Logs name the server, host, port, user, token id, and TLS mode. They do not include token secrets.

## Environment variables

Secrets come only from the environment. An empty value and a missing value are the same error. Startup errors name the variable and the rule, not the secret.

Templates: [deploy/pvepilot.env.example](https://github.com/bauerpawel/pvepilot/blob/main/deploy/pvepilot.env.example) and [.env.example](https://github.com/bauerpawel/pvepilot/blob/main/.env.example). They are the same text. Do not prefix lines with `export` if systemd will read the file.

### MCP endpoint

| Variable | Default | Meaning |
| --- | --- | --- |
| `MCP_HOST` | `127.0.0.1` | Bind address. The Docker image sets `0.0.0.0`. |
| `MCP_PORT` | `8000` | Bind port. |
| `MCP_AUTH_TOKEN` | empty, startup fails | Bearer clients send as `Authorization: Bearer <value>`. |
| `MCP_AUTH_DISABLED` | `false` | Allowed only together with `MCP_HOST=127.0.0.1`. Docker, systemd, and the LXC helper do not set this. |
| `MCP_ALLOWED_HOSTS` | empty | Comma-separated `Host` values for `/mcp`. Set this and `MCP_ALLOWED_ORIGINS` together, or leave both empty. |
| `MCP_ALLOWED_ORIGINS` | empty | Comma-separated `Origin` values. A rejected `Origin` is HTTP 403. |
| `MCP_TRUST_PROXY` | `false` | When `true`, trust `X-Forwarded-For` from the connecting proxy. When `false`, that header is ignored. |
| `MCP_PUBLIC_URL` | empty | Address clients use to reach the server, `http://` or `https://` plus host and optional port, no path. Goes into `/.well-known/oauth-protected-resource/mcp` and the `401` challenge. Empty means `http://<MCP_HOST>:<MCP_PORT>`, with `0.0.0.0` shown as `127.0.0.1`, which is wrong for a client on another machine. |
| `LOG_LEVEL` | `info` | `debug`, `info`, `warning`, `error`, or `critical`. Debug still does not log secrets. |

Empty allow-lists on `127.0.0.1` keep the SDK default (`127.0.0.1`, `localhost`, `[::1]`). The Docker bind `0.0.0.0` does not arm that default. Set both lists if a browser or another host name will call the server:

```bash
MCP_ALLOWED_HOSTS=127.0.0.1:*,localhost:*
MCP_ALLOWED_ORIGINS=http://127.0.0.1:*,http://localhost:*
```

### One Proxmox server

The tool argument `server` may be omitted. Its name is `default`.

```bash
MCP_AUTH_TOKEN=replace-with-a-long-random-string
PROXMOX_HOST=pve.example.com
PROXMOX_PORT=8006
PROXMOX_USER=mcp@pve
PROXMOX_TOKEN_NAME=mcp-readonly
PROXMOX_TOKEN_SECRET=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
PROXMOX_VERIFY_SSL=true
PROXMOX_CA_FILE=/etc/pvepilot/ca/pve-root-ca.pem
PROXMOX_TIMEOUT=30
PROXMOX_ENABLE_WRITE=false
```

| Variable | Default | Meaning |
| --- | --- | --- |
| `PROXMOX_HOST` | required in this layout | Hostname or IPv4, or an IPv6 address in brackets (`[2001:db8::1]`). No scheme and no path. |
| `PROXMOX_PORT` | `8006` | API port. |
| `PROXMOX_USER` | required | `user@realm`, for example `mcp@pve` or `mcp@pam`. |
| `PROXMOX_TOKEN_NAME` | required | Token id. Pattern `[A-Za-z][A-Za-z0-9.\-_]+`. |
| `PROXMOX_TOKEN_SECRET` | required | Token secret. No spaces, `!`, or `=`. |
| `PROXMOX_VERIFY_SSL` | `true` | `true`, `false`, `1`, or `0`. |
| `PROXMOX_CA_FILE` | unset | Path to a copy of `pve-root-ca.pem`. Passed through to TLS verification. Omit it for a publicly trusted certificate. |
| `PROXMOX_TIMEOUT` | `30` | Seconds per request. A GET is retried once after a connection error. A POST is not retried. |
| `PROXMOX_ENABLE_WRITE` | `false` | `true` registers all five write tools and requires the write token below. |
| `PROXMOX_WRITE_USER` | | Write user, `user@realm`. Ignored, and not logged, when write is off. |
| `PROXMOX_WRITE_TOKEN_NAME` | | Write token id. |
| `PROXMOX_WRITE_TOKEN_SECRET` | | Write token secret. |
| `PROXMOX_REDACT_GUEST_CONFIG` | `true` | Mask `sshkeys` and any key whose name contains `password` (including `cipassword`) with `**********`. `false` returns the API body. QEMU still masks `cipassword` before it sends the body. |
| `PROXMOX_STARTUP_CHECK` | `true` | `GET /api2/json/` must succeed, including the write token when write is on. `false` logs a warning and continues. |
| `PROXMOX_MAX_CONCURRENCY` | `4` | In-flight Proxmox calls per server. |
| `PROXMOX_RPS` | `5` | Call starts per second per server. A call that cannot start within a second returns a limit error. |

Do not set `PROXMOX_HOST` and `PROXMOX_SERVERS` together.

### Several servers

Each name is one API endpoint: one cluster, or one standalone node. Do not add a separate name for every node of the same cluster. The API returns the whole cluster and proxies a guest call to the node that holds it.

`server` is required when the list has more than one name. A single name on the list stays optional. A hyphen in the name becomes an underscore in the variable: `home-lab` uses `PROXMOX_SERVER_HOME_LAB_`. An underscore in the name is rejected, because `home-lab` and `home_lab` would share one prefix.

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

`PORT`, `VERIFY_SSL`, `CA_FILE`, and `TIMEOUT` use the same prefix and the same defaults as the single-server variables. Write variables are required for every name when `PROXMOX_ENABLE_WRITE=true`.

## Connect a client

The endpoint is `http://127.0.0.1:8000/mcp` on the machine that runs pvepilot, or `https://<your-host>/mcp` when a reverse proxy terminates TLS. Every client sends:

```http
Authorization: Bearer <MCP_AUTH_TOKEN>
```

pvepilot publishes `/.well-known/oauth-protected-resource/mcp` because the Python SDK requires that document for a bearer check. There is no authorization server behind it. Do not send the client through an OAuth login for this token. Paste the bearer, or let the client read it from an environment variable.

Examples below use `http://127.0.0.1:8000/mcp`. Replace the URL when the server is elsewhere. Syntax is taken from each product's own docs as of this writing.

### Claude Code

[Connect Claude Code to tools via MCP](https://code.claude.com/docs/en/mcp):

```bash
claude mcp add --transport http pvepilot http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <MCP_AUTH_TOKEN>"
```

In `.mcp.json`, the same server is `"type": "http"` plus `url` and `headers`. `streamable-http` is an alias for `http` in that file. An entry with `url` and no `type` is skipped.

### Claude Desktop

Two official paths, and they are not the same.

**Remote custom connector.** [Get started with custom connectors using remote MCP](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) adds the server from Claude settings. The connection is made from Anthropic's network, not from your computer, including when you use the Desktop app. The URL must be public HTTPS on port 443. A host, a private address, or a non-443 port will not connect. Under Request headers, add the fixed `Authorization` bearer. [Authentication for connectors](https://claude.com/docs/connectors/building/authentication) describes that static-header option. It is not available in every organization.

**Local bridge.** `claude_desktop_config.json` starts a local program. It has no `url` field of its own. The [mcp-remote](https://github.com/punkpeye/mcp-remote) project documents this bridge. On Windows, a space inside `args` is mangled, so the header has no space around the colon and the bearer value lives in `env`:

```json
{
  "mcpServers": {
    "pvepilot": {
      "command": "npx",
      "args": [
        "mcp-remote",
        "http://127.0.0.1:8000/mcp",
        "--header",
        "Authorization:${PVEPILOT_AUTH}"
      ],
      "env": {
        "PVEPILOT_AUTH": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

The config file is `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS and `%APPDATA%\Claude\claude_desktop_config.json` on Windows. Restart the app after editing it.

### Cursor

[Cursor MCP docs](https://cursor.com/docs/mcp). Project file `.cursor/mcp.json`, or `~/.cursor/mcp.json` for every project. `${env:NAME}` is expanded in `headers`.

```json
{
  "mcpServers": {
    "pvepilot": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${env:MCP_AUTH_TOKEN}"
      }
    }
  }
}
```

### VS Code and GitHub Copilot

[MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration). Workspace file `.vscode/mcp.json` uses `servers`, `type`, `url`, and `headers`. `inputs` prompts for the token and is not stored in the file. [GitHub's Copilot MCP guide](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/extend-copilot-with-tools-and-context/extend-copilot-chat-with-mcp?tool=vscode) uses the same file for a repository, and user configuration for one machine.

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "pvepilot_token",
      "description": "pvepilot MCP_AUTH_TOKEN",
      "password": true
    }
  ],
  "servers": {
    "pvepilot": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${input:pvepilot_token}"
      }
    }
  }
}
```

A portable `.mcp.json` at the workspace root uses `mcpServers` instead of `servers`. That portable form does not support `inputs`.

### Windsurf

[Windsurf Cascade MCP](https://docs.windsurf.com/windsurf/cascade/mcp). Remote HTTP uses `serverUrl` (or `url`) and `headers`. The documented file is `~/.codeium/windsurf/mcp_config.json`. `${env:NAME}` works in `headers`.

```json
{
  "mcpServers": {
    "pvepilot": {
      "serverUrl": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${env:MCP_AUTH_TOKEN}"
      }
    }
  }
}
```

Refresh the MCP panel after saving.

### Codex CLI

[Codex MCP](https://developers.openai.com/codex/mcp). User file `~/.codex/config.toml`, or `.codex/config.toml` in a trusted project. `bearer_token_env_var` is the name of an environment variable. Codex sends its value as `Authorization: Bearer <value>`.

```toml
[mcp_servers.pvepilot]
url = "http://127.0.0.1:8000/mcp"
bearer_token_env_var = "MCP_AUTH_TOKEN"
```

A static map is `http_headers`, if you would rather not use the environment:

```toml
[mcp_servers.pvepilot]
url = "http://127.0.0.1:8000/mcp"
http_headers = { Authorization = "Bearer <MCP_AUTH_TOKEN>" }
```

Do not commit that second form.

### Gemini CLI

[Gemini CLI MCP servers](https://google-gemini.github.io/gemini-cli/docs/tools/mcp-server.html). `httpUrl` is Streamable HTTP. `url` is the older SSE transport, so do not use `url` for pvepilot. User config is `~/.gemini/settings.json`. Project config is `.gemini/settings.json`.

```bash
gemini mcp add --transport http pvepilot http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <MCP_AUTH_TOKEN>"
```

The same entry in `settings.json`:

```json
{
  "mcpServers": {
    "pvepilot": {
      "httpUrl": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

### Continue

[Continue MCP setup](https://docs.continue.dev/customize/deep-dives/mcp) and the [config reference](https://docs.continue.dev/reference). `type: streamable-http` plus `requestOptions.headers`:

```yaml
mcpServers:
  - name: pvepilot
    type: streamable-http
    url: http://127.0.0.1:8000/mcp
    requestOptions:
      headers:
        Authorization: Bearer <MCP_AUTH_TOKEN>
```

### Zed

[Zed MCP](https://zed.dev/docs/ai/mcp). Settings, AI, MCP Servers, Add Remote Server, or `context_servers` in the settings file. A remote server with no `Authorization` header starts Zed's OAuth prompt, which does not apply here, so set the header.

```json
{
  "context_servers": {
    "pvepilot": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

### Open WebUI

[Open WebUI MCP](https://docs.openwebui.com/features/extensibility/mcp). An admin opens Settings, Integrations, External Tool Servers, Add Connection. Set Type to **MCP (Streamable HTTP)**, not OpenAPI. Set the server URL to `http://127.0.0.1:8000/mcp` (or the HTTPS URL). Under Auth, choose **Bearer** and put `MCP_AUTH_TOKEN` in the key field. Leaving Bearer empty sends `Authorization: Bearer` with nothing after it, and pvepilot rejects that. Open WebUI also has a Headers JSON field if you need to set the header yourself.

### LM Studio

[Use MCP servers in LM Studio](https://lmstudio.ai/docs/app/mcp). Program, Install, Edit `mcp.json`. LM Studio uses the same `url` and `headers` shape as Cursor.

```json
{
  "mcpServers": {
    "pvepilot": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

## Tools

Read tools are always registered. Each one takes an optional `server` argument. With one endpoint the name is `default` (or the single name in `PROXMOX_SERVERS`) and `server` may be omitted. With more than one endpoint, `server` is required.

| Tool | What it calls |
| --- | --- |
| `list_servers` | Local configuration only. No token secret. |
| `get_node_version` | `GET /nodes/{node}/version` |
| `list_nodes` | `GET /nodes` |
| `get_node_status` | `GET /nodes/{node}/status` |
| `get_cluster_status` | `GET /cluster/status` |
| `list_resources` | `GET /cluster/resources`. Optional `type`: `vm`, `storage`, `node`, or `network`. `network` lists SDN zones and is filtered here, because Proxmox VE 9 rejects `type=network` and returns nothing for `type=sdn`. `sdn` means the same as `network`. |
| `list_guests` | `type=vm`, then optional `kind` (`qemu` or `lxc`), `node`, and `status`. |
| `get_guest_status` | `.../qemu/{vmid}/status/current` or `.../lxc/{vmid}/status/current` |
| `get_guest_config` | `.../config` for that kind |
| `list_snapshots` | `GET .../snapshot`, without the `current` entry Proxmox adds for the live state. `current_parent` names the snapshot the live state descends from. |
| `list_storage` | `type=storage`, optional `node` |
| `list_tasks` | `GET /cluster/tasks`, then the first `limit` rows (default 50) here, not in Proxmox |

Pass `node` and `kind` with a VMID, or pass only the VMID and pvepilot looks the guest up. Two resources with the same VMID are an error. An empty guest list means the read token cannot see any guest.

Write tools exist only when `PROXMOX_ENABLE_WRITE=true`, all five or none. Each takes `confirm`, which must match exactly. The tool text tells the model to repeat that string and to call only after you agree. A wrong `confirm` does not call Proxmox. The result is a task id. The tool does not wait for the task.

| Tool | `confirm` |
| --- | --- |
| `guest_start` | `{server}:{node}:{vmid}:start` |
| `guest_shutdown` | `{server}:{node}:{vmid}:shutdown` |
| `guest_stop` | `{server}:{node}:{vmid}:stop` |
| `guest_reboot` | `{server}:{node}:{vmid}:reboot` |
| `guest_snapshot` | `{server}:{node}:{vmid}:snapshot:{snapname}` |

`guest_shutdown` asks the guest to power off (ACPI on QEMU). `guest_stop` powers it off immediately. On QEMU that is the same class of action as pulling the plug and can damage guest disks. Creating a snapshot does not roll one back and does not delete one.

This server does not create, delete, migrate, or reconfigure guests.

## Development

Python 3.13, [`uv`](https://docs.astral.sh/uv/), `mcp` 2.3.x, and `proxmoxer` 2.3.x. Tests mock the Proxmox API.

```bash
uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

`pytest` skips tests marked `live`. `PROXMOX_LIVE_TEST=true uv run pytest -m live` runs `GET /api2/json/`, `list_nodes`, and `list_guests` against the cluster in the environment. CI does not set that variable.

`mcp dev` can still attach over stdio while you edit, because that is how the SDK inspector works. stdio is not a deployment transport. The CLI, the image, the systemd unit, the LXC helper, and `server.json` do not expose it.

[server.json](https://github.com/bauerpawel/pvepilot/blob/main/server.json) is `io.github.bauerpawel/pvepilot`. It has no `remotes` entry. A normal push does not publish the image, the PyPI package, or the registry entry. A `vX.Y.Z` tag runs the release workflow. After the first release, the `Docker refresh` workflow rebuilds the newest tag every Monday without cache, checks `/healthz`, and pushes `X.Y.Z`, `X.Y`, and `latest` again. Debian packages are current, and Python dependencies stay as released. Before the first tag it builds `main` and pushes nothing.
