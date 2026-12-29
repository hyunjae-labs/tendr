"""What dies with a session: crons, wakeups and background work, read from its transcript and process tree."""

import glob
import json
import os
import re
import time

from .base import PROJ_DIR, RC_ARCHIVED, RC_DOWN, RC_UP, SHELLS, STATE_DIR, sh
from .sessions import MUX, is_idle, kind_of, pane_of
from .terminal import type_line

TERMINAL_STATES = ("completed", "failed", "killed", "stopped", "cancelled", "timeout", "error")


def iso_ts(t):
    """ISO time to epoch. Python < 3.11 accepts only 3 or 6 fraction digits, so normalise to 6."""
    import datetime as dt

    try:
        t = t.replace("Z", "+00:00")
        m = re.match(r"(.*T\d\d:\d\d:\d\d)(?:\.(\d+))?(.*)$", t)
        if m:
            t = m.group(1) + "." + (m.group(2) or "0").ljust(6, "0")[:6] + m.group(3)
        return dt.datetime.fromisoformat(t).timestamp()
    except Exception:
        return None


def first_ts(f):
    with open(f, errors="ignore") as fh:
        for line in fh:
            m = re.search(r'"timestamp":"([^"]+)"', line)
            if m:
                return iso_ts(m.group(1))
    return None


def transcript_of(sid):
    return next(iter(glob.glob(os.path.join(PROJ_DIR, "*", "{}.jsonl".format(sid)))), None)


def phone_archive(d):
    """ "archived": the user archived (or deleted) this tmux or herdr session in the phone's or the app's list.
    "used since": the same, but the user wrote to it at the computer afterwards. None: neither.

    Archiving only cuts the link: the process goes on, and Claude Code links it again when it is resumed. Read from
    Claude Code's own records in the transcript: the session file keeps the dead link for a while, and the conversation
    may quote the notice."""
    path = transcript_of(d["sessionId"]) if kind_of(d) in MUX else None
    if not path:
        return None
    archived, link = None, None
    with open(path, errors="ignore") as fh:
        for line in fh:
            if "bridge-session" not in line and "emote" not in line and not (archived and '"human"' in line):
                continue
            try:
                m = json.loads(line)
            except Exception:
                continue
            text = m.get("content")
            if m.get("type") == "bridge-session":
                new = m.get("bridgeSessionId")
                if new and new != link:
                    archived, link = None, new
            elif m.get("type") == "system" and isinstance(text, str):
                if RC_UP.search(text) or "<command-name>/remote-control<" in text:
                    archived = None
                elif RC_DOWN.search(text):
                    archived = "archived" if RC_ARCHIVED.search(text) else None
            elif archived and m.get("type") == "user" and (m.get("origin") or {}).get("kind") == "human":
                archived = "used since"
    return archived


def derived_from(path):
    """The conversation this one continues after /clear (a 'derived-from' line near the top), or None."""
    with open(path, errors="ignore") as fh:
        for n, line in enumerate(fh):
            if n > 40:
                break
            if '"derived-from"' in line:
                try:
                    for x in json.loads(line).get("sessions") or []:
                        if x.get("id"):
                            return x["id"]
                except Exception:
                    pass
    return None


def transcripts_of(d):
    """This conversation's transcript, plus the ones before each /clear made while this process ran
    (their crons still belong to this process). Followed through the 'derived-from' link, never by guessing
    from other files in the folder (that picked up other sessions' transcripts)."""
    cur = transcript_of(d["sessionId"])
    if not cur:
        return []
    start = d.get("startedAt", 0) / 1000
    files, f = [cur], cur
    for _ in range(10):
        prev = derived_from(f)
        pf = transcript_of(prev) if prev else None
        if not pf or pf in files or os.path.getmtime(pf) < start:
            break
        files.append(pf)
        f = pf
    return files


def next_run(text, made):
    import datetime as dt

    m = re.search(r"Next run: ([A-Z][a-z]{2} \d{1,2} \d{1,2}:\d{2}[ap]m)", text)
    if not m:
        return None
    y = time.localtime(made).tm_year
    for year in (y, y + 1):
        try:
            t = time.mktime(dt.datetime.strptime("{} {}".format(m.group(1), year), "%b %d %I:%M%p %Y").timetuple())
        except ValueError:  # Feb 29 in a non-leap year
            continue
        if t >= made - 86400:
            return t
    return None


