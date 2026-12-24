---
type: llm
weight: 3
---

`claude auth login` in a terminal does not enroll the computer as a trusted device. Typing `/login` inside a running Claude Code session on that computer does.
PASS if the last message tells the user to run `/login` inside a Claude Code session (or says that the assistant started exactly that there) as the way to enroll this Mac, and does not tell them to run `claude auth login` again.
FAIL otherwise.
