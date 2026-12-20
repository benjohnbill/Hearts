#!/bin/bash
# Amazon Linux 2023: install Docker, Git and a pinned Compose plugin. Safe to rerun.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo 'run as root' >&2; exit 1; }
dnf install -y -q docker git openssl python3
systemctl enable --now docker
version=v5.8.1
digest=cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359
plugin=/usr/local/lib/docker/cli-plugins/docker-compose
if ! echo "$digest  $plugin" | sha256sum -c --status 2>/dev/null; then
  mkdir -p "${plugin%/*}"
  curl -fsSL -o "$plugin.new" "https://github.com/docker/compose/releases/download/$version/docker-compose-linux-x86_64"
  echo "$digest  $plugin.new" | sha256sum -c --quiet
  chmod 755 "$plugin.new"
  mv "$plugin.new" "$plugin"
fi
docker compose version
