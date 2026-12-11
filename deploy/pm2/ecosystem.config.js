// PM2 config. Nothing host-specific is hardcoded:
// - the app root is derived from this file's location (deploy/pm2/ -> repo root)
// - APP_PORT is read from the server's .env (or the process environment)
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..", "..");
const envFile = path.join(root, ".env");

function readEnvFile(file) {
  const out = {};
  if (!fs.existsSync(file)) return out;
  for (const raw of fs.readFileSync(file, "utf8").split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const i = line.indexOf("=");
    if (i > 0) out[line.slice(0, i).trim()] = line.slice(i + 1).trim().replace(/^["']|["']$/g, "");
  }
  return out;
}

const env = { ...readEnvFile(envFile), ...process.env };
if (!env.APP_PORT) {
  throw new Error(`APP_PORT is not set. Add APP_PORT=<port> to ${envFile}`);
}

const backend = path.join(root, "backend");

module.exports = {
  apps: [
    {
      name: "sorot",
      script: path.join(backend, ".venv", "bin", "uvicorn"),
      args: `app.main:app --host 127.0.0.1 --port ${env.APP_PORT}`,
      cwd: backend,
      interpreter: "none",
      instances: 1,
      exec_mode: "fork",
      autorestart: true,
      max_restarts: 10,
      min_uptime: "10s",
      max_memory_restart: "1G",
      watch: false,
      time: true,
    },
  ],
};