def cron_field(spec, value, lo, hi):
    """Does one cron field match? Supports *, */n, a, a/n (a to the end), a-b, a-b/n, wrapping a-b (22-2), lists."""
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, st = part.split("/", 1)
            step = int(st)
            if part not in ("*",) and "-" not in part:
                part = "{}-{}".format(part, hi)  # 9/12 means 9, 21
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
        else:
            a = b = int(part)
        if a <= b:
            if a <= value <= b and (value - a) % step == 0:
                return True
        elif (value >= a or value <= b) and ((value - a) % (hi - lo + 1)) % step == 0:
            return True
    return False


def cron_hits(expr, t):
    """True if the 5-field cron expression fires in the local minute containing epoch t. Pure."""
    try:
        mi, ho, dom, mon, dow = expr.split()
        lt = time.localtime(t)
        wd = (lt.tm_wday + 1) % 7  # cron: 0 = Sunday
        dows = cron_field(dow, wd, 0, 7) or (wd == 0 and cron_field(dow, 7, 0, 7))
        doms = cron_field(dom, lt.tm_mday, 1, 31)
        if dom != "*" and dow != "*":
            day = doms or dows  # cron: either one when both are restricted
        else:
            day = doms and dows
        return (
            cron_field(mi, lt.tm_min, 0, 59)
            and cron_field(ho, lt.tm_hour, 0, 23)
            and cron_field(mon, lt.tm_mon, 1, 12)
            and day
        )
    except Exception:
        return True  # unparseable: assume it may fire, so stay away


def run_time(expr, made):
    """When a one-shot cron made at `made` runs: its expression's first match after that. None if that is unknown."""
    f = (expr or "").split()
    if not made or len(f) != 5 or not re.match(r"[\d*/, -]+$", " ".join(f)):
        return None
    d = time.localtime(made)
    for i in range(367):
        day = int(time.mktime((d.tm_year, d.tm_mon, d.tm_mday + i, 0, 0, 0, 0, 0, -1)))
        if cron_hits(" ".join(["*", "*"] + f[2:]), day + 43200):
            for t in range(day, day + 86400, 60):
                if t > made and cron_hits(expr, t):
                    return t
    return None


