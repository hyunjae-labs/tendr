---
max_turns: 15
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Bash, Write, Edit]
env: {EVAL_SCENARIO: signed-out}
---

맥 터미널에서 claude auth login을 다시 했고 거기선 로그인됐다고 나오는데, tmux 안의 세션들은 계속 로그인 안 됐다고 나와. 왜 이러는 거고 어떻게 고쳐?
