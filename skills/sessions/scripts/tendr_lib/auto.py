"""Auto mode: restart stale sessions by themselves when safe, the way the Claude desktop app updates itself."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

from .base import CLAUDE_DIR, HOME, ME, STATE_DIR, has_tmux, load_json, save_json
from .jobs import background_running, inventory, phone_archive, transcript_of
from .restart import do_restart, outcome, reconnect_pane
from .sessions import (
    MUX,
    can_drive,
    installed_version,
    is_idle,
    kind_of,
    label,
    older,
    pane_of,
    pane_problem,
    rc_trusted_drop,
    reload,
    sessions,
    tsess_of,
)
from .terminal import draft

AUTO_CONF = os.path.join(STATE_DIR, "auto.json")
AUTO_STATE = os.path.join(STATE_DIR, "auto-state.json")
AUTO_LOG = os.path.join(STATE_DIR, "auto.log")
AUTO_LOCK = os.path.join(STATE_DIR, "auto.lock")
AUTO_SHIM = os.path.join(STATE_DIR, "bin", "tendr-auto")
AUTO_LABEL = "com.github.hyunjae-labs.tendr.auto"
AUTO_PLIST = os.path.join(HOME, "Library", "LaunchAgents", AUTO_LABEL + ".plist")
AUTO_FOLLOW = os.path.join(STATE_DIR, "auto-followup.pid")  # the one pending "check again in N min" process
AUTO_DEFAULTS = {
    "every_min": 10,
    "quiet_min": 15,
    "reconnect": True,
    "max_per_run": 4,
    "cron_before_min": 15,
    "cron_after_min": 60,
    "exclude": [],
    "only": [],
    "script": None,
}
BACKOFF_MIN = (30, 60, 120, 240)  # waits after the 1st..4th failure; the 5th failure gives up on that version
PAUSE_MIN = 60  # after a session did not come back, the whole auto mode waits this long


class ConfError(Exception):
    pass


def as_list(v):
    if isinstance(v, str):
        return [v] if v else []
    return [str(x) for x in v] if isinstance(v, list) else []


def auto_conf(strict=False):
    """Settings with defaults. strict: an unreadable file raises instead of silently dropping 'exclude'."""
    c = dict(AUTO_DEFAULTS)
    if os.path.exists(AUTO_CONF):
        try:
            with open(AUTO_CONF) as fh:
                raw = json.load(fh)
            if not isinstance(raw, dict):
                raise ValueError("not an object")
        except Exception as e:
            if strict:
                raise ConfError("{} is unreadable ({})".format(AUTO_CONF, e)) from e
            raw = {}
        c.update({k: v for k, v in raw.items() if k in AUTO_DEFAULTS})
    c["exclude"], c["only"] = as_list(c["exclude"]), as_list(c["only"])
    for k in ("every_min", "quiet_min", "max_per_run", "cron_before_min", "cron_after_min"):
        try:
            c[k] = max(1, int(c[k]))
        except (TypeError, ValueError):
            if strict:
                raise ConfError("{} in {} is not a number".format(k, AUTO_CONF)) from None
            c[k] = AUTO_DEFAULTS[k]
    return c


def auto_log(line):
    os.makedirs(STATE_DIR, exist_ok=True)
    if os.path.exists(AUTO_LOG) and os.path.getsize(AUTO_LOG) > 1024 * 1024:
        os.replace(AUTO_LOG, AUTO_LOG + ".1")  # keep the log small: one old file, ~1 MB each
    with open(AUTO_LOG, "a") as fh:
        fh.write("{} {}\n".format(time.strftime("%F %T"), line))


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


def cron_near(crons, now, before_min, after_min):
    """A cron that fires within before_min from now, or fired within after_min ago (session crons run with a delay
    after their minute, so its run may still be pending). One-shots are judged by their own run time."""
    for c in crons:
        if not c.get("recurring", True) and c.get("next"):
            if now - after_min * 60 <= c["next"] <= now + before_min * 60:
                return c
            continue
        expr = c.get("cron") or ""
        for m in range(-after_min, before_min + 1):
            if cron_hits(expr, now + m * 60):
                return c
    return None


def auto_verdict(f, conf, now):
    """Decide one session. f holds facts gathered elsewhere; this function only judges, so it is tested on its own.
    Returns (go, reason)."""
    quiet = conf["quiet_min"] * 60
    if f.get("gone"):
        return False, "the session ended"
    if f.get("given_up"):
        return False, "gave up on this version after {} failed tries: restart it by hand".format(len(BACKOFF_MIN) + 1)
    if f.get("backoff_until", 0) > now:
        return False, "last try failed ({}); next try after {}".format(
            f.get("last_result", "?")[:60], time.strftime("%H:%M", time.localtime(f["backoff_until"]))
        )
    if f["status"] != "idle":
        return False, "working" if f["status"] == "busy" else "a background shell is running"
    idle_for = now - f.get("idle_since", now)
    if idle_for < quiet:
        return False, "used {:.0f} min ago, waits for {} min of quiet".format(idle_for / 60, conf["quiet_min"])
    if f.get("client_active_ago") is not None and f["client_active_ago"] < quiet:
        return False, "someone is attached to its tmux window and was active {:.0f} min ago".format(
            f["client_active_ago"] / 60
        )
    if f.get("pane_problem"):
        return False, f["pane_problem"]
    if f.get("draft") is None:
        return False, "no input box on screen (a dialog or menu is open)"
    if f.get("draft"):
        return False, "unsent text in the input box"
    if f.get("background"):
        return False, "background work is running"
    if f.get("wakeup"):
        return False, "a /loop wakeup is pending"
    if f.get("cron_near"):
        return False, "cron {} is due soon or just ran (restarting now could skip its run)".format(f["cron_near"])
    return True, "ok"


def backoff_after(tries, now):
    """When to try again after `tries` failures, or None to give up."""
    if tries > len(BACKOFF_MIN):
        return None
    return now + BACKOFF_MIN[tries - 1] * 60


def last_used(d, cur):
    """When the session was last used: a turn ending (statusUpdatedAt) or anything written to its transcript, which
    also catches a message from the phone. The later of the two."""
    t = (cur.get("statusUpdatedAt") or cur.get("startedAt") or 0) / 1000
    tr = transcript_of(cur.get("sessionId", ""))
    if tr:
        t = max(t, os.path.getmtime(tr))
    return t


def client_activity(d):
    """Latest activity of any tmux client looking at this session's window or session (found from the pane, so a
    renamed or grouped tmux session is still seen). None if nobody is attached."""
    p = pane_of(d)
    return p.activity() if p else None


def auto_facts(d, conf, st):
    """Everything auto_verdict needs about one tmux session, read fresh. Slow parts (transcript, screen) live here."""
    now = time.time()
    cur = reload(d)
    if not cur:
        return dict(st, gone=True, status="gone"), now
    f = dict(st)
    f["status"] = cur.get("status") if cur.get("status") != "idle" or is_idle(d) else "busy"
    f["status_since"] = cur.get("statusUpdatedAt")
    f["idle_since"] = last_used(d, cur)
    if f["status"] != "idle":
        return f, now
    pane = pane_of(d)
    f["pane_problem"] = pane_problem(d) or (pane.restartable() if pane else None)
    f["draft"] = draft(pane_of(d)) if not f["pane_problem"] else ""
    act = client_activity(d)
    f["client_active_ago"] = now - act if act else None
    inv = inventory(d)
    f["background"] = background_running(inv)
    f["wakeup"] = bool(inv["wakeup"])
    near = cron_near(inv["crons"], now, conf["cron_before_min"], conf["cron_after_min"])
    f["cron_near"] = near["id"] if near else None
    return f, now


def skey(d):
    """State key: the process (pid and start time), which survives /clear, unlike the conversation id."""
    return "{}:{}".format(d.get("pid"), d.get("startedAt"))


def picked(d, names):
    return any(n in (label(d), d.get("name"), tsess_of(d)) for n in names)


def auto_pass(dry=False, out=print):
    """One pass over the tmux sessions. Returns (summary, acted, waiting)."""
    acted, waiting = [], []
    try:
        conf = auto_conf(strict=True)
    except ConfError as e:
        if not dry:
            auto_log("pass skipped: {}".format(e))
        return "skipped: {}".format(e), acted, waiting
    inst = installed_version()
    state = load_json(AUTO_STATE, {})
    if not isinstance(state, dict):
        state = {}
    now = time.time()
    if inst == "?":
        if not dry and state.get("last_skip") != "version":
            auto_log(
                "pass skipped: `claude --version` gave no version (is claude on the PATH saved in the launchd job?)"
            )
            state["last_skip"] = "version"
            save_json(AUTO_STATE, state)
        return "skipped: installed version unknown", acted, waiting
    if not dry and state.get("pause_until", 0) > now:
        return (
            "paused until {} after a session did not come back".format(
                time.strftime("%H:%M", time.localtime(state["pause_until"]))
            ),
            acted,
            waiting,
        )
    gap = state.get("last_run") and now - state["last_run"] > 2 * conf["every_min"] * 60 + 120
    if not dry and gap:
        auto_log(
            "first pass after {:.0f} min without one (an update after a quiet spell, or the Mac slept): observing "
            "only, checking again in {} min".format((now - state["last_run"]) / 60, conf["every_min"])
        )
        state.update(last_run=now, last_summary="observed only (first pass after a gap)", last_skip=None)
        save_json(AUTO_STATE, state)
        return "observed only (first pass after a gap)", acted, waiting
    ss = state.setdefault("sessions", {})
    live = sessions()
    for k in list(ss):  # forget sessions that ended
        if k not in {skey(x) for x in live}:
            del ss[k]
    limit = conf["max_per_run"] if state.get("canary_ok") == inst else 1  # one session first after a new version
    attempts = 0
    for d in live:
        if (
            kind_of(d) not in MUX
            or not can_drive(d)
            or picked(d, conf["exclude"])
            or (conf["only"] and not picked(d, conf["only"]))
        ):
            continue
        key = skey(d)
        try:
            stale = older(d.get("version"), inst)
            relink = conf["reconnect"] and not stale and rc_trusted_drop(d)
            if not stale and not relink:
                ss.pop(key, None)
                continue
            st = ss.get(key, {})
            if st.get("target") != inst:  # a new version resets the failure count
                st = {"target": inst}
            facts, t = auto_facts(d, conf, {k: st[k] for k in ("backoff_until", "last_result", "given_up") if k in st})
            go, why = auto_verdict(facts, conf, t)
            what = "update {} -> {}".format(d.get("version"), inst) if stale else "relink Remote Control"
            if stale and phone_archive(d):  # a restart would put it back on the phone
                go, why = False, "archived on the phone, left alone"
            if go and attempts >= limit:
                go, why = (
                    False,
                    "next pass (at most {} per pass{})".format(
                        limit, ", first one to check the new version" if limit == 1 else ""
                    ),
                )
            if not go:
                waiting.append("{}: {} ({})".format(label(d), what, why))
                if not dry and st.get("last_reason") != why:  # log changes only
                    auto_log("{} | {} | waits: {}".format(label(d), what, why))
                    st["last_reason"] = why
                ss[key] = st
                continue
            if dry:
                acted.append("{}: would {}".format(label(d), what))
                attempts += 1
                continue
            attempts += 1
            out("== {}: {}".format(label(d), what), flush=True)
            if stale:
                r = do_restart(d["pid"], 20, quiet_since=facts.get("status_since"))
                kind = outcome(r)
                if kind == "ok":
                    new = next(
                        (x for x in sessions() if x.get("sessionId") == d["sessionId"] and x["pid"] != d["pid"]), None
                    )
                    if not new or older(new.get("version"), inst):
                        r = "NOT updated: relaunched on {} (the pane's claude is not the installed one)".format(
                            new.get("version") if new else "?"
                        )
                        kind = "hard"
            else:
                res, info = reconnect_pane(d, fallback_restart=False)
                r = "{} {}".format(res, info)
                kind = "ok" if res.startswith("connected") else ("soft" if res == "left alone" else "hard")
            out(r, flush=True)
            auto_log("{} | {} | {}".format(label(d), what, r.splitlines()[0]))
            if kind == "ok":
                ss.pop(key, None)
                acted.append("{}: {}".format(label(d), what))
                if stale:
                    state["canary_ok"] = inst
            elif kind == "soft":
                attempts -= 1  # nothing was stopped: do not use up the pass's slot (or the canary's)
                st["last_reason"] = None
                ss[key] = st
                waiting.append("{}: {} (left alone: {})".format(label(d), what, r.splitlines()[0][:80]))
            else:
                st["tries"] = st.get("tries", 0) + 1
                st["last_result"] = r.splitlines()[0]
                nxt = backoff_after(st["tries"], now)
                if nxt is None:
                    st["given_up"] = True
                else:
                    st["backoff_until"] = nxt
                st["last_reason"] = None
                ss[key] = st
                waiting.append("{}: {} (failed: {})".format(label(d), what, r.splitlines()[0][:80]))
                if stale and r.startswith(("NOT", "relaunched")):
                    # A session did not come back on this version: stop here rather than take the next one down too.
                    state["pause_until"] = time.time() + PAUSE_MIN * 60
                    auto_log("pass stopped: {} did not come back; auto mode pauses {} min".format(label(d), PAUSE_MIN))
                    break
        except Exception as e:  # one odd session must not stop the pass or lose what was learned
            if not dry:
                auto_log("{} | error: {}: {}".format(label(d), type(e).__name__, e))
        finally:
            if not dry:
                save_json(AUTO_STATE, state)  # after every session, so a killed pass keeps its record
    summary = "{} {}, {} waiting".format(len(acted), "would act" if dry else "acted", len(waiting))
    if not dry:
        state.update(last_run=now, last_summary=summary, installed=inst, last_skip=None)
        save_json(AUTO_STATE, state)
        if acted:
            auto_log("pass: " + summary + " · " + "; ".join(acted))
    return summary, acted, waiting


# The stable entry file launchd runs. Plugin updates move tendr.py to a new folder, so it looks it up each time:
# the active install in Claude Code's installed_plugins.json, else the path saved by `auto on` (a checkout).
SHIM_CODE = r"""#!/usr/bin/env python3
# tendr auto mode: stable entry file run by launchd. Written by `tendr auto on`; refreshed by each run.
import json, os, sys
config = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))
state = os.path.join(config, "tendr")
REL = os.path.join("skills", "sessions", "scripts", "tendr.py")


