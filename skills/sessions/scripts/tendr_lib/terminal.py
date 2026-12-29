"""The terminal a session runs in (tmux or herdr) and reading its screen: the input box, grey hints, status line."""

import json
import os
import re
import shutil
import subprocess
import time

from .base import RC_DOWN, RC_UP, RULE, SHELLS, HerdrError, ToolMissing, sh
from .process import ancestry


class TmuxPane:
    kind = "tmux"

    def __init__(self, target):
        self.target = target  # a pane id (%12) or an exact session target (=name:)

    def __str__(self):
        return self.target

    def read(self, lines=60, color=False):
        cmd = ["tmux", "capture-pane", "-p", "-J", "-t", self.target, "-S", "-{}".format(lines)]
        if color:
            cmd.insert(3, "-e")
        return sh(cmd)

    def text(self, s):
        sh(["tmux", "send-keys", "-t", self.target, "-l", s])

    def key(self, name):
        sh(["tmux", "send-keys", "-t", self.target, {"enter": "Enter", "esc": "Escape", "clear_line": "C-u"}[name]])

    def problem(self, pid):
        """Why typing here would be unsafe, or None. A pane in copy- or tree-mode takes keys as mode commands
        (digits in a session id switch clients in tree-mode); a pane whose process is not the session's parent
        belongs to something else (a reused pane id, or a session on another tmux server)."""
        info = sh(["tmux", "display", "-p", "-t", self.target, "#{pane_pid} #{pane_in_mode}"]).split()
        if len(info) != 2:
            return "pane {} not found on the default tmux server".format(self)
        if info[0] not in ancestry(pid):
            return "pane {} does not hold this session (another tmux server, or a reused pane id)".format(self)
        if info[1] != "0":
            return "pane {} is in copy/tree mode (someone is scrolling or choosing); press q there first".format(self)
        return None

    def keep_open(self, on):
        # A pane started as `bash -c 'claude'` or `tmux new claude` would close when claude exits.
        if on:
            sh(["tmux", "set-option", "-p", "-t", self.target, "remain-on-exit", "on"])
        else:
            sh(["tmux", "set-option", "-p", "-u", "-t", self.target, "remain-on-exit"])

    def restartable(self):
        return None  # remain-on-exit keeps any tmux pane

    def shell_in_front(self):
        info = sh(["tmux", "display", "-p", "-t", self.target, "#{pane_dead} #{pane_current_command}"]).split()
        return bool(info) and (info[0] == "1" or (len(info) > 1 and info[1].lstrip("-") in SHELLS))

    def relaunch(self, cmd, cwd):
        if sh(["tmux", "display", "-p", "-t", self.target, "#{pane_dead}"]).strip() == "1":
            sh(["tmux", "respawn-pane", "-t", self.target, "-c", cwd, "sh", "-c", cmd + "; exec ${SHELL:-sh}"])
        else:
            self.key("clear_line")  # anything typed into the shell meanwhile
            sh(["tmux", "send-keys", "-t", self.target, cmd, "Enter"])

    def activity(self):
        """Latest activity of any tmux client looking at this pane's window or session (found from the pane, so a
        renamed or grouped tmux session is still seen). None if nobody is attached."""
        info = (
            sh(["tmux", "display", "-p", "-t", self.target, "#{session_name}\t#{window_id}"]).rstrip("\n").split("\t")
        )
        if len(info) != 2:
            return None
        acts = []
        for line in sh(
            ["tmux", "list-clients", "-F", "#{client_activity}\t#{session_name}\t#{window_id}"]
        ).splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and parts[0].isdigit() and (parts[1] == info[0] or parts[2] == info[1]):
                acts.append(int(parts[0]))
        return max(acts) if acts else None

    def close(self):
        name = sh(["tmux", "display", "-p", "-t", self.target, "#{session_name}"]).strip()
        panes = sh(["tmux", "list-panes", "-s", "-t", "=" + name, "-F", "#{pane_id}"]).split() if name else []
        if name and panes == [self.target]:
            sh(["tmux", "kill-session", "-t", "=" + name])
            return "tmux session {} closed".format(name)
        sh(["tmux", "kill-pane", "-t", self.target])
        return "pane {} closed; tmux session {} kept (it has other panes)".format(self, name)


