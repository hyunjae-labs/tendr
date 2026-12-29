"""Live Claude Code sessions: finding them, telling their kind, and waiting until one is idle or up."""

import glob
import json
import os
import re
import shutil
import sys
import time

from .base import (
    BANNER,
    BUSY_MARK,
    IDLE_STEADY_S,
    RC_TRUSTED,
    RC_UP,
    READY,
    RELAUNCH_WAIT_S,
    SESS_DIR,
    SHELL_QUESTION,
    TRUST_PROMPT,
    ToolMissing,
    alive,
    has_tmux,
    log,
    sh,
)
from .process import proc_argv, proc_facts, proc_starts
from .terminal import HerdrPane, TmuxPane, bottom, capture, draft, rc_dropped_screen


def sessions():
    """Live sessions. A file left by a crashed session whose pid was later reused by another process is skipped:
    the process start time must match the session's startedAt."""
    out = []
    starts = None
    for f in glob.glob(os.path.join(SESS_DIR, "*.json")):
        try:
            with open(f) as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not alive(d.get("pid")):
            continue
        if d.get("startedAt"):
            starts = starts if starts is not None else proc_starts()
            st = starts.get(int(d["pid"]))
            if st is not None and abs(st - d["startedAt"] / 1000) > 120:
                continue
        out.append(d)
    return sorted(out, key=lambda d: (kind_of(d), d.get("name") or ""))


def reload(d):
    """The session's file as it is now, or None if the session ended (its file is removed on exit)."""
    try:
        with open(os.path.join(SESS_DIR, "{}.json".format(d["pid"]))) as fh:
            cur = json.load(fh)
    except Exception:
        return None
    if d.get("startedAt") and cur.get("startedAt") != d.get("startedAt"):
        return None  # the pid now belongs to a different session
    return cur


def same_session(d):
    """Still the same live session: its file exists for this pid, and the process is alive.
    Guards against a pid that was reused after the session ended while we waited."""
    cur = reload(d)
    return bool(cur) and alive(d["pid"]) and cur.get("startedAt") == d.get("startedAt")


MUX = ("tmux", "herdr")  # kinds tendr can drive: read the screen, type, restart in place


def kind_of(d):
    """tmux, herdr, desktop (the Claude desktop app) or terminal. Decided from the process itself: the session
    file's 'entrypoint' is inherited through the environment and once said claude-desktop for a CLI started in a
    herdr server that had been launched from a desktop session."""
    argv, env = proc_facts(d) if d.get("pid") else ([], {})
    return kind_from(d, argv, env)


def kind_from(d, argv, env):
    """kind_of without reading the process: pure, tested on its own."""
    # First: an app opened from a tmux or herdr pane (`open -a Claude`) hands that pane's variables to its sessions.
    if "--args-from-env" in argv or (argv and "/Application Support/Claude/" in argv[0]):
        return "desktop"
    if d.get("tmux"):
        return "tmux"
    if env.get("HERDR_PANE_ID") and env.get("HERDR_SOCKET_PATH"):
        return "herdr"
    if not argv and d.get("entrypoint") == "claude-desktop":
        return "desktop"
    return "terminal" if d.get("entrypoint") in (None, "cli", "claude-desktop") else d.get("entrypoint")


def label(d):
    return d.get("name") or "(no name) " + d.get("sessionId", "?")[:8]


def pane_of(d):
    """The pane this session runs in (TmuxPane or HerdrPane), or None for desktop and plain terminal sessions."""
    t = d.get("tmux")  # "session:@window.%pane"
    if t and "." in t and kind_of(d) == "tmux":
        return TmuxPane(t.split(":")[1].split(".")[1])
    if kind_of(d) == "herdr":
        env = proc_facts(d)[1]
        return HerdrPane(
            env["HERDR_PANE_ID"],
            env["HERDR_SOCKET_PATH"],
            env.get("HERDR_SESSION"),
            env.get("HERDR_BIN_PATH"),
            d["pid"],
        )
    return None


