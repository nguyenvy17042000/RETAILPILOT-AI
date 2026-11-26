#!/usr/bin/env bash
# Bootstrap Ubuntu 22.04/24.04 EC2 instance for RetailPilot AI (Docker + Compose + Swap + UFW).
set -euo pipefail

if [ "${EUID}" -ne 0 ]; then
  echo "[bootstrap] ERROR: Please run as root (e.g., sudo bash deploy/ec2_bootstrap.sh)." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive

echo "[bootstrap] 1/5 Checking swap (prevents OOM during Vite Docker build on 2GB RAM instances)..."
if ! swapon --show | grep -q .; then
  if [ ! -f /swapfile ]; then
    fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048
    chmod 600 /swapfile
    mkswap /swapfile
  fi
  swapon /swapfile
  if ! grep -q '^/swapfile ' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' >> /etc/fstab
  fi
  echo "[bootstrap] 2GB swap enabled."
else
  echo "[bootstrap] Swap already active."
fi

echo "[bootstrap] 2/5 Installing Docker Engine and Compose plugin if missing..."
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  apt-get update
  apt-get install -y ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc

  . /etc/os-release
  ARCH="$(dpkg --print-architecture)"
  CODENAME="${VERSION_CODENAME:-noble}"
  echo "deb [arch=${ARCH} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list

  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
else
  echo "[bootstrap] Docker and Compose plugin already installed."
fi

echo "[bootstrap] 3/5 Configuring ubuntu user Docker access..."
TARGET_USER="ubuntu"
if id "${TARGET_USER}" >/dev/null 2>&1; then
  usermod -aG docker "${TARGET_USER}" || true
fi

echo "[bootstrap] 4/5 Configuring UFW firewall (22/tcp, 80/tcp, 443/tcp)..."
if command -v ufw >/dev/null 2>&1; then
  ufw allow 22/tcp
  ufw allow 80/tcp
  ufw allow 443/tcp
  ufw --force enable
else
  echo "[bootstrap] UFW not installed; skipping local firewall setup (ensure AWS Security Group restricts ports)."
fi

echo "[bootstrap] 5/5 Preparing /opt/retailpilot..."
mkdir -p /opt/retailpilot
if id "${TARGET_USER}" >/dev/null 2>&1; then
  chown -R "${TARGET_USER}:${TARGET_USER}" /opt/retailpilot
fi

echo "[bootstrap] Bootstrap completed successfully."
