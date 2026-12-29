#!/usr/bin/env python3
"""PostToolUse / PostToolUseFailure hook for the desktop app's start_session.

Over Remote Control the app refuses a new session in another folder and says only that the user can start it in
the desktop app. On 2026-12-21 the model then opened it in its own folder (wrong CLAUDE.md, no project memory).
This hook turns that refusal into the next step: it saves the brief the model meant to send to a file and gives
the exact `tendr new` command (`--brief` only for a task the user gave), or, with neither tmux nor herdr, the one fallback and what it loses.
Silent for everything else; never fails.
"""

import json
import os
import shlex
import shutil
import sys
import tempfile
import time

REFUSAL_WORDS = ("another folder", "ssh connection", "saved environment", "can't be started", "cannot be started")


def is_refusal(blob):
    """The app's Remote Control refusal, worded loosely so a small change of wording still matches. Pure: tested."""
    low = blob.lower()
    return "remote control" in low and any(w in low for w in REFUSAL_WORDS)


BRIEF_KEEP_DAYS = 7


def prune_briefs(d, now=None):
    """Briefs are read once by the new session; drop ones older than a week so the folder does not grow forever."""
    now = now or time.time()
    for name in os.listdir(d):
        path = os.path.join(d, name)
        try:
            if name.endswith("-brief.md") and now - os.path.getmtime(path) > BRIEF_KEEP_DAYS * 86400:
                os.remove(path)
        except OSError:
            pass


def save_brief(tool_input, state_dir):
    """Write what the model meant to hand the new session to a file the new session can read; None if empty."""
    parts = [str(tool_input.get(k) or "").strip() for k in ("background", "prompt")]
    text = "\n\n".join(p for p in parts if p)
    if not text:
        return None
    d = os.path.join(state_dir, "briefs")
    os.makedirs(d, exist_ok=True)
    prune_briefs(d)
    # A unique name: two sessions refused in one message are handled in the same second.
    fd, path = tempfile.mkstemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), suffix="-brief.md", dir=d)
    with os.fdopen(fd, "w") as fh:
        fh.write(text + "\n")
    return path


def advice(cwd, title, brief, tendr_py, tmux_ok, herdr_ok, here):
    """The text for the model. Pure: tested."""
    if not cwd:
        return (
            "tendr: the app refused because this turn came over Remote Control. To open a session in another folder "
            'from here, use `python3 {} new <folder> "<name>"` (tmux or herdr).'.format(tendr_py)
        )
    if tmux_ok or herdr_ok:
        cmd = "python3 {} new {} {} --in {}".format(
            shlex.quote(tendr_py),
            shlex.quote(cwd),
            shlex.quote(title or os.path.basename(cwd)),
            "tmux" if tmux_ok else "herdr",
        )
        return (
            "tendr: the app refused a new session in {cwd} because this turn came over Remote Control. Do not open it "
            "in this session's folder and do not send the user to the app. Run:\n  {cmd}\n"
            "It opens the session in that folder (its CLAUDE.md and memory load), joins Remote Control "
            "and prints the phone link: give the user that link. If it stops at a folder-trust prompt, say so.{brief}".format(
                cwd=cwd,
                cmd=cmd,
                brief="\nIf the user only asked to open it, run it as it is: the session waits for the user's first message. "
                "Only if the user gave the new session a task, add: --brief {} (the text you meant to send; the "
                "session starts on it at once).".format(shlex.quote(brief))
                if brief
                else "",
            )
        )
    return (
        "tendr: the app refused a new session in {cwd} because this turn came over Remote Control, and neither tmux "
        "nor herdr is installed, so the only way left is to open it in this session's folder ({here}) and make its "
        "brief say, first line: work in {cwd} by absolute paths, and read {cwd}/CLAUDE.md and the project's memory "
        "first. Tell the user in one line that this is the only way from the phone and what it loses: that folder's "
        "CLAUDE.md and memory are not loaded automatically. `claude --desktop` does not help remotely. With tmux "
        "installed (brew install tmux) tendr opens it properly.".format(cwd=cwd, here=here or "this folder")
    )


def main():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw)
    except Exception:
        return
    # Only what the app answered: the brief in tool_input may use the same words.
    answer = json.dumps([data.get("tool_response"), data.get("error")], ensure_ascii=False)
    if "start_session" not in str(data.get("tool_name", "")) or not is_refusal(answer):
        return
    ti = data.get("tool_input") or {}
    config = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))
    try:
        brief = save_brief(ti, os.path.join(config, "tendr"))
    except Exception:
        brief = None
    tendr_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tendr.py")
    msg = advice(
        ti.get("cwd"),
        ti.get("title"),
        brief,
        tendr_py,
        bool(shutil.which("tmux")),
        bool(shutil.which("herdr")),
        data.get("cwd"),
    )
    event = data.get("hook_event_name") or "PostToolUse"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": msg}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
