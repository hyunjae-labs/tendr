#!/usr/bin/env python3
"""Fork another Claude desktop-app session by copying its transcript under a new id (macOS, desktop app).

Use it only when the original session cannot fork itself: the app's own fork (`start_session` with a fork) copies
the session that calls it, so the first choice is to ask the original session to fork itself. This copy is the
fallback, for instance when the original is stopped and does not run messages from other sessions.

  fork_session.py copy  <local_id|session_id>   make the forked transcript, print its new id
  fork_session.py open  <new_session_id>        open it in the desktop app (`claude --desktop --resume`)
  fork_session.py strip <session_id>            remove bridgeSessionId from a transcript (fix an earlier fork)

bridgeSessionId is removed from the copy: kept, the app gives the fork the same Remote Control id as the original,
so the phone shows one row and turning the fork's link off also turns off the original's (seen 2026-12-21).
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tendr_lib.base import PROJ_DIR, SESS_DIR  # noqa: E402


def find_transcript(any_id):
    cli = any_id[len("local_") :] if any_id.startswith("local_") else any_id
    for f in glob.glob(os.path.join(SESS_DIR, "*.json")):  # app id -> session id
        try:
            with open(f) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if d.get("hostSessionId") == "local_" + cli or d.get("sessionId") == cli:
            cli = d["sessionId"]
            break
    hits = glob.glob(os.path.join(PROJ_DIR, "*", cli + ".jsonl"))
    if not hits:
        sys.exit(
            "transcript for {} not found (a stopped desktop session may need its id from list_sessions)".format(any_id)
        )
    return hits[0], cli


def rewrite(src, dst, old=None, new=None):
    """Copy src to dst, replacing the session id and dropping bridgeSessionId. Returns how many were dropped."""
    n = 0
    tmp = dst + ".tmp"
    with open(src, errors="surrogateescape") as f, open(tmp, "w", errors="surrogateescape") as g:
        for line in f:
            if old:
                line = line.replace(old, new)
            if '"bridgeSessionId"' in line:
                try:
                    d = json.loads(line)
                    d.pop("bridgeSessionId", None)
                    line = json.dumps(d, ensure_ascii=False) + "\n"
                    n += 1
                except ValueError:
                    pass
            g.write(line)
    shutil.copymode(src, tmp)  # a transcript is readable by its owner only
    os.replace(tmp, dst)
    return n


def cwd_of(path):
    with open(path, errors="replace") as fh:
        for line in fh:
            if '"cwd"' in line:
                try:
                    return json.loads(line)["cwd"]
                except (ValueError, KeyError):
                    pass
    sys.exit("cwd not found in transcript")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    cmd, arg = sys.argv[1], sys.argv[2]
    if cmd == "copy":
        path, old = find_transcript(arg)
        new = str(uuid.uuid4())
        dst = os.path.join(os.path.dirname(path), new + ".jsonl")
        n = rewrite(path, dst, old, new)
        with open(dst) as fh:
            left = fh.read().count('"bridgeSessionId"')
        print("new_id={}\nfile={}\nbridge_removed={} bridge_left={}\ncwd={}".format(new, dst, n, left, cwd_of(dst)))
    elif cmd == "strip":
        path, _ = find_transcript(arg)
        bak = path + ".bak"
        shutil.copy2(path, bak)
        print("bridge_removed={} backup={}".format(rewrite(path, path), bak))
    elif cmd == "open":
        path, cli = find_transcript(arg)
        # --desktop needs a terminal; `script` gives it one
        r = subprocess.run(
            ["script", "-q", "/dev/null", "claude", "--desktop", "--resume", cli],
            cwd=cwd_of(path),
            capture_output=True,
            text=True,
            timeout=60,
        )
        out = (r.stdout + r.stderr).strip()
        print(out[-300:])
        if "requires signing in" in out:
            print("the CLI is not signed in here: the user runs `claude auth login` in a terminal, then retry open")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
