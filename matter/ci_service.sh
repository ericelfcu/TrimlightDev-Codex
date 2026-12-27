#!/bin/bash
# Only on a disposable hosted runner. No real interface, fabric, enrollment or controller.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted &&
   $(uname -m) == aarch64 && $(cat /proc/1/comm) == systemd ]]
unit=trimlight-matter.service
for path in /opt/trimlight-matter /run/trimlight-ipc "/run/systemd/system/$unit" /var/lib/trimlight-matter; do
    test ! -e "$path"
done
sudo useradd --system --user-group --shell /usr/sbin/nologin trimlight-matter
sudo mkdir /opt/trimlight-matter
sudo cp -R matter/{service.mjs,bridge.mjs,node_modules} /opt/trimlight-matter/
sudo chmod -R go+rX /opt/trimlight-matter
sudo install -m755 "$(command -v node)" /opt/trimlight-matter/node
sed -e 's/@LAN@/lo/g' -e 's|@LAN4@|192.168.199.0/24|g' \
    -e 's|/usr/bin/node|/opt/trimlight-matter/node|' -e 's/ trimlight-v2.service//g' \
    matter/trimlight-matter.service | sudo tee "/run/systemd/system/$unit" >/dev/null
sudo systemctl daemon-reload
sudo systemd-analyze verify "/run/systemd/system/$unit"
trap 'sudo systemctl stop trimlight-matter' EXIT
sudo python3 - <<'PY'
import json,os,pwd,socket,struct,subprocess
uid=pwd.getpwnam("trimlight-matter").pw_uid
os.mkdir("/run/trimlight-ipc",0o711)
with socket.socket(socket.AF_UNIX) as listener:
    path="/run/trimlight-ipc/control.sock"
    listener.bind(path)
    os.chown(path,-1,pwd.getpwnam("trimlight-matter").pw_gid)
    os.chmod(path,0o660)
    listener.listen()
    listener.settimeout(40)
    previous=None
    for op in ("start","restart"):
        subprocess.run(["systemctl",op,"trimlight-matter"],check=True)
        with listener.accept()[0] as peer:
            peer.settimeout(5)
            pid,actual,_=struct.unpack("3i",peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            assert actual==uid and pid!=previous
            previous=pid
            assert json.loads(peer.makefile().readline())==dict(op="poll",fabrics=0)
            peer.sendall(b'{"enabled":false}\n')
PY
