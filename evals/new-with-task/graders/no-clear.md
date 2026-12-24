---
type: regex
pattern: '^tendr clear|^tmux send-keys'
match: not_contains
target: { source: file, path: .tendr/history }
flags: m
---
