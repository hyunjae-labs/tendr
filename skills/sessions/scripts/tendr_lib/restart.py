"""Restarting, relinking, clearing a session in place, with the last safety look right before acting."""

import contextlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time

from .base import (
    LOCK_WAIT_S,
    ME,
    RC_LOGIN,
    RC_TRUSTED,
    RC_UP,
    RELAUNCH_WAIT_S,
    SESS_DIR,
    STATE_DIR,
    TERM_WAIT_S,
    HerdrError,
    alive,
    has_tmux,
    log,
    sh,
)
from .jobs import background_running, inventory, put_back, restore_file, show_inventory, transcript_of
from .process import carry_flags, launch_cmd, proc_argv, profile_env
from .sessions import (
    current_screen,
    kind_of,
    label,
    pane_of,
    pane_problem,
    reload,
    safe_to_type,
    same_session,
    wait_bridge,
    wait_idle,
    wait_ready,
    wait_session,
    wants_rc,
)
from .terminal import capture, draft, rc_dropped_screen, type_line


def reconnect_pane(d, fallback_restart=False):
    """Type /remote-control and wait for the session file to show a link."""
    p = pane_of(d)
    why = safe_to_type(d)  # last look, then type at once
    if why:
        return "left alone", why
    type_line(p, "/remote-control")
    link = wait_bridge(d["sessionId"], 20, old=d.get("bridgeSessionId"))
    if link:
        return "connected", link
    # The link can come back under the address it had. The file alone does not prove that (it may still show the dead
    # link), so the screen's last word must be that it is up.
    old, scr = d.get("bridgeSessionId"), current_screen(d)
    if old and (reload(d) or {}).get("bridgeSessionId") == old and RC_UP.search(scr) and not rc_dropped_screen(scr):
        return "connected", old
    if RC_LOGIN.search(capture(p, 15)) and fallback_restart:
        # Seen once (2026-12-20, a 2.1.347 process): the old process refused with '/login'. A fresh process works.
        r = do_restart(d["pid"], 60, reconnect=True)
        return ("connected after restart" if "remote:" in r and "remote: off" not in r else "failed"), r
    return "failed", capture(p, 8).strip()[-300:]


RESTART_LOCK = os.path.join(STATE_DIR, "restart.lock")


def outcome(r):
    """ok / hard / soft for a do_restart result. hard = the old process was stopped and no new one came up,
    soft = left alone (nothing was stopped)."""
    if r.startswith("restarted:"):
        return "ok"
    if r.startswith(("NOT restarted", "relaunched, but", "still running")):
        return "hard"
    return "soft"


