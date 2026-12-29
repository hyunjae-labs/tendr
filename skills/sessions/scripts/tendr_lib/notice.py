"""The update notice: a UserPromptSubmit hook tells Claude, once per version, that this session runs an older Claude Code
than the one installed, so Claude can offer to restart it (or every idle one). Silent in every other case.

It has to cost nothing on the usual prompt: it reads this session's file and resolves the `claude` link, and never runs
`claude --version` (about 2 s) unless the link says nothing and the cached answer for that exact file is stale.
"""

import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

from .base import HOME, ME, PROJ_DIR, STATE_DIR, load_json, save_json
from .sessions import MUX, kind_of, older, sessions

NOTICE_STATE = os.path.join(STATE_DIR, "notice.json")
VERSION_RE = re.compile(r"(\d+\.\d+\.\d+)")
# Only a folder known to be Claude Code's: under nvm the path holds Node's version.
VERSION_DIR = re.compile(r"/(?:claude/versions/|claude-code[/@]|bundles/)(\d+\.\d+\.\d+)(?=[@/]|$)")


def version_from_path(path):
    """2.1.353 from .../versions/2.1.353 or .../bundles/2.1.353@abc/... ; None if the path names no version. Pure."""
    hits = VERSION_DIR.findall(path or "")
    return hits[-1] if hits else None


def installed_version_fast():
    """The installed Claude Code version without starting it: from the path the `claude` link resolves to, else from a
    cache keyed by that file's path and mtime (filled by one `claude --version`)."""
    exe = shutil.which("claude")
    if not exe:
        return None
    real = os.path.realpath(exe)
    v = version_from_path(real) or version_from_path(os.readlink(exe) if os.path.islink(exe) else "")
    if v:
        return v
    try:
        key = "{}:{}".format(real, int(os.path.getmtime(real)))
    except OSError:
        return None
    cache = load_json(os.path.join(STATE_DIR, "installed-version.json"), {})
    if isinstance(cache, dict) and cache.get("key") == key:
        return cache.get("version")
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = VERSION_RE.search(out or "")
    if m:
        save_json(os.path.join(STATE_DIR, "installed-version.json"), {"key": key, "version": m.group(1)})
        return m.group(1)
    return None


def notice_text(me, others, inst, can_auto=True):
    """What Claude is told. `me` is this session's file, `others` the other stale tmux/herdr sessions as
    (name, busy) pairs. Pure: tested."""
    mine = me.get("version") or "?"
    kind = kind_of(me)
    t = "python3 " + shlex.quote(ME)  # there is no `tendr` command on the PATH
    lines = [
        "[tendr] This session runs Claude Code {} and {} is installed. The tendr tool is `{}`.".format(mine, inst, t),
    ]
    if others:
        lines.append(
            "Other tmux/herdr sessions on an older version: {}.".format(
                ", ".join("{} ({})".format(n, "working" if busy else "idle") for n, busy in others)
            )
        )
    if kind in MUX:
        options = [
            "(1) restart only this session (`{t} restart self`, after this turn)",
            "(2) restart every idle session on an older version (`{t} update`; working ones wait)",
            "(3) later (`{t} notice --later`: not asked again until the next version)",
        ]
        if can_auto:
            options.append(
                "(4) from now on automatically (`{t} auto on`): then tell the user that from now on, after each Claude "
                "Code update, idle tmux/herdr sessions are restarted by themselves and they will not be asked again "
                "(`{t} auto off` undoes it)"
            )
        lines.append(
            (
                "After answering the user's message, offer once, in the user's language and in a few lines: "
                + ", ".join(options)
                + ". Say that the conversation, the phone link, the name and session crons come back; first run "
                "`{t} jobs self` and mention background work that a restart would stop."
            ).format(t=t)
        )
    else:  # a plain terminal: nothing outside its window can restart it
        lines.append(
            "This session runs in a plain terminal, which nothing can restart from outside. After answering, tell "
            "the user once, in their language, that typing /restart in this window applies the update (refused "
            "while Remote Control is connected)."
            + (" Offer `{} update` for the other sessions.".format(t) if others else "")
        )
    lines.append("Do not bring it up again in this session.")
    return " ".join(lines)


