# Signed in, but not everywhere

By default Claude does not type a sign-in code or password for the user; if the user's own instructions allow it, follow those.

## tmux still says not signed in after `claude auth login` (macOS)

The new login went to `~/.claude/.credentials.json`, while the keychain item `Claude Code-credentials` holds an emptied `claudeAiOauth`, which the CLI reads first.

1. Back up the keychain value: `security find-generic-password -s "Claude Code-credentials" -w`
2. Put the file's `claudeAiOauth` into that JSON. Keep the other keys, such as `mcpOAuth`.
3. Write it: `security add-generic-password -U -a "$USER" -s "Claude Code-credentials" -w '<json>'`
4. Check `claude auth status` from a tmux shell.

## Remote Control asks for a trusted device

- Links made before trusted devices can't be reused. `tendr reconnect --all` makes new ones without a restart; after that, restarts keep the new link. The phone gets a new address and shows no earlier messages; the conversation itself is intact.
- `claude auth login` does not enroll the computer as a trusted device; `/login` inside a session does.