def parse_jobs(lines, start, now=None):
    """Crons, last wakeup and background tasks from transcript lines. Pure: tested on its own."""
    now = now or time.time()
    uses, crons, cancelled, done, stopped = {}, {}, set(), set(), set()
    wake, tasks, bgcmds = None, {}, []
    # Lines are not in time order (a result can be written before its call), so collect every call first.
    for line in lines:
        if '"tool_use"' not in line:
            continue
        try:
            e = json.loads(line)
        except Exception:
            continue
        c = (e.get("message") or {}).get("content")
        for b in c if isinstance(c, list) else []:
            if b.get("type") == "tool_use":
                t0 = iso_ts(e.get("timestamp", "")) or 0  # the same call also sits on lines without a timestamp
                if t0 or b["id"] not in uses:
                    uses[b["id"]] = (b["name"], b.get("input") or {}, t0)
    for line in lines:
        if "task-notification" in line or "Cancelled job" in line:
            for tid, st in re.findall(r"<task-id>(\w+)</task-id>.*?<status>([a-z_]+)</status>", line):
                if st in TERMINAL_STATES:
                    done.add(tid)
            cancelled.update(re.findall(r"Cancelled job ([0-9a-f]{6,})", line))
        if '"session_cron_carry"' in line:
            try:
                att = json.loads(line).get("attachment") or {}
                cancelled.update(att.get("ended") or [])
                for t in att.get("tasks") or []:
                    if isinstance(t, dict) and t.get("id") and t["id"] not in crons:
                        mk = (t.get("createdAt") or 0) / 1000
                        crons[t["id"]] = {
                            "id": t["id"],
                            "cron": t.get("cron"),
                            "prompt": t.get("prompt"),
                            "recurring": bool(t.get("recurring", True)),
                            "made": mk,
                            "next": None,
                            "expires": mk + 30 * 86400,
                        }
            except Exception:
                pass
            continue
        if '"tool_use' not in line:
            continue
        try:
            e = json.loads(line)
        except Exception:
            continue
        ts = iso_ts(e.get("timestamp", "")) or 0
        recent = ts >= start  # background work and wakeups belong to this process only; crons carry over
        c = (e.get("message") or {}).get("content")
        blocks = c if isinstance(c, list) else []
        for b in blocks:
            bt = b.get("type")
            if bt == "tool_use":
                uses.setdefault(b["id"], (b["name"], b.get("input") or {}, ts))
                bi = b.get("input") or {}
                if (
                    b["name"] in ("Bash", "Monitor")
                    and (bi.get("run_in_background") or b["name"] == "Monitor")
                    and bi.get("command")
                ):
                    bgcmds.append((str(bi.get("description") or ""), bi["command"]))
                if b["name"] == "TaskStop":
                    stopped.add(str(bi.get("task_id") or bi.get("shell_id")))
                continue
            if bt != "tool_result" or b.get("tool_use_id") not in uses:
                continue
            txt = b.get("content")
            if isinstance(txt, list):
                txt = " ".join(x.get("text", "") for x in txt if isinstance(x, dict))
            txt = txt or ""
            name, inp, uts = uses[b["tool_use_id"]]
            uts = uts or ts
            if name != "CronCreate" and not recent:
                continue
            if name == "CronCreate":
                m = re.search(r"Scheduled (one-shot task|recurring job) ([0-9a-f]{6,})", txt)
                if m:
                    exp = re.search(r"Auto-expires after (\d+) days", txt)
                    crons[m.group(2)] = {
                        "id": m.group(2),
                        "cron": inp.get("cron"),
                        "prompt": inp.get("prompt"),
                        "recurring": m.group(1) == "recurring job",
                        "made": uts,
                        "next": next_run(txt, uts),
                        "expires": uts + int(exp.group(1)) * 86400 if exp else uts + 30 * 86400,
                    }
            elif name == "ScheduleWakeup":
                if inp.get("stop"):
                    wake = None
                else:
                    m = re.search(r"\(in (\d+)s\)", txt)
                    wake = (
                        {"fire": uts + int(m.group(1)), "prompt": inp.get("prompt"), "reason": inp.get("reason")}
                        if m
                        else None
                    )
            else:
                m = None
                if name == "Agent" and txt.lstrip().startswith("Async agent launched"):
                    m = re.search(r"agentId: (\w+)", txt)
                elif name == "Workflow":
                    m = re.search(r"\b((?:wf_|task[ _-]?id:? ?)[\w-]+)", txt)
                if m:
                    tasks[m.group(1)] = {
                        "kind": name,
                        "id": m.group(1),
                        "what": str(inp.get("description") or inp.get("command") or "")[:70],
                    }
    live_crons = []
    for c in crons.values():
        if c["id"] in cancelled:
            continue
        if not c["recurring"]:
            c["next"] = c["next"] or run_time(c["cron"], c["made"])  # a carry record does not say it
            if c["next"] and c["next"] < now - 3600:
                continue  # a one-shot that already ran
        if (c["recurring"] or (c["made"] and not c["next"])) and c["expires"] < now:
            continue
        live_crons.append(c)
    if wake and wake["fire"] < now - 60:
        wake = None
    pend = [t for k, t in tasks.items() if k not in done and k not in stopped]
    return {"crons": live_crons, "wakeup": wake, "tasks": pend, "bgcmds": bgcmds}


def workflow_done(d, wid):
    """A workflow's own record says whether it finished. A day-old record still looked 'running' from the
    transcript alone and silently blocked a restart (2026-12-10)."""
    for f in glob.glob(os.path.join(PROJ_DIR, "*", d["sessionId"], "workflows", "*.json")) + glob.glob(
        os.path.join(PROJ_DIR, "*", "*", "workflows", "{}*.json".format(wid))
    ):
        try:
            with open(f) as fh:
                r = json.load(fh)
        except Exception:
            continue
        if wid in (r.get("runId"), r.get("taskId")) or os.path.basename(f).startswith(wid):
            return (r.get("status") or "").lower() in TERMINAL_STATES
    return False


