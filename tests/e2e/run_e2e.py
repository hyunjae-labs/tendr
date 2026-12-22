#!/usr/bin/env python3
"""End-to-end check of tendr against a real Claude Code session in tmux or herdr.

    python3 tests/e2e/run_e2e.py --in tmux      (or --in herdr)

It opens a session with `tendr new --brief` (it answers the brief), has it answer one message (`tendr clear --then`), restarts it (`tendr restart`:
same conversation, new process), closes it (`tendr close`), brings it back (`tendr restore`) and closes it again.
Every step is checked against the session files Claude Code writes, not against tendr's own words.

Needs: claude signed in (or CLAUDE_CODE_OAUTH_TOKEN), and tmux or herdr. The session runs in a new temporary folder,
which is marked trusted in ~/.claude.json for the run and unmarked afterwards (--ci also marks onboarding done, for a
fresh machine). On a machine with live sessions use --parent <a trusted folder> instead, so ~/.claude.json, which
those sessions keep rewriting, is not touched. Each run costs three short model turns.
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "skills", "sessions", "scripts")
sys.path.insert(0, SCRIPTS)
from tendr_lib.base import PROJ_DIR, alive  # noqa: E402
from tendr_lib.sessions import kind_of, sessions  # noqa: E402

TENDR = [sys.executable, os.path.join(SCRIPTS, "tendr.py")]
CLAUDE_JSON = os.path.join(os.path.expanduser("~"), ".claude.json")


def say(*a):
    print("[e2e]", *a, flush=True)


def tendr(*args, timeout=600):
    r = subprocess.run(TENDR + list(args), capture_output=True, text=True, timeout=timeout)
    out = (r.stdout + r.stderr).strip()
    say("$ tendr " + " ".join(args))
    for line in out.splitlines():
        print("    " + line, flush=True)
    return r.returncode, out


def fail(msg):
    say("FAIL: " + msg)
    sys.exit(1)


def by_sid(sid):
    return next((d for d in sessions() if d.get("sessionId") == sid), None)


def by_name(name):
    return [d for d in sessions() if d.get("name") == name]


def transcript(sid):
    hits = glob.glob(os.path.join(PROJ_DIR, "*", sid + ".jsonl"))
    return hits[0] if hits else None


def assistant_said(sid, word):
    t = transcript(sid)
    if not t:
        return False
    with open(t, errors="ignore") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            m = e.get("message") or {}
            if m.get("role") != "assistant":
                continue
            c = m.get("content")
            parts = c if isinstance(c, list) else [{"type": "text", "text": c or ""}]
            if any(p.get("type") == "text" and word in (p.get("text") or "").lower() for p in parts):
                return True
    return False


def wait_for(what, check, limit):
    end = time.time() + limit
    while time.time() < end:
        v = check()
        if v:
            return v
        time.sleep(2)
    fail("{} within {}s".format(what, limit))


def edit_claude_json(fn):
    try:
        with open(CLAUDE_JSON) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    fn(data)
    tmp = CLAUDE_JSON + ".tendr-e2e"
    with open(tmp, "w") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, CLAUDE_JSON)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="into", choices=("tmux", "herdr"), required=True)
    ap.add_argument("--ci", action="store_true", help="fresh machine: mark the folder trusted and onboarding done")
    ap.add_argument(
        "--parent",
        help="make the folder inside this already-trusted folder instead of editing ~/.claude.json "
        "(on a machine where Claude Code sessions run and write that file themselves)",
    )
    a = ap.parse_args()

    folder = os.path.realpath(tempfile.mkdtemp(prefix="_tendr-e2e-", dir=a.parent and os.path.expanduser(a.parent)))
    base = "e2e-" + uuid.uuid4().hex[:6]
    name = "({}) {}".format(a.into, base)

    def trust(data):
        data.setdefault("projects", {}).setdefault(folder, {})["hasTrustDialogAccepted"] = True
        if a.ci:
            data["hasCompletedOnboarding"] = True

    def untrust(data):
        (data.get("projects") or {}).pop(folder, None)

    if not a.parent:
        edit_claude_json(trust)
    sid = None
    try:
        say("folder", folder, "· backend", a.into)

        # 1. new --brief: a session file with the prefixed name, in the right kind of terminal, and the brief line
        #    typed into it and submitted (it answers what the brief asks)
        brief = os.path.join(folder, "brief.md")
        with open(brief, "w") as fh:
            fh.write("Reply with just the word: briefed\n")
        code, out = tendr("new", folder, base, "--in", a.into, "--no-rc", "--tmux", "tendr-" + base, "--brief", brief)
        if code or not out.startswith("started"):
            fail("new did not start the session")
        if "brief: sent" not in out:
            fail("new --brief did not report the brief as sent")
        d = wait_for("the session file of " + name, lambda: (by_name(name) or [None])[0], 30)
        if kind_of(d) != a.into:
            fail("kind is {}, expected {}".format(kind_of(d), a.into))
        first = d["sessionId"]
        wait_for("an answer to the brief ('briefed')", lambda: assistant_said(first, "briefed"), 180)
        wait_for("the session to go idle", lambda: (by_sid(first) or {}).get("status") == "idle", 120)
        say("new --brief ok: pid {} · kind {} · name {} · brief answered".format(d["pid"], kind_of(d), name))

        # 2. clear --then: a typed first message gets an answer (proves typing into the pane works)
        code, out = tendr("clear", name, "--then", "Reply with just the word: pong", "--wait", "120")
        if code:
            fail("clear --then")
        d = wait_for("the session after /clear", lambda: (by_name(name) or [None])[0], 60)
        sid = d["sessionId"]
        wait_for("an answer containing 'pong'", lambda: assistant_said(sid, "pong"), 180)
        wait_for("the session to go idle", lambda: (by_sid(sid) or {}).get("status") == "idle", 120)
        say("clear + answer ok: session", sid[:8])

        # 3. restart: same conversation, new process
        old_pid = by_sid(sid)["pid"]
        code, out = tendr("restart", name, "--wait", "120")
        if code or "restarted" not in out:
            fail("restart")
        d = wait_for(
            "the restarted process", lambda: (by_sid(sid) or {}).get("pid") not in (None, old_pid) and by_sid(sid), 120
        )
        if alive(old_pid):
            fail("old process {} still alive".format(old_pid))
        say("restart ok: same conversation {}, pid {} -> {}".format(sid[:8], old_pid, d["pid"]))

        # 4. close: the process ends
        pid = d["pid"]
        code, out = tendr("close", name, "--yes", "--kill")
        if code:
            fail("close")
        wait_for("the closed process to end", lambda: not alive(pid), 30)
        say("close ok")

        # 5. restore: the same conversation comes back in the chosen backend
        code, out = tendr("restore", "--run", sid, "--in", a.into, "--hours", "2")
        if code or "-> up" not in out:
            fail("restore")
        d = wait_for("the restored session", lambda: by_sid(sid), 90)
        if kind_of(d) != a.into:
            fail("restored kind is {}, expected {}".format(kind_of(d), a.into))
        if d.get("name") != name:
            fail("restored name is {!r}, expected {!r}".format(d.get("name"), name))
        say("restore ok: same conversation {}, pid {}, name {}".format(sid[:8], d["pid"], name))

        code, out = tendr("close", name, "--yes", "--kill")
        wait_for("the restored process to end", lambda: not alive(d["pid"]), 30)
        say("PASS ({})".format(a.into))
    finally:
        for d in sessions():
            if d.get("name") == name and alive(d["pid"]):
                subprocess.run(["kill", "-TERM", str(d["pid"])])
        if a.into == "tmux":
            subprocess.run(["tmux", "kill-session", "-t", "=tendr-" + base], capture_output=True)
            for tn in subprocess.run(["tmux", "ls", "-F", "#S"], capture_output=True, text=True).stdout.split():
                if os.path.basename(folder).lower().split("e2e-")[-1] in tn and "e2e" in tn:
                    subprocess.run(["tmux", "kill-session", "-t", "=" + tn], capture_output=True)
        if not a.parent:
            edit_claude_json(untrust)
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
