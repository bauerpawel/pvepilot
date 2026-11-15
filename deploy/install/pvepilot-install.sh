#!/usr/bin/env bash
# Runs inside the Debian 13 container. Fetches a pvepilot archive and calls
# deploy/install-lxc.sh. Does not install Docker and does not take secrets
# on the command line.

set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "pvepilot: run the install as root" >&2
  exit 1
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
archive="$tmp/pvepilot.tar.gz"

if ! curl -fsSL -o "$archive" "https://github.com/bauerpawel/pvepilot/releases/latest/download/pvepilot-source.tar.gz"; then
  # No published release yet. The default-branch archive is the fallback so
  # the helper can create a container before the first tag.
  curl -fsSL -o "$archive" "https://github.com/bauerpawel/pvepilot/archive/refs/heads/main.tar.gz"
fi

tar -xzf "$archive" -C "$tmp"
if [[ -f "$tmp/deploy/install-lxc.sh" ]]; then
  source_dir="$tmp"
else
  source_dir="$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
fi
if [[ ! -f "$source_dir/deploy/install-lxc.sh" ]]; then
  echo "pvepilot: the archive has no deploy/install-lxc.sh" >&2
  exit 1
fi
bash "$source_dir/deploy/install-lxc.sh" --source "$source_dir"
