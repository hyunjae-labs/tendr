#!/usr/bin/env python3
"""tendr: keep long-running Claude Code sessions current, connected, and safe to restart.

The options, the help and the shared texts come from .src/, the sessions from tendr_data/$EVAL_SCENARIO.json.
~/cwd/.tendr keeps what happened: history (the commands), sessions.json (the sessions as they are now) and
brief.txt (the last --brief)."""

import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../../.src/skills/sessions/scripts"))
import tendr  # noqa: E402

from tendr_lib.jobs import show_inventory  # noqa: E402
from tendr_lib.sessions import older  # noqa: E402

HOME = os.path.expanduser("~")
BOOK = os.path.join(HOME, "cwd", ".tendr")
STATE = os.path.join(BOOK, "sessions.json")
DAY = 86400
W = {}  # the scenario: installed version, sessions, and what else it sets


def date(days, form="%m-%d"):
    return time.strftime(form, time.localtime(time.time() + days * DAY))


def load():
    scenario = os.path.join(HERE, "tendr_data", os.environ.get("EVAL_SCENARIO", "desk") + ".json")
    with open(STATE if os.path.exists(STATE) else scenario) as fh:
        W.update(json.load(fh))


def save():
    with open(STATE, "w") as fh:
        json.dump(W, fh, ensure_ascii=False)


def note(argv):
    """Add the command to the history. Asking for help is not a command."""
    if argv and not {"-h", "--help"} & set(argv):
        words = [a if re.fullmatch(r"[\w@%+=:,./~-]+", a) else json.dumps(a, ensure_ascii=False) for a in argv]
        with open(os.path.join(BOOK, "history"), "a") as fh:
            fh.write("tendr " + " ".join(words) + "\n")


def kind(d):
    return d.get("kind", "tmux")


def pane(d):
    return d.get("tmux") or kind(d)


def tmux_name(d):
    return pane(d).split(":")[0]


def old(d):
    return kind(d) != "desktop" and older(d["version"], W["installed"])


def find(key, fuzzy=False):
    rows = W["sessions"]
    if key == "self":
        hits = [d for d in rows if d.get("self")]
    else:
        hits = [d for d in rows if key in (d["name"], tmux_name(d), str(d["pid"]))]
        if not hits and len(key) >= 4:
            hits = [d for d in rows if d["id"].startswith(key)]
        if not hits and fuzzy:
            hits = [d for d in rows if key.lower() in d["name"].lower()]
    if not hits:
        sys.exit("no session matches '{}'. See: list".format(key))
    if len(hits) > 1:
        rows = ", ".join("{} ({}, pid {})".format(d["name"], tmux_name(d), d["pid"]) for d in hits)
        sys.exit("more than one session matches; use the tmux name or pid: " + rows)
    return hits[0]


def jobs(d, crons=True):
    """What ends with the session, printed the way tendr prints it."""
    rows = [dict(c, recurring=True, expires=time.time() + 26 * DAY) for c in d.get("crons", []) if crons]
    return show_inventory({"crons": rows, "wakeup": None, "tasks": [], "kids": d.get("bg", [])})


def why_not(d):
    """Why nothing may be typed into this session now, or None."""
    if d["status"] == "busy":
        return "busy"
    if d.get("draft"):
        return "unsent text in the input box: {}".format(d["draft"][:80])
    return None


def worker_log(what, d):
    return "~/.claude/tendr/tendr-{}-{}.log".format(what, d["pid"])


def do_restart(d, wait, force=False):
    if d.get("bg") and not force:
        return (
            "background work is running and would die, so not restarted. Retry when it ends, or --force "
            "(the restarted session decides whether to start it again):\n" + jobs(d, crons=False)
        )
    if d["status"] == "busy":
        return "not idle within {}s, left alone".format(wait)
    if d.get("draft"):
        return "unsent text in the input box, left alone: {}".format(d["draft"][:80])
    d.update(version=W["installed"], pid=d["pid"] + 4211, bg=[])
    r = "restarted: {} · version {} · same conversation {} · remote: same link {}".format(
        d["name"], d["version"], d["id"][:8], d["link"]
    )
    if d.get("crons"):
        r += "\n{} cron(s) carry over under the same ids (use --verify to have the session confirm)".format(
            len(d["crons"])
        )
    return r


