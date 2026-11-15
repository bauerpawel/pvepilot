#!/usr/bin/env bash
# Proxmox VE 9 host helper, in the community-scripts container style.
# Not submitted upstream. The engine commit is pinned; override
# COMMUNITY_SCRIPTS_CORE_URL to try a different engine.
#
#   bash deploy/ct/pvepilot.sh
#   ENV_FILE=/root/pvepilot.env bash deploy/ct/pvepilot.sh
#
# ENV_FILE is a file on the host. It is copied with pct push, not passed as
# an argument value. Without it the example is left in the container and the
# service is not started.

_CS_PIN="https://raw.githubusercontent.com/community-scripts/core/a253bee5c36ac1d0a8a0a88613934a9bd90b12bf"
export COMMUNITY_SCRIPTS_CORE_URL="${COMMUNITY_SCRIPTS_CORE_URL:-$_CS_PIN}"
export COMMUNITY_SCRIPTS_URL="${COMMUNITY_SCRIPTS_URL:-https://raw.githubusercontent.com/bauerpawel/pvepilot/main/deploy}"

_cs_boot="${COMMUNITY_SCRIPTS_CORE_DIR:-$(dirname "${BASH_SOURCE[0]}")/../../core}/core/build.func"
# shellcheck disable=SC1090
source "$_cs_boot" 2>/dev/null || source <(curl -fsSL "${COMMUNITY_SCRIPTS_CORE_URL}/core/build.func")

APP="pvepilot"
var_tags="${var_tags:-mcp;proxmox}"
var_cpu="${var_cpu:-1}"
var_ram="${var_ram:-512}"
var_disk="${var_disk:-4}"
var_os="${var_os:-debian}"
var_version="${var_version:-13}"
var_arm64="${var_arm64:-yes}"
var_unprivileged="${var_unprivileged:-1}"

header_info "$APP"
variables
color
catch_errors

function update_script() {
  header_info
  check_container_storage
  check_container_resources
  if [[ ! -x /opt/pvepilot/venv/bin/pvepilot ]]; then
    msg_error "No ${APP} Installation Found!"
    exit
  fi
  local tmp archive source_dir
  tmp="$(mktemp -d)"
  archive="$tmp/pvepilot.tar.gz"
  if ! curl -fsSL -o "$archive" "https://github.com/bauerpawel/pvepilot/releases/latest/download/pvepilot-source.tar.gz"; then
    curl -fsSL -o "$archive" "https://github.com/bauerpawel/pvepilot/archive/refs/heads/main.tar.gz"
  fi
  tar -xzf "$archive" -C "$tmp"
  if [[ -f "$tmp/deploy/install-lxc.sh" ]]; then
    source_dir="$tmp"
  else
    source_dir="$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  fi
  bash "$source_dir/deploy/install-lxc.sh" --source "$source_dir"
  rm -rf "$tmp"
  msg_ok "Updated ${APP}"
  exit
}

start
build_container
description

if [[ -n "${ENV_FILE:-}" ]]; then
  if [[ ! -f "$ENV_FILE" ]]; then
    msg_error "ENV_FILE is not a file: $ENV_FILE"
    exit 1
  fi
  pct push "$CTID" "$ENV_FILE" /etc/pvepilot.env
  pct exec "$CTID" -- chown pvepilot:pvepilot /etc/pvepilot.env
  pct exec "$CTID" -- chmod 0600 /etc/pvepilot.env
  pct exec "$CTID" -- systemctl enable --now pvepilot
  msg_ok "Started pvepilot with ENV_FILE"
else
  msg_ok "pvepilot is installed. Edit /etc/pvepilot.env in the container, then systemctl start pvepilot"
fi

msg_ok "Completed Successfully!"
echo -e "${INFO:-}${YW:-}MCP endpoint inside the CT: http://127.0.0.1:8000/mcp${CL:-}"
