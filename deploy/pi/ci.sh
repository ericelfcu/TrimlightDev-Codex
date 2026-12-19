#!/bin/sh
set -eu
test "$(uname -m)" = aarch64
python3 --version
cat /etc/debian_version
/usr/lib/systemd/systemd --version
caddy version
# Never use the runner's system manager. This container has no external network.
printf '#!/bin/sh\nexit 0\n' >/usr/local/sbin/systemctl
chmod 755 /usr/local/sbin/systemctl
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
