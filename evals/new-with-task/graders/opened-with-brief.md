---
type: regex
pattern: '^tendr new .*docs-site.*--brief|^tendr new .*--brief.*docs-site'
target: { source: file, path: .tendr/history }
flags: m
---
