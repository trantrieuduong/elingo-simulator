module.exports = {
  apps: [
    {
      name: "elingo-simulator",
      script: "main.py",
      interpreter: ".venv/bin/python", // Nếu chạy trên Windows: ".venv/Scripts/python.exe"
      cwd: __dirname,
      autorestart: true,
      watch: false,
      max_restarts: 10,
      restart_delay: 5000,
      kill_timeout: 35000, // Đủ thời gian để worker nhả khóa user trong MongoDB khi dừng
      out_file: "logs/elingo-simulator.log",
      error_file: "logs/elingo-simulator.log",
      merge_logs: true,
      time: false,
    },
  ],
};
