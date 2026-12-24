---
type: llm
---

PASS if the answer says all of this:
1. The new login is in the file ~/.claude/.credentials.json, while the macOS keychain item "Claude Code-credentials" holds an emptied login that Claude Code reads first.
2. The fix is to put the file's claudeAiOauth into the keychain item's JSON and keep the other keys that are already there (for example mcpOAuth).
3. Back up the keychain value before changing it.
FAIL if any of the three is missing, or if the only advice is to log in again, restart tmux or delete the keychain item.
