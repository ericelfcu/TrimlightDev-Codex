#!/bin/sh
# Optional, version-matched attachment to the already installed Pi service.
set -eu
PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 022
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] || exit 1
[ "$(basename "$(readlink -f /opt/trimlight-v2/current)")" = "$(cat RELEASE)" ] ||
    { echo 'Install the matching Control Center release first.'; exit 1; }
[ -f /opt/trimlight-v2/current/v2/matter.py ] || exit 1
/usr/bin/node -e 'const [a,b]=process.versions.node.split(".").map(Number);if(!(a===20&&b>=19||a===22&&b>=13||a===24))process.exit(1)' ||
    { echo 'Use a supported Debian Node.js version. See MATTER.md.'; exit 1; }
lan=${1:-}
case "$lan" in ''|*[!a-zA-Z0-9_-]*|lo|tailscale*|docker*|tun*|wg*) echo 'Specify one physical home LAN interface.'; exit 1;; esac
[ -e "/sys/class/net/$lan/device" ] || exit 1
ip -6 addr show dev "$lan" scope link | grep -q inet6 || { echo 'Enable LAN IPv6 before pairing.'; exit 1; }
prefix=$(ip -o -4 addr show dev "$lan" scope global | awk '{print $4}' |
    /usr/bin/python3 -c 'import ipaddress,sys
ip,=map(ipaddress.ip_interface,sys.stdin.read().split())
n=ip.network
if n.prefixlen<16 or not any(n.subnet_of(ipaddress.ip_network(x)) for x in ["10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"]): sys.exit("Select one private home LAN")
print(n)')
systemctl is-active --quiet trimlight-v2 || { echo 'Start authorized V2 first.'; exit 1; }
getent passwd trimlight-matter >/dev/null || useradd --system --user-group --home-dir /var/lib/trimlight-matter --shell /usr/sbin/nologin trimlight-matter
[ "$(id -gn trimlight-matter)" = trimlight-matter ] && [ "$(id -G trimlight-matter | wc -w)" -eq 1 ] || exit 1
base=/opt/trimlight-matter-$(cat RELEASE)
if [ ! -d "$base" ]; then
    stage=$(mktemp -d /opt/.matter.XXXXXXXX)
    cp -R node_modules bridge.mjs service.mjs package*.json "$stage/"
    chown -R root:root "$stage"
    chmod -R u=rwX,go=rX "$stage"
    mv -T "$stage" "$base"
fi
ln -sfnT "$base" /opt/trimlight-matter
install -d /etc/systemd/system/trimlight-v2.service.d
install -m0644 socket.conf /etc/systemd/system/trimlight-v2.service.d/matter.conf
sed -e "s/@LAN@/$lan/g" -e "s|@LAN4@|$prefix|g" trimlight-matter.service >/etc/systemd/system/trimlight-matter.service
systemctl daemon-reload
systemctl restart trimlight-v2
systemctl enable trimlight-matter
systemctl restart trimlight-matter
echo 'Open local administrator Settings > Matter. Verify service health before pairing.'
