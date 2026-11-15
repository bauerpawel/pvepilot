#!/usr/bin/env bash
# Install pvepilot on Debian 13. Run as root inside the LXC (or a VM).
# The MCP endpoint stays on 127.0.0.1 unless /etc/pvepilot/pvepilot.env says otherwise.
# This script does not set MCP_AUTH_DISABLED.

set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "pvepilot: run this install as root" >&2
  exit 1
fi

SOURCE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --source)
      SOURCE="${2:-}"
      shift 2
      ;;
    *)
      echo "pvepilot: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$SOURCE" ]]; then
  SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi

if [[ ! -f /etc/os-release ]]; then
  echo "pvepilot: /etc/os-release is missing; Debian 13 is required" >&2
  exit 1
fi
# shellcheck disable=SC1091
source /etc/os-release
if [[ "${VERSION_ID:-}" != "13" ]]; then
  echo "pvepilot: Debian 13 is required (found VERSION_ID=${VERSION_ID:-unknown})" >&2
  exit 1
fi
if [[ ! -f "$SOURCE/pyproject.toml" || ! -f "$SOURCE/uv.lock" ]]; then
  echo "pvepilot: $SOURCE does not look like the pvepilot source tree" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates python3 python3-venv curl

if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi

if ! id pvepilot >/dev/null 2>&1; then
  useradd --system --create-home --home-dir /var/lib/pvepilot --shell /usr/sbin/nologin pvepilot
fi

install -d -o root -g root -m 0755 /usr/local/src/pvepilot /etc/pvepilot
source_real="$(cd "$SOURCE" && pwd)"
if [[ "$source_real" != "/usr/local/src/pvepilot" ]]; then
  tar -C "$source_real" \
    --exclude .git \
    --exclude .venv \
    --exclude tests \
    -cf - . | tar -C /usr/local/src/pvepilot -xf -
fi

cd /usr/local/src/pvepilot
UV_PROJECT_ENVIRONMENT=/opt/pvepilot uv sync --frozen --no-dev --python /usr/bin/python3
chmod -R a+rX /opt/pvepilot

install -o root -g root -m 0644 "$SOURCE/deploy/pvepilot.service" /etc/systemd/system/pvepilot.service

if [[ ! -f /etc/pvepilot/pvepilot.env ]]; then
  install -o root -g pvepilot -m 0640 "$SOURCE/.env.example" /etc/pvepilot/pvepilot.env
  ENV_CREATED=1
else
  ENV_CREATED=0
  chown root:pvepilot /etc/pvepilot/pvepilot.env
  chmod 0640 /etc/pvepilot/pvepilot.env
fi

systemctl daemon-reload
systemctl enable pvepilot

echo
echo "pvepilot is installed."
echo "Edit /etc/pvepilot/pvepilot.env, then: systemctl restart pvepilot"
echo "The unit listens on 127.0.0.1:8000 unless MCP_HOST / MCP_PORT say otherwise."
echo "Health check: curl -fsS http://127.0.0.1:8000/healthz"
if [[ "$ENV_CREATED" -eq 1 ]]; then
  echo "A template env file was created. Replace the placeholder token before starting."
fi