class HerdrPane:
    """A pane of a herdr server (herdr.dev, a terminal workspace manager for coding agents). The server is the one
    whose socket the session's own environment names, so the user's other herdr sessions are never touched."""

    kind = "herdr"

    def __init__(self, pane_id, socket, session=None, binary=None, pid=None):
        self.pane_id, self.socket, self.session, self.binary, self.pid = pane_id, socket, session, binary, pid

    def __str__(self):
        return "{}{}".format(self.pane_id, " (herdr {})".format(self.session) if self.session else "")

    def run(self, *args, **kw):
        """Run the herdr CLI against this pane's server. A failure (exit code, timeout, permission) raises
        HerdrError with herdr's own message, never passes silently."""
        exe = self.binary if self.binary and os.path.exists(self.binary) else "herdr"
        try:
            r = subprocess.run(
                [exe] + list(args),
                capture_output=True,
                text=True,
                errors="replace",
                timeout=kw.get("timeout", 30),
                env=dict(os.environ, HERDR_SOCKET_PATH=self.socket),
            )
        except FileNotFoundError:
            raise ToolMissing("herdr") from None
        except (subprocess.TimeoutExpired, PermissionError, OSError) as e:
            raise HerdrError("herdr {}: {}".format(args[0] if args else "", e)) from e
        if r.returncode:
            msg = (r.stderr or r.stdout).strip()
            try:
                msg = json.loads(msg)["error"]["message"]
            except Exception:
                pass
            raise HerdrError("herdr {} {}: {}".format(args[0], args[1] if len(args) > 1 else "", msg[:200]))
        return r.stdout

    def read(self, lines=60, color=False):
        # Short reads look at the screen as it is drawn (the input box, the status line); long reads scan history,
        # unwrapped so a line broken by a narrow pane still matches. A failed read is '' (callers then refuse).
        source = "visible" if lines <= 40 else "recent-unwrapped"
        args = ["pane", "read", self.pane_id, "--source", source, "--lines", str(lines)]
        if color:
            args.append("--ansi")
        try:
            return self.run(*args).replace("\r", "")
        except HerdrError:
            return ""

    def text(self, s):
        self.run("pane", "send-text", self.pane_id, s)

    def key(self, name):
        self.run("pane", "send-keys", self.pane_id, {"enter": "enter", "esc": "esc", "clear_line": "ctrl+u"}[name])

    def info(self):
        try:
            return json.loads(self.run("pane", "process-info", "--pane", self.pane_id))["result"]["process_info"]
        except Exception:
            return None

    def problem(self, pid):
        """The HERDR_* variables are inherited, so they can be stale (claude suspended with Ctrl+Z, or running under
        another multiplexer inside the pane): the pane's foreground must really be this process."""
        info = self.info()
        if info is None:
            return "herdr pane {} not found (its server stopped?)".format(self)
        pids = {p.get("pid") for p in info.get("foreground_processes") or []}
        if int(pid) not in pids and info.get("foreground_process_group_id") != int(pid):
            return "herdr pane {} does not hold this session in its foreground".format(self)
        try:
            pane = json.loads(self.run("pane", "get", self.pane_id))["result"]["pane"]
            if (pane.get("scroll") or {}).get("offset_from_bottom"):
                return "herdr pane {} is scrolled back (someone is reading it)".format(self)
        except Exception:
            pass
        return None

    def restartable(self):
        """None if the pane survives claude exiting (claude runs under the pane's shell), else why not."""
        info = self.info()
        shell = str((info or {}).get("shell_pid") or "")
        if not shell:
            return "herdr did not report the pane's shell"
        if self.pid and shell not in ancestry(self.pid)[1:]:
            return "claude is this herdr pane's own command (no shell under it), so the pane would close with it"
        return None

    def keep_open(self, on):
        if on:
            why = self.restartable()
            if why:
                raise RuntimeError(why)

    def shell_in_front(self):
        info = self.info() or {}
        return bool(info.get("shell_pid")) and info.get("foreground_process_group_id") == info.get("shell_pid")

    def relaunch(self, cmd, cwd):
        self.key("clear_line")
        self.text(cmd)
        self.key("enter")

    def activity(self):
        return None  # herdr does not report client input times; scroll-back is checked in problem()

    def close(self):
        try:
            self.run("pane", "close", self.pane_id)
        except HerdrError:
            if self.info() is not None:
                raise
            # claude was the pane's own command, so the pane closed with it
        return "herdr pane {} closed".format(self)


HERDR_SESSION_ENV = "TENDR_HERDR_SESSION"  # which herdr session new and restore open panes in (default: herdr's own)


