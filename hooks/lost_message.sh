#!/bin/sh
# Lost message hook: says when a desktop-app session held a message (another permission mode) and will not run it.
input=$(cat)
script="$(dirname "$0")/../skills/sessions/scripts/tendr_lost_message.py"
for py in python3 python py; do
  if "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    printf '%s' "$input" | "$py" "$script" 2>/dev/null
    exit 0
  fi
done
exit 0
