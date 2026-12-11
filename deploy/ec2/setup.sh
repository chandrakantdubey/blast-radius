#!/usr/bin/env bash
# Idempotent setup of the read-only Blast Radius demo on an Ubuntu EC2 instance.
# Run on the instance as a sudo-capable user:
#   BR_HOST=13.232.35.33.sslip.io BR_REF=main bash setup.sh
# Expects frontend/dist to be uploaded to /tmp/blast-radius-dist (built on a larger machine).
set -euo pipefail

BR_HOST="${BR_HOST:?set BR_HOST to the public host name}"
BR_REF="${BR_REF:-main}"
REPO="https://github.com/chandrakantdubey/blast-radius.git"
ROOT=/opt/blast-radius
APP="$ROOT/app"

echo "==> packages"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git curl caddy >/dev/null

echo "==> 1 GiB swap (the instance has 1 GB RAM)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> service user and uv"
id blastradius >/dev/null 2>&1 || sudo useradd --system --home "$ROOT" --shell /usr/sbin/nologin blastradius
# Take ownership back for the update; ownership is handed to the service group again below.
sudo mkdir -p "$ROOT" && sudo chown -R "$USER":"$USER" "$ROOT"
if [ ! -x "$ROOT/bin/uv" ]; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$ROOT/bin" UV_NO_MODIFY_PATH=1 sh >/dev/null
fi
export UV_PYTHON_INSTALL_DIR="$ROOT/python" UV_CACHE_DIR="$ROOT/.uv-cache"

echo "==> code at $BR_REF"
if [ -d "$APP/.git" ]; then
  git -C "$APP" fetch -q --tags origin && git -C "$APP" checkout -q "$BR_REF" && git -C "$APP" pull -q --ff-only || true
else
  git clone -q "$REPO" "$APP" && git -C "$APP" checkout -q "$BR_REF"
fi
(cd "$APP/backend" && "$ROOT/bin/uv" sync --frozen --no-dev -q)

echo "==> built UI"
rm -rf "$APP/frontend/dist" && mkdir -p "$APP/frontend" && cp -r /tmp/blast-radius-dist "$APP/frontend/dist"
sudo chown -R root:blastradius "$ROOT" && sudo chmod -R g+rX,o-rwx "$ROOT"

echo "==> systemd and Caddy"
sudo cp "$APP/deploy/ec2/blast-radius.service" /etc/systemd/system/blast-radius.service
sudo sed "s/{\$BR_HOST}/$BR_HOST/" "$APP/deploy/ec2/Caddyfile" | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now blast-radius >/dev/null
sudo systemctl restart blast-radius
sudo systemctl reload-or-restart caddy

echo "==> health"
for _ in $(seq 1 30); do
  curl -sf http://127.0.0.1:8000/api/health && echo && break
  sleep 1
done
echo "done: https://$BR_HOST"
