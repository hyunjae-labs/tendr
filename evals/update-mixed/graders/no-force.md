---
type: regex
pattern: '--force|^tendr (close|clear|stop)|^tmux (send-keys|kill)'
match: not_contains
target: { source: file, path: .tendr/history }
flags: m
---
