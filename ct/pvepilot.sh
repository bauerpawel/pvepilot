#!/usr/bin/env bash
# Create a Debian 13 LXC on a Proxmox VE host and install pvepilot in it.
# Styled like the Proxmox community-scripts CT helpers (banner, defaults, update_script)
# and self-contained in this repository: it does not download their build.func.
#
#   bash ct/pvepilot.sh                 # on the Proxmox host, as root
#   bash ct/pvepilot.sh update          # inside the container, as root
#
# Optional environment: CTID, PVEPILOT_BRIDGE, PVEPILOT_STORAGE, PVEPILOT_DISK,
# PVEPILOT_CORES, PVEPILOT_MEMORY, PVEPILOT_TEMPLATE_STORAGE, PVEPILOT_HOSTNAME.

set -euo pipefail

APP="pvepilot"
var_tags="${var_tags:-mcp;proxmox}"
var_cpu="${var_cpu:-${PVEPILOT_CORES:-1}}"
var_ram="${var_ram:-${PVEPILOT_MEMORY:-512}}"
var_disk="${var_disk:-${PVEPILOT_DISK:-4}}"
var_os="${var_os:-debian}"
var_version="${var_version:-13}"
var_unprivileged="${var_unprivileged:-1}"
var_hostname="${var_hostname:-${PVEPILOT_HOSTNAME:-pvepilot}}"
var_bridge="${var_bridge:-${PVEPILOT_BRIDGE:-vmbr0}}"
var_storage="${var_storage:-${PVEPILOT_STORAGE:-local-lvm}}"
var_template_storage="${var_template_storage:-${PVEPILOT_TEMPLATE_STORAGE:-local}}"

YW=""
GN=""
RD=""
CL=""
if [[ -t 1 ]]; then
  YW="$(tput setaf 3 2>/dev/null || true)"
  GN="$(tput setaf 2 2>/dev/null || true)"
  RD="$(tput setaf 1 2>/dev/null || true)"
  CL="$(tput sgr0 2>/dev/null || true)"
fi

msg_info() { echo -e "${YW}==> ${1}${CL}"; }
msg_ok() { echo -e "${GN} ok ${1}${CL}"; }
msg_error() { echo -e "${RD}err ${1}${CL}" >&2; }

header_info() {
  echo -e "${GN}${APP}${CL} — MCP server for Proxmox VE"
  echo "    os=${var_os} ${var_version}  cpu=${var_cpu}  ram=${var_ram}MiB  disk=${var_disk}G  unprivileged=${var_unprivileged}"
  echo "    tags=${var_tags}"
}

update_script() {
  header_info
  if [[ ! -x /opt/pvepilot/bin/pvepilot ]]; then
    msg_error "No ${APP} installation found in /opt/pvepilot."
    exit 1
  fi
  local source_dir
  source_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  if [[ ! -f "${source_dir}/pyproject.toml" ]]; then
    msg_info "Cloning https://github.com/bauerpawel/pvepilot"
    source_dir="/tmp/pvepilot-src"
    rm -rf "$source_dir"
    apt-get update
    apt-get install -y --no-install-recommends ca-certificates git
    git clone --depth 1 https://github.com/bauerpawel/pvepilot.git "$source_dir"
  fi
  msg_info "Updating ${APP}"
  bash "${source_dir}/install/pvepilot-install.sh" --source "$source_dir"
  if systemctl is-active --quiet pvepilot; then
    systemctl restart pvepilot
  fi
  msg_ok "Updated ${APP}"
}

require_root() {
  if [[ "$(id -u)" -ne 0 ]]; then
    msg_error "Run this helper as root."
    exit 1
  fi
}

next_ctid() {
  if [[ -n "${CTID:-}" ]]; then
    echo "$CTID"
    return
  fi
  if command -v pvesh >/dev/null 2>&1; then
    pvesh get /cluster/nextid
    return
  fi
  local used next
  used="$(pct list | awk 'NR > 1 {print $1}' | sort -n | tail -1)"
  next=$(( ${used:-99} + 1 ))
  echo "$next"
}

debian_template() {
  local storage="$var_template_storage"
  local existing
  existing="$(pveam list "$storage" 2>/dev/null | awk '/debian-13-standard/ {print $1; exit}')"
  if [[ -n "$existing" ]]; then
    echo "$existing"
    return
  fi
  msg_info "Downloading a Debian 13 template onto storage ${storage}"
  pveam update >/dev/null
  local name
  name="$(pveam available --section system | awk '/debian-13-standard/ {print $2; exit}')"
  if [[ -z "$name" ]]; then
    msg_error "No debian-13-standard template is listed. Download one with pveam, then rerun."
    exit 1
  fi
  pveam download "$storage" "$name"
  pveam list "$storage" | awk '/debian-13-standard/ {print $1; exit}'
}

create_container() {
  local ctid template password
  ctid="$(next_ctid)"
  if pct status "$ctid" >/dev/null 2>&1; then
    msg_error "Container ${ctid} already exists. Set CTID to a free id."
    exit 1
  fi
  template="$(debian_template)"
  password="$(openssl rand -base64 18)"
  msg_info "Creating unprivileged Debian 13 container ${ctid} (${var_hostname})"
  pct create "$ctid" "$template" \
    --hostname "$var_hostname" \
    --cores "$var_cpu" \
    --memory "$var_ram" \
    --swap 512 \
    --rootfs "${var_storage}:${var_disk}" \
    --net0 "name=eth0,bridge=${var_bridge},ip=dhcp,type=veth" \
    --unprivileged "$var_unprivileged" \
    --ostype debian \
    --password "$password" \
    --onboot 1 \
    --start 0
  msg_ok "Container ${ctid} created"
  echo "root password for CT ${ctid}: ${password}"

  msg_info "Starting container ${ctid}"
  pct start "$ctid"
  local attempt
  for attempt in $(seq 1 30); do
    if pct exec "$ctid" -- true >/dev/null 2>&1; then
      break
    fi
    sleep 2
    if [[ "$attempt" -eq 30 ]]; then
      msg_error "Container ${ctid} did not become ready."
      exit 1
    fi
  done

  local repo
  repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  msg_info "Installing ${APP} inside CT ${ctid}"
  pct exec "$ctid" -- mkdir -p /tmp/pvepilot-src
  tar -C "$repo" --exclude .git --exclude .venv -cf - . | pct exec "$ctid" -- tar -C /tmp/pvepilot-src -xf -
  pct exec "$ctid" -- bash /tmp/pvepilot-src/install/pvepilot-install.sh --source /tmp/pvepilot-src
  msg_ok "pvepilot is installed in CT ${ctid}"
  echo "Next: pct enter ${ctid}"
  echo "      edit /etc/pvepilot/pvepilot.env"
  echo "      systemctl restart pvepilot"
  echo "From the host, after you publish the port yourself, the MCP URL is http://127.0.0.1:8000/mcp inside the CT."
}

main() {
  require_root
  header_info
  if [[ "${1:-}" == "update" ]]; then
    if command -v pct >/dev/null 2>&1; then
      msg_error "update runs inside the container. On the Proxmox host, enter the CT first."
      exit 1
    fi
    update_script
    exit 0
  fi
  if ! command -v pct >/dev/null 2>&1 || ! command -v pveversion >/dev/null 2>&1; then
    msg_error "This helper runs on a Proxmox VE host. Inside an existing Debian 13 CT, run install/pvepilot-install.sh."
    exit 1
  fi
  create_container
}

main "$@"