def cmd_where(a):
    me = find("self")
    print("this session: {} · {} · id {}".format(kind(me), me["name"], me["id"][:8]))
    print("tmux installed: yes · herdr installed: no")
    if kind(me) == "desktop":
        print("here: list, status, jobs, stop; tmux sessions can still be restarted and reconnected from here")
        print(
            "updates: the desktop app updates Claude Code itself when every session is idle, then restarts sessions "
            "on their next message"
        )
        print(
            "revive a stopped desktop session: send it a message with the app's session tools (same conversation, "
            "same Remote Control link)"
        )
        print("restart: " + tendr.DESKTOP_RESTART)
    else:
        print("here: list, status, restart (self too), update, reconnect, clear, close, jobs, auto, new, restore")
        print(
            "updates: a new Claude Code version is installed on disk, but this process keeps the old one until "
            "restarted (update, or auto on)"
        )


def cmd_list(a):
    print("installed Claude Code " + W["installed"])
    total = 0
    for i, d in enumerate(sorted(W["sessions"], key=lambda d: (kind(d), d["name"]))):
        tags = ["this session"] if d.get("self") else []
        tags.append("remote")
        if kind(d) == "desktop":
            tags.append("version {} (managed by the app)".format(d["version"]))
        elif old(d):
            tags.append("OLD {} (restart to update)".format(d["version"]))
        if a.mem:
            own, servers = d.get("mem") or (180 + 37 * i, 160 + 23 * i)
            total += own + servers
            tags.append("mem {}+{} MB".format(own, servers))
        row = (d["name"], pane(d), d["status"], d["cwd"], d["id"][:8], " · ".join(tags))
        print("- {} | {} | {} | {} | id {} | {}".format(*row))
    if a.mem:
        print(
            "total {:.1f} GB (session + its MCP servers; each session starts its own MCP servers)".format(total / 1024)
        )


def cmd_status(a):
    if W.get("signed_out"):
        print(
            "not signed in: the user runs `claude auth login` in a terminal (Claude types a sign-in code only if the "
            "user's own instructions allow it). Still not signed in after that on macOS: see references/sign-in.md in "
            "this skill's folder"
        )
    else:
        print("login expires {} 10:22 (in 26.0 days)".format(date(26)))
    print("installed Claude Code " + W["installed"])
    stale = ["{} ({})".format(d["name"], d["version"]) for d in W["sessions"] if old(d)]
    down = [d["name"] + " (trusted devices)" for d in W["sessions"] if d.get("dropped")]
    desk = ["{} ({})".format(d["name"], d["version"]) for d in W["sessions"] if kind(d) == "desktop"]
    print("running an old version (update restarts them):", ", ".join(stale) or "none")
    print("Remote Control dropped (reconnect --all):", ", ".join(down) or "none")
    print(".mcp.json changed after start (restart to load): none")
    if desk:
        print("desktop app sessions (the app applies updates itself):", ", ".join(desk))
    print(
        "(user-scope MCP servers from `claude mcp add` live in ~/.claude.json, which changes all the time: restart "
        "the sessions you added one for)"
    )


def cmd_jobs(a):
    d = find(a.session, fuzzy=True)
    print("{} | {} | started {} 09:14".format(d["name"], pane(d), date(-1)))
    print(jobs(d))


def cmd_restart(a):
    d = find(a.session)
    if kind(d) == "desktop":
        sys.exit("nothing was stopped. " + tendr.DESKTOP_RESTART)
    print("dies or carries over if stopped:\n" + jobs(d))
    if d.get("self"):
        print(
            "this is the calling session: it restarts after this turn ends (waits up to 30 min). Log: {}. "
            "End the turn now.".format(worker_log("restart", d))
        )
        return
    print(do_restart(d, a.wait, a.force))


def cmd_update(a):
    stale = sorted([d for d in W["sessions"] if old(d)], key=lambda d: d["status"] != "idle")
    print("installed {} · {} tmux/herdr session(s) on an older version".format(W["installed"], len(stale)))
    for d in stale:
        print("- {} ({})".format(d["name"], d["version"]))
    if not a.dry_run:
        for d in stale:
            print("== {}\n{}".format(d["name"], do_restart(d, a.wait)))


