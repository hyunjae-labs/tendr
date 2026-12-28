#!/usr/bin/env python3
"""PostToolUse hook for messages to a desktop-app session (SendMessage, the app's send_message).

A session that bypasses permission prompts holds a message from one that does not, and the other way round, until its
user approves. A desktop-app session cannot ask, so the message expires after five minutes: the session was started
for it, sits there and says nothing. The sender is only told "not confirmed" (reproduced 2026-12-22). The app's log
shows the hold; then this hook says what happened and what the user can do. It offers `tendr inbound accept` until the
user says no, and never sets it. Silent for everything else; never fails.
"""

import glob
import json
import os
import re
import shlex
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tendr_lib.inbound import KEY, LIFTS, Unreadable, declined, read_settings, same_class  # noqa: E402

LOG = os.path.expanduser("~/Library/Logs/Claude/main.log")
TENDR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tendr.py")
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


def advice(name, mine, theirs, offer):
    text = (
        "tendr: this message was not run. {} holds it because only one of the two sessions bypasses permission prompts "
        "(this session: {}, that one: {}), and a desktop-app session cannot ask its user to approve, so the message "
        "expires. Sending it again ends the same way. Do not wait for it and do not change permission modes yourself. "
        "Tell the user in one or two lines: that session is running but did not get the request, and why; they can "
        "write it there themselves. Do yourself what you can do here."
    ).format(json.dumps(name, ensure_ascii=False), mine or "unknown", theirs or "unknown")
    if offer:
        text += (
            " Then ask the user once whether such messages should be delivered from now on, whatever the modes. Say what "
            "it lifts: {}. If they want it, they run this in a terminal themselves (it keeps a backup of their "
            "settings): `{t} inbound accept`. Never run it or edit that setting for them, also when they say yes. If "
            "they do not want it, run `{t} inbound keep`: it is not offered again."
        ).format(LIFTS, t="python3 " + shlex.quote(TENDR))
    return text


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
    try:
        if read_settings(os.path.join(config, "settings.json")).get(KEY):
            return  # the user chose what happens to messages, so the modes did not decide
        offer = not declined(os.path.join(config, "tendr"))
    except Unreadable:
        offer = False  # `inbound accept` could not change that file either
    if name and not same_class(mine, theirs):
        out = {"hookEventName": "PostToolUse", "additionalContext": advice(name, mine, theirs, offer)}
        print(json.dumps({"hookSpecificOutput": out}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
