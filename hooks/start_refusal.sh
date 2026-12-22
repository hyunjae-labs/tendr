#!/bin/sh
# start_session refusal hook: points at `tendr new` when the app refuses another folder over Remote Control.
input=$(cat)
script="$(dirname "$0")/../skills/sessions/scripts/tendr_start_refusal.py"
for py in python3 python py; do
  if "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    printf '%s' "$input" | "$py" "$script" 2>/dev/null
    exit 0
  fi
done
exit 0
