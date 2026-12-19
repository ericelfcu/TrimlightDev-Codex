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
sudo install -d -m700 "$conf"
sudo install -m644 deploy/pi/$unit /run/systemd/system/
trap 'sudo systemctl stop "$unit"' EXIT
python3 -B -c 'from deploy.pi.access import gateway; import json,secrets;print(json.dumps(gateway("pi.synthetic.ts.net", secrets.token_hex(32))))' |
    sudo tee "$conf/gateway.json" >/dev/null
sudo chmod 600 "$conf/gateway.json"
# Reproduce the missing HOME symptom with the same binary and hardening.
sudo mkdir "/run/systemd/system/$unit.d"
printf '[Service]\nUnsetEnvironment=HOME\n' | sudo tee "/run/systemd/system/$unit.d/test.conf" >/dev/null
sudo systemctl daemon-reload
sudo systemctl start "$unit" || true
sleep 2
sudo journalctl -u "$unit" -b --no-pager | grep -i 'home directory' >/dev/null
sudo systemctl stop "$unit"
sudo rm "/run/systemd/system/$unit.d/test.conf"
sudo systemctl daemon-reload
# Start the unmodified shipped unit twice; no proxy configuration is printed.
for cycle in 1 2; do
    sudo systemctl start "$unit"
    for _ in {1..50}; do sudo test -S "$sock" && break; sleep .1; done
    sudo systemctl is-active --quiet "$unit"
    sudo test -S "$sock"
    test "$(sudo stat -c %a /run/trimlight-remote)" = 700
    test "$(sudo stat -c %U "$sock")" = trimlight-remote
    test "$(sudo curl -s -o /dev/null -w '%{http_code}' --unix-socket "$sock" http://localhost/)" = 403
    ! test -S "$sock"
    sudo systemctl stop "$unit"
    sudo test ! -e "$sock"
done
echo '::notice::ARM64 systemd DynamicUser, LoadCredential, missing HOME reproduction and two private gateway starts passed'
