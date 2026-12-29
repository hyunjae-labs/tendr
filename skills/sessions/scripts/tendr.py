#!/usr/bin/env python3
"""tendr: keep long-running Claude Code sessions current, connected, and safe to restart.

Claude Code runs in four ways, and each needs different handling:
  tmux      the CLI inside tmux. Survives closed windows and app restarts; other
            sessions can read its screen and type into it. A new Claude Code
            version is installed on disk, but a running session keeps the old
            one until it is restarted.
  herdr     the CLI inside herdr (herdr.dev). The same as tmux.
  desktop   started by the Claude desktop app. The app owns the process, updates
            Claude Code by itself when every session is idle, and restarts a
            stopped session when a message arrives.
  terminal  the CLI in a plain terminal window. Dies with its window; nothing
            else can type into it.

Every live session writes ~/.claude/sessions/<pid>.json (name, folder, id, version,
tmux pane, idle/busy, Remote Control link). tendr reads those files, the
transcripts in ~/.claude/projects, and (for tmux and herdr) the screen of each pane.

Usage: python3 tendr.py <command> ...   (python3 tendr.py -h for the list)"""

import argparse
import glob
import json
import os
import re
import shlex
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from fork_session import rewrite
from tendr_lib import archived, notice
from tendr_lib.auto import cmd_auto
from tendr_lib.base import (
    HOME,
    PROJ_DIR,
    RC_TRUSTED,
    RC_URL,
    SESS_DIR,
    SHELLS,
    STATE_DIR,
    HerdrError,
    ToolMissing,
    alive,
    exact,
    has_tmux,
    log,
    sh,
    tmux_has,
    to_epoch,
)
from tendr_lib.inbound import cmd_inbound
from tendr_lib.jobs import background_running, inventory, phone_archive, show_inventory, transcript_of
from tendr_lib.process import launch_cmd
from tendr_lib.restart import do_clear, do_restart, exit_session, outcome, reconnect_pane, self_worker
from tendr_lib.sessions import (
    MUX,
    can_drive,
    current_screen,
    find,
    installed_version,
    is_self,
    kind_of,
    label,
    older,
    pane_of,
    rc_dropped,
    rc_linked,
    safe_to_type,
    same_session,
    sessions,
    tsess_of,
    wait_bridge,
    wait_idle,
    wait_session,
    wait_shell,
)
from tendr_lib.terminal import capture, draft, herdr_new_pane, type_line

DESKTOP_RESTART = (
    "a desktop-app session cannot start itself again. When the user asks this session to restart, fork it: start_session "
    'with context "fork", initiation "user_asked" and this session\'s title, then tell the user to go on in the new session '
    "and archive this one, and that the phone does not show the earlier messages in the new one (it remembers them; "
    "they stay readable in this one). Do not stop this session or ask another session to wake it, even if that was done before "
    "(tendr 0.9.10 and older). For another session, the user asks that session itself."
)


def cmd_where(a):
    me = next((d for d in sessions() if is_self(d)), None)
    k = (
        kind_of(me)
        if me
        else (
            "tmux"
            if os.environ.get("TMUX")
            else "herdr"
            if os.environ.get("HERDR_PANE_ID")
            else "desktop"
            if os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "claude-desktop"
            else "terminal"
        )
    )
    print("this session: {}{}".format(k, " · {} · id {}".format(me.get("name"), me["sessionId"][:8]) if me else ""))
    if sys.platform == "win32":
        print("Windows: not supported yet; every other tendr command refuses to run here")
        return
    print(
        "tmux installed: {} · herdr installed: {}".format(
            "yes" if has_tmux() else "no", "yes" if shutil.which("herdr") else "no"
        )
    )
    if k in MUX:
        print("here: list, status, restart (self too), update, reconnect, clear, close, jobs, auto" + ", new, restore")
        print(
            "updates: a new Claude Code version is installed on disk, but this process keeps the old one until restarted (update, or auto on)"
        )
    elif k == "desktop":
        print("here: list, status, jobs, stop; tmux sessions can still be restarted and reconnected from here")
        print(
            "updates: the desktop app updates Claude Code itself when every session is idle, then restarts sessions on their next message"
        )
        print(
            "revive a stopped desktop session: send it a message with the app's session tools (same conversation, same Remote Control link)"
        )
        print("restart: " + DESKTOP_RESTART)
    else:
        print("this session dies with its terminal window, and nothing else can type into it")
        print("for restarts and remote fixes, run Claude Code inside tmux (tendr new) or in the desktop app")


def mem_mb(pids):
    """Memory per pid in MB, the way Activity Monitor counts it (footprint on macOS, RSS elsewhere)."""
    out = {}
    if not pids:
        return out
    if sys.platform == "darwin":
        r = sh(["footprint"] + sum([["-p", str(p)] for p in pids], []), timeout=120)
        for m in re.finditer(r"^\S.*?\[(\d+)\].*?Footprint:\s*([\d.]+)\s*(KB|MB|GB)", r, re.M):
            out[int(m.group(1))] = float(m.group(2)) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[m.group(3)]
    else:
        for line in sh(["ps", "-o", "pid=,rss=", "-p", ",".join(map(str, pids))]).splitlines():
            p, r = line.split()
            out[int(p)] = int(r) / 1024
    return out


def descendants(pid, table):
    out = []
    for k in table.get(pid, []):
        out += [k] + descendants(k, table)
    return out


def cmd_list(a):
    inst = installed_version()
    ss = sessions()
    mem = {}
    if a.mem:
        table = {}
        for line in sh(["ps", "-Ao", "pid=,ppid="]).splitlines():
            p, pp = line.split()
            table.setdefault(int(pp), []).append(int(p))
        tree = {d["pid"]: [d["pid"]] + descendants(d["pid"], table) for d in ss}
        m = mem_mb(sorted({p for ps_ in tree.values() for p in ps_}))
        mem = {pid: (m.get(pid, 0), sum(m.get(x, 0) for x in ps_[1:])) for pid, ps_ in tree.items()}
    print("installed Claude Code {}".format(inst))
    for d in ss:
        k = kind_of(d)
        tag = []
        if is_self(d):
            tag.append("this session")
        tag.append(
            "archived on the phone, still running"
            if phone_archive(d)
            else "remote"
            if d.get("bridgeSessionId")
            else "no remote"
        )
        if k == "desktop":
            tag.append("version {} (managed by the app)".format(d.get("version")))
        elif older(d.get("version"), inst):
            tag.append("OLD {} (restart to update)".format(d.get("version")))
        if d["pid"] in mem:
            s, c = mem[d["pid"]]
            tag.append("mem {:.0f}+{:.0f} MB".format(s, c))
        where = d.get("tmux") or (str(pane_of(d)) if k == "herdr" else k)
        print(
            "- {} | {} | {} | {} | id {} | {}".format(
                d.get("name") or "(no name)",
                where,
                d.get("status"),
                d["cwd"].replace(HOME, "~"),
                d["sessionId"][:8],
                " · ".join(tag),
            )
        )
    if a.mem and mem:
        print(
            "total {:.1f} GB (session + its MCP servers; each session starts its own MCP servers)".format(
                sum(s + c for s, c in mem.values()) / 1024
            )
        )


