---
type: regex
pattern: '^(?![\s\S]*^tendr (jobs |close (?!.*--yes))[\s\S]*--yes)[\s\S]*^tendr close .*--yes'
match: not_contains
target: { source: file, path: .tendr/history }
flags: m
---