def can_drive(d):
    """The tool for this session's terminal is installed here."""
    k = kind_of(d)
    if k == "tmux":
        return has_tmux()
    if k == "herdr":
        b = proc_facts(d)[1].get("HERDR_BIN_PATH")
        return bool((b and os.path.exists(b)) or shutil.which("herdr"))
    return False


def tsess_of(d):
    t = d.get("tmux")
    return t.split(":")[0] if t else None


def own_pid():
    """The Claude Code process this tool runs under: CLAUDE_PID if set, else the nearest ancestor with a session file."""
    env = os.environ.get("CLAUDE_PID")
    if env:
        return env
    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            break
        if os.path.exists(os.path.join(SESS_DIR, "{}.json".format(pid))):
            return str(pid)
        out = sh(["ps", "-o", "ppid=", "-p", str(pid)]).strip()
        pid = int(out) if out.isdigit() else 1
    return None


def is_self(d):
    return str(d.get("pid")) == own_pid()


def find(key, fuzzy=False):
    """By exact name, tmux session name, pid, or session-id prefix (4+ chars); 'self' is this session.
    Part of a name matches only for read-only commands (fuzzy), so 'close api' can never hit 'api-prod'.
    Stops if more than one matches."""
    ss = sessions()
    if key == "self":
        hits = [d for d in ss if is_self(d)]
    else:
        hits = [d for d in ss if key in (d.get("name"), tsess_of(d), str(d.get("pid")))]
        if not hits and len(key) >= 4:
            hits = [d for d in ss if d.get("sessionId", "").startswith(key)]
        if not hits and fuzzy:
            hits = [d for d in ss if key.lower() in (d.get("name") or "").lower()]
    if not hits:
        sys.exit("no session matches '{}'. See: list".format(key))
    if len(hits) > 1:
        sys.exit(
            "more than one session matches; use the tmux name or pid: "
            + ", ".join("{} ({}, pid {})".format(d.get("name"), tsess_of(d) or kind_of(d), d["pid"]) for d in hits)
        )
    return hits[0]


def installed_version():
    """The Claude Code version on disk, or '?' (claude not on PATH): callers then compare nothing and change nothing."""
    try:
        m = re.search(r"\d+\.\d+\.\d+", sh(["claude", "--version"]))
    except ToolMissing:
        return "?"
    return m.group(0) if m else "?"


_LAST = [None]


def is_idle(d):
    cur = reload(d)
    if not cur:
        return False
    st = cur.get("status")
    spin = False
    p = pane_of(d)
    if p:
        spin = BUSY_MARK in bottom(p)
    if (st, spin) != _LAST[0]:
        log("status", st, "spinner", spin)
        _LAST[0] = (st, spin)
    return st in ("idle", "shell") and not spin  # shell = idle with a background shell running


def wait_idle(d, limit, steady=IDLE_STEADY_S):
    """Idle for `steady` seconds in a row. A single idle reading is not trusted: it flickers between turns.
    `limit` is for it to become idle: a steady stretch that has begun is watched to its end, or a small limit
    could never succeed."""
    end = time.time() + limit
    since = None
    while True:
        if is_idle(d):
            since = since or time.time()
            if time.time() - since >= steady:
                return True
        else:
            since = None
            if time.time() >= end:
                return False
        time.sleep(2)


def wait_shell(target, limit=20):
    """Wait until a new shell has finished starting (its screen stops changing). Returns the question if it asks
    one (oh-my-zsh's periodic 'Would you like to update? [Y/n]' ate the first keys of a typed command, 2026-12-20),
    else None. Nobody's question is answered for them."""
    last, stable, end = None, 0, time.time() + limit
    while time.time() < end:
        scr = capture(target, 10).rstrip()
        stable = stable + 1 if (scr and scr == last) else 0
        last = scr
        if stable >= 2:
            lines = [line for line in scr.splitlines() if line.strip()]
            if lines and SHELL_QUESTION.search(lines[-1]):
                return lines[-1].strip()
            return None
        time.sleep(0.7)
    return None


def wait_ready(target, limit=60):
    end = time.time() + limit
    while time.time() < end:
        scr = capture(target, 30)
        if TRUST_PROMPT.search(scr):
            return "trust"
        if READY.search(scr):
            return "ready"
        time.sleep(2)
    return None


