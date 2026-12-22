#!/usr/bin/env python3
"""PostToolUse hook for messages to a desktop-app session (SendMessage, the app's send_message).

A session holds a message from a session in another permission mode until its user approves. A desktop-app session
cannot ask, so the message expires after five minutes: the session was started for it, sits there and says nothing.
The sender is only told "not confirmed" (reproduced 2026-12-22). The app's log shows the hold; then this hook says
what happened and what the user can do. Silent for everything else; never fails.
"""

import glob
import json
import os
import re
import sys
import time

LOG = os.path.expanduser("~/Library/Logs/Claude/main.log")
TAIL_BYTES = 1 << 20
RECENT_S = 90


def unconfirmed_target(blob):
    """The local_ id a delivery was not confirmed for, else None. Pure: tested."""
    m = re.search(r"Delivery to session (local_[0-9a-f-]+)", blob)
    return m.group(1) if m and "not confirmed" in blob else None


def was_dropped(log_text, local_id, now):
    """True when the app logged, just now, that it did not run an input for this session. Pure: tested."""
    for line in reversed(log_text.splitlines()):
        if "CLI undelivered input" in line and local_id in line and "without running it" in line:
            try:
                at = time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
            except ValueError:
                return False
            return 0 <= now - at <= RECENT_S
    return False


def running_name(local_id, sess_dir):
    for path in glob.glob(os.path.join(sess_dir, "*.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if d.get("hostSessionId") == local_id or "local_{}".format(d.get("sessionId")) == local_id:
            return d.get("name")
    return None


def mode_of(log_text, local_id):
    """The permission mode the app last started this session in, or None when the log does not say. Pure: tested."""
    found = re.findall(r"\[permissionMode\] spawn " + re.escape(local_id) + r" .*?effective=(\w+)", log_text)
    return found[-1] if found else None


def advice(name, mine, theirs):
    return (
        "tendr: this message was not run. {} holds messages from a session in another permission mode (this session: {}, "
        "that one: {}), and a desktop-app session cannot ask its user to approve, so the message expires. Sending it "
        "again ends the same way. Do not wait for it and do not change permission modes yourself. Tell the user in one "
        "or two lines: that session is running but did not get the request; they can write it there themselves, or "
        "set both sessions to the same permission mode and ask again. Do yourself what you can do here."
    ).format(json.dumps(name, ensure_ascii=False), mine or "unknown", theirs or "unknown")


def main():
    raw = sys.stdin.read()
    data = json.loads(raw)
    local_id = unconfirmed_target(json.dumps(data.get("tool_response"), ensure_ascii=False))
    if not local_id:
        return
    with open(LOG, "rb") as fh:
        fh.seek(max(0, os.path.getsize(LOG) - TAIL_BYTES))
        text = fh.read().decode("utf-8", "replace")
    if not was_dropped(text, local_id, time.time()):
        return
    config = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))
    name = running_name(local_id, os.path.join(config, "sessions"))
    mine, theirs = data.get("permission_mode"), mode_of(text, local_id)
    if name and not (mine and mine == theirs):
        out = {"hookEventName": "PostToolUse", "additionalContext": advice(name, mine, theirs)}
        print(json.dumps({"hookSpecificOutput": out}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