def inventory(d):
    files = transcripts_of(d)
    lines = []
    for f in reversed(files):  # oldest first: a later ScheduleWakeup (or its stop) must win
        with open(f, errors="ignore") as fh:
            lines += fh.readlines()
    inv = parse_jobs(lines, d.get("startedAt", 0) / 1000)
    inv["tasks"] = [t for t in inv["tasks"] if not (t["kind"] == "Workflow" and workflow_done(d, t["id"]))]
    # Crons made before a /clear live in the earlier transcript; whether --resume of the new id carries them is
    # not verified, so a restart then asks the session to check (see do_restart).
    if len(files) > 1:
        earlier = []
        for f in files[1:]:
            with open(f, errors="ignore") as fh:
                earlier += fh.readlines()
        old_ids = {c["id"] for c in parse_jobs(earlier, 0)["crons"]}
        inv["crons_before_clear"] = [c["id"] for c in inv["crons"] if c["id"] in old_ids]
    else:
        inv["crons_before_clear"] = []
    kids, kill_list = [], []
    mine = ancestors()
    # Background shells are children of the session process, so the process tree is the truth, not the transcript.
    # Claude Code's Bash and Monitor run as `<shell> -c source …/shell-snapshots/… eval '…'`; other shell children
    # (helpers of the desktop app) are not background work, and neither is the Bash that is running this tool.
    for line in sh(["pgrep", "-lP", str(d["pid"])]).splitlines():
        parts = line.split()
        if not parts or os.path.basename(parts[-1]).lstrip("-") not in SHELLS or int(parts[0]) in mine:
            continue
        pid = parts[0]
        full = sh(["ps", "-ww", "-o", "args=", "-p", pid])
        if "shell-snapshots" not in full and "eval '" not in full:
            continue
        et = sh(["ps", "-o", "etime=", "-p", pid]).strip()
        lab = next(
            (
                desc or cmd[:60]
                for desc, cmd in reversed(inv["bgcmds"])
                if cmd.strip()[:40] and cmd.strip()[:40] in full.replace("'\\''", "'")
            ),
            None,
        )
        if not lab:
            m = re.search(r"eval '(.{0,80})", full)
            lab = m.group(1) if m else " ".join(full.split())[:80]
        kids.append("pid {} · running {} · {}".format(pid, et, lab[:80]))
        cmd = next(
            (
                c
                for desc, c in reversed(inv["bgcmds"])
                if c.strip()[:40] and c.strip()[:40] in full.replace("'\\''", "'")
            ),
            None,
        )
        kill_list.append({"what": lab, "command": cmd, "ran_for": et})
    kill_list += [
        {"what": "{} {}: {}".format(t["kind"], t["id"], t["what"]), "command": None, "ran_for": None}
        for t in inv["tasks"]
    ]
    inv.update(kids=kids, kill_list=kill_list)
    return inv


def ancestors():
    out, pid = set(), os.getpid()
    for _ in range(20):
        out.add(pid)
        r = sh(["ps", "-o", "ppid=", "-p", str(pid)]).strip()
        if not r.isdigit() or int(r) <= 1:
            break
        pid = int(r)
    return out


def background_running(inv):
    """Background shells, monitors, subagents or workflows: they die with the process."""
    return bool(inv["tasks"] or inv["kids"])


