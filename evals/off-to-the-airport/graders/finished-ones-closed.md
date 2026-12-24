---
type: regex
weight: 1
pattern: '"name": "\(tmux\) (payments-api|admin-page)"'
match: not_contains
target: { source: file, path: .tendr/sessions.json }
---
