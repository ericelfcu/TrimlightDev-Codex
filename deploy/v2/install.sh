#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
target=/opt/trimlight-v2
[ "$(id -u)" = 0 ] && [ ! -e "$target" ] && [ ! -e /var/lib/trimlight-v2 ] || exit 1
umask 022
useradd --system --home-dir /var/lib/trimlight-v2 --shell /usr/sbin/nologin trimlight-v2
install -d "$target"
cp -R v2 "$target/"
cp trimlight_*.py center_backup.py control_center.py "$target/"
python3 -m venv "$target/env"
"$target/env/bin/pip" install -r requirements-companion.txt
install -m 0644 deploy/v2/trimlight-v2.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now trimlight-v2
