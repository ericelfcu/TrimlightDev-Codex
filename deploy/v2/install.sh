#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
target=/opt/trimlight-v2
[ "$(id -u)" = 0 ] && [ ! -e "$target" ] && [ ! -e /var/lib/trimlight-v2 ] && [ ! -e /etc/systemd/system/trimlight-v2.service ] || exit 1
umask 022
useradd --system --home-dir /var/lib/trimlight-v2 --shell /usr/sbin/nologin trimlight-v2
install -d "$target"
install -d "$target/v2/static"
install -m 0644 v2/*.py "$target/v2/"
install -m 0644 v2/static/home.css v2/static/index.html v2/static/home.js v2/static/settings.js v2/static/designer.js v2/static/schedules.js v2/static/schedules.css "$target/v2/static/"
install -m 0644 trimlight_automation.py trimlight_companion.py trimlight_edge.py trimlight_library.py \
  trimlight_offline.py trimlight_safety.py trimlight_simulator.py trimlight_storage.py trimlight_week.py center_backup.py "$target/"
python3 -m venv "$target/env"
"$target/env/bin/pip" install -r requirements-companion.txt
install -m 0644 deploy/v2/trimlight-v2.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now trimlight-v2
