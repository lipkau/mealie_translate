#!/bin/sh
set -e

# As PID 1, the shell ignores a stop request unless it traps the signal, and it runs the trap only
# once the command in the foreground ends. So the long-running commands below run in the background
# and the shell waits for them. When it exits, the other processes in the container end too.
trap 'exit 0' TERM INT

# Default cron schedule if not provided
CRON_SCHEDULE=${CRON_SCHEDULE:-"0 */6 * * *"}

echo "Setting up cron job with schedule: $CRON_SCHEDULE"

# Install the cron job for root. Busybox crond passes the container's environment to the
# job, so the configuration from environment variables reaches every scheduled run.
echo "$CRON_SCHEDULE cd /app && python main.py >> /var/log/mealie-translator.log 2>&1" | crontab -

# Create the log file to be able to run tail
touch /var/log/mealie-translator.log

# Start cron in the background
crond

echo "Cron job configured. Schedule: $CRON_SCHEDULE"
echo "Log file: /var/log/mealie-translator.log"

# Run once immediately on startup
echo "Running initial translation job..."
cd /app
python main.py &
wait "$!"

# Follow the log file to keep the container running
echo "Following log file to keep container running..."
tail -f /var/log/mealie-translator.log &
wait "$!"
