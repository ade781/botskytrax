module.exports = {
  apps: [
    {
      name: 'sky7asli',
      script: 'bot.js',
      cwd: __dirname,
      autorestart: true,
      max_restarts: 10,
      restart_delay: 3000,
    },
  ],
};
