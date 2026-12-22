#!/usr/bin/env python3
"""UserPromptSubmit hook: tell Claude once per version that this session runs an older Claude Code. Silent otherwise,
and silent on any error, so a prompt is never held up or blocked by it."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if sys.platform == "win32":
    sys.exit(0)  # tendr cannot restart sessions on Windows yet, so there is nothing to offer

try:
    from tendr_lib.notice import hook_main

    hook_main(sys.stdin.read())
except Exception:
    pass