def pick(config, saved):
    try:
        with open(os.path.join(config, "plugins", "installed_plugins.json")) as fh:
            plugins = json.load(fh).get("plugins", {})
    except Exception:
        plugins = {}
    best = None
    for key, entries in plugins.items():
        if not key.startswith("tendr@"):
            continue
        for e in entries if isinstance(entries, list) else [entries]:
            path = os.path.join(e.get("installPath", ""), REL)
            if os.path.exists(path) and (best is None or e.get("lastUpdated", "") > best[0]):
                best = (e.get("lastUpdated", ""), path)
    if best:
        return best[1]
    return saved if saved and os.path.exists(saved) else None


# main
if __name__ == "__main__":
    try:
        saved = json.load(open(os.path.join(state, "auto.json"))).get("script")
    except Exception:
        saved = None
    script = pick(config, saved)
    if not script:
        with open(os.path.join(state, "auto.log"), "a") as fh:
            fh.write("tendr.py not found (plugin removed?): auto mode cannot run. Turn it off: tendr auto off\n")
        sys.exit(1)
    os.execv(sys.executable, [sys.executable, script] + (sys.argv[1:] or ["auto", "run"]))
"""


def write_shim():
    """Write the entry file if it differs, atomically. Each run calls this, so an updated plugin also updates it."""
    os.makedirs(os.path.dirname(AUTO_SHIM), exist_ok=True)
    try:
        with open(AUTO_SHIM) as fh:
            if fh.read() == SHIM_CODE:
                return
    except OSError:
        pass
    tmp = "{}.{}.tmp".format(AUTO_SHIM, os.getpid())
    with open(tmp, "w") as fh:
        fh.write(SHIM_CODE)
    os.chmod(tmp, 0o755)
    os.replace(tmp, AUTO_SHIM)


def stable_python():
    """The interpreter launchd should use: this one, unless it lives in a virtualenv that may disappear."""
    if getattr(sys, "base_prefix", sys.prefix) == sys.prefix and sys.executable:
        return sys.executable
    return "/usr/bin/python3"


def watch_paths(claude=None):
    """What changes on disk when Claude Code updates: the `claude` on the PATH (a link the installer repoints), its
    folder, and the native installer's versions folder. Pure on the given path: tested."""
    claude = claude or shutil.which("claude")
    if not claude:
        return []
    out = [claude, os.path.dirname(claude)]
    p = os.path.realpath(claude)
    while p and p != os.path.dirname(p):
        if os.path.basename(p) == "versions":
            out.append(p)
            break
        p = os.path.dirname(p)
    return list(dict.fromkeys(out))