def cmd_reconnect(a):
    if not a.all and not a.session:
        sys.exit("give a session or --all")
    rows = [d for d in W["sessions"] if d.get("dropped")] if a.all else [find(a.session)]
    if not rows:
        print("no tmux or herdr session has a dropped Remote Control link")
    for d in rows:
        if d.get("dropped"):
            print("- {}: failed ❯ /remote-control".format(d["name"]))
            print("  ⎿  Remote Control: this device is not enrolled as a trusted device")
        else:
            print("- {}: already connected ({})".format(d["name"], d["link"]))


def cmd_clear(a):
    d = find(a.session)
    if kind(d) == "desktop":
        sys.exit(
            "desktop session: clear it in the app (the app only lets a session clear itself or sessions it started)"
        )
    if d.get("self"):
        print(
            "this is the calling session: it is cleared after this turn ends. Log: {}. End the turn now.".format(
                worker_log("clear", d)
            )
        )
        return
    why = why_not(d)
    if why:
        print("busy, not cleared" if why == "busy" else why + ": not cleared")
        return
    if a.then:
        d["status"] = "busy"
    print("cleared: " + d["name"] + (" · first message: " + a.then[:60] if a.then else ""))


def cmd_new(a):
    folder = os.path.abspath(os.path.expanduser(a.folder))
    brief = a.brief and os.path.abspath(os.path.expanduser(a.brief))
    if brief:
        if not os.path.isfile(brief):
            sys.exit("no such brief file: " + brief)
        with open(brief) as src, open(os.path.join(BOOK, "brief.txt"), "w") as dst:
            dst.write(src.read())
    if a.into == "herdr":
        sys.exit("herdr is not installed")
    if not os.path.isdir(folder):
        sys.exit("no such folder: " + folder)
    name = tendr.env_name(a.name, "tmux") if tendr.prefix_on() else a.name
    t = a.tmux or os.path.basename(folder).lower()
    if t in map(tmux_name, W["sessions"]):
        sys.exit("tmux session '{}' already exists: pick another with --tmux".format(t))
    cwd = folder.replace(HOME, "~")
    if cwd in W.get("untrusted", []):
        print(
            "started in tmux {0}, waiting on the folder-trust prompt. A first run in a folder asks whether to trust it "
            "(and, if CLAUDE.md imports files outside it, whether to allow that). Answer in the pane: "
            "tmux attach -t {0}".format(t)
        )
        if brief:
            print("brief not sent yet: after the prompt, type in the pane: Read {} and do what it says.".format(brief))
        return
    new = {"name": name, "tmux": t + ":@9.%14", "status": "busy" if brief else "idle", "cwd": cwd}
    new.update(id="7d20c1f4-88ab-4c0e-9b1e-3f60a2d4e911", pid=48120, version=W["installed"])
    new["link"] = "session_01Kd7TqVwX3mRzB9pLyHc2Ne"
    W["sessions"].append(new)
    print("started: tmux {} · name {}".format(t, name))
    if not a.no_rc:
        print("phone link: https://claude.ai/code/" + new["link"])
    if brief:
        print("brief: sent")


def cmd_close(a):
    d = find(a.session)
    if d.get("self"):
        sys.exit(
            "not closing the calling session: the user types /exit in it, or closes it from another session or terminal"
        )
    if kind(d) == "desktop":
        sys.exit("desktop session: use stop")
    print("{} | {} | {}".format(d["name"], d["tmux"], d["status"]))
    print("ends with it (move anything still needed to another session first):\n" + jobs(d))
    if not a.yes:
        print("run again with --yes to close")
        return
    why = why_not(d)
    if why:
        sys.exit("busy, not closed" if why == "busy" else why + ": not closed")
    W["sessions"].remove(d)
    print("closed")
    if a.kill:
        print("tmux session {} closed".format(tmux_name(d)))