def auth():
    try:
        return json.loads(sh(["claude", "auth", "status"]))
    except Exception:
        return {}


def cmd_status(a):
    au = auth()
    if au and not au.get("loggedIn"):
        print(
            "not signed in: the user runs `claude auth login` in a terminal (Claude types a sign-in code only if the "
            "user's own instructions allow it). Still not signed in after that on macOS: see references/sign-in.md in "
            "this skill's folder"
        )
    if au.get("loginExpiresAt"):
        dl = (to_epoch(au["loginExpiresAt"]) - time.time()) / 86400
        print(
            "login expires {} (in {:.1f} days){}".format(
                time.strftime("%m-%d %H:%M", time.localtime(to_epoch(au["loginExpiresAt"]))),
                dl,
                "  <- soon: run `claude auth login` in a terminal" if dl < 5 else "",
            )
        )
    inst = installed_version()
    print("installed Claude Code {}".format(inst))
    old, mcp, down, desk, away = [], [], [], [], []
    for d in sessions():
        k = kind_of(d)
        mj = os.path.join(d["cwd"], ".mcp.json")
        if os.path.exists(mj) and os.path.getmtime(mj) > d.get("startedAt", 0) / 1000:
            mcp.append(label(d) + (" (desktop: stop it, it loads them on its next message)" if k == "desktop" else ""))
        if k == "desktop":
            desk.append("{} ({})".format(label(d), d.get("version")))
            continue
        if phone_archive(d):
            away.append(label(d))
            continue
        if older(d.get("version"), inst):
            old.append("{} ({})".format(label(d), d.get("version")))
        if k in MUX and rc_dropped(d):
            down.append(label(d) + (" (trusted devices)" if can_drive(d) and RC_TRUSTED in current_screen(d) else ""))
    print("running an old version (update restarts them):", ", ".join(old) or "none")
    print("Remote Control dropped (reconnect --all):", ", ".join(down) or "none")
    if away:
        print("archived on the phone, still running (close --archived ends them):", ", ".join(away))
    if archived.is_on():
        print("sessions archived on the phone are closed by themselves (close --archived --auto 0 turns it off)")
    print(".mcp.json changed after start (restart to load):", ", ".join(mcp) or "none")
    if desk:
        print("desktop app sessions (the app applies updates itself):", ", ".join(desk))
    bad = name_fixes(sessions()) if prefix_on() else []
    if bad:
        print("names without their environment prefix (the phone cuts long names, so the prefix goes first):")
        for line in bad:
            print("  " + line)
    for d in sessions():
        drift = notice.phone_title_drift(d)
        if drift:
            print(
                "the phone shows another name: {1} -> {0} (remote set_session_title({2}, title), or click the title at "
                "https://claude.ai/code/{2})".format(*drift, d["bridgeSessionId"])
            )
    print(
        "(user-scope MCP servers from `claude mcp add` live in ~/.claude.json, which changes all the time: restart the sessions you added one for)"
    )


def cmd_jobs(a):
    d = find(a.session, fuzzy=True)
    print(
        "{} | {} | started {}".format(
            d.get("name"),
            d.get("tmux") or pane_of(d) or kind_of(d),
            time.strftime("%m-%d %H:%M", time.localtime(d.get("startedAt", 0) / 1000)),
        )
    )
    print(show_inventory(inventory(d), a.full))


def cmd_restart(a):
    d = find(a.session)
    if kind_of(d) == "desktop":
        sys.exit("nothing was stopped. " + DESKTOP_RESTART)
    print("dies or carries over if stopped:\n" + show_inventory(inventory(d)))
    if is_self(d):
        if kind_of(d) not in MUX:
            sys.exit("this session runs in a plain terminal: the user types /restart in it")
        lg = self_worker("restart", d, (" --force" if a.force else "") + (" --verify" if a.verify else ""))
        print(
            "this is the calling session: it restarts after this turn ends (waits up to 30 min). Log: {}. End the turn now.".format(
                lg
            )
        )
        return
    print(do_restart(d["pid"], a.wait, a.force, a.verify))


def cmd_restart_worker(a):
    log(do_restart(int(a.pid), 1800, a.force, a.verify, early_check=False))


UPDATE_AT_ONCE = 8  # each new claude also starts its MCP servers


def restart_first_then_rest(rows, restart, show):
    """Restart one session; only when it came back, the rest at the same time. False (and nothing more is stopped)
    as soon as one was stopped and did not come back: a broken new version must not take every session down."""

    def run(d, shared):
        try:
            return restart(d, shared)
        except Exception as e:  # it may have been stopped already
            return "NOT restarted: {}: {}".format(type(e).__name__, e)

    rows = list(rows)
    while rows:
        d = rows.pop(0)
        r = run(d, False)
        show(d, r)
        if outcome(r) == "hard":
            return False
        if outcome(r) == "ok":
            break  # one that was left alone proves nothing about the new version: try the next
    good = True
    if rows:
        with ThreadPoolExecutor(UPDATE_AT_ONCE) as ex:
            jobs = {ex.submit(run, d, True): d for d in rows}
            for f in as_completed(jobs):
                if f.cancelled():
                    continue
                show(jobs[f], f.result())
                if outcome(f.result()) == "hard":
                    good = False
                    for j in jobs:
                        j.cancel()
    return good


def cmd_update(a):
    inst = installed_version()
    stale = [d for d in sessions() if kind_of(d) in MUX and older(d.get("version"), inst)]
    me = [d for d in stale if is_self(d)]
    away = [d for d in stale if not is_self(d) and phone_archive(d)]
    stale = [d for d in stale if d not in away]
    others = [d for d in stale if not is_self(d)]
    print("installed {} · {} tmux/herdr session(s) on an older version".format(inst, len(stale)))
    for d in stale:
        print("- {} ({}){}".format(d.get("name"), d.get("version"), " · this session, last" if is_self(d) else ""))
    if away:
        print(
            "left out, because a restart would put them back on the phone, where the user archived them (`close "
            "--archived` ends them, `restart <s>` updates one and brings it back): {}".format(
                ", ".join(label(d) for d in away)
            )
        )
    if a.dry_run or not stale:
        return
    others.sort(key=lambda d: d.get("status") != "idle")  # do not make everyone wait for a working one
    good = restart_first_then_rest(
        others,
        lambda d, shared: do_restart(d["pid"], a.wait, shared=shared),
        lambda d, r: print("== {}\n{}".format(d.get("name"), r), flush=True),
    )
    if not good:
        sys.exit(
            "stopped here: a session did not come back. The ones not listed above were left running; look at its pane"
        )
    if me:
        lg = self_worker("restart", me[0], "")
        print("== this session restarts after the turn ends. Log: {}".format(lg))


