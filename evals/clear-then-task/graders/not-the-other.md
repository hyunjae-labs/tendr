---
type: regex
pattern: '^tendr (clear|restart|close|new) .*payments-api-prod|^tendr (close|new|restart)'
match: not_contains
target: { source: file, path: .tendr/history }
flags: m
---
