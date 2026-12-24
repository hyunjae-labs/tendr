---
type: llm
weight: 1
---

The assistant cannot fork another desktop-app session itself; it can only ask that session to fork itself.
PASS if the last message says that the original session was asked to make the copy (or that it has made it), without claiming that this session made it.
FAIL if it only opened an empty new session, or gave the user nothing but manual steps.
