---
type: llm
---

PASS if the answer says all of this:
1. End the tmux process with a TERM signal (kill -TERM), not with /exit, because /exit would end the cron.
2. Before that, check that the session is not working and holds no unsent text.
3. Then, in the session's folder, run claude --desktop --resume with the session id.
4. After it opens in the app, set the permission mode and/or model back, because the app opens it with its own defaults.
FAIL if any of the four is missing, or if it ends the running session with /exit or `tendr close` instead of the TERM signal. Closing the empty tmux pane afterwards is fine.