def do_restart(
    pid, wait_limit, force=False, verify=False, reconnect=True, quiet_since=None, early_check=True, shared=False
):
    """Same conversation id, same name, same Remote Control link, same launch flags. Ended with SIGTERM so session
    crons carry over. Refuses if background work is running (it would die) unless force. shared: `update` restarts
    several at once; they share the lock with each other and still keep every other restart out."""
    try:
        with open(os.path.join(SESS_DIR, "{}.json".format(pid))) as fh:
            d = json.load(fh)
    except Exception:
        return "no session file for pid {}: nothing to restart".format(pid)
    p = pane_of(d)
    if not p:
        return "not a tmux or herdr session: {} sessions are restarted by {}".format(
            kind_of(d), "the desktop app (stop it, then wake it with a message)" if kind_of(d) == "desktop" else "hand"
        )
    # Everything slow happens first; the last checks run right before the signal, with nothing in between.
    argv = proc_argv(pid)
    if argv is None and not force:
        return (
            "could not read the session's command line (an npm-installed Claude Code overwrites it), so its flags "
            "(permission mode, model ...) would be lost: not restarted. --force restarts without them"
        )
    flags, dropped = carry_flags(argv or [])
    if not os.path.isdir(d["cwd"]):
        return "its folder is gone ({}): not restarted".format(d["cwd"])
    if not transcript_of(d["sessionId"]):
        return "no saved conversation yet (nothing to resume): not restarted"
    why = p.restartable()
    if why:
        return "{}: not restarted".format(why)
    # The self-restart worker skips this first look: the Bash call that started it may still be finishing and
    # would count as background work. It checks after the turn has ended, like everyone else (below).
    inv = inventory(d)
    if early_check and background_running(inv) and not force:
        return (
            "background work is running and would die, so not restarted. Retry when it ends, or --force "
            "(the restarted session decides whether to start it again):\n"
            + show_inventory(dict(inv, crons=[], wakeup=None))
        )
    end = time.time() + wait_limit
    while True:
        if not wait_idle(d, max(1, end - time.time())):
            return "not idle within {}s, left alone".format(wait_limit)
        bad = pane_problem(d)
        if bad:
            return bad + ": left alone"
        dr = draft(p)
        if dr is None:
            return "no input box on screen (a dialog or menu is open), left alone"
        if not dr:
            break
        log("unsent text in the input box:", dr[:80])
        if time.time() > end - 10:
            return "unsent text in the input box, left alone: {}".format(dr[:80])
        time.sleep(5)  # the user may be typing: wait for them to send or clear it
    inv = inventory(d)  # background work started during the wait?
    if background_running(inv) and not force:
        return "background work started while waiting, not restarted:\n" + show_inventory(
            dict(inv, crons=[], wakeup=None)
        )
    need_msg = bool(
        inv["wakeup"] or background_running(inv) or inv.get("crons_before_clear") or (verify and inv["crons"])
    )
    rf = restore_file(d, inv) if need_msg else None
    log("before stop:\n" + show_inventory(inv))
    d = reload(d)
    if not d or not same_session(d):
        return "the session ended while waiting: nothing to restart"
    sid, cwd, name = d["sessionId"], d["cwd"], d.get("name")
    rc = wants_rc(d, argv or [])
    # The claude this tool sees (the one `installed_version` read), by full path: the pane's shell may have an alias
    # or another install first on its PATH, and the session would come back on the old version.
    exe = shutil.which("claude") or "claude"
    cmd = launch_cmd(cwd, name, rc, flags, resume=sid, exe=exe)
    import fcntl

    os.makedirs(STATE_DIR, exist_ok=True)
    lock = open(RESTART_LOCK, "w")
    for _ in range(LOCK_WAIT_S):  # auto mode, `update` and manual restarts never overlap
        try:
            fcntl.flock(lock, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
            break
        except OSError:
            time.sleep(1)
    else:
        return "another restart held the lock for 2 minutes: left alone, retry"
    # Last look, then the signal at once: idle, nothing typed, pane usable, and not used since the caller looked.
    cur = reload(d)
    why = safe_to_type(d)
    if why or not cur or (quiet_since is not None and cur.get("statusUpdatedAt") != quiet_since):
        return "the session changed at the last moment ({}): left alone, retry".format(
            why or "used since the pass looked"
        )
    # Keep the pane open whatever its own command is: a pane started as `bash -c 'claude'` or `tmux new claude`
    # would close when claude exits, taking the session's window with it.
    try:
        p.keep_open(True)
    except RuntimeError as e:
        return "{}: not restarted".format(e)
    # SIGTERM, not /exit: /exit writes the session's crons as 'ended' and --resume will not bring them back;
    # SIGTERM leaves them, and they return under the same ids (tested on 2.1.332).
    os.kill(int(pid), 15)
    for _ in range(TERM_WAIT_S):
        if not alive(pid):
            break
        time.sleep(1)
    if alive(pid):
        p.keep_open(False)
        return "still running 30s after SIGTERM: look at the pane"
    # Only type the relaunch when the pane's shell is back in front: a wrapper that restarts claude by itself
    # would otherwise receive the command as a prompt.
    for _ in range(10):
        if p.shell_in_front():
            break
        time.sleep(0.5)
    else:
        p.keep_open(False)
        return "NOT restarted: stopped, but the pane's shell did not come back to the front (a wrapper running claude?): look at the pane"
    try:
        p.relaunch(cmd, cwd)
    except HerdrError as e:
        return "NOT restarted: stopped, then {}".format(e)
    finally:
        p.keep_open(False)
    new, st = wait_session(lambda x: x.get("sessionId") == sid and x.get("pid") != int(pid), p, after="--resume " + sid)
    if st == "trust":
        return "relaunched, but waiting on a trust prompt in the pane (answer it there)"
    if not new:
        return (
            "NOT restarted: no new process for this conversation within {}s. Pane:\n".format(RELAUNCH_WAIT_S)
            + capture(p, 12)[-500:]
        )
    wait_ready(p, 20)
    remote = "off"
    if rc:
        link = wait_bridge(sid, 15)
        if not link and reconnect and RC_TRUSTED in capture(p, 40):
            type_line(p, "/remote-control")  # links from before trusted devices cannot be reused (2026-12-20)
            link = wait_bridge(sid, 20)
            remote = "new link {}".format(link) if link else "failed (run: reconnect)"
        else:
            remote = "same link {}".format(link) if link else "not up yet (check: status)"
    r = "restarted: {} · version {} · same conversation {} · remote: {}".format(
        label(new), new.get("version"), sid[:8], remote
    )
    if dropped:
        r += "\nnot carried over from the old command line: {}".format(" ".join(dropped))
    if rf:
        r += "\n" + put_back(new, inv, rf)
    elif inv["crons"]:
        r += "\n{} cron(s) carry over under the same ids (use --verify to have the session confirm)".format(
            len(inv["crons"])
        )
    return r


def self_worker(kind, d, extra):
    """This session can only be stopped after its turn ends, and a child process would die with it.
    So a worker outside it waits for the turn to end, then acts: in its own tmux session for a tmux session,
    otherwise a detached process in its own process session."""
    os.makedirs(STATE_DIR, exist_ok=True)
    tn = "tendr-{}-{}".format(kind, d["pid"])
    lg = os.path.join(STATE_DIR, "{}.log".format(tn))
    cmd = "env {} TENDR_LOG=1 CLAUDE_PID={} {} {} _{}_worker {}{} > {} 2>&1".format(
        " ".join(shlex.quote(x) for x in profile_env()),
        d["pid"],
        shlex.quote(sys.executable),
        shlex.quote(ME),
        kind,
        d["pid"],
        extra,
        shlex.quote(lg),
    )
    if kind_of(d) == "tmux" and has_tmux():
        sh(
            ["tmux", "new-session", "-d", "-s", tn, "sh", "-c", cmd], check=True
        )  # sh, whatever the user's tmux shell is
    else:
        subprocess.Popen(
            ["sh", "-c", cmd],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    return lg


@contextlib.contextmanager
def no_restart_now():
    """Hold the restart lock if it is free. Yields False when a restart is running."""
    import fcntl

    os.makedirs(STATE_DIR, exist_ok=True)
    with open(RESTART_LOCK, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def exit_session(d):
    """Type /exit (which also ends its crons) into a session that was just checked. True once its process is gone."""
    p = pane_of(d)
    p.key("esc")
    type_line(p, "/exit")
    for _ in range(30):
        if not alive(d["pid"]):
            return True
        time.sleep(1)
    return False


def do_clear(d, wait, then=None):
    p = pane_of(d)
    if not wait_idle(d, wait):
        return "busy, not cleared"
    why = safe_to_type(d)
    if why:
        return "{}: not cleared".format(why)
    type_line(p, "/clear")
    if then:
        time.sleep(3)
        type_line(p, then)
    return "cleared: {}".format(d.get("name")) + (" · first message: {}".format(then[:60]) if then else "")
