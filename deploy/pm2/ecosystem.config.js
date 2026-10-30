module.exports = {
  apps: [
    {
      name: "sorot",
      script: "/var/www/sorot/backend/.venv/bin/uvicorn",
      args: "app.main:app --host 127.0.0.1 --port 8140",
      cwd: "/var/www/sorot/backend",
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