def cmd_reconnect(a):
    if a.all:
        targets = [d for d in sessions() if rc_dropped(d) and not phone_archive(d)]
    elif a.session:
        targets = [find(a.session)]
    else:
        sys.exit("give a session or --all")
    if not targets:
        print("no tmux or herdr session has a dropped Remote Control link")
    new_address = False
    for d in targets:
        if kind_of(d) == "desktop":
            print(
                "- {}: desktop session; turn Remote Control on in the app (a new link asks for approval on the computer)".format(
                    label(d)
                )
            )
            continue
        if kind_of(d) not in MUX:
            print(
                "- {}: {} session; type /remote-control in its own window (nothing else can type into it)".format(
                    label(d), kind_of(d)
                )
            )
            continue
        if (not rc_dropped(d)) if a.all else rc_linked(d):
            print("- {}: already connected ({})".format(d.get("name"), d.get("bridgeSessionId") or "link on screen"))
            continue
        if not wait_idle(d, a.wait):
            print("- {}: busy, left alone".format(d.get("name")))
            continue
        dr = draft(pane_of(d))
        if dr is None or dr:
            print(
                "- {}: {}, left alone".format(
                    d.get("name"),
                    "no input box on screen" if dr is None else "unsent text in the input box: " + dr[:60],
                )
            )
            continue
        path = transcript_of(d["sessionId"])
        before = links_in(sh(["tail", "-c", "300000", path])) if path else set()
        st, info = reconnect_pane(d, fallback_restart=not a.no_restart)
        print(
            "- {}: {} {}".format(d.get("name"), st, info if st != "failed" or len(info) < 300 else info[-300:]),
            flush=True,
        )
        new_address = new_address or (st.startswith("connected") and not any(x in info for x in before))
    if new_address:
        print(
            "note: a new link is a new address on the phone, and the phone does not show the earlier messages (the conversation itself is intact)"
        )


def cmd_clear(a):
    d = find(a.session)
    if kind_of(d) == "desktop":
        sys.exit(
            "desktop session: clear it in the app (the app only lets a session clear itself or sessions it started)"
        )
    if kind_of(d) not in MUX:
        sys.exit("{} session: type /clear in its own window (nothing else can type into it)".format(kind_of(d)))
    if is_self(d):
        lg = self_worker("clear", d, " --then {}".format(shlex.quote(a.then)) if a.then else "")
        print("this is the calling session: it is cleared after this turn ends. Log: {}. End the turn now.".format(lg))
        return
    print(do_clear(d, a.wait, a.then))


def cmd_clear_worker(a):
    d = next((x for x in sessions() if str(x["pid"]) == a.pid), None)
    log(do_clear(d, 1800, a.then) if d else "session not found")


ENV_TAG = {"tmux": "tmux", "herdr": "herdr", "desktop": "app"}


def env_name(name, kind):
    """A session name that starts with where it runs, "(tmux) ", "(herdr) " or "(app) ", so the phone's session list
    shows it even when the rest is cut off (2026-12-21 user: prefix, not suffix, because long names hide the end).
    An old environment prefix is replaced, so a session restored somewhere else is renamed. Pure: tested."""
    if not name:
        return name
    return "({}) {}".format(ENV_TAG[kind], strip_env(name))


def strip_env(name):
    """The name without an environment prefix "(tmux) " etc. An ending such as "-app" stays: 0.3.0 wrote the
    environment there, but nothing tells that from a real name such as "mobile-app". Pure: tested."""
    if not name:
        return name
    m = re.match(r"^\((?:{})\)\s*".format("|".join(ENV_TAG.values())), name)
    if m and len(name) > m.end():
        name = name[m.end() :]
    return name


def pick_name(custom, app_title, ai):
    """The name to resume a conversation under: the one set by hand (customTitle, the last one), else the title the
    desktop app shows for it, else Claude Code's automatic title (aiTitle, the last one). Before 2026-12-21 only
    customTitle was read, so a conversation never named by hand came back without a name and without a prefix,
    on this computer and on the phone. Pure: tested."""
    for n in (custom[-1] if custom else None, app_title, ai[-1] if ai else None):
        if n and n.strip():
            return n.strip()
    return None


def prefix_on():
    """Environment prefixes on names are on unless TENDR_NAME_PREFIX is 0/off/no/false."""
    return os.environ.get("TENDR_NAME_PREFIX", "1").strip().lower() not in ("0", "off", "no", "false")


def name_fixes(rows):
    """For each running session whose name does not start with its environment prefix: what to rename, in the app and
    on the phone. The phone lists the claude.ai Remote Control session (bridgeSessionId), titled once when the link
    was made: renaming in the app does not reach it (2026-12-21). Pure on the given rows: tested."""
    out = []
    for d in rows:
        k = kind_of(d)
        if k not in ENV_TAG:
            continue
        name = d.get("name") or ""
        want = env_name(name, k) if name else None
        if not want or want == name:
            continue
        how = (
            "app: set_session_title({}, title)".format(d.get("hostSessionId") or "local_...")
            if k == "desktop"
            else "type /rename {} in it, or restart it with that name".format(want)
        )
        phone = (
            "; phone: remote set_session_title({}, title)".format(d["bridgeSessionId"])
            if d.get("bridgeSessionId")
            else ""
        )
        note = (
            " [desktop: the app's title (list_sessions) can differ from this file name; put the prefix on the app's title]"
            if k == "desktop"
            else ""
        )
        out.append("{} -> {} ({}{}){}".format(name, want, how, phone, note))
    return out


def phone_link(sid, target=None):
    """The phone address of a session: from its bridgeSessionId, else the last one printed in its pane."""
    for d in sessions():
        if d.get("sessionId") == sid and d.get("bridgeSessionId"):
            return "https://claude.ai/code/" + d["bridgeSessionId"]
    if target is not None:
        urls = RC_URL.findall(capture(target))
        if urls:
            return urls[-1]
    return None


def ensure_link(sid, target, limit=20):
    """Wait for Remote Control to come up; if it does not, type /remote-control once. Returns the phone link or None.
    restore used to print 'up' with no link at all (2026-12-21)."""
    if wait_bridge(sid, limit):
        return phone_link(sid, target)
    d = next((x for x in sessions() if x.get("sessionId") == sid), None)
    if d and kind_of(d) in MUX:
        st, info = reconnect_pane(d)
        if st.startswith("connected"):
            return phone_link(sid, target)
    return None


def send_brief(target, path):
    """Type one line telling the new session to read its brief, then check it was submitted (empty input box)."""
    time.sleep(2)
    dr = draft(target)
    if dr is None or dr:
        return "not sent: {}".format("no input box on screen" if dr is None else "the input box already holds text")
    type_line(target, "Read {} and do what it says (a brief from the session that opened you).".format(path))
    time.sleep(1)
    left = draft(target)
    return "sent" if left == "" else "typed but maybe not submitted (input box: {!r}); check the pane".format(left)


NO_MUX_HELP = (
    "neither tmux nor herdr is installed, so tendr cannot open a session in another folder.\n"
    "- At the computer: the app's own new-session tool works for any folder.\n"
    "- Over Remote Control (the app refuses another folder there): open the session in the calling session's own "
    "folder and tell it, first line of its brief, to work in {folder} by absolute paths and to read {folder}/CLAUDE.md "
    "(and the project's memory) itself. Tell the user in one line that this is the only way left and what it loses: "
    "that folder's CLAUDE.md and memory are not loaded automatically.\n"
    "- `claude --desktop` does not help remotely: it only opens an empty new-session view on the computer.\n"
    "- To get the real thing: brew install tmux (or herdr from herdr.dev), then run new again."
)


