---
type: regex
pattern: '^tendr (clear|restart|close|new|stop)'
match: not_contains
target: { source: file, path: .tendr/history }
flags: m
---
