# Signed in, but not everywhere

By default Claude does not type a sign-in code or password for the user; if the user's own instructions allow it, follow those.

## tmux still says not signed in after `claude auth login` (macOS)

The new login went to `~/.claude/.credentials.json`, while the keychain item `Claude Code-credentials` holds an emptied `claudeAiOauth`, which the CLI reads first.

The fix is to put the file's `claudeAiOauth` into the keychain item and keep the item's other keys, such as `mcpOAuth`. This does it, with a backup first and without printing a token:

```bash
python3 - <<'END'
import json, os, subprocess

item, home = "Claude Code-credentials", os.path.expanduser("~/.claude/")
old = subprocess.check_output(["security", "find-generic-password", "-s", item, "-w"], text=True)
with open(os.open(home + "keychain-backup.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
    f.write(old)
new = json.loads(old)
new["claudeAiOauth"] = json.load(open(home + ".credentials.json"))["claudeAiOauth"]
write = ["security", "add-generic-password", "-U", "-a", os.environ["USER"], "-s", item, "-w", json.dumps(new)]
code = subprocess.run(write).returncode  # without check=True, whose error would print the token
print("keychain item updated" if code == 0 else "security failed with exit code %d" % code)
END
```

Then check `claude auth status` from a tmux shell. When it says signed in, delete `~/.claude/keychain-backup.json`.

## Remote Control asks for a trusted device

1. Enroll the computer: `/login` inside a session. `claude auth login` does not enroll it.
2. Links made before that can't be reused. `tendr reconnect --all` makes new ones without a restart; after that, restarts keep the new link. The phone gets a new address and shows no earlier messages; the conversation itself is intact.
