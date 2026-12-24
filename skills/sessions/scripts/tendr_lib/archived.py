"""Closing sessions the user archived on the phone, without being asked: `close --archived --auto 1`. Off by default."""

import os
import shlex
import sys

from .auto import (
    AUTO_CONF,
    ConfError,
    auto_conf,
    auto_facts,
    auto_loaded,
    auto_log,
    auto_verdict,
    install_job,
    launchctl,
    picked,
    plist_xml,
    write_shim,
)
from .base import HOME, ME, STATE_DIR, save_json
from .jobs import inventory, phone_archive
from .restart import exit_session, no_restart_now
from .sessions import label, pane_of, safe_to_type, sessions

LABEL = "com.github.hyunjae-labs.tendr.archived"
PLIST = os.path.join(HOME, "Library", "LaunchAgents", LABEL + ".plist")
RUN = "_close_archived"
EVERY_MIN = 5
QUIET_MIN = 5


def why_not(d, conf):
    """Why this archived session is not closed by itself now, or None."""
    if picked(d, conf["exclude"]):
        return "excluded (auto exclude)"
    if phone_archive(d) == "used since":
        return "used again since it was archived"
    if inventory(d)["crons"]:
        return "it has a cron"
    facts, now = auto_facts(d, conf, {})
    go, why = auto_verdict(facts, dict(conf, quiet_min=QUIET_MIN), now)
    return None if go else why


def close_archived():
    """One pass, run by launchd. Only what was closed is logged."""
    try:
        conf = auto_conf(strict=True)
    except ConfError as e:
        auto_log("archived sessions not closed: {}".format(e))
        return
    for d in sessions():
        try:
            if not phone_archive(d) or why_not(d, conf):
                continue
            with no_restart_now() as free:
                if not free or safe_to_type(d):  # last look, then type at once
                    continue
                ended = exit_session(d)
            if ended:
                pane_of(d).close()
            auto_log(
                "{} | archived on the phone | {} · id {}".format(
                    label(d), "closed" if ended else "did not close: look at its pane", d["sessionId"]
                )
            )
        except Exception as e:  # one odd session must not keep the others open
            auto_log("{} | archived on the phone | error: {}: {}".format(label(d), type(e).__name__, e))


def is_on():
    return os.path.exists(PLIST) and auto_loaded(LABEL)


def switch(on):
    if sys.platform != "darwin":
        sys.exit(
            "this installs a launchd job, which is macOS only (not tried on Linux). From cron instead, with a line to "
            "add or remove:\n  */{} * * * * {} {} {}".format(
                EVERY_MIN, shlex.quote(sys.executable), shlex.quote(ME), RUN
            )
        )
    if not on:
        launchctl("bootout", "gui/{}/{}".format(os.getuid(), LABEL))
        if os.path.exists(PLIST):
            os.remove(PLIST)
        auto_log("closing archived sessions by itself: off")
        print("off: a session archived on the phone keeps running until it is closed (close --archived)")
        return
    try:
        conf = auto_conf(strict=True)
    except ConfError as e:
        sys.exit("{}: fix or delete it first".format(e))
    save_json(AUTO_CONF, dict(conf, script=ME))
    write_shim()
    xml = plist_xml(EVERY_MIN, os.environ.get("PATH", "/usr/bin:/bin"), label=LABEL, args=(RUN,))
    install_job(LABEL, PLIST, xml)
    auto_log("closing archived sessions by itself: on")
    print(
        "on: a tmux or herdr session archived on the phone is closed after {} min of quiet (checked every {} min). Left "
        "open: one that works, holds unsent text, has a cron, a wakeup or background work, or was used again since. The "
        "conversation stays (restore brings it back). Log: {}".format(
            QUIET_MIN, EVERY_MIN, os.path.join(STATE_DIR, "auto.log")
        )
    )
