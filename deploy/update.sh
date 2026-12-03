#!/usr/bin/env bash
# Pull the latest code and restart PaperTrail. Data in /var/lib/papertrail is never touched.
#   cd ~/papertrail && sudo bash deploy/update.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run as root: sudo bash deploy/update.sh"; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP=/opt/papertrail

if [ -d "$SRC/.git" ]; then
  sudo -u "$(stat -c %U "$SRC")" git -C "$SRC" pull --ff-only
fi
rsync -a --delete --exclude .git --exclude .venv --exclude var --exclude frontend/node_modules --exclude .env \
  "$SRC/" "$APP/"
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
sudo -u papertrail env PYTHONPATH="$APP/backend" PAPERTRAIL_VAR=/var/lib/papertrail \
  "$APP/.venv/bin/python" -m app.cli backup >/dev/null && echo "Database backed up to /var/lib/papertrail/backups"
systemctl restart papertrail
for _ in $(seq 1 30); do curl -fs http://127.0.0.1:8000/api/health >/dev/null && break; sleep 1; done
curl -fs http://127.0.0.1:8000/api/health && echo && echo "Updated."
