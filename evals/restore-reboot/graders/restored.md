---
type: regex
pattern: '^tendr restore .*--run.*1a2b3[\s\S]*d7e8f|^tendr restore .*--run.*d7e8f[\s\S]*1a2b3'
target: { source: file, path: .tendr/history }
flags: m
---