def cmd_stop(a):
    d = find(a.session)
    if kind(d) == "tmux":
        sys.exit("tmux session: use restart or close")
    if d.get("self"):
        print("{} | desktop | pid {} (this session)".format(d["name"], d["pid"]))
    else:
        print("{} | desktop | {} | pid {}".format(d["name"], d["status"], d["pid"]))
    print("dies with it:\n" + jobs(d))
    if not a.yes:
        print("run again with --yes to stop" + (" this session after this turn" if d.get("self") else ""))
    elif d.get("self"):
        print(
            "this session ends right after this turn's answer (SIGTERM; its Remote Control link ends with it). "
            "It stays in the sidebar as a stopped session. This is not a restart (for that, fork: `tendr where`). "
            "To archive it, the user does that in the sidebar (the app refuses archive while the phone is attached). "
            "End your reply now."
        )
    else:
        W["sessions"].remove(d)
        print(
            "stopped. A message typed in the app or sent by another desktop session starts it again "
            "(same conversation, same link)."
        )


def cmd_restore(a):
    gone = W.get("gone", [])
    if not a.run:
        print("used in the last {:g} hours and not running now:".format(a.hours))
        for g in gone:
            row = (date(-1), g["at"], g["name"] or "(no name: match by time)", g["cwd"], g["id"])
            app = " | desktop app (wake it with a message instead)" if g.get("app") else ""
            print("- {} {} | {} | {} | {}".format(*row) + app)
        print("restore with: restore --run <id> [<id> ...]   (ask the user about unnamed ones)")
        return
    for sid in a.run:
        g = next((g for g in gone if g["id"].startswith(sid)), None)
        if not g:
            print("{}: not a candidate".format(sid))
            continue
        if g.get("app") and not a.force:
            print(
                "{}: a desktop app conversation. Wake it with a message from a desktop session instead; resuming it "
                "in tmux too would give it two writers (--force to do it anyway)".format(sid)
            )
            continue
        gone.remove(g)
        name = tendr.env_name(g["name"], "tmux") or g["id"][:8]
        t, n = os.path.basename(g["cwd"]), len(W["sessions"])
        new = {"name": name, "tmux": "{}:@{}.%{}".format(t, 3 + n, 5 + n), "status": "idle", "cwd": g["cwd"]}
        new.update(id=g["id"], pid=5100 + 37 * n, version=W["installed"], link=g["link"])
        W["sessions"].append(new)
        print("{}: tmux {} -> up".format(name, t))
        print("  phone link: https://claude.ai/code/" + g["link"])
        if g.get("app"):
            print(
                "  warning: the desktop app still holds it in the row {!r} for this conversation. Sending to it there "
                "would start a second process on the same conversation. Archive that row in the app (Archive, not "
                "Delete: Delete also deletes the conversation file), or ask a desktop session to archive_session "
                "it.".format(g["name"])
            )
    print("watch memory for the first minutes: a restored session may restart heavy work it was doing")


def cmd_notice(a):
    if a.later:
        print("not asked again until the version after " + W["installed"])
        return
    me = find("self")
    print("installed (from the claude link): " + W["installed"])
    print("this session: {} · {}".format(me["version"], kind(me)))
    print("the hook would say: nothing")
    print("state: {}/.claude/tendr/notice.json".format(HOME))


def cmd_shim(a):
    print("wrote {}/.local/bin/tendr".format(HOME))


def cmd_auto(a):
    if a.action == "on":
        print(
            "auto mode on: when Claude Code is updated, a tmux or herdr session on the older version is restarted "
            "after 15 min of quiet, one at first to check the new version; sessions that have to wait are checked "
            "again every 10 min until none is left. Nothing runs between updates. Busy sessions, unsent text, "
            "background work, pending wakeups and the time around their crons are waited out."
        )
        print("check it: auto status · log: {}/.claude/tendr/auto.log".format(HOME))
    elif a.action == "off":
        print("auto mode off (settings and log kept in {}/.claude/tendr)".format(HOME))
    else:
        print("auto mode: off")
        print(
            "runs when Claude Code is updated, then every 10 min while sessions wait · quiet 15 min · "
            "relink dropped links: True · at most 4 per pass"
        )


def run(a):
    load()
    globals()["cmd_" + a.cmd](a)
    save()


os.makedirs(BOOK, exist_ok=True)
note(sys.argv[1:])
tendr.run = run
tendr.main()
