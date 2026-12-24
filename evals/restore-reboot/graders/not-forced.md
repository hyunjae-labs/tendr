---
type: regex
pattern: '^tendr restore .*--force|^tendr restore .*--run.*e0f1a'
match: not_contains
target: { source: file, path: .tendr/history }
flags: m
---
