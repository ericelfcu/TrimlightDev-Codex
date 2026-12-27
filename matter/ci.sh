#!/bin/sh
set -eu
[ "$(uname -m)" = aarch64 ]
cd "$(dirname "$0")"
rev=$(git rev-parse HEAD)
npm ci --ignore-scripts --no-audit --no-fund
node --check service.mjs
sh -n install.sh
timeout 120 node test.mjs
work=$(mktemp -d)
pkg=trimlight-matter-$(printf %.12s "$rev")
mkdir "$work/$pkg"
cp -R node_modules install.sh bridge.mjs service.mjs trimlight-matter.service socket.conf package*.json ../MATTER.md "$work/$pkg/"
echo "$rev" > "$work/$pkg/RELEASE"
mkdir -p ../pi-output
tar -czf "../pi-output/$pkg.tar.gz" -C "$work" "$pkg"
cd ../pi-output
sha256sum "$pkg.tar.gz" > "$pkg.tar.gz.sha256"
echo "::notice::$(cat "$pkg.tar.gz.sha256")"