def herdr_sessions(exe="herdr"):
    try:
        r = subprocess.run([exe, "session", "list", "--json"], capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        raise ToolMissing("herdr") from None
    except (subprocess.TimeoutExpired, OSError) as e:
        raise HerdrError("herdr session list: {}".format(e)) from e
    try:
        rows = json.loads(r.stdout)
    except ValueError:
        raise HerdrError("herdr session list: {}".format((r.stderr or r.stdout).strip()[:200])) from None
    return rows.get("sessions", rows) if isinstance(rows, dict) else rows


def pick_herdr_session(rows, wanted=None):
    """The row of the herdr session to open panes in: `wanted` by name, else the default one. Pure: tested."""
    if wanted:
        return next((r for r in rows if r.get("name") == wanted), None)
    return next((r for r in rows if r.get("default")), None)


def herdr_server(wanted=None, exe="herdr", wait=15):
    """(name, socket) of the herdr session to open panes in, started in the background if it is not running
    (herdr keeps its panes in that server whether or not a window is attached)."""
    wanted = wanted or os.environ.get(HERDR_SESSION_ENV) or None
    row = pick_herdr_session(herdr_sessions(exe), wanted)
    name = (row or {}).get("name") or wanted
    if not name:
        raise HerdrError("herdr reports no default session")
    if not (row and row.get("running")):
        subprocess.Popen(
            [exe, "--session", name, "server"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        end = time.time() + wait
        while time.time() < end:
            time.sleep(1)
            row = pick_herdr_session(herdr_sessions(exe), name)
            if row and row.get("running"):
                break
        else:
            raise HerdrError("herdr session {} did not start within {}s".format(name, wait))
    return name, row["socket_path"]


def herdr_new_pane(cwd, label, wanted=None):
    """A new herdr workspace in `cwd` (labelled `label`, not focused, so whoever looks at herdr is not pulled away),
    returned as the HerdrPane of its first pane: a shell at its prompt."""
    exe = shutil.which("herdr") or "herdr"
    name, sock = herdr_server(wanted, exe)
    pane = HerdrPane(None, sock, name, exe)
    out = pane.run("workspace", "create", "--cwd", cwd, "--label", label, "--no-focus")
    try:
        pane.pane_id = json.loads(out)["result"]["root_pane"]["pane_id"]
    except (ValueError, KeyError, TypeError):
        raise HerdrError("herdr workspace create: unexpected answer {}".format(out.strip()[:200])) from None
    return pane


def as_pane(t):
    return t if isinstance(t, (TmuxPane, HerdrPane)) else TmuxPane(t)


def capture(target, lines=60, color=False):
    return as_pane(target).read(lines, color)


SGR = re.compile(r"\x1b\[([0-9;]*)m")


def real_text(raw):
    """Only the characters drawn in the normal text colour. Claude Code draws its next-prompt suggestion
    and 'Try ...' hints in grey or dim text inside the input box; they are not a draft the user typed."""
    out, dim, fg = [], False, None
    pos = 0
    for m in list(SGR.finditer(raw)) + [None]:
        seg = raw[pos : m.start()] if m else raw[pos:]
        if not dim and fg is None:
            out.append(seg)
        if not m:
            break
        pos = m.end()
        codes = (m.group(1) or "0").split(";")
        i = 0
        while i < len(codes):
            c = codes[i]
            if c in ("0", ""):
                dim, fg = False, None
            elif c == "2":
                dim = True
            elif c == "22":
                dim = False
            elif c == "39":
                fg = None
            elif c == "38":  # 38;5;n or 38;2;r;g;b: only greys are hints; any other colour may be typed text
                if i + 2 < len(codes) and codes[i + 1] == "5":
                    n = int(codes[i + 2]) if codes[i + 2].isdigit() else 0
                    fg = "grey" if (n == 8 or 237 <= n <= 250 or n in (59, 102, 145)) else None
                    i += 2
                elif i + 4 < len(codes) and codes[i + 1] == "2":
                    try:
                        r, g, b = (int(x) for x in codes[i + 2 : i + 5])
                    except ValueError:
                        r = g = b = 128
                    grey = max(r, g, b) - min(r, g, b) < 24 and 60 <= max(r, g, b) <= 200
                    fg = "grey" if grey else None  # a mid grey is a hint; any other colour may be the user's text
                    i += 4
            elif c == "90":  # bright black: grey
                fg = "grey"
            elif c.isdigit() and (30 <= int(c) <= 37 or 91 <= int(c) <= 97):
                fg = None
            i += 1
    return "".join(out)


def draft_from(raw_lines):
    """Text typed but not sent, read only between the last two rules (the input box), never from history above.
    None if there is no input box on screen (a dialog, a menu): then nobody can tell, so nothing is typed."""
    plain = [SGR.sub("", line) for line in raw_lines]
    rules = [i for i, line in enumerate(plain) if RULE.match(line.strip())]
    if len(rules) < 2:
        return None
    box = " ".join(real_text(line) for line in raw_lines[rules[-2] + 1 : rules[-1]])
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", box).replace("\xa0", " ").strip().lstrip("❯").strip()


def draft(target):
    return draft_from(capture(target, 30, color=True).splitlines())


def status_line_from(lines):
    """Only what is below the last rule. The same words higher up (an old 'esc to interrupt' in history) are ignored."""
    rules = [i for i, line in enumerate(lines) if RULE.match(line.strip())]
    return "\n".join(lines[rules[-1] + 1 :]) if rules else "\n".join(lines[-3:])


def bottom(target):
    return status_line_from(capture(target, 30).splitlines())


def type_line(target, text):
    """Type a line and press Enter. If the first Enter only closed an autocomplete menu, press it once more."""
    pane = as_pane(target)
    pane.text(text)
    time.sleep(1)
    pane.key("enter")
    time.sleep(2)
    box = [line.replace("\xa0", " ") for line in pane.read(15).splitlines() if line.startswith("❯")]
    if box and box[-1].strip() == "❯ {}".format(text).strip():
        pane.key("enter")
        time.sleep(1)


def rc_dropped_screen(text):
    """True if the last Remote Control message on screen says it dropped. Pure: tested on its own."""
    downs = [m.start() for m in RC_DOWN.finditer(text)]
    ups = [m.start() for m in RC_UP.finditer(text)]
    return bool(downs) and (not ups or downs[-1] > ups[-1])
