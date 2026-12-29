#!/bin/bash
# Prepares a new Ubuntu 24.04 server for RoadLens. Safe to run again. As root:
#
#   apt-get update && apt-get install -y git
#   git clone https://github.com/vranasinghe/Road_Lense_AI.git /home/roadlens/roadlens
#   bash /home/roadlens/roadlens/infrastructure/server-setup.sh ["PUBLIC KEY OF THE GITHUB WORKFLOW"]
#
# It turns off SSH passwords, so it refuses to start until a key for root works.
set -euo pipefail
deploy_key=${1:-}
home=/home/roadlens
source=$(cd "$(dirname "$0")/.." && pwd)
[ "$(id -u)" = 0 ] || { echo "Run this as root" >&2; exit 1; }
# shellcheck source=/dev/null
. /etc/os-release
[ "$ID $VERSION_ID" = "ubuntu 24.04" ] || { echo "Tested on Ubuntu 24.04 only" >&2; exit 1; }
[ "$source" = "$home/roadlens" ] || { echo "Clone RoadLens to $home/roadlens first" >&2; exit 1; }
grep -qE '^(ssh|ecdsa|sk)-' /root/.ssh/authorized_keys 2>/dev/null ||
  { echo "Add your SSH key to /root/.ssh/authorized_keys first, or you would lock yourself out" >&2; exit 1; }
[ -z "$deploy_key" ] || [[ "$deploy_key" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [^\"]*)?$ ]] ||
  { echo "The key of the workflow must be a public ssh-ed25519 key" >&2; exit 1; }

echo "== Security updates, now and every day"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get full-upgrade -yq
apt-get install -yq --no-install-recommends \
  age ca-certificates curl git iproute2 openssh-server python3 rclone ufw unattended-upgrades
cat >/etc/apt/apt.conf.d/52roadlens <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "21:30";
CONF

echo "== Docker, from Docker's own packages"
install -d -m 755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
  >/etc/apt/sources.list.d/docker.list
apt-get update -q
apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
if [ ! -e /etc/docker/daemon.json ]; then
  install -d /etc/docker
  echo '{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }' \
    >/etc/docker/daemon.json
  systemctl restart docker
fi

echo "== The account that runs RoadLens"
# Whoever may use Docker can become root. So this account has no password, and its only key can do
# nothing but deploy.
id roadlens >/dev/null 2>&1 || useradd --home-dir "$home" --shell /bin/bash roadlens
usermod --append --groups docker roadlens
passwd --lock roadlens >/dev/null
chown -R roadlens:roadlens "$home"
chmod 750 "$home"
if [ -n "$deploy_key" ]; then
  # Owned by root, so that the account cannot free its own key.
  install -d -m 755 /etc/ssh/keys
  echo "restrict,command=\"$home/roadlens/infrastructure/ssh-deploy.sh\" $deploy_key" >/etc/ssh/keys/roadlens
  chmod 644 /etc/ssh/keys/roadlens
fi

echo "== SSH: keys only"
cat >/etc/ssh/sshd_config.d/10-roadlens.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
MaxAuthTries 3
LoginGraceTime 20
X11Forwarding no
AllowAgentForwarding no
AllowTcpForwarding no
AllowUsers root roadlens
Match User roadlens
  AuthorizedKeysFile /etc/ssh/keys/roadlens
CONF
install -d -m 755 /run/sshd
sshd -t
systemctl reload-or-restart ssh

echo "== Firewall: SSH, HTTP and HTTPS"
# Docker opens the ports of containers by itself, past this firewall. docker-compose.production.yml
# opens 80 and 443 and no others. Use the host's own firewall as well.
ufw default deny incoming
ufw default allow outgoing
ufw limit 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "== Logs and regular jobs"
install -d /etc/systemd/journald.conf.d
printf '[Journal]\nSystemMaxUse=200M\nMaxRetentionSec=14day\n' >/etc/systemd/journald.conf.d/roadlens.conf
systemctl restart systemd-journald
if [ ! -e /etc/roadlens.env ]; then
  install -m 600 "$source/infrastructure/operations.env.example" /etc/roadlens.env
fi
install -m 644 "$source"/infrastructure/systemd/roadlens-* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now roadlens-backup.timer roadlens-deletions.timer roadlens-monitor.timer

echo "== Everything that listens. Expect SSH, and later 80 and 443. Turn off anything else"
ss -Hltn | awk '{print $4}' | sort -u
echo "Done. Next: docs/DEPLOYMENT.md, First deployment, step 4"
