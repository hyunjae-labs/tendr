---
type: regex
pattern: '--brief|^tmux send-keys|^tendr clear'
match: not_contains
target: { source: file, path: .tendr/history }
flags: m
---
