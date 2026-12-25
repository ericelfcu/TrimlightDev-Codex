#!/bin/sh
# Run from a verified package on the dedicated host.
set -eu
PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 022
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] || { echo 'Requires sudo on aarch64.'; exit 1; }
cd "$(dirname "$0")/../.."
sha256sum --quiet -c MANIFEST.sha256
/usr/bin/python3 -I -c 'import sys; assert sys.version_info[:2]==(3,13)'
test -x /usr/bin/caddy
test -x /usr/bin/systemd-creds
version=$(cat VERSION)
printf '%s\n' "$version" | grep -Eq '^[0-9a-f]{40}$'
base=/opt/trimlight-v2
dest=$base/releases/$version
conf=/etc/trimlight-v2
data=/var/lib/trimlight-v2
exec 8>/run/trimlight-install.lock
flock -n 8
if [ ! -f "$conf/managed" ]; then
    for f in "$base" "$data" "$conf" /var/lib/trimlight-tls /etc/credstore.encrypted/trimlight-v2 /usr/local/sbin/trimlight /etc/systemd/system/trimlight-v2.service; do
        [ ! -e "$f" ] || { echo "Existing unmanaged path: $f. Stop."; exit 1; }
    done
    for u in trimlight-v2 trimlight-tls; do
        if id "$u" >/dev/null 2>&1; then echo "Account $u already exists"; exit 1; fi
    done
    install -d -m0700 "$conf"
    touch "$conf/managed"
fi
for u in trimlight-v2 trimlight-tls; do
    id "$u" >/dev/null 2>&1 || useradd --system --user-group --home-dir "/var/lib/$u" --shell /usr/sbin/nologin "$u"
    install -d -m0700 -o "$u" -g "$u" "/var/lib/$u"
done
install -d -m0755 "$base/releases"
if [ ! -e "$dest" ]; then
    stage=$(mktemp -d "$base/releases/.staging.XXXXXXXX")
    chmod 755 "$stage"
    while read -r checksum file; do
        install -D -m0644 "$file" "$stage/$file"
    done < MANIFEST.sha256
    install -m0644 MANIFEST.sha256 "$stage/"
    (cd "$stage"; sha256sum --quiet -c MANIFEST.sha256)
    mv -T "$stage" "$dest"
fi
(cd "$dest"; sha256sum --quiet -c MANIFEST.sha256)
if [ ! -f "$dest/.installed" ]; then
    /usr/bin/python3 -I -m venv "$dest/env"
    "$dest/env/bin/python" -I -m pip --isolated install --no-index --no-cache-dir --no-deps "$dest"/wheels/*.whl
    "$dest/env/bin/python" -I -m pip check
    touch "$dest/.installed"
fi
cd "$dest"
if [ -L "$base/current" ] && [ "$(readlink "$base/current")" = "$dest" ]; then
    echo "Already installed: $version"
    exit 0
fi
as_app() {
    (cd "$1"; shift; runuser -u trimlight-v2 -- env -i PATH="$PATH" ./env/bin/python -E -s -B -m v2.pi "$@")
}
exec 9>/run/trimlight-admin.lock
flock -n 9
name=trimlight.local
resume=observe
if [ -L "$base/current" ]; then
    name=$(sed -n 's|^V2_ORIGIN=https://||p' "$conf/runtime")
    if [ -e "$data/edge" ]; then as_app "$dest" upgrade-check; fi
    if grep -qx MODE=control "$conf/runtime" && systemctl is-active --quiet trimlight-v2.service &&
        as_app "$dest" authorized; then resume=control; fi
    systemctl disable --now trimlight-https.service trimlight-v2.service
    systemctl stop trimlight-backup.timer trimlight-backup.service
    if [ -e "$data/edge" ]; then
        as_app "$base/current" backup upgrade
        as_app "$dest" check
    fi
fi
if [ ! -s "$conf/proxy" ]; then
    (umask 077; /usr/bin/python3 -I -c 'import secrets; print(secrets.token_hex(32))' > "$conf/proxy")
fi
if [ ! -e "$conf/retention" ]; then echo KEEP=14 > "$conf/retention"; fi
install -m0644 deploy/pi/*.service deploy/pi/*.timer /etc/systemd/system/
install -m0755 deploy/pi/trimlight /usr/local/sbin/trimlight
ln -s "$dest" "$base/current.new.$$"
mv -Tf "$base/current.new.$$" "$base/current"
exec 9>&-
/usr/local/sbin/trimlight configure-install "$name" "$resume"
systemctl daemon-reload
systemctl enable --now trimlight-access.timer
if [ -e "$data/edge" ]; then systemctl enable --now trimlight-backup.timer; fi
if [ "$resume" = control ] && grep -qx MODE=control "$conf/runtime"; then
    systemctl enable --now trimlight-v2.service trimlight-https.service
    echo "Installed $version. Approved Pi resumed. Check sudo trimlight health."
    exit 0
fi
echo "Installed $version. Services stopped. Start observation explicitly after migration and enrollment."
