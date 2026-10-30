#!/usr/bin/env bash
# First-time Ubuntu bootstrap for https://sorot.ivanandhika.com
# Run on the server with sudo once. Day-to-day deploys use PM2 (no sudo).
#
# Usage:
#   sudo bash deploy/bootstrap_ubuntu.sh
#   # then create /var/www/sorot/.env and start PM2 as the deploy user

set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/sorot}"
APP_USER="${APP_USER:-deploy}"
DOMAIN="${DOMAIN:-sorot.ivanandhika.com}"
DB_NAME="${DB_NAME:-sorot}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo bash deploy/bootstrap_ubuntu.sh"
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
PM2_SRC="$(cd "$(dirname "$0")" && pwd)/pm2/ecosystem.config.js"
if [[ -f "$PM2_SRC" ]]; then
  install -m 644 "$PM2_SRC" "$APP_DIR/deploy/pm2/ecosystem.config.js"
  sed -i "s|/var/www/sorot|${APP_DIR}|g" "$APP_DIR/deploy/pm2/ecosystem.config.js"
  chown -R "$APP_USER:$APP_USER" "$APP_DIR/deploy"
fi
# Optional: keep systemd unit on disk but do not enable it (PM2 owns the process).
UNIT_SRC="$(cd "$(dirname "$0")" && pwd)/systemd/sorot.service"
if [[ -f "$UNIT_SRC" ]]; then
  install -m 644 "$UNIT_SRC" /etc/systemd/system/sorot.service.disabled
fi

echo "[6/6] Nginx site for $DOMAIN"
NGINX_SRC="$(cd "$(dirname "$0")" && pwd)/nginx/sorot.ivanandhika.com.conf"
if [[ -f "$NGINX_SRC" ]]; then
  install -m 644 "$NGINX_SRC" "/etc/nginx/sites-available/${DOMAIN}.conf"
  sed -i "s|sorot.ivanandhika.com|${DOMAIN}|g" "/etc/nginx/sites-available/${DOMAIN}.conf"
  ln -sfn "/etc/nginx/sites-available/${DOMAIN}.conf" "/etc/nginx/sites-enabled/${DOMAIN}.conf"
  nginx -t
  systemctl reload nginx
fi

cat <<EOF

Bootstrap done. Process manager: PM2 (no sudo for deploys).

As ${APP_USER}:
  1. Create ${APP_DIR}/.env from .env.example
  2. After first code sync: cd ${APP_DIR}/backend && uv sync --no-dev
  3. pm2 start ${APP_DIR}/deploy/pm2/ecosystem.config.js
     pm2 save && pm2 startup   # follow the printed command once (needs root)
  4. GitHub production secrets:
       DEPLOY_HOST, DEPLOY_USER=${APP_USER}, DEPLOY_SSH_KEY, DEPLOY_PATH=${APP_DIR}
       DEPLOY_RESTART_CMD='pm2 restart sorot'
  5. After first deploy: cd ${APP_DIR}/backend && uv run python -m app.seed

EOF
