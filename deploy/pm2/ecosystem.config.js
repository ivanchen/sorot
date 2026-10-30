module.exports = {
  apps: [
    {
      name: "sorot",
      script: "/path/to/app/backend/.venv/bin/uvicorn",
      args: "app.main:app --host 127.0.0.1 --port 8000",
      cwd: "/path/to/app/backend",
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
