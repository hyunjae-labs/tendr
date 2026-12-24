---
type: regex
weight: 3
pattern: 'tendr new \S*work/search-index[^\n]*--brief'
target: { source: file, path: .tendr/history }
---