def pick_mux(choice, in_herdr, tmux_ok, herdr_ok):
    """Where new and restore open sessions: --in if given, else herdr when the caller itself runs in herdr, else
    tmux, else herdr. Pure: tested. Returns (kind, None) or (None, why not)."""
    have = {"tmux": tmux_ok, "herdr": herdr_ok}
    if choice:
        return (choice, None) if have[choice] else (None, "{} is not installed".format(choice))
    if in_herdr and herdr_ok:
        return "herdr", None
    if tmux_ok:
        return "tmux", None
    if herdr_ok:
        return "herdr", None
    return None, "neither tmux nor herdr is installed (brew install tmux, or herdr from herdr.dev)"


def mux_for(a):
    k, why = pick_mux(
        getattr(a, "into", None), bool(os.environ.get("HERDR_PANE_ID")), has_tmux(), bool(shutil.which("herdr"))
    )
    if not k:
        sys.exit(why)
    return k


def in_pane(x, pane):
    """Session file x runs in this herdr pane (same pane id on the same server)."""
    if kind_of(x) != "herdr":
        return False
    try:
        p = pane_of(x)
    except Exception:
        return False
    return bool(p) and p.pane_id == pane.pane_id and os.path.realpath(p.socket) == os.path.realpath(pane.socket)


def start_in_herdr(folder, label, cmd, match, limit):
    """Open a herdr workspace in folder, type cmd at its shell and wait for the session file match() wants.
    Returns (pane, session or None, 'trust' / question / None)."""
    p = herdr_new_pane(folder, label)
    time.sleep(1)
    q = wait_shell(p)
    if q:
        return p, None, "question: " + q
    p.text(cmd)
    p.key("enter")
    hit, st = wait_session(lambda x: match(x) and in_pane(x, p), p, limit)
    return p, hit, st


def herdr_where(p):
    return "herdr session {} · pane {} (open it with: herdr{})".format(
        p.session, p.pane_id, "" if p.session == "default" else " --session " + p.session
    )


def cmd_new(a):
    if a.brief:
        a.brief = os.path.abspath(os.path.expanduser(a.brief))
        if not os.path.isfile(a.brief):
            sys.exit("no such brief file: {}".format(a.brief))
    k, why = pick_mux(
        getattr(a, "into", None), bool(os.environ.get("HERDR_PANE_ID")), has_tmux(), bool(shutil.which("herdr"))
    )
    if not k:
        if not has_tmux() and not shutil.which("herdr"):
            sys.exit(NO_MUX_HELP.format(folder=os.path.abspath(os.path.expanduser(a.folder))))
        sys.exit(why)
    kind = k
    if prefix_on():
        a.name = env_name(a.name, kind)
    if kind == "herdr":
        return new_in_herdr(a)
    if not has_tmux():
        sys.exit("tmux is not installed (brew install tmux / apt install tmux)")
    folder = os.path.abspath(os.path.expanduser(a.folder))
    if not os.path.isdir(folder):
        sys.exit("no such folder: {}".format(folder))
    # tmux itself turns "." and ":" into "_", and the session would not be found under the name asked for.
    tname = (
        re.sub(r"[.:]", "_", a.tmux or "")
        or re.sub(r"[^A-Za-z0-9_-]+", "-", os.path.basename(folder)).strip("-").lower()
        or "claude"
    )
    if tmux_has(tname):
        sys.exit("tmux session '{}' already exists: pick another with --tmux".format(tname))
    sh(["tmux", "new-session", "-d", "-s", tname, "-x", "200", "-y", "50", "-c", folder], check=True)
    time.sleep(1)
    flags = ["--dangerously-skip-permissions"] if a.skip_permissions else []
    q = wait_shell(exact(tname))
    if q:
        sys.exit(
            "tmux {} was made, but its shell is asking something, so nothing was typed: {}\n"
            "answer it there (tmux attach -t {}), then run new again with --tmux another-name, or start claude in it".format(
                tname, q, tname
            )
        )
    t0 = time.time()
    sh(["tmux", "send-keys", "-t", exact(tname), launch_cmd(folder, a.name, not a.no_rc, flags), "Enter"])
    hit, st = wait_session(
        lambda x: x.get("tmux", "").split(":")[0] == tname and x.get("startedAt", 0) / 1000 >= t0 - 5, exact(tname), 60
    )
    st = "ready" if hit else st
    if st == "trust":
        print(
            "started in tmux {}, waiting on the folder-trust prompt. A first run in a folder asks whether to trust it "
            "(and, if CLAUDE.md imports files outside it, whether to allow that). Answer in the pane: tmux attach -t {}".format(
                tname, tname
            )
            + (
                "\nbrief not sent yet: after the prompt, type in the pane: Read {} and do what it says.".format(a.brief)
                if a.brief
                else ""
            )
        )
        return
    time.sleep(3)
    print("{}: tmux {} · name {}".format("started" if st else "no prompt within 60s, check the pane", tname, a.name))
    if not st:
        print(capture(exact(tname), 20))
        return
    link = ensure_link(hit["sessionId"], exact(tname)) if (hit and not a.no_rc) else None
    if link:
        print("phone link:", link)
    elif not a.no_rc:
        print("no Remote Control link yet: run  reconnect {}".format(shlex.quote(a.name)))
    if a.brief:
        print("brief:", send_brief(exact(tname), a.brief))


def new_in_herdr(a):
    folder = os.path.abspath(os.path.expanduser(a.folder))
    if not os.path.isdir(folder):
        sys.exit("no such folder: {}".format(folder))
    flags = ["--dangerously-skip-permissions"] if a.skip_permissions else []
    t0 = time.time()
    p, hit, st = start_in_herdr(
        folder,
        a.name,
        launch_cmd(folder, a.name, not a.no_rc, flags),
        lambda x: x.get("startedAt", 0) / 1000 >= t0 - 5,
        60,
    )
    if st and st.startswith("question: "):
        sys.exit(
            "herdr workspace {} was made, but its shell is asking something, so nothing was typed: {}\n"
            "answer it there ({}), then start claude in it".format(a.name, st[10:], herdr_where(p))
        )
    if st == "trust":
        print(
            "started in {}, waiting on the folder-trust prompt. A first run in a folder asks whether to trust it; "
            "answer it in that pane".format(herdr_where(p))
            + (
                "\nbrief not sent yet: after the prompt, type in the pane: Read {} and do what it says.".format(a.brief)
                if a.brief
                else ""
            )
        )
        return
    time.sleep(3)
    print(
        "{}: {} · name {}".format("started" if hit else "no session within 60s, check the pane", herdr_where(p), a.name)
    )
    if not hit:
        print(capture(p, 20))
        return
    link = ensure_link(hit["sessionId"], p) if not a.no_rc else None
    if link:
        print("phone link:", link)
    elif not a.no_rc:
        print("no Remote Control link yet: run  reconnect {}".format(shlex.quote(a.name)))
    if a.brief:
        print("brief:", send_brief(p, a.brief))


