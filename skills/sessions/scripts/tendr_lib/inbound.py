"""Claude Code's `crossSessionInbound` user setting: what a session does with a message from another session.

Unset, Claude Code sorts sessions into two classes, those that bypass permission prompts and all others, and holds a
message that crosses between them. `accept` delivers it. That lifts a safeguard, so nothing in tendr sets it by itself:
the user runs `tendr inbound accept`.
"""

import json
import os
import shutil
import sys
import tempfile
import time

from .base import CLAUDE_DIR, STATE_DIR, load_json, save_json

KEY = "crossSessionInbound"
LIFTS = (
    "a session that asks before it acts and one that bypasses permission prompts can then give each other work without "
    "you approving the message first, and two sessions that keep answering each other use up your limits"
)


class Unreadable(Exception):
    pass


def same_class(a, b):
    """True when a message between these permission modes is not held: both bypass prompts, or neither does. None when
    a mode is unknown, or is plan, which counts as either. Pure: tested."""
    if not a or not b or "plan" in (a, b):
        return None
    return (a == "bypassPermissions") == (b == "bypassPermissions")


def read_settings(path):
    """The settings as a dict; {} when the file is missing or empty. Raises Unreadable for anything else."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Unreadable(str(e)) from None
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Unreadable("not valid JSON: {}".format(e)) from None
    if not isinstance(data, dict):
        raise Unreadable("not a JSON object")
    return data


def write_setting(path, value):
    """Set the key, or remove it (None). Every other entry, the file's permissions and a symlink stay as they are.
    Returns (changed, backup path or None)."""
    data = read_settings(path)
    if data.get(KEY) == value:
        return False, None
    if value is None:
        del data[KEY]
    else:
        data[KEY] = value
    real = os.path.realpath(path)  # write through a symlink instead of replacing it
    os.makedirs(os.path.dirname(real), exist_ok=True)
    backup = None
    if os.path.exists(real):
        stem = "{}.tendr-{}".format(path, time.strftime("%Y%m%d-%H%M%S"))
        backup, n = stem + ".bak", 1
        while os.path.lexists(backup):
            backup, n = "{}-{}.bak".format(stem, n), n + 1
        shutil.copy2(real, backup)
    fd, tmp = tempfile.mkstemp(prefix=".settings.", dir=os.path.dirname(real))  # mode 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        if backup:
            shutil.copymode(real, tmp)
        os.replace(tmp, real)
    except BaseException:
        os.unlink(tmp)
        raise
    return True, backup


def load_state(state_dir):
    state = load_json(os.path.join(state_dir, "inbound.json"), {})
    return state if isinstance(state, dict) else {}


def save_state(state_dir, **changes):
    """Merge into tendr's own record; None removes an entry."""
    state = dict(load_state(state_dir), **changes)
    save_json(os.path.join(state_dir, "inbound.json"), {k: v for k, v in state.items() if v is not None})


def declined(state_dir):
    return bool(load_state(state_dir).get("declined_at"))


def cmd_inbound(a):
    path = os.path.join(CLAUDE_DIR, "settings.json")
    if a.action == "keep":
        save_state(STATE_DIR, declined_at=int(time.time()))
        print("not offered again. Nothing was changed; `inbound accept` still works.")
        return
    if a.action == "accept" and os.environ.get("CLAUDECODE"):
        sys.exit(
            "nothing was changed: this lifts a safeguard, so it does not run inside Claude Code. The user runs it in a "
            "terminal window of their own, or picks it in a terminal session under /config, 'Messages from your other "
            "sessions'."
        )
    try:
        before = read_settings(path).get(KEY)
        if a.action == "status":
            print("{}: {} ({})".format(KEY, before or "not set", path))
            if before is None:
                print("a message between a session that bypasses permission prompts and one that does not is held")
                print("`inbound accept` delivers it. What that lifts: {}.".format(LIFTS))
                if declined(STATE_DIR):
                    print("The user said no to this (`inbound keep`): do not offer it again.")
            return
        if a.action == "accept":
            value = "accept"
        elif before == "accept":
            value = load_state(STATE_DIR).get("previous")  # what `accept` replaced; None: it was not set
        else:
            value = before  # not what `accept` wrote, so there is nothing to undo
        if a.action == "accept" and before != value:
            save_state(STATE_DIR, previous=before)  # first: without it, `default` could not put the value back
        changed, backup = write_setting(path, value)
    except (Unreadable, OSError) as e:
        sys.exit("{} was not changed: {}".format(path, e))
    if changed and a.action == "default":
        try:
            save_state(STATE_DIR, previous=None)
        except OSError:
            pass  # the setting is back; the next `accept` writes this entry anew
    print("{}: {}{} ({})".format(KEY, value or "not set", "" if changed else ", as before", path))
    if backup:
        print("the file as it was: {}".format(backup))
    if a.action == "accept":
        print("What this lifts: {}.".format(LIFTS))
        print("Undo: `inbound default`. A managed setting, or a stricter one in a project, still comes first.")
