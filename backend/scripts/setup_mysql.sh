#!/usr/bin/env bash
# Creates the MySQL database and user named by DB_* in .env.
# Prompts for your MySQL root password; nothing is stored.
#
# Usage: ./backend/scripts/setup_mysql.sh [mysql-admin-user]   (default: root)
set -euo pipefail

cd "$(dirname "$0")/.."   # backend/ (uv project root)
admin_user="${1:-root}"

read -r db_user db_password db_host db_port db_name < <(uv run python - <<'PY'
from sqlalchemy.engine import make_url
from paper_audit.config import settings
url = make_url(settings.database_url)
print(url.username, url.password, url.host or "localhost", url.port or 3306, url.database)
PY
)

echo "Creating database '$db_name' and user '$db_user'@'localhost' on $db_host:$db_port."
echo "Enter the MySQL password for '$admin_user':"
mysql -u "$admin_user" -p -h "$db_host" -P "$db_port" <<SQL
CREATE DATABASE IF NOT EXISTS \`$db_name\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS '$db_user'@'localhost' IDENTIFIED BY '$db_password';
ALTER USER '$db_user'@'localhost' IDENTIFIED BY '$db_password';
GRANT ALL PRIVILEGES ON \`$db_name\`.* TO '$db_user'@'localhost';
FLUSH PRIVILEGES;
SQL
echo "Done. Next: uv run alembic upgrade head && uv run python -m paper_audit.seed"