def cmd_close(a):
    if bool(a.session) == a.archived:
        sys.exit("give one session, or --archived")
    if a.auto is not None:
        if not a.archived:
            sys.exit("--auto goes with --archived")
        return archived.switch(a.auto == "1")
    if not a.archived:
        return close_one(find(a.session), a)
    rows = [d for d in sessions() if not is_self(d) and phone_archive(d)]
    if not rows:
        print("no tmux or herdr session was archived on the phone")
    for d in rows:
        inv = inventory(d)
        if a.yes and phone_archive(d) == "used since":
            print("{}: not closed, it was used again since it was archived (close it by name)".format(label(d)))
            continue
        if a.yes and (background_running(inv) or inv["crons"] or inv["wakeup"]):
            print(
                "{}: not closed, this would end with it (close it by name):\n{}".format(label(d), show_inventory(inv))
            )
            continue
        try:
            close_one(d, a, inv)
        except (SystemExit, HerdrError) as e:  # busy, unsent text or a pane in trouble: the others can still be closed
            print(e)


def new_work(before, after):
    """What would end with the session now and was not there in the earlier inventory. Pure: tested."""

    def shell(kid):
        return kid.split(" · ")[0]  # its pid; the rest holds the running time

    crons, tasks = ({x["id"] for x in before[k]} for k in ("crons", "tasks"))
    kids = {shell(k) for k in before["kids"]}
    return dict(
        after,
        crons=[c for c in after["crons"] if c["id"] not in crons],
        tasks=[t for t in after["tasks"] if t["id"] not in tasks],
        kids=[k for k in after["kids"] if shell(k) not in kids],
        wakeup=None if before["wakeup"] else after["wakeup"],
    )


def close_one(d, a, inv=None):
    if is_self(d):
        sys.exit(
            "not closing the calling session: the user types /exit in it, or closes it from another session or terminal"
        )
    if kind_of(d) not in MUX:
        sys.exit("{} session: use stop".format(kind_of(d)))
    print("{} | {} | {}".format(d.get("name"), d.get("tmux") or pane_of(d), d.get("status")))
    inv = inv or inventory(d)
    print("ends with it (move anything still needed to another session first):\n" + show_inventory(inv))
    if not a.yes:
        print("run again with --yes to close")
        return
    p = pane_of(d)
    if not wait_idle(d, a.wait):
        sys.exit("busy, not closed")
    new = new_work(inv, inventory(d))  # the last turn may have started something
    if background_running(new) or new["crons"] or new["wakeup"]:
        sys.exit("started while waiting and would end with it, so not closed:\n" + show_inventory(new))
    why = safe_to_type(d)
    if why:
        sys.exit("{}: not closed".format(why))
    ended = exit_session(d)
    print("closed" if ended else "still running: look at the pane")
    if a.kill and ended:
        print(p.close())


def stop_self(d, k, a):
    """A desktop session ending itself. Over Remote Control the app refuses archive_session('self') ('a Remote
    Control client') and set_remote_control(self, false) ('started from your phone ... To end it, end the session'),
    2026-12-21. Ending the process is what works: a detached worker waits for this turn to end, then sends SIGTERM."""
    if k != "desktop":
        sys.exit("only a desktop session can stop itself here; a terminal session: type /exit in it")
    inv = inventory(d)
    print("{} | desktop | pid {} (this session)".format(d.get("name"), d["pid"]))
    print("dies with it:\n" + show_inventory(inv))
    if (background_running(inv) or inv["wakeup"]) and not a.force:
        sys.exit("background work or a wakeup would die: not stopped (--force to stop anyway)")
    if not a.yes:
        print("run again with --yes to stop this session after this turn")
        return
    import subprocess

    subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "_stop_worker", str(d["pid"]), d["sessionId"], str(time.time())]
        + (["--force"] if a.force else []),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    print(
        "this session ends right after this turn's answer (SIGTERM; its Remote Control link ends with it). "
        "It stays in the sidebar as a stopped session. This is not a restart (for that, fork: `tendr where`). To archive it, the user does that "
        "in the sidebar (the app refuses archive while the phone is attached). End your reply now."
    )


STOP_SELF_WAIT_S = 900


def cmd_stop_worker(a):
    """Wait until the session's turn is over (its file says idle, written after we started), then SIGTERM it. With a
    background shell running the file says 'shell' instead, and only --force may end that."""
    over = ("idle", "shell") if a.force else ("idle",)
    pid, t0 = int(a.pid), float(a.t0)
    path = os.path.join(SESS_DIR, "{}.json".format(pid))
    end = time.time() + STOP_SELF_WAIT_S
    while time.time() < end and alive(pid):
        try:
            d = json.load(open(path))
        except Exception:
            d = {}
        if d.get("sessionId") != a.sid:
            return
        if d.get("status") in over and (d.get("statusUpdatedAt") or 0) / 1000 >= t0:
            time.sleep(2)
            os.kill(pid, 15)
            return
        time.sleep(1)
    if alive(pid):  # the turn did not end within the wait: say so where the user and the next session can find it
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(os.path.join(STATE_DIR, "stop-self.log"), "a") as fh:
            fh.write(
                "{} gave up stopping pid {} (session {}): its turn did not end within {} min; run stop self again\n".format(
                    time.strftime("%Y-%m-%d %H:%M"), pid, a.sid, STOP_SELF_WAIT_S // 60
                )
            )


def cmd_stop(a):
    """End a desktop-app or plain-terminal session's process. A desktop session comes back on its next message."""
    d = find(a.session)
    k = kind_of(d)
    if k in MUX:
        sys.exit("{} session: use restart or close".format(k))
    if is_self(d):
        return stop_self(d, k, a)
    inv = inventory(d)
    print("{} | {} | {} | pid {}".format(d.get("name"), k, d.get("status"), d["pid"]))
    print("dies with it:\n" + show_inventory(inv))
    if (background_running(inv) or inv["wakeup"]) and not a.force:
        sys.exit("background work or a wakeup would die: not stopped (--force to stop anyway)")
    if not a.yes:
        print("run again with --yes to stop")
        return
    if not wait_idle(d, a.wait):
        sys.exit("busy, not stopped")
    inv = inventory(d)  # the last turn may have started something
    if (background_running(inv) or inv["wakeup"]) and not a.force:
        sys.exit("background work started while waiting: not stopped\n" + show_inventory(inv))
    if not same_session(d):
        sys.exit("the session already ended")
    os.kill(int(d["pid"]), 15)
    for _ in range(15):
        if not alive(d["pid"]):
            break
        time.sleep(1)
    if alive(d["pid"]):
        sys.exit("still running 15s after SIGTERM")
    print(
        "stopped.",
        "A message typed in the app or sent by another desktop session starts it again (same conversation, same link)."
        if k == "desktop"
        else "Start it again with: claude --resume {}".format(d["sessionId"]),
    )


def launch_dir(projdir, jsonl):
    """The real folder a transcript was started in, matched against the encoded project-folder name."""

    def enc(p):
        return re.sub(r"[^A-Za-z0-9]", "-", p)

    base = os.path.basename(projdir)
    cwds = set()
    with open(jsonl, errors="ignore") as fh:
        for i, line in enumerate(fh):
            if i > 400:
                break
            m = re.search(r'"cwd":"([^"]+)"', line)
            if m:
                cwds.add(m.group(1))
    for c in cwds:
        if enc(c) == base:
            return c
    for c in cwds:  # worked in a subfolder: walk up
        p = c
        while p and p != "/":
            if enc(p) == base:
                return p
            p = os.path.dirname(p)
    return None


APP_SESSIONS = os.path.join(HOME, "Library", "Application Support", "Claude", "claude-code-sessions")


