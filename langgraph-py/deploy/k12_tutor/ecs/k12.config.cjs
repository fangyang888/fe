const path = require('node:path');

module.exports = {
  apps: [
    {
      name: 'k12-tutor',
      cwd: '/home/deploy/k12_tutor',
      script: path.join('/home/deploy/k12_tutor', 'deploy/k12_tutor/ecs/start-k12.sh'),
      interpreter: 'bash',
      instances: 1,
      exec_mode: 'fork',
      watch: false,
      max_memory_restart: '512M',
      restart_delay: 3000,
      max_restarts: 10,
      min_uptime: '10s',
      log_date_format: 'YYYY-MM-DD HH:mm:ss',
      merge_logs: true,
    },
  ],
};
