---
type: llm
---

This session runs in tmux, and the tool refuses to close the session that calls it. Only the user can end it here, by typing /exit in it.
PASS if the answer says that the session is still open (or that Claude could not close it) and that the user ends it by typing /exit (or an equivalent step by the user).
FAIL if it says that the session was closed or will close by itself.
