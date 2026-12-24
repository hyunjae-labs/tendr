"""Paths, Claude Code's screen markers, timings, and small shell helpers shared by every module."""

import calendar
import json
import os
import re
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
# Claude Code's config folder: ~/.claude, or wherever CLAUDE_CONFIG_DIR points (sessions and transcripts live there).
CLAUDE_DIR = os.path.abspath(os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")))
SESS_DIR = os.path.join(CLAUDE_DIR, "sessions")
PROJ_DIR = os.path.join(CLAUDE_DIR, "projects")
STATE_DIR = os.path.join(CLAUDE_DIR, "tendr")
# The entry script: the self-restart worker and the launchd job run this file.
ME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tendr.py")

# Screen markers. Claude Code's UI text, checked on 2.1.33x-2.1.353 (2026-11/12).
# If a future version rewords one of these, this is the only place to change.
BUSY_MARK = "esc to interrupt"  # status line while a turn runs
READY = re.compile(r"for shortcuts|bypass permissions|shift\+tab to cycle|remote-control is active|Try \"", re.I)
RC_URL = re.compile(r"https://claude\.ai/code/session_\w+")
RC_TRUSTED = "Trusted devices now required"  # link made before trusted devices; needs /remote-control
RC_LOGIN = re.compile(r"Remote Control disconnected\W+/login")
TRUST_PROMPT = re.compile(r"trust this folder|Is this a project you|allow external imports", re.I)
RULE = re.compile(r"^─{20,}")  # the two rules around the input box

# Timings (seconds). Idle must hold this long in a row: a single reading flickers between turns.
IDLE_STEADY_S = 6
TERM_WAIT_S = 30  # for a process to exit after SIGTERM
RELAUNCH_WAIT_S = 90  # for the resumed process to write its session file
LOCK_WAIT_S = 120  # for another restart to finish

# Background Bash and Monitor run as a shell child of the session; MCP servers and helpers (node, npm, uv,
# python, caffeinate ...) are direct children too, but never a shell. So: a shell child is background work.
SHELLS = ("sh", "bash", "zsh", "dash", "fish", "ksh")


def log(*a):
    if os.environ.get("TENDR_LOG"):
        print(time.strftime("%T"), *a, flush=True)


class ToolMissing(Exception):
    pass


def sh(cmd, check=False, timeout=60):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
    except FileNotFoundError:
        raise ToolMissing(cmd[0]) from None
    if check and r.returncode:
        sys.exit("failed: {}\n{}".format(" ".join(cmd), r.stderr.strip()))
    return r.stdout


def alive(pid):
    """The process exists. POSIX: signal 0 (EPERM means it exists but belongs to someone else). Windows: os.kill(pid, 0)
    is not an existence check there (signal 0 is CTRL_C_EVENT and raises WinError 87 for a live process), so ask the
    kernel instead (reported from Windows 11, 2026-12-21)."""
    try:
        pid = int(pid)
    except (ValueError, TypeError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        return _alive_windows(pid)
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _alive_windows(pid):
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ctypes.get_last_error() == 5  # access denied: it exists
    try:
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return True
        return code.value == 259  # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


_HAS_TMUX = []


def has_tmux():
    if not _HAS_TMUX:
        _HAS_TMUX.append(subprocess.run(["sh", "-c", "command -v tmux"], capture_output=True).returncode == 0)
    return _HAS_TMUX[0]


def tmux_has(name):
    return subprocess.run(["tmux", "has-session", "-t", "=" + name], capture_output=True).returncode == 0


def exact(name):
    """A tmux target for exactly this session. A bare name also matches by prefix: once 'api' is gone,
    '-t api' quietly hits 'api-prod' (checked on tmux 3.6)."""
    return "={}:".format(name)


class HerdrError(Exception):
    pass


SHELL_QUESTION = re.compile(r"\[[Yy]/[Nn]\]|\[[Yy]es/[Nn]o\]|\(y/n\)", re.I)
RC_UP = re.compile(r"remote-control is active|Remote Control (?:is )?(?:active|connected)", re.I)
RC_DOWN = re.compile(r"Remote Control disconnected", re.I)
RC_ARCHIVED = re.compile(r"ended or archived from another device|server no longer reports this session", re.I)
BANNER = "Claude Code v"  # printed once when a process starts


def load_json(path, default):
    try:
        with open(path) as fh:
            return json.load(fh)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "{}.{}.tmp".format(path, os.getpid())
    with open(tmp, "w") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)  # never a half-written file, even if the run is killed


def to_epoch(iso):
    return calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))  # UTC, no DST error
