#!/usr/bin/env bash
# PaperTrail on one Ubuntu 24.04 server (tested for AWS EC2), with HTTPS.
#
#   git clone https://github.com/<you>/papertrail.git && cd papertrail
#   sudo bash deploy/ec2-setup.sh                      # HTTPS on <public-ip>.sslip.io
#   sudo DOMAIN=ap.example.com bash deploy/ec2-setup.sh # or your own domain (point its A record here first)
#
# What it does: installs Python, Tesseract and Caddy; copies the app to /opt/papertrail; keeps all data
# (database, uploads, page images, AI cache, saved policy edits) in /var/lib/papertrail; runs the app as a
# systemd service on 127.0.0.1:8000; and puts Caddy in front for automatic HTTPS. Safe to run again.
#
# Options (environment variables):
#   DOMAIN=...                 hostname for HTTPS (default: <public-ip>.sslip.io)
#   NO_CADDY=1                 skip Caddy; the app listens on 0.0.0.0:8000 over plain HTTP instead
#   ANTHROPIC_API_KEY=...      optional, enables the AI reader (GEMINI_API_KEY works too)
#   LLM_MAX_CALLS_PER_DAY=200  cap on paid AI reads per day for a public demo (default 200)
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run as root: sudo bash deploy/ec2-setup.sh"; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP=/opt/papertrail
DATA=/var/lib/papertrail
ENV_FILE=/etc/papertrail.env
SVC=papertrail

echo "==> System packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3 python3-venv python3-pip tesseract-ocr git curl rsync sqlite3

# A small instance (1 GB) can run out of memory while pip builds wheels; a swap file avoids that.
if [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 2500000 ] && ! swapon --show | grep -q /swapfile; then
  echo "==> Adding a 2 GB swap file"
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> App user, code and data folder"
id -u papertrail >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin papertrail
mkdir -p "$APP" "$DATA"
if [ "$SRC" != "$APP" ]; then
  rsync -a --delete --exclude .git --exclude .venv --exclude var --exclude frontend/node_modules --exclude .env \
    "$SRC/" "$APP/"
fi
chown -R papertrail:papertrail "$DATA"

echo "==> Python environment"
[ -x "$APP/.venv/bin/python" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --upgrade pip
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"

echo "==> Settings in $ENV_FILE"
if [ ! -f "$ENV_FILE" ]; then
  cat > "$ENV_FILE" <<EOF
# PaperTrail settings. Edit, then: sudo systemctl restart $SVC
PAPERTRAIL_VAR=$DATA
READER=auto
ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-}
GEMINI_API_KEY=${GEMINI_API_KEY:-}
LLM_MAX_CALLS_PER_DAY=${LLM_MAX_CALLS_PER_DAY:-200}
MAX_UPLOAD_FILES=10
MAX_UPLOAD_MB=15
MAX_UPLOAD_PAGES=5
EOF
  chmod 640 "$ENV_FILE" && chgrp papertrail "$ENV_FILE"
fi

HOST=127.0.0.1
[ "${NO_CADDY:-0}" = "1" ] && HOST=0.0.0.0

echo "==> systemd service"
cat > /etc/systemd/system/$SVC.service <<EOF
[Unit]
Description=PaperTrail AP invoice agent
After=network-online.target
Wants=network-online.target

[Service]
User=papertrail
Group=papertrail
WorkingDirectory=$APP
Environment=PYTHONPATH=backend PYTHONUNBUFFERED=1 PYTHONWARNINGS=ignore
EnvironmentFile=$ENV_FILE
# One process on purpose: a single worker thread owns every write, which keeps the PO ledger consistent.
ExecStart=$APP/.venv/bin/python -m uvicorn app.server:app --host $HOST --port 8000 --proxy-headers
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$DATA

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now $SVC
systemctl restart $SVC

if [ "${NO_CADDY:-0}" = "1" ]; then
  IP=$(curl -fs --max-time 3 https://checkip.amazonaws.com || hostname -I | awk '{print $1}')
  echo; echo "PaperTrail is running at http://$IP:8000  (open port 8000 in the security group)"
  exit 0
fi

echo "==> Caddy (automatic HTTPS)"
if ! command -v caddy >/dev/null; then
  apt-get install -y -q debian-keyring debian-archive-keyring apt-transport-https gnupg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q && apt-get install -y -q caddy
fi

if [ -z "${DOMAIN:-}" ]; then
  # Public IPv4 from the EC2 metadata service (IMDSv2), falling back to an external lookup.
  TOKEN=$(curl -fs -X PUT --max-time 2 http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 60" || true)
  IP=$(curl -fs --max-time 2 -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4 || true)
  [ -n "$IP" ] || IP=$(curl -fs --max-time 3 https://checkip.amazonaws.com)
  DOMAIN="${IP//./-}.sslip.io"
fi

cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
    encode gzip
    reverse_proxy 127.0.0.1:8000
}
EOF
systemctl reload caddy || systemctl restart caddy

echo "==> Waiting for the app"
for _ in $(seq 1 60); do curl -fs http://127.0.0.1:8000/api/health >/dev/null && break; sleep 2; done
curl -fs http://127.0.0.1:8000/api/health && echo

echo
echo "PaperTrail is live at:  https://$DOMAIN"
echo "(the first HTTPS request can take ~30 s while the certificate is issued)"
echo "Data:      $DATA          Settings: $ENV_FILE"
echo "Logs:      journalctl -u $SVC -f      Update: sudo bash deploy/update.sh"