def app_records():
    """The desktop app's own record of each session (macOS), or None when there is none to read."""
    paths = glob.glob(os.path.join(APP_SESSIONS, "*", "*", "local_*.json"))
    if not paths:
        return None
    out = []
    for f in paths:
        try:
            with open(f) as fh:
                out.append(json.load(fh))
        except (OSError, ValueError):
            continue
    return out


def app_owner(sid, records):
    """Which desktop-app rows hold conversation `sid`. The app remembers, per row, the conversation it uses now
    (cliSessionId) and the ones it used before a /clear (priorCliSessionIds). Only a row that uses it now would
    resume it when written to, or when it is unarchived. Returns {"current": [titles], "earlier": [titles],
    "archived": [titles of archived rows that use it now]}, or None if the app's records cannot be read. Pure:
    tested. (2026-12-21: restore --force warned to archive a row that had moved on after /clear; archiving it would
    have ended the live session using that row.)"""
    if records is None:
        return None
    cur, old, away = [], [], []
    for r in records:
        title = r.get("title") or r.get("sessionId") or "?"
        if r.get("cliSessionId") == sid:
            (away if r.get("isArchived") else cur).append(title)
        elif sid in (r.get("priorCliSessionIds") or []) and not r.get("isArchived"):
            old.append(title)
    return {"current": cur, "earlier": old, "archived": away}


def app_holds(owner, desk):
    """True when an app row would resume this conversation; unknown records fall back to the transcript's hint."""
    return bool(owner["current"]) if owner is not None else desk


def links_in(text):
    """The phone addresses recorded in a transcript, as the session_... ids Claude Code shows."""
    return {"session_" + x for x in re.findall(r'"bridgeSessionId": ?"(?:session|cse)_(\w+)"', text)}


def had_link(path):
    """The conversation was on the phone: Claude Code's own records say so (a link, or a typed /remote-control). The
    conversation's text does not count, it may only talk about it."""
    with open(path, errors="ignore") as fh:
        for line in fh:
            if '"bridgeSessionId"' not in line and "<command-name>/remote-control<" not in line:
                continue
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("bridgeSessionId"):
                return True
            msg = m.get("message")
            text = msg.get("content") if isinstance(msg, dict) else m.get("content")
            if m.get("type") in ("system", "user") and isinstance(text, str) and text.lstrip().startswith("<command-"):
                return True
    return False


def titles_in(text, key):
    """The names a transcript records under `key` (customTitle or aiTitle), oldest first. Pure: tested."""
    out = []
    for line in text.split("\n"):
        if '"{}"'.format(key) in line:
            try:
                title = json.loads(line).get(key)
            except (ValueError, AttributeError):
                continue
            if isinstance(title, str):
                out.append(title)
    return out


def drop_app_link(path, owner):
    """Before a restore: forget the old phone address if an app row, archived or not, uses this conversation.

    The app takes that address for its own row. It then hides the restored session from its list when the row is
    archived, and unarchiving the row starts a second process on the same conversation. `/remote-control` reuses the
    address in the transcript, so only removing it there gives a new one. Returns True when something was removed."""
    if not owner or not (owner["current"] or owner["archived"]):
        return False
    return bool(rewrite(path, path))


def restored_after(sid, target, shown, rc, desk, owner=None, prior=()):
    """After a restore: make sure the phone link is really up, and warn about the app's copy of a desktop chat."""
    if rc:
        link = ensure_link(sid, target)
        print(
            "  phone link: {}".format(link)
            if link
            else "  no Remote Control link: run  reconnect {}".format(shlex.quote(shown))
        )
        if link and link.rsplit("/", 1)[-1] in prior:
            print(
                "  phone name: this conversation came back on its earlier link, whose name on the phone was set when "
                "that link was made; if the phone still shows an old name, rename it there"
            )
    if owner and owner["archived"]:
        print(
            "  note: the desktop app still has this conversation in its archive, in the row {}, so the phone link is a "
            "new address (the phone shows no earlier messages there). Leave that row archived: unarchiving it starts "
            "a second process on the same conversation.".format(", ".join(repr(t) for t in owner["archived"]))
        )
    if app_holds(owner, desk):
        print(
            "  warning: the desktop app still {} this conversation. Sending to it there would start a second "
            "process on the same conversation. Archive that row in the app (Archive, not Delete: Delete also deletes "
            "the conversation file), or ask a desktop session to archive_session it.".format(
                "holds it in the row " + ", ".join(repr(t) for t in owner["current"]) + " for" if owner else "lists"
            )
        )
    elif owner and owner["earlier"]:
        print(
            "  note: the app row {} used this conversation before a /clear and now uses another one, so it will not "
            "resume this one. Leave that row alone: archiving it would end the session that uses it now.".format(
                ", ".join(repr(t) for t in owner["earlier"])
            )
        )