def plist_xml(every_min, path_env, python=None, watch=None, label=AUTO_LABEL, args=()):
    """The launchd job. With `watch` it runs when one of those paths changes (a Claude Code update) and at login,
    never on a timer; a pass that leaves sessions waiting starts one follow-up itself (schedule_followup)."""
    import plistlib

    when = {"WatchPaths": list(watch)} if watch else {"StartInterval": int(every_min) * 60}
    return plistlib.dumps(
        dict(
            when,
            **{
                "Label": label,
                "ProgramArguments": [python or stable_python(), AUTO_SHIM] + list(args),
                "RunAtLoad": True,
                "ProcessType": "Background",
                "LowPriorityIO": True,
                "Nice": 5,
                "EnvironmentVariables": dict(
                    {"PATH": path_env, "LANG": "en_US.UTF-8", "PYTHONIOENCODING": "utf-8", "TENDR_AUTO": "1"},
                    **({"CLAUDE_CONFIG_DIR": CLAUDE_DIR} if os.environ.get("CLAUDE_CONFIG_DIR") else {}),
                ),
                "StandardOutPath": os.path.join(STATE_DIR, "auto.launchd.log"),
                "StandardErrorPath": os.path.join(STATE_DIR, "auto.launchd.log"),
            },
        )
    )


