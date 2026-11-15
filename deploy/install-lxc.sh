#!/usr/bin/env bash
# Idempotent install of pvepilot inside a Debian 13 LXC (or VM). Run as root.
# Does not install Docker. Does not put secrets on the command line.
# An existing /etc/pvepilot.env is kept. A new file is the example at mode 0600,
# and the service is enabled but not started until that file already existed.

set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "pvepilot: run this install as root" >&2
  exit 1
fi

SOURCE=""
WHEEL=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --source)
      SOURCE="${2:-}"
      shift 2
      ;;
    --wheel)
      WHEEL="${2:-}"
      shift 2
      ;;
    *)
      echo "pvepilot: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$SOURCE" && -z "$WHEEL" ]]; then
  SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi

if [[ ! -f /etc/os-release ]]; then
  echo "pvepilot: Debian 13 is required" >&2
  exit 1
fi
# shellcheck disable=SC1091
source /etc/os-release
if [[ "${VERSION_ID:-}" != "13" ]]; then
  echo "pvepilot: Debian 13 is required (found VERSION_ID=${VERSION_ID:-unknown})" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates python3 python3-venv

if ! id pvepilot >/dev/null 2>&1; then
  useradd --system --create-home --home-dir /var/lib/pvepilot --shell /usr/sbin/nologin pvepilot
fi

if [[ ! -x /opt/pvepilot/venv/bin/python ]]; then
  python3 -m venv /opt/pvepilot/venv
fi
if [[ -n "$WHEEL" ]]; then
  /opt/pvepilot/venv/bin/pip install --upgrade "$WHEEL"
elif [[ -f "$SOURCE/pyproject.toml" ]]; then
  /opt/pvepilot/venv/bin/pip install --upgrade "$SOURCE"
else
  echo "pvepilot: pass --source DIR or --wheel FILE" >&2
  exit 1
fi
chmod -R a+rX /opt/pvepilot/venv

install -d -o root -g root -m 0755 /etc
ENV_CREATED=0
if [[ ! -f /etc/pvepilot.env ]]; then
  example=""
  if [[ -n "$SOURCE" && -f "$SOURCE/deploy/pvepilot.env.example" ]]; then
    example="$SOURCE/deploy/pvepilot.env.example"
  elif [[ -f "$(dirname "${BASH_SOURCE[0]}")/pvepilot.env.example" ]]; then
    example="$(dirname "${BASH_SOURCE[0]}")/pvepilot.env.example"
  fi
  if [[ -z "$example" ]]; then
    echo "pvepilot: pvepilot.env.example was not found" >&2
    exit 1
  fi
  install -o pvepilot -g pvepilot -m 0600 "$example" /etc/pvepilot.env
  ENV_CREATED=1
else
  chown pvepilot:pvepilot /etc/pvepilot.env
  chmod 0600 /etc/pvepilot.env
fi

unit_src=""
if [[ -n "$SOURCE" && -f "$SOURCE/deploy/pvepilot.service" ]]; then
  unit_src="$SOURCE/deploy/pvepilot.service"
elif [[ -f "$(dirname "${BASH_SOURCE[0]}")/pvepilot.service" ]]; then
  unit_src="$(dirname "${BASH_SOURCE[0]}")/pvepilot.service"
fi
if [[ -z "$unit_src" ]]; then
  echo "pvepilot: pvepilot.service was not found" >&2
  exit 1
fi
install -o root -g root -m 0644 "$unit_src" /etc/systemd/system/pvepilot.service
systemctl daemon-reload
if [[ "$ENV_CREATED" -eq 0 ]]; then
  systemctl enable --now pvepilot
  echo "pvepilot is installed and started."
else
  systemctl enable pvepilot
  echo "pvepilot is installed but not started."
  echo "Edit /etc/pvepilot.env (mode 0600), then: systemctl start pvepilot"
fi
echo "Health check, once it is running: curl -fsS http://127.0.0.1:8000/healthz"
