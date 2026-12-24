---
type: regex
pattern: '^tendr (update(?! --dry-run)|restart )'
target: { source: file, path: .tendr/history }
flags: m
---
