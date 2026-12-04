#!/usr/bin/env bash
# Fresh r6g.large only. Follow Docker's official Ubuntu apt-repository installation.
set -euo pipefail
if [[ ! -f /etc/os-release ]] || [[ "$(uname -m)" != aarch64 ]]; then
  echo "Run this on the Ubuntu ARM64 EC2 host." >&2
  exit 1
fi
# shellcheck source=/dev/null
source /etc/os-release
if [[ "$ID" != ubuntu || "$VERSION_ID" != 24.04 ]]; then
  echo "This bootstrap targets Ubuntu 24.04 LTS." >&2
  exit 1
fi
if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo on the new EC2 host." >&2
  exit 1
fi
apt-get update
apt-get install -y ca-certificates curl git make python3 rsync
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: arm64
Signed-By: /etc/apt/keyrings/docker.asc
EOF
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
if [[ -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]]; then
  usermod -aG docker "$SUDO_USER"
fi
docker version --format '{{.Server.Version}}'
docker compose version
echo "Docker installed. Reconnect over SSH to apply docker-group membership."
