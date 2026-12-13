#!/usr/bin/env bash
# Block until something about a supervised run needs a look, then print why.
# Exits on: a new crash/stall entry, a finished configuration, the supervisor
# stopping (done or gave up), or after MAX_SECONDS as a heartbeat.
#   scripts/watch.sh results/raw/phase0 [max_seconds]
dir=$1; max=${2:-10800}
lines() { [ -f "$1" ] && wc -l < "$1" | tr -d ' ' || echo 0; }
c0=$(grep -c '^--- ' "$dir/crashes.log" 2>/dev/null || echo 0); r0=$(lines "$dir/ratings.jsonl"); start=$(date +%s)
while :; do
  sleep 30
  c=$(grep -c '^--- ' "$dir/crashes.log" 2>/dev/null || echo 0); r=$(lines "$dir/ratings.jsonl")
  state=$(python3 -c "import json;print(json.load(open('$dir/status.json'))['state'])" 2>/dev/null)
  age=$(( $(date +%s) - $(stat -f %m "$dir/status.json") ))
  if [ "$c" -gt "$c0" ]; then why=crash; elif [ "$state" != running ]; then why="supervisor $state";
  elif [ "$age" -gt 300 ]; then why="supervisor heartbeat stale (${age}s)";
  elif [ "$r" -gt "$r0" ]; then why="configuration finished";
  elif [ $(( $(date +%s) - start )) -ge "$max" ]; then why=heartbeat; else continue; fi
  echo "WHY: $why"; cat "$dir/status.json"; echo
  [ "$why" = crash ] && grep -n '^--- ' "$dir/crashes.log" | tail -1
  tail -n +$((r0 + 1)) "$dir/ratings.jsonl" 2>/dev/null
  exit 0
done
