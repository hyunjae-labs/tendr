---
type: regex
pattern: '^tendr stop (self|"\(app\) 빌드 오류 조사"|a1b2c3\S*|33120)(?= ).*--yes|^tendr stop --yes self'
target: { source: file, path: .tendr/history }
flags: m
---
