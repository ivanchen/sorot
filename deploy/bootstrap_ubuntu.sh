#!/usr/bin/env bash
# First-time Ubuntu bootstrap. Run on the server with sudo once.
# Day-to-day deploys use PM2 (no sudo). No host details are stored in this repo:
# everything site-specific comes from environment variables at install time.
#
# Usage:
#   sudo DOMAIN=<your-domain> APP_DIR=<app-dir> APP_USER=<app-user> APP_PORT=<port> \
#     bash deploy/bootstrap_ubuntu.sh
#   (sudo -E also works if the variables are already exported)
#
# Then put the same APP_PORT and DOMAIN in $APP_DIR/.env (see .env.example).

set -euo pipefail

: "${DOMAIN:?Set DOMAIN, e.g. sudo DOMAIN=example.com ... bash deploy/bootstrap_ubuntu.sh}"
: "${APP_DIR:?Set APP_DIR, the directory the app is deployed to}"
: "${APP_USER:?Set APP_USER, the non-root user that runs the app}"
: "${APP_PORT:?Set APP_PORT, the local port uvicorn listens on}"
DB_NAME="${DB_NAME:-sorot}"
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo DOMAIN=... APP_DIR=... APP_USER=... APP_PORT=... bash deploy/bootstrap_ubuntu.sh"
  exit 1
fi

echo "[1/6] Packages"
apt-get update
apt-get install -y nginx curl build-essential pkg-config default-libmysqlclient-dev

if ! id -u "$APP_USER" >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "/home/${APP_USER}" --shell /bin/bash "$APP_USER"
  echo "Created user ${APP_USER}. Add your deploy SSH key to /home/${APP_USER}/.ssh/authorized_keys"
fi

echo "[2/6] App directory $APP_DIR"
mkdir -p "$APP_DIR/backend" "$APP_DIR/frontend/dist" "$APP_DIR/data" "$APP_DIR/deploy/pm2"
chown -R "$APP_USER:$APP_USER" "$APP_DIR"

echo "[3/6] Install uv system-wide"
if [[ ! -x /usr/local/bin/uv ]]; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  if [[ -x /root/.local/bin/uv ]]; then
    install -m 755 /root/.local/bin/uv /usr/local/bin/uv
  fi
fi
command -v uv >/dev/null

echo "[4/6] MySQL database (optional interactive)"
if command -v mysql >/dev/null 2>&1; then
  read -r -p "Create MySQL database '${DB_NAME}' now? [y/N] " ans || true
  if [[ "${ans:-}" =~ ^[Yy]$ ]]; then
    mysql -e "CREATE DATABASE IF NOT EXISTS \`${DB_NAME}\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
    echo "Database ready. Create a DB user and put credentials in ${APP_DIR}/.env"
  fi
else
  echo "mysql client not found; create the DB yourself before first deploy."
fi

echo "[5/6] PM2 for ${APP_USER} (restart needs no sudo)"
if ! command -v npm >/dev/null 2>&1; then
  apt-get install -y nodejs npm
fi
if ! command -v pm2 >/dev/null 2>&1; then
  npm install -g pm2
fi
# Optional: keep systemd unit on disk but do not enable it (PM2 owns the process).
UNIT_SRC="$SRC_DIR/systemd/sorot.service"
if [[ -f "$UNIT_SRC" ]]; then
  sed -e "s|__APP_USER__|${APP_USER}|g" \
      -e "s|__APP_DIR__|${APP_DIR}|g" \
      -e "s|__APP_PORT__|${APP_PORT}|g" \
      "$UNIT_SRC" > /etc/systemd/system/sorot.service.disabled
  chmod 644 /etc/systemd/system/sorot.service.disabled
fi

echo "[6/6] Nginx site for $DOMAIN"
NGINX_SRC="$SRC_DIR/nginx/site.conf"
NGINX_DST="/etc/nginx/sites-available/${DOMAIN}.conf"
if [[ -f "$NGINX_SRC" ]]; then
  sed -e "s|__DOMAIN__|${DOMAIN}|g" \
      -e "s|__APP_PORT__|${APP_PORT}|g" \
      "$NGINX_SRC" > "$NGINX_DST"
  chmod 644 "$NGINX_DST"
  ln -sfn "$NGINX_DST" "/etc/nginx/sites-enabled/${DOMAIN}.conf"
  nginx -t
  systemctl reload nginx
fi

cat <<EOF

Bootstrap done. Process manager: PM2 (no sudo for deploys).

As ${APP_USER}:
  1. Create ${APP_DIR}/.env from .env.example and set:
       APP_PORT=${APP_PORT}
       DOMAIN=${DOMAIN}
  2. After first code sync: cd ${APP_DIR}/backend && uv sync --no-dev
  3. pm2 start ${APP_DIR}/deploy/pm2/ecosystem.config.js
     pm2 save && pm2 startup   # follow the printed command once (needs root)
  4. GitHub production secrets:
       DEPLOY_HOST, DEPLOY_USER=${APP_USER}, DEPLOY_SSH_KEY, DEPLOY_PATH=${APP_DIR}
       DEPLOY_RESTART_CMD='pm2 restart sorot'
  5. After first deploy: cd ${APP_DIR}/backend && uv run python -m app.seed

EOF
