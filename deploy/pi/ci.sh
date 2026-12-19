#!/bin/sh
set -eu
test "$(uname -m)" = aarch64
python3 --version
cat /etc/debian_version
/usr/lib/systemd/systemd --version
caddy version
# Never use the runner's system manager. This container has no external network.
printf '#!/bin/sh\nexit 0\n' >/usr/bin/systemctl
chmod 755 /usr/bin/systemctl
cd /src
python3 -B deploy/pi/package.py "$1" /wheels /out
cd /out
sha256sum -c *.sha256
cd /tmp
tar xzf /out/*.tar.gz
cd trimlight-pi-*
sh deploy/pi/install.sh
sh deploy/pi/install.sh
cd /opt/trimlight-v2/current
systemd-analyze verify /etc/systemd/system/trimlight-*.service /etc/systemd/system/trimlight-backup.timer
printf 'synthetic' | systemd-creds encrypt --with-key=host --name=edge - /tmp/fixture.cred
test "$(systemd-creds decrypt --name=edge /tmp/fixture.cred -)" = synthetic
python3 /src/deploy/pi/ci_proxy.py
export PYTHONPATH=/src
env/bin/python -B -m unittest -v test_v2_pi test_v2_engine test_v2_schedule
env/bin/python -B - <<'PY'
from test_v2_pi import ApplianceTests
from v2 import archives
from pathlib import Path
t=ApplianceTests()
t.setUp()
archives.write_archive(Path('/tmp/synthetic.json'),t.s,False)
PY
/usr/local/sbin/trimlight import </tmp/synthetic.json
/usr/local/sbin/trimlight check
/usr/local/sbin/trimlight backup
/usr/local/sbin/trimlight restore-test </tmp/synthetic.json
test "$(stat -c %U:%a /var/lib/trimlight-v2/edge)" = trimlight-v2:700
test "$(stat -c %U:%a /etc/trimlight-v2/proxy)" = root:600
# A second synthetic version of the same compatible schema and a rollback.
unset PYTHONPATH
mkdir /tmp/alt
python3 /src/deploy/pi/package.py 0123456789012345678901234567890123456789 /wheels /tmp/alt
(cd /tmp/alt && tar xzf ./*.tar.gz && cd trimlight-pi-*/ && sh deploy/pi/install.sh)
test "$(readlink /opt/trimlight-v2/current)" = /opt/trimlight-v2/releases/0123456789012345678901234567890123456789
cd /tmp/trimlight-pi-*
sh deploy/pi/install.sh
test "$(readlink /opt/trimlight-v2/current)" = "/opt/trimlight-v2/releases/$1"
test "$(find /var/lib/trimlight-v2/snapshots -name 'upgrade-*.json' | wc -l)" = 2
grep -qx MODE=observe /etc/trimlight-v2/runtime
/usr/local/sbin/trimlight check
