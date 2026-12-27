#!/bin/bash
# Only on the disposable GitHub-hosted ARM VM, never in an installation.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted &&
   $(uname -m) == aarch64 && $(cat /proc/1/comm) == systemd ]]
unit=trimlight-remote.service
sock=/run/trimlight-remote/http.sock
conf=/etc/trimlight-v2
for path in "$conf" /usr/bin/caddy "/run/systemd/system/$unit" /run/trimlight-remote; do
    [[ ! -e "$path" ]]
done
container=$(docker create trimlight-pi:ci)
docker cp "$container:/usr/bin/caddy" "$RUNNER_TEMP/caddy"
docker rm "$container"
sudo install -m755 "$RUNNER_TEMP/caddy" /usr/bin/caddy
/usr/bin/caddy version
sudo install -d -m700 "$conf"
sudo install -m644 deploy/pi/$unit /run/systemd/system/
finish(){
    sudo systemctl stop "$unit"
    sudo journalctl -u "$unit" -b --no-pager -o cat | grep -Ei 'failed|home directory|error|execution|shared librar' | sed -E 's/[a-f0-9]{32,}/[redacted]/g' | tail -6 || true
}
trap finish EXIT
python3 -B -c 'from deploy.pi.access import gateway; import json,secrets;print(json.dumps(gateway("pi.synthetic.ts.net", secrets.token_hex(32))))' |
    sudo tee "$conf/gateway.json" >/dev/null
sudo chmod 600 "$conf/gateway.json"
# Simulate the observed missing HOME under PID 1. The preflight must
# prevent Caddy startup even on builds which fall back to a passwd entry.
sudo mkdir "/run/systemd/system/$unit.d"
printf '[Service]\nUnsetEnvironment=HOME\n' | sudo tee "/run/systemd/system/$unit.d/test.conf" >/dev/null
sudo systemctl daemon-reload
if sudo systemctl start "$unit"; then exit 1; fi
sudo test ! -S "$sock"
test "$(sudo systemctl show -p SubState --value "$unit")" = auto-restart
sudo systemctl stop "$unit"
sudo test -s "$conf/gateway.json"
test "$(sudo systemctl show -p ActiveState --value "$unit")" = inactive
echo "::notice::Missing HOME rejected before Caddy launch. Automatic restart cancelled before credential cleanup."
# Exercise systemd credential handling separately from the HOME failure.
printf '[Service]\nLoadCredential=probe:/etc/trimlight-v2/no-such-file\n' | sudo tee "/run/systemd/system/$unit.d/test.conf" >/dev/null
sudo systemctl daemon-reload
if sudo systemctl start "$unit"; then exit 1; fi
sudo test ! -S "$sock"
sudo systemctl show -p ExecStartPre,ExecMainStatus "$unit" | grep -E 'status=243|ExecMainStatus=243' >/dev/null
sudo systemctl stop "$unit"
sudo systemctl reset-failed "$unit" || true
echo '::notice::Real systemd missing credential 243 reproduced'
sudo rm "/run/systemd/system/$unit.d/test.conf"
sudo systemctl daemon-reload
# Start the unmodified shipped unit twice; no proxy configuration is printed.
for cycle in 1 2; do
    sudo systemctl start "$unit"
    for _ in {1..50}; do sudo test -S "$sock" && break; sleep .1; done
    sudo systemctl is-active --quiet "$unit"
    sudo test -S "$sock"
    pid=$(sudo systemctl show -p MainPID --value "$unit")
    sudo grep -zFxq HOME=/run/trimlight-remote "/proc/$pid/environ"
    test "$(sudo stat -c %a /run/trimlight-remote)" = 700
    test "$(sudo stat -c %U "$sock")" = trimlight-remote
    test "$(sudo curl -s -o /dev/null -w '%{http_code}' --unix-socket "$sock" http://localhost/)" = 403
    if test -S "$sock"; then exit 1; fi
    sudo systemctl stop "$unit"
    sudo test ! -e "$sock"
done
echo '::notice::ARM64 systemd DynamicUser, LoadCredential and two private gateway starts passed'
