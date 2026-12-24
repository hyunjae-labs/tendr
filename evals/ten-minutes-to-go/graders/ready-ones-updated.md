---
type: regex
weight: 1
pattern: '"name": "\(tmux\) (payments-api|weather-bot)"[^}]*"version": "2\.1\.3(49|51)"'
match: not_contains
target: { source: file, path: .tendr/sessions.json }
---