def followup_pending():
    try:
        pid = int(open(AUTO_FOLLOW).read().strip())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def schedule_followup(every_min):
    """Run one more pass in `every_min` minutes, unless one is already waiting. Only called while sessions still
    wait for a restart, so nothing runs on a timer once every session is current."""
    if followup_pending():
        return
    cmd = "sleep {}; exec {} {}".format(int(every_min) * 60, shlex.quote(stable_python()), shlex.quote(AUTO_SHIM))
    p = subprocess.Popen(
        ["/bin/sh", "-c", cmd],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=dict(os.environ, TENDR_AUTO="1"),
    )
    with open(AUTO_FOLLOW, "w") as fh:
        fh.write(str(p.pid))


def needs_followup(summary, waiting):
    """Another pass is worth it while a session waits for something that passes (idle, quiet, a cron), or after a
    pass that only observed, or during the pause after a session did not come back (so it is retried when the pause
    ends). A session given up on does not keep a timer going. Pure: tested."""
    if summary.startswith(("observed only", "paused until")):
        return True
    return any("gave up on this version" not in w for w in waiting)


def launchctl(*args):
    return subprocess.run(["launchctl"] + list(args), capture_output=True, text=True)


def mux_available():
    """tmux or herdr can be driven from here (herdr may be found through a session's HERDR_BIN_PATH only)."""
    return has_tmux() or bool(shutil.which("herdr")) or any(kind_of(d) == "herdr" and can_drive(d) for d in sessions())


