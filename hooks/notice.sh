#!/bin/sh
# Update-notice hook. Finds a working Python 3.8+ (python3, python, py): on Windows `python3` can be the Microsoft
# Store stub, which prints "Python was not found" and fails. Never fails itself, so a prompt is never held up.
input=$(cat)
script="$(dirname "$0")/../skills/sessions/scripts/tendr_notice.py"
for py in python3 python py; do
  if "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    printf '%s' "$input" | "$py" "$script" 2>/dev/null
    exit 0
  fi
done
exit 0
