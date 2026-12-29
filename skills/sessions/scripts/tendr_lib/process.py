"""Reading another process exactly: argv and environment from the kernel, which launch flags carry over."""

import ctypes
import ctypes.util
import os
import shlex
import struct
import subprocess
import sys
import time

from .base import CLAUDE_DIR, sh

# Launch flags tendr carries over on restart. Flags that decide which conversation
# runs (--resume, --continue, --session-id, --fork-session, --name, --remote-control,
# --worktree, --print ...) are rebuilt by tendr itself and never copied.
CARRY_BOOL = {
    "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions",
    "--chrome",
    "--no-chrome",
    "--ide",
    "--verbose",
    "--strict-mcp-config",
    "--brief",
    "--disable-slash-commands",
    "--ax-screen-reader",
    "--restricted",
    "--safe-mode",
    "--bare",
    "--exclude-dynamic-system-prompt-sections",
}
CARRY_ONE = {
    "--model",
    "--permission-mode",
    "--effort",
    "--agent",
    "--agents",
    "--append-system-prompt",
    "--append-system-prompt-file",
    "--system-prompt",
    "--system-prompt-file",
    "--settings",
    "--setting-sources",
    "--fallback-model",
    "--autocompact",
    "--plugin-dir",
    "--plugin-url",
    "--debug-file",
    "--remote-control-session-name-prefix",
    "--permission-prompts",
}
CARRY_MANY = {
    "--add-dir",
    "--allowedTools",
    "--allowed-tools",
    "--disallowedTools",
    "--disallowed-tools",
    "--mcp-config",
    "--betas",
    "--tools",
}

# Rebuilt by tendr: which conversation, its name and its link.
REBUILT_ONE = {"--session-id", "-n", "--name"}
REBUILT_OPT = {"-r", "--resume", "--remote-control"}
REBUILT_BOOL = {"-c", "--continue", "--fork-session"}

# Not carried, and reported: they only mean something at the first start (the resumed session already runs in
# its worktree; --print/--bg/--cloud start a different kind of session).
REPORT_OPT = {"-w", "--worktree", "--from-pr", "--teleport", "--cloud", "-d", "--debug"}
REPORT_BOOL = {"--tmux", "--bg", "--background", "--desktop", "-p", "--print"}


def ancestry(pid):
    """The pid and its parents, up to 6 levels (through wrappers such as version-manager shims)."""
    chain, cur = [str(pid)], str(pid)
    for _ in range(6):
        cur = sh(["ps", "-o", "ppid=", "-p", cur]).strip()
        if not cur.isdigit() or cur in ("0", "1"):
            break
        chain.append(cur)
    return chain


_PROC = {}


def proc_facts(d):
    """(argv, env) of a session's process, read once per process."""
    k = (d.get("pid"), d.get("startedAt"))
    if k not in _PROC:
        _PROC[k] = (read_argv(d["pid"]) or [], read_env(d["pid"]))
    return _PROC[k]


def proc_starts():
    """pid -> process start time (epoch), from one ps call."""
    out = {}
    r = subprocess.run(
        ["ps", "-A", "-o", "pid=,lstart="],
        capture_output=True,
        text=True,
        errors="replace",
        env=dict(os.environ, LC_ALL="C"),
    )
    for line in r.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            try:
                out[int(parts[0])] = time.mktime(time.strptime(parts[1].strip(), "%a %b %d %H:%M:%S %Y"))
            except ValueError:
                pass
    return out


def proc_argv(pid):
    """A Claude Code session's exact argv, or None if it cannot be read reliably."""
    argv = read_argv(pid)
    return argv if argv_readable(argv) else None


