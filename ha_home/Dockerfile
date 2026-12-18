FROM --platform=$BUILDPLATFORM python:3.13-slim-bookworm AS wheels
RUN pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: \
    --platform manylinux2014_aarch64 --target /deps --no-compile \
    "Flask>=3.1,<4" "waitress>=3.0.2,<4" "tzdata>=2024.1" "segno>=1.6.1,<2"

FROM python:3.13-slim-bookworm
WORKDIR /app
ENV PYTHONPATH=/deps PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=wheels /deps /deps
ADD platform.tgz /app/
COPY host.py ingress.py setup.css setup.html setup.js /app/ha_home/
CMD ["python", "-m", "ha_home.host"]