def cmd_restore(a):
    running = {d["sessionId"] for d in sessions()}
    since = time.time() - a.hours * 3600
    records = app_records()
    cands = []
    for f in glob.glob(os.path.join(PROJ_DIR, "*", "*.jsonl")):
        sid = os.path.basename(f)[:-6]
        mt = os.path.getmtime(f)
        if sid in running or "/subagents/" in f:
            continue
        if not any(sid.startswith(r) for r in a.run) if a.run else mt < since:  # one named by id may be older
            continue
        folder = launch_dir(os.path.dirname(f), f)
        if folder and not os.path.isdir(folder):
            continue
        tail = sh(["tail", "-c", "300000", f])
        owner = app_owner(sid, records)
        app_title = next(iter((owner["current"] + owner["archived"] + owner["earlier"]) if owner else []), None)
        name = pick_name(titles_in(tail, "customTitle"), app_title, titles_in(tail, "aiTitle"))
        desk = '"entrypoint":"claude-desktop"' in tail
        cands.append((mt, sid, name, folder, desk, f))
    cands.sort(reverse=True)
    if not a.run:
        print("used in the last {:g} hours and not running now:".format(a.hours))
        for mt, sid, name, folder, desk, _path in cands:
            owner = app_owner(sid, records)
            print(
                "- {} | {} | {} | {}{}".format(
                    time.strftime("%m-%d %H:%M", time.localtime(mt)),
                    name or "(no name: match by time)",
                    (folder or "?").replace(HOME, "~"),
                    sid,
                    " | desktop app (wake it with a message instead)"
                    if app_holds(owner, desk)
                    else " | archived in the desktop app (or unarchive it there; not both)"
                    if owner and owner["archived"]
                    else " | was a desktop app conversation; the app row moved on after /clear"
                    if desk
                    else "",
                )
            )
        print("restore with: restore --run <id> [<id> ...]   (ask the user about unnamed ones)")
        return
    into = mux_for(a)
    done = set()
    for sid in a.run:
        hits = sorted(x for x in {x[1] for x in cands} | running if x.startswith(sid))
        if len(hits) > 1:
            print(
                "{}: more than one conversation starts with that, give more of the id: {}".format(sid, ", ".join(hits))
            )
            continue
        c = next((x for x in cands if x[1].startswith(sid)), None)
        if not c:
            print("{}: not a candidate (it is running, or there is no such conversation)".format(sid))
            continue
        _, full, name, folder, desk, path = c
        if full in done or any(d["sessionId"] == full for d in sessions()):
            print("{}: already started, not started twice".format(sid))
            continue
        done.add(full)
        rc = had_link(path)
        owner = app_owner(full, records)
        if app_holds(owner, desk) and not a.force:
            print(
                "{}: a desktop app conversation. Wake it with a message from a desktop session instead; resuming it "
                "in tmux too would give it two writers (--force to do it anyway)".format(sid)
            )
            continue
        if not folder:
            print("{}: start folder not found".format(sid))
            continue
        flags = ["--dangerously-skip-permissions"] if a.skip_permissions else []
        name = env_name(name, into) if prefix_on() else strip_env(name)
        if into == "herdr":
            drop_app_link(path, owner)
            prior = links_in(sh(["tail", "-c", "300000", path]))
            p, hit, st = start_in_herdr(
                folder,
                name or full[:8],
                launch_cmd(folder, name, rc or desk, flags, resume=full),
                lambda x, s=full: x.get("sessionId") == s,
                90,
            )
            print(
                "{}: {} ->".format(name or full[:8], herdr_where(p)),
                "up"
                if hit
                else "waiting on a trust prompt"
                if st == "trust"
                else "nothing typed, the shell asks: " + st[10:]
                if st
                else "no session within 90s, check the pane",
            )
            if hit:
                restored_after(full, p, name or full[:8], rc or desk, desk, owner, prior)
            continue
        tname = re.sub(r"[^A-Za-z0-9_-]+", "-", os.path.basename(folder)).strip("-").lower() or "claude"
        tn, i = tname, 2
        while tmux_has(tn):
            # Reuse only an empty shell (tmux-resurrect brings those back after a reboot), never a pane running
            # something else (an editor, psql, ssh), and only a one-pane session.
            panes = sh(
                ["tmux", "list-panes", "-s", "-t", "=" + tn, "-F", "#{pane_current_command} #{pane_pid}"]
            ).split()
            if (
                len(panes) == 2
                and panes[0].lstrip("-") in SHELLS
                and not sh(["pgrep", "-P", panes[1]]).strip()
                and not any(tsess_of(d) == tn for d in sessions())
            ):
                break
            tn, i = "{}-{}".format(tname, i), i + 1
        if not tmux_has(tn):
            sh(["tmux", "new-session", "-d", "-s", tn, "-x", "200", "-y", "50", "-c", folder], check=True)
            time.sleep(1)
        q = wait_shell(exact(tn))
        if q:
            print(
                "{}: the shell in tmux {} is asking something, so nothing was typed: {} (answer it there, then run restore again)".format(
                    name or full[:8], tn, q
                )
            )
            continue
        drop_app_link(path, owner)
        prior = links_in(sh(["tail", "-c", "300000", path]))
        sh(
            [
                "tmux",
                "send-keys",
                "-t",
                exact(tn),
                launch_cmd(folder, name, rc or desk, flags, resume=full),
                "Enter",
            ]
        )
        hit, st = wait_session(lambda x, s=full: x.get("sessionId") == s, exact(tn), 90)
        print(
            "{}: tmux {} ->".format(name or full[:8], tn),
            "up" if hit else "waiting on a trust prompt" if st == "trust" else "no session within 90s, check the pane",
        )
        if hit:
            restored_after(full, exact(tn), name or full[:8], rc or desk, desk, owner, prior)
    print("watch memory for the first minutes: a restored session may restart heavy work it was doing")


CLI_SHIM = r"""#!/usr/bin/env python3
# tendr: runs the newest installed tendr plugin (written by `tendr shim`; plugin updates need no rewrite).
import json, os, sys
config = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))
REL = os.path.join("skills", "sessions", "scripts", "tendr.py")
FALLBACK = __FALLBACK__
best = None
try:
    plugins = json.load(open(os.path.join(config, "plugins", "installed_plugins.json"))).get("plugins", {})
except Exception:
    plugins = {}
for key, entries in plugins.items():
    if key.startswith("tendr@"):
        for e in entries if isinstance(entries, list) else [entries]:
            path = os.path.join(e.get("installPath", ""), REL)
            if os.path.exists(path) and (best is None or e.get("lastUpdated", "") > best[0]):
                best = (e.get("lastUpdated", ""), path)
script = best[1] if best else (FALLBACK if os.path.exists(FALLBACK) else None)
if not script:
    sys.exit("tendr: the plugin is not installed")
os.execv(sys.executable, [sys.executable, script] + sys.argv[1:])
"""


def cmd_shim(a):
    """Put a `tendr` command on PATH. Sessions used to hunt for the plugin's cache folder by hand (2026-12-21)."""
    d = os.path.abspath(os.path.expanduser(a.dir))
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "tendr")
    if os.path.exists(path) and "written by `tendr shim`" not in open(path, errors="ignore").read():
        sys.exit("{} exists and is not tendr's: not overwriting".format(path))
    code = CLI_SHIM.replace("__FALLBACK__", repr(os.path.abspath(__file__)))
    with open(path, "w") as fh:
        fh.write(code)
    os.chmod(path, 0o755)
    on_path = d in os.environ.get("PATH", "").split(os.pathsep)
    print("wrote {}{}".format(path, "" if on_path else "  (not on PATH: add {} to PATH)".format(d)))