def read_env(pid):
    """A process's environment as a dict ({} if unreadable). Herdr marks its panes there (HERDR_PANE_ID,
    HERDR_SOCKET_PATH), which is how a session running in herdr is found."""
    pid = int(pid)
    raw = None
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/{}/environ".format(pid), "rb") as fh:
                parts = fh.read().split(b"\0")
        except OSError:
            return {}
    else:
        try:
            libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
            argmax = ctypes.c_int()
            size = ctypes.c_size_t(ctypes.sizeof(argmax))
            if libc.sysctl((ctypes.c_int * 2)(1, 8), 2, ctypes.byref(argmax), ctypes.byref(size), None, 0):
                return {}
            buf = ctypes.create_string_buffer(argmax.value)
            size = ctypes.c_size_t(argmax.value)
            if libc.sysctl((ctypes.c_int * 3)(1, 49, pid), 3, buf, ctypes.byref(size), None, 0):
                return {}
            raw = buf.raw[: size.value]
            argc = struct.unpack("i", raw[:4])[0]
            rest = raw[4:]
            rest = rest[rest.index(b"\0") :].lstrip(b"\0")
            parts = rest.split(b"\0")[argc:]  # KERN_PROCARGS2: exec path, argv, then the environment
        except Exception:
            return {}
    env = {}
    for x in parts:
        k, eq, v = x.partition(b"=")
        if eq and k:
            env[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
    return env


def read_argv(pid):
    """The exact argv of a process. `ps` mangles non-ASCII (a session named in Korean comes back as M-l...),
    so read it from the kernel: /proc on Linux, sysctl KERN_PROCARGS2 on macOS."""
    pid = int(pid)
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/{}/cmdline".format(pid), "rb") as fh:
                return [a.decode("utf-8", "replace") for a in fh.read().split(b"\0")[:-1]]
        except OSError:
            return None
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        argmax = ctypes.c_int()
        size = ctypes.c_size_t(ctypes.sizeof(argmax))
        if libc.sysctl((ctypes.c_int * 2)(1, 8), 2, ctypes.byref(argmax), ctypes.byref(size), None, 0):  # KERN_ARGMAX
            return None
        buf = ctypes.create_string_buffer(argmax.value)
        size = ctypes.c_size_t(argmax.value)
        if libc.sysctl((ctypes.c_int * 3)(1, 49, pid), 3, buf, ctypes.byref(size), None, 0):  # KERN_PROCARGS2
            return None
        raw = buf.raw[: size.value]
        argc = struct.unpack("i", raw[:4])[0]
        rest = raw[4:]
        rest = rest[rest.index(b"\0") :].lstrip(b"\0")  # skip the exec path and its padding
        return [a.decode("utf-8", "replace") for a in rest.split(b"\0")[:argc]]
    except Exception:
        return None


def argv_readable(argv):
    """A node process that sets process.title (npm-installed tools) blanks its argv area: ['npm exec x', '', ''].
    A real Claude Code argv names claude in argv[0] (a path such as …/claude/versions/2.1.353 counts) or, when run
    through node, in argv[1]. Empty arguments alone are fine (--append-system-prompt "")."""
    if not argv:
        return False
    if len(argv) > 1 and all(a == "" for a in argv[1:]):
        return False
    return "claude" in argv[0].lower() or (len(argv) > 1 and "claude" in argv[1].lower())


def carry_flags(argv):
    """Split a session's launch argv into (flags to carry over, things not carried) for a restart."""
    keep, dropped = [], []
    args = list(argv[1:]) if argv else []
    i = 0
    while i < len(args):
        a = args[i]
        flag, eq, val = a.partition("=")
        nxt = args[i + 1] if i + 1 < len(args) else None
        has_val = nxt is not None and not nxt.startswith("-")
        if not a.startswith("-"):
            dropped.append(a)  # a startup prompt: sending it again would repeat it
            i += 1
        elif flag in CARRY_BOOL:
            keep.append(a)
            i += 1
        elif flag in CARRY_ONE:
            if eq:
                keep.append(a)
                i += 1
            else:
                keep += [a] + ([nxt] if nxt is not None else [])
                i += 2
        elif flag in CARRY_MANY:
            if eq:
                keep.append(a)
                i += 1
                continue
            keep.append(a)
            i += 1
            while i < len(args) and not args[i].startswith("-"):
                keep.append(args[i])
                i += 1
        elif flag in REBUILT_ONE:
            i += 1 if eq else 2
        elif flag in REBUILT_OPT:
            i += 1 if (eq or not has_val) else 2
        elif flag in REBUILT_BOOL:
            i += 1
        elif flag in REPORT_OPT:
            take = 1 if (eq or not has_val) else 2
            dropped += args[i : i + take]
            i += take
        elif flag in REPORT_BOOL:
            dropped.append(a)
            i += 1
        else:
            dropped.append(a)  # unknown flag: not guessed, reported instead
            i += 1
    return keep, dropped


CLEAN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "claude-clean")


def profile_env():
    """CLAUDE_CONFIG_DIR as an assignment to put before a command, when it is set here: a tmux or herdr server that
    already runs does not hand it to a new pane, and claude would start on ~/.claude."""
    return ["CLAUDE_CONFIG_DIR=" + CLAUDE_DIR] if os.environ.get("CLAUDE_CONFIG_DIR") else []


def launch_cmd(cwd, name, rc, flags=(), resume=None, exe="claude"):
    """The shell line that starts claude in a pane. It goes through claude-clean, which drops the desktop app's
    variables a tmux or herdr server can carry when it was first started from a desktop-app session."""
    env = profile_env()
    parts = (["env"] + env if env else []) + [CLEAN, exe] + list(flags)
    if resume:
        parts += ["--resume", resume]
    if rc:
        parts += ["--remote-control"] + ([name] if name else [])
    if name:
        parts += ["-n", name]
    return "cd {} && {}".format(shlex.quote(cwd), " ".join(shlex.quote(p) for p in parts))