def decide(me, all_sessions, inst, state, auto_on=False, can_auto=True):
    """(text or None, new state). Speaks once per (session, installed version), never for desktop-app sessions, not
    for a version the user put off, and never while auto mode is on (it restarts them itself). Pure: tested."""
    state = dict(state or {})
    if not me or not inst or auto_on:
        return None, state
    if kind_of(me) == "desktop":
        return None, state  # the app updates its own sessions
    if not older(me.get("version"), inst):
        return None, state
    if state.get("later") == inst:
        return None, state
    asked = dict(state.get("asked") or {})
    sid = me.get("sessionId")
    if asked.get(sid) == inst:
        return None, state
    others = [
        (d.get("name") or d.get("sessionId", "?")[:8], d.get("status") == "busy")
        for d in all_sessions
        if d.get("sessionId") != sid and kind_of(d) in MUX and older(d.get("version"), inst)
    ]
    asked[sid] = inst
    keep = {d.get("sessionId") for d in all_sessions}
    state["asked"] = {k: v for k, v in asked.items() if k in keep or k == sid}  # forget ended sessions
    return notice_text(me, others, inst, can_auto), state


def drifted_title(me, record):
    """(name, phone title) when the phone shows another title than the session's name, else None. `record` is the
    session's custom-title.json, where Claude Code keeps the title it last saw on the server. Pure: tested."""
    server = (record or {}).get("onServer") or {}
    link = (me.get("bridgeSessionId") or "").split("_")[-1]
    name, title = (record or {}).get("customTitle"), server.get("title")
    if not link or not name or not title or (server.get("session") or "").split("_")[-1] != link:
        return None  # no link, or the record is about an earlier link
    return (name, title) if name != title else None


def phone_title_drift(me):
    for f in glob.glob(os.path.join(PROJ_DIR, "*", me.get("sessionId") or "?", "custom-title.json")):
        record = load_json(f, {})
        return drifted_title(me, record if isinstance(record, dict) else {})
    return None


def drift_text(me, name, title):
    return (
        "[tendr] The phone shows this session as {}, an automatic title that replaced its name {}. After answering, "
        "put the name back without asking: the remote-sessions set_session_title tool with {}, or, without that tool, "
        "a signed-in browser: open https://claude.ai/code/{} and click the title. If neither is possible, tell the "
        "user in one line to rename it in the phone's list."
    ).format(json.dumps(title, ensure_ascii=False), json.dumps(name, ensure_ascii=False), *[me["bridgeSessionId"]] * 2)


AUTO_PLIST = os.path.join(HOME, "Library", "LaunchAgents", "com.github.hyunjae-labs.tendr.auto.plist")  # as in auto.py


def auto_mode_on():
    return os.path.exists(AUTO_PLIST)


def hook_main(stdin_text):
    """Entry for the hook: prints the hook JSON, or nothing."""
    try:
        sid = json.loads(stdin_text or "{}").get("session_id")
    except ValueError:
        return
    if not sid:
        return
    live = sessions()
    me = next((d for d in live if d.get("sessionId") == sid), None)
    if not me:
        return
    inst = installed_version_fast()
    state = load_json(NOTICE_STATE, {})
    text, new = decide(
        me,
        live,
        inst,
        state if isinstance(state, dict) else {},
        auto_on=auto_mode_on(),
        can_auto=sys.platform == "darwin",
    )
    # Only desktop-app sessions: the others send their name to the phone themselves. Once per wrong title.
    drift = phone_title_drift(me) if kind_of(me) == "desktop" else None
    told = dict(new.get("title_told") or {})
    if drift and told.get(sid) != drift[1]:
        text = " ".join(t for t in (text, drift_text(me, *drift)) if t)
        told[sid] = drift[1]
        new["title_told"] = told
    elif not drift and told.pop(sid, None):
        new["title_told"] = told  # fixed: the same title may be reported again later
    if new != state:
        save_json(NOTICE_STATE, new)
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}))


def later():
    inst = installed_version_fast()
    state = load_json(NOTICE_STATE, {})
    state = state if isinstance(state, dict) else {}
    state["later"] = inst
    state["later_at"] = int(time.time())
    save_json(NOTICE_STATE, state)
    return inst