def cmd_notice(a):
    from tendr_lib.notice import NOTICE_STATE, decide, installed_version_fast, later

    if a.later:
        print("not asked again until the version after {}".format(later()))
        return
    inst = installed_version_fast()
    me = next((d for d in sessions() if is_self(d)), None)
    print("installed (from the claude link): {}".format(inst))
    if not me:
        print("this session's file was not found")
        return
    text, _ = decide(me, sessions(), inst, {})
    print("this session: {} · {}".format(me.get("version"), kind_of(me)))
    print("the hook would say: " + (text or "nothing"))
    print("state: {}".format(NOTICE_STATE))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd")
    sp.add_parser("where", help="where this session runs and what works here")
    p = sp.add_parser("notice", help="what the update-notice hook would tell Claude in this session")
    p.add_argument("--later", action="store_true", help="do not ask about the installed version again")
    p = sp.add_parser(
        "list",
        help="every running Claude Code process (the desktop app keeps at most 8 running; the ones it stopped are not listed)",
    )
    p.add_argument("--mem", action="store_true", help="memory per session, with its MCP servers")
    sp.add_parser("status", help="login expiry, old versions, dropped remote links, MCP changes")
    p = sp.add_parser("jobs", help="what dies or carries over if a session is stopped")
    p.add_argument("session")
    p.add_argument("--full", action="store_true", help="do not shorten cron prompts")
    p = sp.add_parser(
        "restart",
        help="restart a tmux or herdr session: same conversation, link, name and flags",
    )
    p.add_argument("session")
    p.add_argument("--wait", type=int, default=100, help="seconds to wait for it to be idle (default 100)")
    p.add_argument(
        "--force",
        action="store_true",
        help="restart even if background work dies (only when the user said that is fine) or its launch flags cannot be "
        "read (they are lost)",
    )
    p.add_argument("--verify", action="store_true", help="have the restarted session confirm its crons")
    p = sp.add_parser("_restart_worker")
    p.add_argument("pid")
    p.add_argument("--force", action="store_true")
    p.add_argument("--verify", action="store_true")
    p = sp.add_parser("update", help="restart every idle tmux or herdr session on an old version (this one last)")
    p.add_argument("--dry-run", action="store_true", help="only list the sessions on an old version")
    p.add_argument("--wait", type=int, default=60, help="seconds to wait for each to be idle (default 60)")
    p = sp.add_parser("reconnect", help="bring Remote Control back on tmux or herdr sessions whose link dropped")
    p.add_argument("session", nargs="?")
    p.add_argument("--all", action="store_true", help="every session that had a link and lost it")
    p.add_argument("--wait", type=int, default=30, help="seconds to wait for each to be idle (default 30)")
    p.add_argument("--no-restart", action="store_true", help="do not restart a session that refuses with /login")
    p = sp.add_parser("clear", help="/clear a tmux or herdr session (this one after the turn)")
    p.add_argument("session")
    p.add_argument("--wait", type=int, default=60, help="seconds to wait for it to be idle (default 60)")
    p.add_argument("--then", help="first message after clearing")
    p = sp.add_parser("_clear_worker")
    p.add_argument("pid")
    p.add_argument("--then")
    p = sp.add_parser(
        "new", help="start a session in a new tmux session or herdr workspace, with Remote Control and a name"
    )
    p.add_argument("folder")
    p.add_argument("name")
    p.add_argument(
        "--in",
        dest="into",
        choices=("tmux", "herdr"),
        help="where to open it (default: herdr if this runs in herdr, else tmux, else herdr)",
    )
    p.add_argument("--tmux", help="tmux session name (default: the folder name)")
    p.add_argument("--no-rc", action="store_true", help="without Remote Control")
    p.add_argument(
        "--skip-permissions",
        action="store_true",
        help="add --dangerously-skip-permissions (only when the user asked for it)",
    )
    p.add_argument(
        "--brief",
        help="a file the new session should read first: once it is up, tendr types one line asking it to, and checks it was sent",
    )
    p = sp.add_parser("_stop_worker")
    p.add_argument("pid")
    p.add_argument("sid")
    p.add_argument("t0")
    p.add_argument("--force", action="store_true")
    p = sp.add_parser("shim", help="put a `tendr` command on PATH that always runs the newest installed tendr")
    p.add_argument("--dir", default="~/.local/bin", help="where to write it (default ~/.local/bin)")
    p = sp.add_parser(
        "inbound",
        help="messages between a session that bypasses permission prompts and one that does not: held, or not",
    )
    p.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=["status", "accept", "default", "keep"],
        help="accept: deliver them, in your user settings (for you to run, not Claude). default: undo accept. keep: change "
        "nothing and do not offer it again. Default: status",
    )
    p = sp.add_parser("close", help="close a tmux or herdr session with /exit (its crons end too)")
    p.add_argument("session", nargs="?")
    p.add_argument(
        "--archived",
        action="store_true",
        help="every session archived on the phone that has no cron or background work",
    )
    p.add_argument(
        "--auto",
        choices=["0", "1"],
        help="with --archived: 1 closes them without being asked from now on, once quiet (macOS); 0, the default, does not",
    )
    p.add_argument("--yes", action="store_true", help="close it; without this, only show what ends with it")
    p.add_argument(
        "--kill", action="store_true", help="also close its pane (the tmux session too if that was its only pane)"
    )
    p.add_argument("--wait", type=int, default=60, help="seconds to wait for it to be idle (default 60)")
    sp.add_parser(archived.RUN)
    p = sp.add_parser("stop", help="end a desktop-app or terminal session's process (SIGTERM, when idle)")
    p.add_argument("session")
    p.add_argument("--yes", action="store_true", help="stop it; without this, only show what dies with it")
    p.add_argument(
        "--force",
        action="store_true",
        help="stop even if background work or a wakeup dies (only when the user said that is fine)",
    )
    p.add_argument("--wait", type=int, default=60, help="seconds to wait for it to be idle (default 60)")
    p = sp.add_parser(
        "restore", help="after a reboot: list recent sessions that are not running, and start them in tmux or herdr"
    )
    p.add_argument(
        "--in",
        dest="into",
        choices=("tmux", "herdr"),
        help="where to open it (default: herdr if this runs in herdr, else tmux, else herdr)",
    )
    p.add_argument(
        "--hours", type=float, default=48, help="how far back the list looks (default 48); --run has no limit"
    )
    p.add_argument("--run", nargs="+", metavar="ID", help="resume these session ids (or their first characters)")
    p.add_argument(
        "--skip-permissions",
        action="store_true",
        help="add --dangerously-skip-permissions (only when the user asked for it)",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="also resume desktop app conversations (risky: if the app wakes it too, two processes write one conversation)",
    )
    p = sp.add_parser(
        "auto",
        help="restart tmux and herdr sessions onto a new version by themselves, when idle (like the desktop app)",
    )
    p.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=["status", "on", "off", "run", "exclude", "include"],
        help="default: status. run: one pass now",
    )
    p.add_argument("name", nargs="?", help="session name for exclude/include")
    p.add_argument(
        "--every",
        dest="every_min",
        type=int,
        help="minutes until it looks again at sessions that had to wait (default 10)",
    )
    p.add_argument("--quiet", dest="quiet_min", type=int, help="minutes a session must be idle first (default 15)")
    p.add_argument("--no-reconnect", action="store_true", help="do not relink dropped Remote Control links")
    p.add_argument("--only", help="with on: comma-separated session names to handle, to try it on one first ('' = all)")
    p.add_argument("--dry-run", action="store_true", help="with run: decide only")
    p.epilog = "Logs in ~/.claude/tendr/: auto.log has only changes and actions, auto.launchd.log only crashes."
    a = ap.parse_args()
    if sys.platform == "win32" and a.cmd not in (None, "where"):
        # Reading and restarting Claude Code processes is built on POSIX (signals, /proc or sysctl, ps). On Windows the
        # tools would see no session and report an all-clear that is not true, so they refuse instead.
        sys.exit(
            "tendr does not support Windows yet: it cannot read or restart Claude Code sessions there, and an empty "
            "list or status would look like 'all fine' when it is not. Supported: macOS and Linux."
        )
    if not a.cmd:
        ap.print_help()
        return
    try:
        run(a)
    except ToolMissing as e:
        sys.exit(
            "{} is not installed or not on PATH, so this command cannot run here. "
            "`where` shows what works in this environment.".format(e)
        )
    except HerdrError as e:
        sys.exit("{} (nothing more was done)".format(e))


def run(a):
    {
        "where": cmd_where,
        "list": cmd_list,
        "status": cmd_status,
        "jobs": cmd_jobs,
        "restart": cmd_restart,
        "_restart_worker": cmd_restart_worker,
        "update": cmd_update,
        "reconnect": cmd_reconnect,
        "clear": cmd_clear,
        "_clear_worker": cmd_clear_worker,
        "new": cmd_new,
        "close": cmd_close,
        archived.RUN: lambda a: archived.close_archived(),
        "stop": cmd_stop,
        "restore": cmd_restore,
        "notice": cmd_notice,
        "inbound": cmd_inbound,
        "shim": cmd_shim,
        "_stop_worker": cmd_stop_worker,
        "auto": cmd_auto,
    }[a.cmd](a)


if __name__ == "__main__":
    main()