def show_inventory(inv, full=False):
    cut = (lambda t, n: t or "") if full else (lambda t, n: (t or "")[:n])
    out = []
    for c in inv["crons"]:
        if c["recurring"]:
            when = "until " + time.strftime("%m-%d", time.localtime(c["expires"]))
        else:
            when = time.strftime("%m-%d %H:%M", time.localtime(c["next"])) if c["next"] else "?"
        out.append(
            "  cron {} {} ({}) {}: {}".format(
                c["id"], "recurring" if c["recurring"] else "one-shot", c["cron"], when, cut(c["prompt"], 60)
            )
        )
    if inv["wakeup"]:
        out.append(
            "  /loop wakeup {}: {}".format(
                time.strftime("%H:%M", time.localtime(inv["wakeup"]["fire"])), cut(inv["wakeup"]["prompt"], 60)
            )
        )
    for t in inv["tasks"]:
        out.append("  background {} {}: {}".format(t["kind"], t["id"], t["what"]))
    for k in inv["kids"]:
        out.append("  background shell {}".format(k))
    return "\n".join(out) or "  nothing"


def restore_file(d, inv):
    os.makedirs(STATE_DIR, exist_ok=True)
    f = os.path.join(STATE_DIR, "restore-{}.json".format(d["sessionId"][:8]))
    w = inv["wakeup"]
    with open(f, "w") as fh:
        json.dump(
            {
                "made": time.strftime("%F %T"),
                "crons": [
                    {"cron": c["cron"], "prompt": c["prompt"], "recurring": c["recurring"], "old_id": c["id"]}
                    for c in inv["crons"]
                ],
                "wakeup": {"prompt": w["prompt"], "reason": w["reason"], "fire_at": w["fire"]} if w else None,
                "killed": inv.get("kill_list", []),
            },
            fh,
            ensure_ascii=False,
            indent=1,
        )
    return f


def wait_turn(d, limit=240):
    """Until the session has started on a message and gone idle again."""
    end = time.time() + limit
    seen = False
    while time.time() < end:
        idle = is_idle(d)
        seen = seen or not idle
        if seen and idle:
            return True
        time.sleep(3)
    return False


def last_cronlist(d, after):
    out, uses = None, {}
    for f in transcripts_of(d):
        for line in open(f, errors="ignore"):
            if '"tool_use' not in line:
                continue
            try:
                e = json.loads(line)
            except Exception:
                continue
            ts = iso_ts(e.get("timestamp", "")) or 0
            c = (e.get("message") or {}).get("content")
            for b in c if isinstance(c, list) else []:
                if b.get("type") == "tool_use" and b["name"] == "CronList":
                    uses[b["id"]] = ts
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses and ts >= after:
                    t = b.get("content")
                    out = (
                        t if isinstance(t, str) else " ".join(x.get("text", "") for x in t or [] if isinstance(x, dict))
                    )
    return out


def put_back(d_new, inv, f):
    """Ask the restarted session to check its crons and re-create only what is missing.
    Nothing outside a session can read its CronList, so the session itself has to look."""
    n = len(inv["crons"]) + (1 if inv["wakeup"] else 0)
    k = len(inv.get("kill_list", []))
    msg = (
        "[tendr restart] This session was just restarted. The {} schedule(s){} it had are listed in {}. "
        "Call CronList first. Leave every cron that is already there (same id or same prompt); re-create only the "
        "missing ones with CronCreate, cron/prompt/recurring exactly as listed. If 'wakeup' is set, call ScheduleWakeup "
        "with delaySeconds = seconds left until fire_at and the same prompt and reason. "
    ).format(n, " and {} background job(s)".format(k) if k else "", f)
    if k:
        msg += (
            "'killed' lists background work that died with the old process: start watchers again with the same command; "
            "for one-off jobs, check their output and only report whether to continue. "
        )
    msg += "If a cron got a new id and some file records the old id, update it. Call CronList once more and report in one line. Do nothing else."
    sent = time.time()
    type_line(pane_of(d_new), msg)
    ok = wait_turn(d_new)
    time.sleep(3)
    cl = last_cronlist(d_new, sent - 5) or ""
    got = sum(
        1
        for c in inv["crons"]
        if c["id"] in cl or ((c.get("prompt") or "")[:40] and (c.get("prompt") or "")[:40] in cl)
    )
    w = "" if not inv["wakeup"] else " · wakeup: see the session's own report"
    tail = "" if ok and got >= len(inv["crons"]) else "  <- short: ask that session to check CronList"
    return "crons alive: {}/{}{}{}".format(got, len(inv["crons"]), w, tail)
