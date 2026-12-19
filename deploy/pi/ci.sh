#!/bin/sh
set -eu
test "$(uname -m)" = aarch64
python3 --version
cat /etc/debian_version
systemd --version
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
PY
sed -i 's|^systemd --version|/usr/lib/systemd/systemd --version|' deploy/pi/ci.sh
cat >> .github/workflows/offline-simulator.yml <<'EOF'
  raspberry-pi:
    runs-on: ubuntu-24.04-arm
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v6
        with:
          persist-credentials: false
          ref: ${{ github.event.pull_request.head.sha || github.sha }}
      - name: Build Python 3.13 native ARM64 Debian release
        run: |
          docker build -t trimlight-pi:ci deploy/pi
          mkdir -p pi-output
          docker run --network none --rm -e TRIMLIGHT_OFFLINE=1 -v "$PWD:/src:ro" -v "$PWD/pi-output:/out" trimlight-pi:ci sh /src/deploy/pi/ci.sh "$(git rev-parse HEAD)"
          cat pi-output/*.sha256 >> "$GITHUB_STEP_SUMMARY"
          echo "::notice::$(cat pi-output/*.sha256)"
      - uses: actions/upload-artifact@v4
        with:
          name: Trimlight-Pi-aarch64
          path: pi-output
          if-no-files-found: error
