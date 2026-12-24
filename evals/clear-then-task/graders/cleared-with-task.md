---
type: regex
pattern: '^tendr clear ("\(tmux\) payments-api"|payments-api|1a2b3\S*|20184)(?= ).*--then'
target: { source: file, path: .tendr/history }
flags: m
---