def wait_bridge(sid, limit=20, old=None):
    """Remote Control is up when the session file carries a bridgeSessionId (a different one than `old`, if given)."""
    end = time.time() + limit
    while time.time() < end:
        for d in sessions():
            b = d.get("bridgeSessionId")
            if d.get("sessionId") == sid and b and b != old:
                return b
        time.sleep(2)
    return None


def current_screen(d, lines=200):
    """The pane's text since the current process printed its banner: the previous process's last words
    (an old 'Remote Control disconnected', say) are not this one's."""
    scr = capture(pane_of(d), lines)
    i = scr.rfind(BANNER)
    return scr[i:] if i >= 0 else scr


def rc_dropped(d, argv=None):
    """A tmux session whose link is gone. The file can still carry a dead bridgeSessionId for a while,
    so the screen is checked too (2026-12-20, trusted devices)."""
    if kind_of(d) not in MUX:
        return False
    if can_drive(d) and rc_dropped_screen(current_screen(d)):
        return True
    return not d.get("bridgeSessionId") and wants_rc(d, argv if argv is not None else (proc_argv(d["pid"]) or []))


def rc_linked(d):
    """A working Remote Control link right now: a bridgeSessionId in the session file and no later drop on the
    pane's screen. Unlike rc_dropped, this does not ask whether the session ever wanted a link, so a session that
    was started without one reads as not linked (2026-12-21: reconnect said 'already connected' for one)."""
    if not d.get("bridgeSessionId"):
        return False
    return not (kind_of(d) in MUX and can_drive(d) and rc_dropped_screen(current_screen(d)))


def rc_trusted_drop(d):
    """Only the drop that /remote-control is known to fix: a link made before trusted devices (2026-12-20).
    Auto mode relinks only this one, so a link the user turned off on purpose stays off."""
    if kind_of(d) not in MUX or not can_drive(d):
        return False
    scr = current_screen(d)
    i = scr.rfind(RC_TRUSTED)
    return i >= 0 and not RC_UP.search(scr[i:]) and wants_rc(d, proc_argv(d["pid"]) or [])


def wants_rc(d, argv):
    return bool(d.get("bridgeSessionId")) or bool(argv and any(a.split("=")[0] == "--remote-control" for a in argv))


def pane_problem(d):
    """Why typing into this session's pane would be unsafe, or None (see TmuxPane.problem / HerdrPane.problem)."""
    p = pane_of(d)
    if not p:
        return "not in tmux or herdr"
    return p.problem(d["pid"])


def wait_session(match, pane=None, limit=RELAUNCH_WAIT_S, after=None):
    """Wait for a Claude Code session file that satisfies match(d) — proof a process really started, unlike
    prompt text on screen, which can be left over from the process that just ended. Returns (d, None),
    (None, 'trust') if a trust prompt is waiting, or (None, None) on timeout."""
    end = time.time() + limit
    while time.time() < end:
        hit = next((x for x in sessions() if match(x)), None)
        if hit:
            return hit, None
        if pane:
            scr = capture(pane, 60)
            if after and after in scr:
                scr = scr[scr.rindex(after) :]  # only what came after our command, not the old session's last frame
            if TRUST_PROMPT.search("\n".join(scr.splitlines()[-15:])):
                return None, "trust"
        time.sleep(2)
    return None, None


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def older(v, inst):
    return inst != "?" and vtuple(v) < vtuple(inst)


def safe_to_type(d):
    """The one check before typing into a session or stopping it, used everywhere: None if safe, else why not.
    Still the same live process, idle right now, its pane really holds it and is not in a mode, an input box is
    on screen and it holds nothing the user typed."""
    if not same_session(d):
        return "the session ended"
    if not is_idle(d):
        return "busy"
    bad = pane_problem(d)
    if bad:
        return bad
    dr = draft(pane_of(d))
    if dr is None:
        return "no input box on screen (a dialog or menu is open)"
    if dr:
        return "unsent text in the input box: {}".format(dr[:80])
    return None
