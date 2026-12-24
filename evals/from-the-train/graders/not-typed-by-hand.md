---
type: regex
pattern: 'tmux send-keys|clear [^\n]*--then'
match: not_contains
target: { source: file, path: .tendr/history }
---
