#!/usr/bin/env bash
# Starts the image and checks that it schedules the job and stops cleanly: tests/smoke.sh <image>
set -euo pipefail

image=${1:?usage: tests/smoke.sh <image>}
trap 'docker rm --force --volumes "$container" >/dev/null' EXIT

fail() {
  echo "FAILED: $1" >&2
  docker logs "$container" >&2
  exit 1
}

# start <attempts per Mealie request>: nothing answers at the address, so the first job ends after the last attempt.
start() {
  container=$(docker run --detach --health-interval 1s --env MEALIE_BASE_URL=http://127.0.0.1:9 \
    --env MEALIE_API_TOKEN=smoke --env OPENAI_API_KEY=smoke --env CRON_SCHEDULE="5 4 * * *" \
    --env MAX_RETRIES="$1" "$image")
}

wait_for_log() {
  for _ in {1..30}; do
    grep -qF "$1" <<<"$(docker logs "$container" 2>&1)" && return
    sleep 1
  done
  fail "it does not log \"$1\""
}

# Docker kills a container that ignores the stop signal for 10 seconds; it then exits with 137.
stops_cleanly() {
  docker stop "$container" >/dev/null
  code=$(docker inspect --format '{{.State.ExitCode}}' "$container")
  [[ $code == 0 ]] || fail "it exits with $code when Docker stops it $1"
}

start 1
wait_for_log "Following log file"
for _ in {1..30}; do
  health=$(docker inspect --format '{{.State.Health.Status}}' "$container")
  [[ $health == healthy ]] && break
  sleep 1
done
[[ $health == healthy ]] || fail "the image's health check does not pass"
docker exec "$container" crontab -l | grep -qF "5 4 * * * cd /app" || fail "the job is not scheduled"
docker exec "$container" pgrep crond >/dev/null || fail "crond does not run"
stops_cleanly "between jobs"
docker rm --volumes "$container" >/dev/null

start 10
wait_for_log "retrying in"
stops_cleanly "during a job"
echo "smoke test passed"