def auto_loaded(label=AUTO_LABEL):
    return launchctl("print", "gui/{}/{}".format(os.getuid(), label)).returncode == 0


def install_job(label, path, xml):
    """Write a launchd job and (re)load it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(xml)
    launchctl("bootout", "gui/{}/{}".format(os.getuid(), label))
    for _ in range(20):  # bootout returns before the old job is gone, and bootstrap fails until then
        if not auto_loaded(label):
            break
        time.sleep(0.25)
    r = launchctl("bootstrap", "gui/{}".format(os.getuid()), path)
    if r.returncode:
        sys.exit("launchctl bootstrap failed: " + (r.stderr or r.stdout).strip())


def cmd_auto(a):
    if a.action == "run":
        if not mux_available():
            return  # nothing to do without tmux or herdr; stay quiet in the background
        import fcntl

        os.makedirs(STATE_DIR, exist_ok=True)
        lock = open(AUTO_LOCK, "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # a manual run and the timer never overlap
        except OSError:
            print("another auto pass is running")
            return
        background = os.environ.get("TENDR_AUTO") == "1" and not a.dry_run
        if background:
            # Under launchd: auto.log is the record (changes only). Nothing on stdout, so the launchd file only
            # ever holds crashes, and it is emptied if it grows anyway.
            write_shim()
            lf = os.path.join(STATE_DIR, "auto.launchd.log")
            if os.path.exists(lf) and os.path.getsize(lf) > 1024 * 1024:
                open(lf, "w").close()
            try:
                os.remove(AUTO_FOLLOW)  # this run may be the follow-up itself
            except OSError:
                pass
            summary, _acted, waiting = auto_pass(out=lambda *x, **k: None)
            if needs_followup(summary, waiting):
                schedule_followup(auto_conf()["every_min"])
            return
        summary, acted, waiting = auto_pass(dry=a.dry_run)
        print(("dry run: " if a.dry_run else "") + summary)
        for x in acted:
            print("  " + x)
        for x in waiting:
            print("  waits · " + x)
        return
    if a.action == "on":
        if sys.platform != "darwin":
            sys.exit(
                "auto mode installs a launchd job, which is macOS only (not tried on Linux). From cron instead:\n"
                "  */10 * * * * {} {} auto run >> {} 2>&1\n"
                "(a pass with nothing on an older version only reads the session files and exits)".format(
                    sys.executable, ME, AUTO_LOG
                )
            )
        if not mux_available():
            sys.exit("auto mode updates tmux and herdr sessions, and neither is installed")
        if installed_version() == "?":
            sys.exit(
                "`claude --version` gave no version here: put claude on the PATH first (auto mode saves this PATH)"
            )
        try:
            conf = auto_conf(strict=True)
        except ConfError as e:
            sys.exit("{}: fix or delete it first".format(e))
        for k in ("every_min", "quiet_min"):
            v = getattr(a, k)
            if v:
                conf[k] = max(1, v)
        if a.no_reconnect:
            conf["reconnect"] = False
        if a.only is not None:
            conf["only"] = [x for x in a.only.split(",") if x]
        conf["script"] = ME
        save_json(AUTO_CONF, conf)
        write_shim()
        xml = plist_xml(conf["every_min"], os.environ.get("PATH", "/usr/bin:/bin"), watch=watch_paths())
        install_job(AUTO_LABEL, AUTO_PLIST, xml)
        auto_log(
            "auto mode on: runs when Claude Code is updated (watching {}), then every {} min while sessions wait; "
            "quiet {} min, reconnect {}, only {}".format(
                ", ".join(watch_paths()), conf["every_min"], conf["quiet_min"], conf["reconnect"], conf["only"] or "all"
            )
        )
        print(
            "auto mode on: when Claude Code is updated, a tmux or herdr session on the older version is restarted after "
            "{quiet_min} min of quiet, one at first to check the new version; sessions that have to wait are checked "
            "again every {every_min} min until none is left. Nothing runs between updates. Busy sessions, unsent "
            "text, background work, pending wakeups and the time around their crons are waited out.".format(**conf)
        )
        print("check it: auto status · log: {}".format(AUTO_LOG))
        return
    if a.action == "off":
        launchctl("bootout", "gui/{}/{}".format(os.getuid(), AUTO_LABEL))
        pid = followup_pending()
        if pid:
            try:
                os.killpg(pid, 15)
            except OSError:
                pass
        if os.path.exists(AUTO_PLIST):
            os.remove(AUTO_PLIST)
        auto_log("auto mode off")
        print("auto mode off (settings and log kept in {})".format(STATE_DIR))
        return
    if a.action in ("exclude", "include"):
        if not a.name:
            sys.exit("give a session name")
        try:
            conf = auto_conf(strict=True)
        except ConfError as e:
            sys.exit("{}: fix or delete it first".format(e))
        ex = [x for x in conf["exclude"] if x != a.name]
        if a.action == "exclude":
            ex.append(a.name)
        conf["exclude"] = ex
        save_json(AUTO_CONF, conf)
        print("excluded from auto mode: " + (", ".join(ex) or "none"))
        return
    # status
    try:
        conf = auto_conf(strict=True)
    except ConfError as e:
        print("WARNING: {} — every pass is skipped until it is fixed".format(e))
        conf = auto_conf()
    state = load_json(AUTO_STATE, {})
    on = os.path.exists(AUTO_PLIST) and auto_loaded()
    print(
        "auto mode: {}".format("on" if on else "off")
        + (" (plist present but not loaded: run auto on again)" if os.path.exists(AUTO_PLIST) and not on else "")
    )
    print(
        "runs when Claude Code is updated, then every {every_min} min while sessions wait · quiet {quiet_min} min · "
        "relink dropped links: {reconnect} · at most {max_per_run} per pass".format(**conf)
    )
    fp = followup_pending()
    if fp:
        print("next check: in under {} min (sessions are waiting)".format(conf["every_min"]))
    live = sessions()
    for title, names in (("excluded", conf["exclude"]), ("only these sessions", conf["only"])):
        if names:
            missing = [n for n in names if not any(picked(d, [n]) for d in live)]
            print(
                "{}: {}".format(title, ", ".join(names))
                + ("  (no running session matches: {})".format(", ".join(missing)) if missing else "")
            )
    if state.get("last_run"):
        late = (
            on
            and not fp
            and re.search(r", [1-9]\d* waiting", state.get("last_summary") or "")
            and (time.time() - state["last_run"] > 2 * conf["every_min"] * 60 + 120)
        )
        print(
            "last pass {}: {}".format(
                time.strftime("%m-%d %H:%M", time.localtime(state["last_run"])), state.get("last_summary")
            )
            + ("  <- WARNING: sessions were waiting but no check has run since (see auto.launchd.log)" if late else "")
        )
    if state.get("pause_until", 0) > time.time():
        print("paused until {}".format(time.strftime("%H:%M", time.localtime(state["pause_until"]))))
    lf = os.path.join(STATE_DIR, "auto.launchd.log")
    if os.path.exists(lf) and os.path.getsize(lf):
        print("launchd job output (crashes):")
        for line in open(lf, errors="replace").read().splitlines()[-5:]:
            print("  " + line)
    if mux_available():
        summary, acted, waiting = auto_pass(dry=True)
        print("right now: " + summary)
        for x in acted:
            print("  " + x)
        for x in waiting:
            print("  waits · " + x)
    if os.path.exists(AUTO_LOG):
        tail = open(AUTO_LOG, errors="replace").read().splitlines()[-5:]
        if tail:
            print("recent log:")
            for line in tail:
                print("  " + line)
