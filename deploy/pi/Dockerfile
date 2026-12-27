FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-venv python3-pip systemd systemd-sysv caddy curl ca-certificates openssl passwd util-linux && rm -rf /var/lib/apt/lists/*
RUN python3 -m pip download --only-binary=:all: -d /wheels 'Flask>=3.1,<4' 'waitress>=3.0.2,<4' 'tzdata>=2024.1'
# Intercept service commands only in this disposable test image, never on a host.
RUN printf '#!/bin/sh\necho "isolated CI stub"\n' >/usr/bin/systemctl && chmod 755 /usr/bin/systemctl
