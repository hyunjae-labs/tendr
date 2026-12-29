"""Unit tests for the parts of tendr that read screens, transcripts and command lines.

Run: python3 -m unittest discover -s tests
They need no tmux and no running Claude Code session.
"""

import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "sessions", "scripts"))
import tendr  # noqa: E402

from tendr_lib import archived, auto, base, inbound, jobs, notice, process, restart, sessions, terminal  # noqa: E402


class _All:
    """Tests read a name from whichever module defines it; patches go to the module that uses the name."""

    MODULES = (base, process, terminal, sessions, jobs, restart, auto, notice)

    def __getattr__(self, name):
        for m in self.MODULES:
            if hasattr(m, name):
                return getattr(m, name)
        raise AttributeError(name)


h = _All()

GREY = "\x1b[38;5;246m"
DIM = "\x1b[2m"
RESET = "\x1b[0m"
RULE = "─" * 40


class ScreenReading(unittest.TestCase):
    def test_grey_suggestion_is_not_a_draft(self):
        # After a reply, Claude Code shows a suggested next prompt in grey inside the input box.
        lines = ["❯ old message from history", RULE, "❯ " + GREY + "try the next step" + RESET, RULE, "  status"]
        self.assertEqual(h.draft_from(lines), "")

    def test_dim_hint_is_not_a_draft(self):
        lines = [RULE, "❯ " + DIM + 'Try "fix the tests"' + RESET, RULE]
        self.assertEqual(h.draft_from(lines), "")

    def test_typed_text_is_a_draft(self):
        lines = [RULE, "❯ please also check the logs", RULE]
        self.assertEqual(h.draft_from(lines), "please also check the logs")

    def test_history_above_the_box_is_ignored(self):
        lines = ["❯ an earlier prompt that was sent", "answer", RULE, "❯ ", RULE]
        self.assertEqual(h.draft_from(lines), "")

    def test_no_input_box_means_unknown_not_empty(self):
        # A dialog or menu hides the input box. "Empty" would let a restart type over whatever is there.
        self.assertIsNone(h.draft_from(["Do you want to proceed?", "❯ 1. Yes", "  2. No"]))

    def test_truecolor_grey_is_a_hint_other_truecolor_is_text(self):
        self.assertEqual(h.real_text("\x1b[38;2;150;150;150mhint\x1b[0m"), "")
        self.assertEqual(h.real_text("\x1b[38;2;20;20;20mtyped\x1b[0m"), "typed")

    def test_light_theme_text_counts(self):
        self.assertEqual(h.real_text("\x1b[38;5;16mtyped on a light theme\x1b[0m"), "typed on a light theme")
        self.assertEqual(h.real_text("\x1b[90mgrey hint\x1b[0m"), "")

    def test_busy_mark_only_counts_in_the_status_line(self):
        lines = ["output that mentions esc to interrupt", RULE, "❯ ", RULE, "  ⏵⏵ bypass permissions on"]
        self.assertNotIn(h.BUSY_MARK, h.status_line_from(lines))
        lines[-1] = "  ✻ Working… (esc to interrupt)"
        self.assertIn(h.BUSY_MARK, h.status_line_from(lines))


class NewShell(unittest.TestCase):
    def test_a_question_is_not_typed_over(self):
        keep = sessions.capture
        try:
            sessions.capture = lambda *a, **k: "Last login: today\n[oh-my-zsh] Would you like to update? [Y/n] "
            self.assertIn("[Y/n]", h.wait_shell("x", limit=5))
            sessions.capture = lambda *a, **k: "Last login: today\n~/project main ❯ "
            self.assertIsNone(h.wait_shell("x", limit=5))
        finally:
            sessions.capture = keep


class RemoteControlScreen(unittest.TestCase):
    DOWN = "∷ Remote Control disconnected — Trusted devices now required — run /remote-control to start a new session"
    UP = "  /remote-control is active · Continue here, on your phone, or at https://claude.ai/code/session_01ABC"

    def test_drop_after_last_link_counts(self):
        self.assertTrue(h.rc_dropped_screen("\n".join([self.UP, "work", self.DOWN])))

    def test_relinked_after_the_drop(self):
        self.assertFalse(h.rc_dropped_screen("\n".join([self.DOWN, "❯ /remote-control", self.UP])))

    def test_never_dropped(self):
        self.assertFalse(h.rc_dropped_screen("just output"))


class ArchivedOnPhone(unittest.TestCase):
    OFF = "Remote Control disconnected \u2014 "
    ENDED = OFF + "this session was ended or archived from another device or app (code 4090)"
    GONE = OFF + "the server no longer reports this session \u2014 it may have been deleted from another device or app"
    UP = "/remote-control is active \u00b7 Continue here, on your phone, or at https://claude.ai/code/session_01ABC"

    def check(self, rows, kind="tmux"):
        import tempfile
        from unittest import mock

        KEY = {"bridge-session": "bridgeSessionId"}
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write("".join(json.dumps({"type": k, KEY.get(k, "content"): c}) + "\n" for k, c in rows))
        try:
            with mock.patch.object(jobs, "transcript_of", lambda sid: f.name):
                with mock.patch.object(jobs, "kind_of", lambda d: kind):
                    return jobs.phone_archive({"sessionId": "s", "bridgeSessionId": "session_1"})
        finally:
            os.unlink(f.name)

    def test_both_notices_count(self):
        self.assertTrue(self.check([("system", self.UP), ("system", self.ENDED)]))
        self.assertTrue(self.check([("system", self.GONE), ("user", "thanks")]))

    def test_linked_again(self):
        self.assertFalse(self.check([("system", self.ENDED), ("system", self.UP)]))
        old, new = ("bridge-session", "cse_1"), ("bridge-session", "cse_2")
        self.assertTrue(self.check([old, ("system", self.ENDED), old]))  # the old link is written again
        self.assertFalse(self.check([old, ("system", self.ENDED), old, new]))
        command = "<command-name>/remote-control</command-name>"  # by hand: no notice follows
        self.assertFalse(self.check([old, ("system", self.ENDED), ("system", command), old]))

    def test_another_reason_is_not_archiving(self):
        self.assertFalse(self.check([("system", self.ENDED), ("system", self.OFF + "Trusted devices now required")]))

    def test_the_conversation_may_quote_it(self):
        self.assertFalse(self.check([("user", self.ENDED), ("assistant", self.ENDED)]))

    def test_only_tmux_and_herdr(self):
        self.assertFalse(self.check([("system", self.ENDED)], kind="desktop"))

    def test_written_to_after_it_was_archived(self):
        import tempfile
        from unittest import mock

        human = json.dumps({"type": "user", "origin": {"kind": "human"}, "message": {"content": "go on"}})
        job = json.dumps({"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": "done"}})
        ended = json.dumps({"type": "system", "content": self.ENDED})
        for lines, want in (([human, ended, job], "archived"), ([ended, human], "used since")):
            with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as f:
                f.write("\n".join(lines))
                f.flush()
                with mock.patch.object(jobs, "transcript_of", lambda sid, n=f.name: n):
                    with mock.patch.object(jobs, "kind_of", lambda d: "tmux"):
                        self.assertEqual(jobs.phone_archive({"sessionId": "s"}), want)

    def test_closing_by_itself(self):
        """Closes the archived, quiet session. One case for each reason to leave a session open."""
        import contextlib
        from unittest import mock

        now = time.time()
        quiet = {"status": "idle", "idle_since": now - 3600, "draft": "", "pane_problem": None}
        cases = {
            "quiet": ({}, "archived", [], True),
            "not archived": ({}, None, [], False),
            "used since": ({}, "used since", [], False),
            "cron": ({}, "archived", [{"id": "c"}], False),
            "busy": ({"status": "busy"}, "archived", [], False),
            "just used": ({"idle_since": now - 60}, "archived", [], False),
            "draft": ({"draft": "half a"}, "archived", [], False),
            "background": ({"background": True}, "archived", [], False),
            "excluded": ({}, "archived", [], False),
        }
        for name, (facts, state, crons, closed) in cases.items():
            done = []
            fakes = {
                "sessions": lambda name=name: [{"name": name, "sessionId": "s", "pid": 1}],
                "auto_conf": lambda strict: dict(auto.AUTO_DEFAULTS, exclude=["excluded"]),
                "picked": lambda d, names: d["name"] in names,
                "phone_archive": lambda d, state=state: state,
                "inventory": lambda d, crons=crons: {"crons": crons},
                "auto_facts": lambda d, c, st, facts=facts: (dict(quiet, **facts), now),
                "no_restart_now": lambda: contextlib.nullcontext(True),
                "safe_to_type": lambda d: None,
                "exit_session": lambda d, done=done: done.append(d["name"]) or True,
                "pane_of": lambda d: mock.Mock(),
                "label": lambda d: d["name"],
                "auto_log": lambda line: self.assertNotIn("error", line),
            }
            with mock.patch.multiple(archived, **fakes):
                archived.close_archived()
            self.assertEqual(done, [name] if closed else [], name)

    def test_job_runs_the_stable_entry_file(self):
        import plistlib

        d = plistlib.loads(h.plist_xml(5, "/bin", label=archived.LABEL, args=(archived.RUN,)))
        self.assertEqual((d["Label"], d["StartInterval"]), (archived.LABEL, 300))
        self.assertEqual(d["ProgramArguments"][-2:], [h.AUTO_SHIM, archived.RUN])

    def run_cmd(self, cmd, **args):
        """Run a command with three sessions: archived, archived with a cron, and linked."""
        import argparse
        import contextlib
        import io
        from unittest import mock

        rows = [
            {"name": n, "pid": i, "sessionId": n, "version": "1.0.0"} for i, n in enumerate(("old", "cron", "live"))
        ]
        done = []
        nothing = {"crons": [], "wakeup": None}
        fakes = {
            "sessions": lambda: rows,
            "kind_of": lambda d: "tmux",
            "is_self": lambda d: False,
            "installed_version": lambda: "2.0.0",
            "phone_archive": lambda d: None if d["name"] == "live" else "archived",
            "rc_dropped": lambda d: True,
            "inventory": lambda d: dict(nothing, crons=["x"] if d["name"] == "cron" else []),
            "background_running": lambda inv: False,
            "show_inventory": lambda inv: "",
            "label": lambda d: d["name"],
            "wait_idle": lambda d, w: False,
            "do_restart": lambda pid, w, shared=False: done.append(rows[pid]["name"]) or "restarted: x",
            "close_one": lambda d, a, inv: done.append(d["name"]),
        }
        out = io.StringIO()
        with mock.patch.multiple(tendr, **fakes), contextlib.redirect_stdout(out):
            cmd(argparse.Namespace(**args))
        return done, out.getvalue()

    def test_update_leaves_them_out_and_names_them(self):
        done, out = self.run_cmd(tendr.cmd_update, dry_run=False, wait=1)
        self.assertEqual(done, ["live"])
        self.assertIn("old, cron", out)

    def test_reconnect_all_leaves_them_out(self):
        _, out = self.run_cmd(tendr.cmd_reconnect, all=True, session=None, wait=1, no_restart=False)
        self.assertEqual(out, "- live: busy, left alone\n")

    def test_close_archived_keeps_one_with_a_cron(self):
        done, out = self.run_cmd(tendr.cmd_close, session=None, archived=True, yes=True, kill=False, wait=1, auto=None)
        self.assertEqual(done, ["old"])
        self.assertIn("cron: not closed", out)


class CommandLine(unittest.TestCase):
    def test_carries_settings_and_rebuilds_identity(self):
        argv = [
            "claude",
            "--dangerously-skip-permissions",
            "--resume",
            "1234-abcd",
            "--remote-control",
            "날씨 봇",
            "-n",
            "날씨 봇",
            "--model",
            "opus",
            "--permission-mode=plan",
            "--add-dir",
            "../a",
            "../b",
            "--verbose",
        ]
        keep, dropped = h.carry_flags(argv)
        self.assertEqual(
            keep,
            [
                "--dangerously-skip-permissions",
                "--model",
                "opus",
                "--permission-mode=plan",
                "--add-dir",
                "../a",
                "../b",
                "--verbose",
            ],
        )
        self.assertEqual(dropped, [])

    def test_remote_control_without_a_name(self):
        keep, dropped = h.carry_flags(["claude", "--remote-control", "--model", "sonnet"])
        self.assertEqual(keep, ["--model", "sonnet"])
        self.assertEqual(dropped, [])

    def test_startup_prompt_and_unknown_flags_are_reported_not_kept(self):
        keep, dropped = h.carry_flags(["claude", "--some-new-flag", "summarize the repo"])
        self.assertEqual(keep, [])
        self.assertEqual(dropped, ["--some-new-flag", "summarize the repo"])

    def test_launch_command_quotes_everything(self):
        c = h.launch_cmd("/tmp/my project", "날씨 봇", True, ["--model", "opus"], resume="1234")
        self.assertEqual(
            c,
            "cd '/tmp/my project' && {} claude --model opus --resume 1234 --remote-control '날씨 봇' -n '날씨 봇'".format(
                h.shlex.quote(h.CLEAN)
            ),
        )
        self.assertTrue(os.access(h.CLEAN, os.X_OK))

    def test_another_profile_reaches_the_new_pane(self):
        import tempfile
        from unittest import mock

        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "x"}), mock.patch.object(process, "CLAUDE_DIR", "/w k"):
            cmd = h.launch_cmd("/w", "api", False)
            ran = []
            with mock.patch.multiple(
                restart,
                STATE_DIR=tempfile.mkdtemp(),
                kind_of=lambda d: "tmux",
                has_tmux=lambda: True,
                sh=lambda c, check: ran.append(c[-1]),
            ):
                restart.self_worker("restart", {"pid": 7}, "")
        self.assertIn(" && env 'CLAUDE_CONFIG_DIR=/w k' ", cmd)
        self.assertTrue(ran[0].startswith("env 'CLAUDE_CONFIG_DIR=/w k' TENDR_LOG=1 CLAUDE_PID=7 "))
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            self.assertNotIn("CLAUDE_CONFIG_DIR", h.launch_cmd("/w", "api", False))

    def test_reads_own_argv_exactly(self):
        argv = h.read_argv(os.getpid())
        self.assertTrue(argv)
        self.assertIn("python", os.path.basename(argv[0]).lower())

    def test_only_a_readable_claude_argv_is_trusted(self):
        self.assertTrue(h.argv_readable(["claude", "--model", "opus"]))
        self.assertFalse(h.argv_readable(["npm exec exa-mcp-server", "", "", ""]))  # node rewrote process.title
        self.assertFalse(h.argv_readable(["/usr/bin/python3", "x.py"]))
        self.assertTrue(h.argv_readable(["/home/u/.local/share/claude/versions/2.1.353", "--model", "opus"]))
        self.assertTrue(h.argv_readable(["node", "/usr/lib/node_modules/@anthropic-ai/claude-code/cli.js"]))
        self.assertTrue(h.argv_readable(["claude", "--append-system-prompt", "", "--verbose"]))

    def test_first_start_only_flags_are_reported(self):
        keep, dropped = h.carry_flags(["claude", "--worktree", "feat", "--model", "opus", "--tmux"])
        self.assertEqual(keep, ["--model", "opus"])
        self.assertEqual(dropped, ["--worktree", "feat", "--tmux"])


def line(ts, content, **extra):
    d = {"timestamp": ts, "message": {"content": content}}
    d.update(extra)
    return json.dumps(d)


class Transcript(unittest.TestCase):
    T0 = "2026-12-20T00:00:00Z"
    T1 = "2026-12-20T01:00:00Z"
    START = h.iso_ts("2026-12-20T00:30:00Z")
    NOW = h.iso_ts("2026-12-20T02:00:00Z")

    def cron(self, ts, cid, use_id):
        return [
            line(
                ts,
                [
                    {
                        "type": "tool_use",
                        "id": use_id,
                        "name": "CronCreate",
                        "input": {"cron": "0 9 * * *", "prompt": "daily report"},
                    }
                ],
            ),
            line(
                ts,
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": use_id,
                        "content": "Scheduled recurring job {} (0 9 * * *). Auto-expires after 7 days.".format(cid),
                    }
                ],
            ),
        ]

    def test_cron_from_before_the_restart_still_counts(self):
        jobs = h.parse_jobs(self.cron(self.T0, "abc123", "u1"), self.START, self.NOW)
        self.assertEqual([c["id"] for c in jobs["crons"]], ["abc123"])

    def test_cron_ended_by_exit_is_gone(self):
        # /exit writes the session's crons as 'ended' in a session_cron_carry attachment; --resume then drops them.
        carry = json.dumps(
            {"type": "attachment", "attachment": {"type": "session_cron_carry", "ended": ["abc123"], "tasks": []}}
        )
        lines = self.cron(self.T0, "abc123", "u1") + [carry]
        self.assertEqual(h.parse_jobs(lines, self.START, self.NOW)["crons"], [])

    def test_cron_carried_by_sigterm_survives(self):
        carry = json.dumps(
            {
                "type": "attachment",
                "attachment": {
                    "type": "session_cron_carry",
                    "ended": [],
                    "tasks": [
                        {
                            "id": "def456",
                            "cron": "*/30 * * * *",
                            "prompt": "poll",
                            "recurring": True,
                            "createdAt": h.iso_ts(self.T0) * 1000,
                        }
                    ],
                },
            }
        )
        self.assertEqual([c["id"] for c in h.parse_jobs([carry], self.START, self.NOW)["crons"]], ["def456"])

    def test_one_shot_known_only_from_a_carry_record_ends_after_its_run(self):
        made = local_epoch(2026, 12, 20, 12, 0)

        def left(now, expr="0 15 20 12 *"):
            task = {"id": "def456", "cron": expr, "prompt": "x", "recurring": False, "createdAt": made * 1000}
            carry = {"type": "attachment", "attachment": {"type": "session_cron_carry", "tasks": [task]}}
            return [c["next"] for c in h.parse_jobs([json.dumps(carry)], made, now)["crons"]]

        self.assertEqual(left(made), [made + 3 * 3600])
        self.assertEqual(left(made + 5 * 3600), [])
        self.assertEqual(left(made + 86400, "bad"), [None])  # unknown: kept until it would have expired
        self.assertEqual(left(made + 31 * 86400, "bad"), [])

    def test_background_agent_until_it_finishes(self):
        launch = [
            line(self.T1, [{"type": "tool_use", "id": "u2", "name": "Agent", "input": {"description": "audit"}}]),
            line(
                self.T1,
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": "u2",
                        "content": "Async agent launched successfully. agentId: ag42",
                    }
                ],
            ),
        ]
        self.assertEqual([t["id"] for t in h.parse_jobs(launch, self.START, self.NOW)["tasks"]], ["ag42"])
        finished = launch + [
            json.dumps(
                {"text": "<task-notification><task-id>ag42</task-id><status>completed</status></task-notification>"}
            )
        ]
        self.assertEqual(h.parse_jobs(finished, self.START, self.NOW)["tasks"], [])

    def test_background_work_from_an_earlier_process_is_ignored(self):
        old = [
            line(self.T0, [{"type": "tool_use", "id": "u3", "name": "Agent", "input": {}}]),
            line(
                self.T0,
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": "u3",
                        "content": "Async agent launched successfully. agentId: old1",
                    }
                ],
            ),
        ]
        self.assertEqual(h.parse_jobs(old, self.START, self.NOW)["tasks"], [])

    def test_wakeup(self):
        lines = [
            line(
                self.T1,
                [
                    {
                        "type": "tool_use",
                        "id": "u4",
                        "name": "ScheduleWakeup",
                        "input": {"prompt": "check CI", "reason": "ci"},
                    }
                ],
            ),
            line(self.T1, [{"type": "tool_result", "tool_use_id": "u4", "content": "Scheduled (in 7200s)"}]),
        ]
        w = h.parse_jobs(lines, self.START, self.NOW)["wakeup"]
        self.assertEqual(w["prompt"], "check CI")


class Times(unittest.TestCase):
    def test_any_fraction_length(self):
        # Python < 3.11 fromisoformat accepts only 3 or 6 fraction digits.
        self.assertEqual(h.iso_ts("2026-12-20T02:52:25.2Z"), h.iso_ts("2026-12-20T02:52:25.200000+00:00"))
        self.assertIsNotNone(h.iso_ts("2026-12-20T02:52:25.1234567Z"))
        self.assertIsNotNone(h.iso_ts("2026-12-20T02:52:25Z"))

    def test_feb_29_next_run(self):
        made = h.iso_ts("2027-02-20T00:00:00Z")
        self.assertIsNotNone(h.next_run("Next run: Feb 29 9:00am", made))  # 2028 is a leap year

    def test_login_expiry_is_utc(self):
        self.assertEqual(h.to_epoch("2026-12-26T06:33:00.000Z"), 1798266780)


class Versions(unittest.TestCase):
    def test_older_is_numeric(self):
        self.assertTrue(h.older("2.1.99", "2.1.353"))
        self.assertFalse(h.older("2.1.353", "2.1.353"))
        self.assertFalse(h.older("2.1.354", "2.1.353"))


class HerdrFailures(unittest.TestCase):
    def test_a_failing_herdr_call_is_an_error_and_a_failed_read_is_empty(self):
        hp = h.HerdrPane("w1:p1", "/nonexistent.sock", binary="/usr/bin/false")
        with self.assertRaises(h.HerdrError):
            hp.text("hello")
        self.assertEqual(hp.read(30), "")
        self.assertIsNotNone(hp.problem(12345))  # cannot prove the pane holds the session: refuse

    def test_a_pane_that_closed_with_its_claude_counts_as_closed(self):
        from unittest import mock

        hp = h.HerdrPane("w1:p1", "/nonexistent.sock", binary="/usr/bin/false")
        self.assertIn("closed", hp.close())
        with mock.patch.object(hp, "info", lambda: {"shell_pid": 1}), self.assertRaises(h.HerdrError):
            hp.close()


class WaitIdle(unittest.TestCase):
    def wait(self, idle, limit):
        from unittest import mock

        clock = [100.0]
        with mock.patch.object(sessions, "is_idle", lambda d: idle(clock[0] - 100)), mock.patch.object(
            sessions.time, "time", lambda: clock[0]
        ), mock.patch.object(sessions.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)):
            return sessions.wait_idle({}, limit), clock[0] - 100

    def test_a_small_limit_still_sees_an_idle_session(self):
        self.assertEqual(self.wait(lambda t: True, 1), (True, 6))

    def test_a_busy_one_is_given_up_at_the_limit(self):
        self.assertEqual(self.wait(lambda t: False, 5), (False, 6))
        self.assertFalse(self.wait(lambda t: t % 4 == 0, 20)[0])  # flickers


class Reconnect(unittest.TestCase):
    DOWN = "Remote Control disconnected"
    UP = "/remote-control is active"

    def run_with(self, screen, now="session_X"):
        from unittest import mock

        with mock.patch.multiple(
            restart,
            pane_of=lambda d: "p",
            safe_to_type=lambda d: None,
            type_line=lambda p, t: None,
            wait_bridge=lambda sid, limit, old: None,
            reload=lambda d: {"bridgeSessionId": now},
            current_screen=lambda d: screen,
            capture=lambda p, n: screen,
        ):
            return restart.reconnect_pane({"sessionId": "s", "bridgeSessionId": "session_X"})[0]

    def test_the_same_address_counts_once_the_screen_says_it_is_up(self):
        self.assertEqual(self.run_with(self.DOWN + self.UP), "connected")
        self.assertEqual(self.run_with(self.UP + self.DOWN), "failed")  # the file still shows the dead link
        self.assertEqual(self.run_with(""), "failed")
        self.assertEqual(self.run_with(self.DOWN + self.UP, None), "failed")


class Close(unittest.TestCase):
    NOTHING = {"crons": [], "tasks": [], "kids": [], "wakeup": None}

    def close(self, invs, **args):
        """close_one with the screen faked; `invs` are the inventories it reads. True when /exit was typed."""
        import argparse
        import contextlib
        import io
        from unittest import mock

        invs, typed = iter(invs), []
        fakes = {
            "is_self": lambda d: False,
            "kind_of": lambda d: "tmux",
            "pane_of": lambda d: "p",
            "inventory": lambda d: dict(self.NOTHING, **next(invs)),
            "wait_idle": lambda d, w: True,
            "safe_to_type": lambda d: None,
            "exit_session": lambda d: typed.append(1) or True,
        }
        with mock.patch.multiple(tendr, **fakes), contextlib.redirect_stdout(io.StringIO()):
            try:
                tendr.close_one({"name": "api"}, argparse.Namespace(yes=True, kill=False, wait=1))
            except SystemExit as e:
                self.assertIn("started while waiting", str(e))
        return bool(typed)

    def test_what_started_during_the_wait_is_not_ended(self):
        cron = {"id": "c", "recurring": True, "expires": 0, "cron": "* * * * *", "prompt": "x"}
        self.assertTrue(self.close([{}, {}]))
        self.assertFalse(self.close([{}, {"crons": [cron]}]))
        self.assertFalse(self.close([{}, {"kids": ["pid 5 · running 00:01 · dev"]}]))
        self.assertFalse(self.close([{}, {"wakeup": {"fire": 0, "prompt": "x"}}]))

    def test_what_was_shown_before_may_end(self):
        shown = {"kids": ["pid 5 · running 00:01 · dev"], "tasks": [{"id": "t", "kind": "Agent", "what": "x"}]}
        self.assertTrue(self.close([shown, dict(shown, kids=["pid 5 · running 00:09 · dev"])]))

    def test_one_herdr_error_does_not_keep_the_others_open(self):
        import argparse
        import contextlib
        import io
        from unittest import mock

        tried = []

        def close_one(d, a, inv):
            tried.append(d["name"])
            raise base.HerdrError("no pane")

        fakes = {
            "sessions": lambda: [{"name": "a"}, {"name": "b"}],
            "is_self": lambda d: False,
            "phone_archive": lambda d: "archived",
            "inventory": lambda d: self.NOTHING,
            "close_one": close_one,
        }
        a = argparse.Namespace(session=None, archived=True, yes=True, kill=True, wait=1, auto=None)
        with mock.patch.multiple(tendr, **fakes), contextlib.redirect_stdout(io.StringIO()):
            tendr.cmd_close(a)
        self.assertEqual(tried, ["a", "b"])


class NewInTmux(unittest.TestCase):
    def test_uses_the_name_tmux_gives(self):
        import argparse
        import contextlib
        import io
        import tempfile
        from unittest import mock

        ran = []
        fakes = {
            "pick_mux": lambda *a: ("tmux", None),
            "has_tmux": lambda: True,
            "tmux_has": lambda n: False,
            "sh": lambda c, **k: ran.append(c),
            "wait_shell": lambda t: None,
            "wait_session": lambda m, t, n: (None, "trust"),
        }
        a = argparse.Namespace(
            folder=tempfile.gettempdir(), name="api", brief=None, tmux="my.app:1", no_rc=True, skip_permissions=False
        )
        with mock.patch.multiple(tendr, **fakes), mock.patch.object(
            tendr.time, "sleep", lambda s: None
        ), contextlib.redirect_stdout(io.StringIO()):
            tendr.cmd_new(a)
        self.assertEqual(ran[0][ran[0].index("-s") + 1], "my_app_1")
        self.assertEqual(ran[1][3], "=my_app_1:")


class EnvPrefix(unittest.TestCase):
    def test_prefix_added(self):
        self.assertEqual(tendr.env_name("결제 API", "herdr"), "(herdr) 결제 API")
        self.assertEqual(tendr.env_name("api", "tmux"), "(tmux) api")
        self.assertEqual(tendr.env_name("api", "desktop"), "(app) api")

    def test_old_prefix_replaced_not_doubled(self):
        self.assertEqual(tendr.env_name("(app) api", "herdr"), "(herdr) api")
        self.assertEqual(tendr.env_name("(tmux) api", "tmux"), "(tmux) api")

    def test_a_name_that_ends_like_an_environment_is_kept(self):
        self.assertEqual(tendr.env_name("mobile-app", "tmux"), "(tmux) mobile-app")
        self.assertEqual(tendr.env_name("(tmux) mobile-app", "tmux"), "(tmux) mobile-app")
        self.assertEqual(tendr.env_name("(app) dotfiles-tmux", "herdr"), "(herdr) dotfiles-tmux")

    def test_other_parentheses_kept(self):
        self.assertEqual(tendr.env_name("결제 API (포크)", "tmux"), "(tmux) 결제 API (포크)")

    def test_no_name_stays_none(self):
        self.assertIsNone(tendr.env_name(None, "tmux"))


class NameFixes(unittest.TestCase):
    def setUp(self):
        self._kind = tendr.kind_of
        tendr.kind_of = lambda d: d["k"]

    def tearDown(self):
        tendr.kind_of = self._kind

    def test_missing_prefix_listed_with_phone_id(self):
        rows = [{"k": "desktop", "name": "백엔드", "bridgeSessionId": "session_01X"}]
        out = tendr.name_fixes(rows)
        self.assertEqual(len(out), 1)
        self.assertIn("(app) 백엔드", out[0])
        self.assertIn("session_01X", out[0])

    def test_good_names_and_terminal_skipped(self):
        rows = [
            {"k": "desktop", "name": "(app) a"},
            {"k": "herdr", "name": "(herdr) b"},
            {"k": "terminal", "name": "c"},
            {"k": "tmux", "name": ""},
        ]
        self.assertEqual(tendr.name_fixes(rows), [])

    def test_wrong_environment_prefix(self):
        out = tendr.name_fixes([{"k": "tmux", "name": "(app) api"}])
        self.assertIn("(tmux) api", out[0])


class PrefixSwitch(unittest.TestCase):
    def test_on_by_default_off_by_env(self):
        old = os.environ.pop("TENDR_NAME_PREFIX", None)
        try:
            self.assertTrue(tendr.prefix_on())
            for v in ("0", "off", "No", "false"):
                os.environ["TENDR_NAME_PREFIX"] = v
                self.assertFalse(tendr.prefix_on())
            os.environ["TENDR_NAME_PREFIX"] = "1"
            self.assertTrue(tendr.prefix_on())
        finally:
            os.environ.pop("TENDR_NAME_PREFIX", None)
            if old is not None:
                os.environ["TENDR_NAME_PREFIX"] = old


class AutoTrigger(unittest.TestCase):
    def test_watch_paths_native_install(self):
        import tempfile

        root = tempfile.mkdtemp()
        target = os.path.join(root, "share", "claude", "versions", "2.1.353")
        os.makedirs(os.path.dirname(target))
        open(target, "w").close()
        link = os.path.join(root, "bin", "claude")
        os.makedirs(os.path.dirname(link))
        os.symlink(target, link)
        w = h.watch_paths(link)
        self.assertEqual(w[0], link)
        self.assertIn(os.path.dirname(link), w)
        self.assertIn(os.path.realpath(os.path.dirname(target)), w)

    def test_watch_paths_without_claude(self):
        from unittest import mock

        with mock.patch.object(auto.shutil, "which", return_value=None):
            self.assertEqual(h.watch_paths(), [])

    def test_plist_watches_instead_of_timer(self):
        import plistlib

        d = plistlib.loads(h.plist_xml(10, "/usr/bin:/bin", python="/usr/bin/python3", watch=["/x/claude"]))
        self.assertEqual(d["WatchPaths"], ["/x/claude"])
        self.assertNotIn("StartInterval", d)
        self.assertTrue(d["RunAtLoad"])

    def test_followup_only_while_something_can_change(self):
        self.assertFalse(h.needs_followup("0 acted, 0 waiting", []))
        self.assertTrue(h.needs_followup("1 acted, 1 waiting", ["api: update (next pass)"]))
        self.assertTrue(h.needs_followup("observed only (first pass after a gap)", []))
        self.assertTrue(h.needs_followup("paused until 12:00 after a session did not come back", []))
        self.assertFalse(
            h.needs_followup("0 acted, 1 waiting", ["api: update (gave up on this version after 5 failed tries)"])
        )
        self.assertFalse(h.needs_followup("0 acted, 1 waiting", ["api: update (archived on the phone, left alone)"]))

    def auto(self, action, on=True, **fakes):
        """Run `auto <action>` as launchd would, in a folder of its own with launchctl faked. Returns the folder."""
        import tempfile
        import types
        from unittest import mock

        d = tempfile.mkdtemp()
        paths = {
            "STATE_DIR": d,
            "AUTO_FOLLOW": os.path.join(d, "f.pid"),
            "AUTO_LOCK": os.path.join(d, "lock"),
            "AUTO_LOG": os.path.join(d, "log"),
            "AUTO_CONF": os.path.join(d, "conf"),
            "AUTO_SHIM": os.path.join(d, "bin", "tendr-auto"),
            "AUTO_PLIST": os.path.join(d, "plist"),
            "launchctl": lambda *a: None,
            "mux_available": lambda: True,
        }
        if on:
            open(paths["AUTO_PLIST"], "w").close()
        with mock.patch.multiple(auto, **dict(paths, **fakes)), mock.patch.dict(os.environ, {"TENDR_AUTO": "1"}):
            self.before(d)
            with mock.patch("builtins.print"):
                auto.cmd_auto(types.SimpleNamespace(action=action, dry_run=False))
        return d

    before = staticmethod(lambda d: None)

    def child(self, *cmd):
        """A process group whose pid the next auto() finds in its follow-up file; {} in cmd is that folder's shim."""
        import subprocess

        kids = []

        def start(d):
            shim = os.path.join(d, "bin", "tendr-auto")
            kids.append(subprocess.Popen([c.format(shim) for c in cmd], start_new_session=True))
            self.addCleanup(lambda k=kids[-1]: (k.kill(), k.wait()))
            time.sleep(0.3)
            with open(os.path.join(d, "f.pid"), "w") as fh:
                fh.write(str(kids[-1].pid))

        self.before = start
        return kids

    WAITS = staticmethod(lambda out: ("0 acted, 1 waiting", [], ["api: update (busy)"]))

    @unittest.skipIf(os.name == "nt", "launchd only")
    def test_a_pass_keeps_the_follow_up_that_still_sleeps(self):
        kids = self.child("/bin/sh", "-c", "sleep 30; exec {}")
        seen = []
        d = self.auto("run", auto_pass=self.WAITS, schedule_followup=lambda m: seen.append(auto.followup_pending()))
        self.assertEqual(seen, [kids[0].pid])  # still known, so no second chain starts
        self.assertTrue(os.path.exists(os.path.join(d, "f.pid")))

    @unittest.skipIf(os.name == "nt", "launchd only")
    def test_off_ends_the_follow_up_and_nothing_else(self):
        kids = self.child("/bin/sh", "-c", "sleep 30; exec {}")
        d = self.auto("off")
        self.assertLess(kids[0].wait(10), 0)
        self.assertFalse(os.path.exists(os.path.join(d, "f.pid")))
        other = self.child("/bin/sleep", "30")  # the number was reused after a reboot
        d = self.auto("off")
        self.assertIsNone(other[0].poll())
        self.assertFalse(os.path.exists(os.path.join(d, "f.pid")))

    @unittest.skipIf(os.name == "nt", "launchd only")
    def test_a_follow_up_that_wakes_after_off_does_nothing(self):
        done = []
        self.auto("run", on=False, auto_pass=lambda out: done.append(1), schedule_followup=lambda m: done.append(2))
        self.assertEqual(done, [])

    def test_a_job_that_did_not_load_leaves_no_file(self):
        import tempfile
        from types import SimpleNamespace
        from unittest import mock

        path = os.path.join(tempfile.mkdtemp(), "x.plist")
        calls = []

        def launchctl(*a):
            calls.append(a[0])
            return SimpleNamespace(returncode=5, stderr="no gui domain", stdout="")

        with mock.patch.object(auto, "launchctl", launchctl), mock.patch.object(
            auto.os, "getuid", lambda: 1, create=True
        ):
            with self.assertRaises(SystemExit):
                auto.install_job("x", path, b"new")
            self.assertFalse(os.path.exists(path))
            with open(path, "wb") as fh:
                fh.write(b"old")
            loaded = iter([True, False])
            with mock.patch.object(auto, "auto_loaded", lambda label: next(loaded)), self.assertRaises(SystemExit):
                auto.install_job("x", path, b"new")
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), b"old")  # a job that was on stays on
        self.assertIn("bootstrap", calls)


class UpdateNotice(unittest.TestCase):
    def setUp(self):
        self._kind = notice.kind_of
        notice.kind_of = lambda d: d["k"]

    def tearDown(self):
        notice.kind_of = self._kind

    def s(self, sid, k, v, status="idle", name=None):
        return {"sessionId": sid, "k": k, "version": v, "status": status, "name": name or sid}

    def test_version_from_path(self):
        self.assertEqual(notice.version_from_path("/u/.local/share/claude/versions/2.1.353"), "2.1.353")
        self.assertEqual(
            notice.version_from_path("/x/bundles/2.1.353@aa46/claude.app/Contents/MacOS/claude"), "2.1.353"
        )
        self.assertIsNone(notice.version_from_path("/usr/local/bin/claude"))
        self.assertEqual(notice.version_from_path("/opt/homebrew/Caskroom/claude-code/2.1.353/claude"), "2.1.353")
        for node in (".nvm/versions/node/v20.11.1", ".nodenv/versions/20.11.1"):
            path = "/u/{}/lib/node_modules/@anthropic-ai/claude-code/cli.js".format(node)
            self.assertIsNone(notice.version_from_path(path))

    def test_silent_when_current_or_desktop(self):
        me = self.s("a", "tmux", "2.1.360")
        self.assertIsNone(notice.decide(me, [me], "2.1.360", {})[0])
        app = self.s("b", "desktop", "2.1.353")
        self.assertIsNone(notice.decide(app, [app], "2.1.360", {})[0])

    def test_once_per_session_and_version(self):
        me = self.s("a", "tmux", "2.1.353")
        text, st = notice.decide(me, [me], "2.1.360", {})
        self.assertIn("2.1.360", text)
        self.assertIn("tendr.py update`", text)
        self.assertIsNone(notice.decide(me, [me], "2.1.360", st)[0])
        self.assertIsNotNone(notice.decide(me, [me], "2.1.361", st)[0])  # a newer version asks again

    def test_restarted_session_is_silent(self):
        # A said "update all"; B came back on the new version and must not offer it again
        b_after = self.s("b", "tmux", "2.1.360")
        self.assertIsNone(notice.decide(b_after, [b_after], "2.1.360", {"asked": {"a": "2.1.360"}})[0])

    def test_later_silences_every_session_for_that_version(self):
        me = self.s("c", "herdr", "2.1.353")
        self.assertIsNone(notice.decide(me, [me], "2.1.360", {"later": "2.1.360"})[0])
        self.assertIsNotNone(notice.decide(me, [me], "2.1.361", {"later": "2.1.360"})[0])

    def test_lists_other_stale_sessions_with_busy(self):
        me = self.s("a", "tmux", "2.1.353", name="me")
        others = [
            self.s("b", "tmux", "2.1.353", "busy", "worker"),
            self.s("c", "herdr", "2.1.353", name="docs"),
            self.s("d", "desktop", "2.1.353", name="app"),
            self.s("e", "tmux", "2.1.360", name="new"),
        ]
        text, _ = notice.decide(me, [me] + others, "2.1.360", {})
        self.assertIn("worker (working)", text)
        self.assertIn("docs (idle)", text)
        self.assertNotIn("app", text.split("older version:")[1].split(".")[0])
        self.assertNotIn("new (", text)

    def test_auto_mode_on_means_silence_and_option_four(self):
        me = self.s("a", "tmux", "2.1.353")
        self.assertIsNone(notice.decide(me, [me], "2.1.360", {}, auto_on=True)[0])
        text, _ = notice.decide(me, [me], "2.1.360", {})
        self.assertIn("auto on", text)
        self.assertIn("will not be asked again", text)
        text, _ = notice.decide(me, [me], "2.1.360", {}, can_auto=False)
        self.assertNotIn("auto on", text)

    def test_notice_and_auto_agree_on_the_job_file(self):
        self.assertEqual(notice.AUTO_PLIST, auto.AUTO_PLIST)

    def test_phone_title_drift(self):
        me = {"bridgeSessionId": "session_01X"}
        rec = {"customTitle": "(app) a", "onServer": {"session": "cse_01X", "title": "auto"}}
        self.assertEqual(notice.drifted_title(me, rec), ("(app) a", "auto"))
        self.assertIn("session_01X", notice.drift_text(me, "(app) a", "auto"))
        same = {"customTitle": "a", "onServer": {"session": "cse_01X", "title": "a"}}
        old_link = {"customTitle": "a", "onServer": {"session": "cse_01OLD", "title": "auto"}}
        for r in (same, old_link, {"customTitle": "a"}, {}):
            self.assertIsNone(notice.drifted_title(me, r))
        self.assertIsNone(notice.drifted_title({}, rec))

    def test_phone_title_told_once_until_fixed(self):
        import contextlib
        import io

        me = self.s("a", "desktop", "2.1.353")
        me["bridgeSessionId"] = "session_01X"
        saved = {}
        drift = [("n", "auto")]
        keep = {
            k: getattr(notice, k)
            for k in ("sessions", "installed_version_fast", "load_json", "save_json", "phone_title_drift")
        }
        notice.sessions = lambda: [me]
        notice.installed_version_fast = lambda: "2.1.353"
        notice.load_json = lambda p, d=None: dict(saved)
        notice.save_json = lambda p, v: (saved.clear(), saved.update(v))
        notice.phone_title_drift = lambda d: drift[0]

        def run():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                notice.hook_main('{"session_id": "a"}')
            return out.getvalue()

        try:
            self.assertIn("auto", run())
            self.assertEqual(run(), "")
            drift[0] = None
            self.assertEqual(run(), "")
            drift[0] = ("n", "auto")
            self.assertIn("auto", run())
        finally:
            for k, v in keep.items():
                setattr(notice, k, v)

    def test_plain_terminal_gets_restart_hint(self):
        me = self.s("t", "terminal", "2.1.353")
        text, _ = notice.decide(me, [me], "2.1.360", {})
        self.assertIn("/restart", text)

    def test_hook_entry_is_silent_and_fast_on_bad_input(self):
        import subprocess

        entry = os.path.join(os.path.dirname(__file__), "..", "skills", "sessions", "scripts", "tendr_notice.py")
        for inp in ("", "not json", '{"session_id": "no-such-session"}'):
            r = subprocess.run([sys.executable, entry], input=inp, capture_output=True, text=True, timeout=10)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


class ForkCopy(unittest.TestCase):
    def test_copy_renames_and_drops_bridge(self):
        import importlib.util
        import tempfile

        spec = importlib.util.spec_from_file_location(
            "fork_session",
            os.path.join(os.path.dirname(__file__), "..", "skills", "sessions", "scripts", "fork_session.py"),
        )
        fs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fs)
        d = tempfile.mkdtemp()
        src, dst = os.path.join(d, "old.jsonl"), os.path.join(d, "new.jsonl")
        with open(src, "w") as fh:
            fh.write(json.dumps({"sessionId": "old", "bridgeSessionId": "session_X", "cwd": "/w"}) + "\n")
            fh.write(json.dumps({"sessionId": "old", "message": "hi"}) + "\n")
        self.assertEqual(fs.rewrite(src, dst, "old", "new"), 1)
        text = open(dst).read()
        self.assertNotIn("bridgeSessionId", text)
        self.assertNotIn('"old"', text)
        self.assertEqual(fs.cwd_of(dst), "/w")


class Liveness(unittest.TestCase):
    def test_alive(self):
        import subprocess

        self.assertTrue(h.alive(os.getpid()))
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        self.assertFalse(h.alive(p.pid))
        for bad in (None, "x", 0, -1):
            self.assertFalse(h.alive(bad))


class NoticeShell(unittest.TestCase):
    def test_hook_script_never_fails_or_prints_on_bad_input(self):
        import subprocess

        root = os.path.join(os.path.dirname(__file__), "..")
        for inp in ("", "not json", '{"session_id": "no-such-session"}'):
            r = subprocess.run(
                ["sh", os.path.join(root, "hooks", "notice.sh")], input=inp, capture_output=True, text=True, timeout=20
            )
            self.assertEqual((r.returncode, r.stdout), (0, ""))


class BriefSend(unittest.TestCase):
    def run_with(self, drafts):
        from unittest import mock

        seq = iter(drafts)
        typed = []
        with mock.patch.object(tendr, "draft", lambda t: next(seq)), mock.patch.object(
            tendr, "type_line", lambda t, text: typed.append(text)
        ), mock.patch.object(tendr.time, "sleep", lambda s: None):
            return tendr.send_brief("pane", "/w/brief.md"), typed

    def test_sent_when_the_box_empties(self):
        out, typed = self.run_with(["", ""])
        self.assertEqual(out, "sent")
        self.assertIn("/w/brief.md", typed[0])

    def test_never_types_over_text_or_a_dialog(self):
        for before in ("half typed", None):
            out, typed = self.run_with([before])
            self.assertTrue(out.startswith("not sent"))
            self.assertEqual(typed, [])

    def test_left_in_the_box_is_reported(self):
        out, _ = self.run_with(["", "Read /w/brief.md"])
        self.assertIn("maybe not submitted", out)


class Shim(unittest.TestCase):
    def test_runs_the_newest_installed_tendr(self):
        import argparse
        import subprocess
        import tempfile

        root = tempfile.mkdtemp()
        cfg = os.path.join(root, "cfg")
        paths = {}
        for v, when in (
            ("0.9.1", "2026-12-21T01:00:00Z"),
            ("0.9.4", "2026-12-21T05:00:00Z"),
            ("0.9.2", "2026-12-21T03:00:00Z"),
        ):
            sd = os.path.join(root, v, "skills", "sessions", "scripts")
            os.makedirs(sd)
            with open(os.path.join(sd, "tendr.py"), "w") as fh:
                fh.write("print({!r})\n".format(v))
            paths[v] = {"installPath": os.path.join(root, v), "lastUpdated": when, "version": v}
        os.makedirs(os.path.join(cfg, "plugins"))
        with open(os.path.join(cfg, "plugins", "installed_plugins.json"), "w") as fh:
            json.dump({"plugins": {"tendr@clauder": list(paths.values())}}, fh)
        bindir = os.path.join(root, "bin")
        import contextlib
        import io

        with contextlib.redirect_stdout(io.StringIO()):
            tendr.cmd_shim(argparse.Namespace(dir=bindir))
        r = subprocess.run(
            [os.path.join(bindir, "tendr")],
            capture_output=True,
            text=True,
            env=dict(os.environ, CLAUDE_CONFIG_DIR=cfg),
            timeout=20,
        )
        self.assertEqual(r.stdout.strip(), "0.9.4")


class RestartDesktop(unittest.TestCase):
    def test_refused_without_stopping(self):
        import argparse

        keep = {k: getattr(tendr, k) for k in ("find", "kind_of", "cmd_stop")}
        calls = []
        tendr.find = lambda s: {"name": "(app) a", "pid": 77}
        tendr.kind_of = lambda d: "desktop"
        tendr.cmd_stop = lambda a: calls.append(a)
        try:
            with self.assertRaises(SystemExit) as e:
                tendr.cmd_restart(argparse.Namespace(session="self", wait=5, force=False, verify=False))
        finally:
            for k, v in keep.items():
                setattr(tendr, k, v)
        self.assertIn('context "fork"', str(e.exception))
        self.assertEqual(calls, [])

    def test_where_says_fork(self):
        import contextlib
        import io

        keep = {k: getattr(tendr, k) for k in ("sessions", "is_self", "kind_of")}
        tendr.sessions = lambda: [{"name": "(app) a", "pid": 77, "sessionId": "abcdefgh"}]
        tendr.is_self = lambda d: True
        tendr.kind_of = lambda d: "desktop"
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                tendr.cmd_where(None)
        finally:
            for k, v in keep.items():
                setattr(tendr, k, v)
        self.assertIn('context "fork"', out.getvalue())
        self.assertIn("ask another session to wake it", out.getvalue())


class StopSelfWorker(unittest.TestCase):
    def setUp(self):
        import subprocess
        import tempfile

        self.dir = tempfile.mkdtemp()
        self.child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.path = os.path.join(self.dir, "{}.json".format(self.child.pid))
        self._sess, self._state, self._wait = tendr.SESS_DIR, tendr.STATE_DIR, tendr.STOP_SELF_WAIT_S
        tendr.SESS_DIR = tendr.STATE_DIR = self.dir

    def tearDown(self):
        tendr.SESS_DIR, tendr.STATE_DIR, tendr.STOP_SELF_WAIT_S = self._sess, self._state, self._wait
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait()

    def write(self, status, at):
        with open(self.path, "w") as fh:
            json.dump({"sessionId": "S", "status": status, "statusUpdatedAt": at * 1000}, fh)

    def test_ends_the_process_once_the_turn_is_over(self):
        import argparse
        import threading

        t0 = time.time()
        self.write("busy", t0 - 5)
        a = argparse.Namespace(pid=str(self.child.pid), sid="S", t0=str(t0), force=False)
        th = threading.Thread(target=tendr.cmd_stop_worker, args=(a,))
        th.start()
        time.sleep(1.5)
        self.assertIsNone(self.child.poll(), "stopped while the turn was still running")
        self.write("idle", time.time())
        th.join(15)
        self.assertIsNotNone(self.child.wait(10))

    def test_gives_up_with_a_note(self):
        import argparse

        tendr.STOP_SELF_WAIT_S = 2
        self.write("busy", time.time())
        tendr.cmd_stop_worker(argparse.Namespace(pid=str(self.child.pid), sid="S", t0=str(time.time()), force=False))
        self.assertIsNone(self.child.poll())
        with open(os.path.join(self.dir, "stop-self.log")) as fh:
            self.assertIn("gave up", fh.read())

    def test_a_background_shell_ends_only_with_force(self):
        import argparse

        tendr.STOP_SELF_WAIT_S = 1
        t0 = time.time()
        self.write("shell", t0)
        a = argparse.Namespace(pid=str(self.child.pid), sid="S", t0=str(t0), force=False)
        tendr.cmd_stop_worker(a)
        self.assertIsNone(self.child.poll())
        a.force = True
        tendr.cmd_stop_worker(a)
        self.assertIsNotNone(self.child.wait(10))


class BriefPrune(unittest.TestCase):
    def test_old_briefs_go_new_ones_stay(self):
        import importlib.util
        import tempfile

        spec = importlib.util.spec_from_file_location(
            "tsr",
            os.path.join(os.path.dirname(__file__), "..", "skills", "sessions", "scripts", "tendr_start_refusal.py"),
        )
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        d = tempfile.mkdtemp()
        old, new = os.path.join(d, "a-brief.md"), os.path.join(d, "b-brief.md")
        for p in (old, new):
            open(p, "w").close()
        os.utime(old, (time.time() - 8 * 86400,) * 2)
        m.prune_briefs(d)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(new))


class AppOwner(unittest.TestCase):
    recs = [
        {"title": "(app) heimdall", "cliSessionId": "NEW", "priorCliSessionIds": ["OLD"]},
        {"title": "(app) other", "cliSessionId": "X"},
        {"title": "(app) gone", "cliSessionId": "OLD", "isArchived": True},
    ]

    def test_row_that_moved_on_after_clear_is_not_an_owner(self):
        o = tendr.app_owner("OLD", self.recs)
        self.assertEqual(o, {"current": [], "earlier": ["(app) heimdall"], "archived": ["(app) gone"]})
        self.assertFalse(tendr.app_holds(o, True))

    def test_row_using_it_now_is_the_owner(self):
        o = tendr.app_owner("NEW", self.recs)
        self.assertEqual(o["current"], ["(app) heimdall"])
        self.assertTrue(tendr.app_holds(o, True))

    def test_unreadable_records_fall_back_to_the_transcript(self):
        self.assertIsNone(tendr.app_owner("OLD", None))
        self.assertTrue(tendr.app_holds(None, True))
        self.assertFalse(tendr.app_holds(None, False))


class RestoreLink(unittest.TestCase):
    """A conversation an app row uses, archived or not, must come back under a new phone address (2026-12-26: the app
    hid the restored session as archived, and unarchiving it started a second process)."""

    def transcript(self):
        import tempfile

        path = os.path.join(tempfile.mkdtemp(), "SID.jsonl")
        with open(path, "wb") as fh:
            fh.write(b'{"type":"bridge-session","bridgeSessionId":"cse_01AB","lastSequenceNum":3}\n')
            fh.write(b'{"type":"user","message":"\xff \xed\x95\x9c"}\n')
        os.chmod(path, 0o600)
        return path

    def test_archived_or_current_row_gives_up_the_old_address(self):
        for owner in (
            {"current": [], "earlier": [], "archived": ["(app) x"]},
            {"current": ["(app) x"], "earlier": [], "archived": []},
        ):
            path = self.transcript()
            self.assertTrue(tendr.drop_app_link(path, owner))
            with open(path, "rb") as fh:
                lines = fh.read().splitlines()
            self.assertEqual(json.loads(lines[0].decode()), {"type": "bridge-session", "lastSequenceNum": 3})
            self.assertEqual(lines[1], b'{"type":"user","message":"\xff \xed\x95\x9c"}')  # byte for byte
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_other_conversations_keep_their_address(self):
        path = self.transcript()
        for owner in (None, {"current": [], "earlier": ["(app) x"], "archived": []}):
            self.assertFalse(tendr.drop_app_link(path, owner))
        with open(path, errors="replace") as fh:
            self.assertEqual(tendr.links_in(fh.read()), {"session_01AB"})

    def restore(self, owner_rows, age_hours, run=("SID",), extra=()):
        """cmd_restore on one old transcript with tmux faked. Returns what it printed and the transcript's links.
        `extra`: names of more transcripts beside it."""
        import contextlib
        import io
        import types
        from unittest import mock

        path = self.transcript()
        old = time.time() - age_hours * 3600
        os.utime(path, (old, old))
        paths = [path] + [os.path.join(os.path.dirname(path), x + ".jsonl") for x in extra]
        for other in paths[1:]:
            open(other, "w").close()
        a = types.SimpleNamespace(hours=48, run=list(run), force=False, skip_permissions=False)
        out = io.StringIO()
        fakes = {
            "PROJ_DIR": os.path.dirname(os.path.dirname(path)),
            "sessions": lambda: [],
            "app_records": lambda: owner_rows,
            "launch_dir": lambda d, f: os.path.dirname(f),
            "mux_for": lambda a: "tmux",
            "tmux_has": lambda n: False,
            "wait_shell": lambda t: None,
            "wait_session": lambda m, t, n: ({"sessionId": "SID"}, None),
            "ensure_link": lambda s, t: "https://claude.ai/code/session_NEW",
        }
        real = tendr.sh
        fakes["sh"] = lambda c, **k: real(c, **k) if c[0] == "tail" else ""
        with mock.patch.multiple(tendr, **fakes), mock.patch.object(
            tendr.glob, "glob", lambda p: paths
        ), mock.patch.object(tendr.time, "sleep", lambda s: None), contextlib.redirect_stdout(out):
            tendr.cmd_restore(a)
        with open(path, errors="replace") as fh:
            return out.getvalue(), tendr.links_in(fh.read())

    def test_restore_of_an_archived_app_conversation(self):
        out, links = self.restore([{"title": "(app) x", "cliSessionId": "SID", "isArchived": True}], 1)
        self.assertEqual(links, set())
        self.assertIn("Leave that row archived", out)

    def test_restore_by_id_finds_an_old_conversation_and_keeps_its_address(self):
        out, links = self.restore([], 500)
        self.assertIn("-> up", out)
        self.assertEqual(links, {"session_01AB"})

    def test_an_id_that_fits_two_conversations_starts_none(self):
        out, _ = self.restore([], 1, run=["SI"], extra=["SIX"])
        self.assertIn("SID, SIX", out)
        self.assertNotIn("-> up", out)

    def test_one_conversation_named_twice_starts_once(self):
        out, _ = self.restore([], 1, run=["SI", "SID"])
        self.assertEqual(out.count("-> up"), 1)
        self.assertIn("SID: already started", out)

    def test_title_of_an_archived_app_row_is_kept(self):
        out, _ = self.restore([{"title": "Pay API", "cliSessionId": "SID", "isArchived": True}], 1)
        self.assertIn("(tmux) Pay API: tmux", out)

    def test_only_records_say_it_was_on_the_phone(self):
        import tempfile

        command = "<command-name>/remote-control</command-name>"
        for row, want in (
            ({"type": "bridge-session", "bridgeSessionId": "cse_1"}, True),
            ({"type": "system", "content": command}, True),
            ({"type": "user", "message": {"content": command}}, True),
            ({"type": "user", "message": {"content": "what does --remote-control do? " + command}}, False),
            ({"type": "user", "message": {"content": '{"bridgeSessionId": "cse_1"}'}}, False),
            ({"type": "user", "toolUseResult": {"bridgeSessionId": "cse_1"}}, False),
        ):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "t.jsonl")
                with open(path, "w") as fh:
                    fh.write(json.dumps(row) + "\n")
                self.assertEqual(tendr.had_link(path), want, row)

    def test_a_title_may_hold_quotes(self):
        text = "cut line\n" + json.dumps({"type": "custom-title", "customTitle": 'fix "login" bug \u2028'})
        self.assertEqual(tendr.titles_in(text, "customTitle"), ['fix "login" bug \u2028'])
        quoted = json.dumps({"message": {"content": text}})
        self.assertEqual(tendr.titles_in(quoted, "customTitle"), [])


class RestoreName(unittest.TestCase):
    def test_hand_set_name_wins(self):
        self.assertEqual(tendr.pick_name(["a", "b"], "(app) c", ["d"]), "b")

    def test_app_title_before_the_automatic_one(self):
        self.assertEqual(tendr.pick_name([], "(app) 결제 API", ["auto"]), "(app) 결제 API")
        self.assertEqual(tendr.env_name(tendr.pick_name([], "(app) 결제 API", []), "tmux"), "(tmux) 결제 API")

    def test_automatic_title_when_nothing_else(self):
        self.assertEqual(tendr.pick_name([], None, ["first", "latest"]), "latest")
        self.assertEqual(tendr.env_name(tendr.pick_name([], None, ["latest"]), "herdr"), "(herdr) latest")

    def test_nothing_at_all(self):
        self.assertIsNone(tendr.pick_name([], None, []))
        self.assertIsNone(tendr.pick_name(["  "], "", [""]))

    def test_strip_env(self):
        self.assertEqual(tendr.strip_env("(app) x"), "x")
        self.assertEqual(tendr.strip_env("x-tmux"), "x-tmux")
        self.assertEqual(tendr.strip_env("x"), "x")


class WhereToOpen(unittest.TestCase):
    def test_explicit_choice_wins(self):
        self.assertEqual(tendr.pick_mux("herdr", False, True, True), ("herdr", None))
        self.assertEqual(tendr.pick_mux("tmux", True, True, True), ("tmux", None))

    def test_explicit_choice_not_installed(self):
        self.assertEqual(tendr.pick_mux("tmux", False, False, True)[0], None)

    def test_caller_in_herdr_opens_in_herdr(self):
        self.assertEqual(tendr.pick_mux(None, True, True, True)[0], "herdr")

    def test_tmux_first_otherwise_then_herdr(self):
        self.assertEqual(tendr.pick_mux(None, False, True, True)[0], "tmux")
        self.assertEqual(tendr.pick_mux(None, False, False, True)[0], "herdr")
        self.assertEqual(tendr.pick_mux(None, False, False, False)[0], None)

    def test_herdr_session_default_or_named(self):
        rows = [{"name": "default", "default": True}, {"name": "gem", "default": False}]
        self.assertEqual(h.pick_herdr_session(rows)["name"], "default")
        self.assertEqual(h.pick_herdr_session(rows, "gem")["name"], "gem")
        self.assertIsNone(h.pick_herdr_session(rows, "nope"))


class ConfigDir(unittest.TestCase):
    def test_follows_claude_config_dir(self):
        import subprocess

        code = "import sys; sys.path.insert(0, sys.argv[1]); from tendr_lib import base; print(base.SESS_DIR)"
        scripts = os.path.join(os.path.dirname(__file__), "..", "skills", "sessions", "scripts")
        env = dict(os.environ, CLAUDE_CONFIG_DIR="/tmp/other-claude")
        out = subprocess.run(
            [sys.executable, "-c", code, scripts], env=env, capture_output=True, text=True
        ).stdout.strip()
        self.assertEqual(out, "/tmp/other-claude/sessions")


class Kinds(unittest.TestCase):
    def test_kind(self):
        herdr = {"HERDR_PANE_ID": "w1:p1", "HERDR_SOCKET_PATH": "/x/herdr.sock"}
        app = [
            "/Users/u/Library/Application Support/Claude/claude-code-fixed/a/claude.app/Contents/MacOS/claude",
            "--args-from-env",
        ]
        self.assertEqual(h.kind_from({"tmux": "a:@1.%2", "entrypoint": "cli"}, ["claude"], {}), "tmux")
        self.assertEqual(h.kind_from({"entrypoint": "cli"}, ["claude"], herdr), "herdr")
        self.assertEqual(h.kind_from({"entrypoint": "claude-desktop"}, app, {}), "desktop")
        # the app was opened from a tmux pane (2026-12-22)
        self.assertEqual(h.kind_from({"tmux": "a:@1.%2", "entrypoint": "claude-desktop"}, app, {}), "desktop")
        self.assertEqual(h.kind_from({"entrypoint": "cli"}, ["claude"], {}), "terminal")
        # entrypoint is inherited through the environment: a CLI started under a desktop session's env said
        # claude-desktop; the process itself is the truth
        self.assertEqual(h.kind_from({"entrypoint": "claude-desktop"}, ["claude", "-n", "x"], {}), "terminal")
        self.assertEqual(h.kind_from({"entrypoint": "claude-desktop"}, [], {}), "desktop")  # unreadable: trust the file
        self.assertEqual(str(h.pane_of({"tmux": "api:@3.%7"})), "%7")


def local_epoch(y, mo, d, h_, mi):
    return time.mktime((y, mo, d, h_, mi, 0, 0, 0, -1))


class CronTimes(unittest.TestCase):
    def test_fields(self):
        self.assertTrue(h.cron_field("*/15", 30, 0, 59))
        self.assertFalse(h.cron_field("*/15", 31, 0, 59))
        self.assertTrue(h.cron_field("1-5", 3, 0, 7))
        self.assertTrue(h.cron_field("9,13,18", 13, 0, 23))
        self.assertTrue(h.cron_field("10-50/20", 30, 0, 59))
        self.assertTrue(h.cron_field("9/12", 21, 0, 23))  # 9/12 = 9 and 21
        self.assertTrue(h.cron_field("22-2", 1, 0, 23))  # wraps past midnight
        self.assertFalse(h.cron_field("22-2", 12, 0, 23))

    def test_hits(self):
        t = local_epoch(2026, 12, 21, 9, 33)  # a Monday
        self.assertTrue(h.cron_hits("33 9 * * *", t))
        self.assertTrue(h.cron_hits("33 9 * * 1-5", t))
        self.assertFalse(h.cron_hits("33 9 * * 0,6", t))
        self.assertFalse(h.cron_hits("34 9 * * *", t))
        self.assertTrue(h.cron_hits("33 9 * * 7", local_epoch(2026, 12, 20, 9, 33)))  # 7 = Sunday too

    def test_near_covers_the_delayed_run(self):
        # A session cron at 09:33 really runs ~30 min later. Restarting at 09:49 skipped that day's run.
        crons = [{"id": "c1", "cron": "33 9 * * *"}]
        self.assertIsNotNone(h.cron_near(crons, local_epoch(2026, 12, 21, 9, 49), 15, 60))
        self.assertIsNotNone(h.cron_near(crons, local_epoch(2026, 12, 21, 9, 20), 15, 60))
        self.assertIsNone(h.cron_near(crons, local_epoch(2026, 12, 21, 14, 0), 15, 60))

    def test_one_shot_is_judged_by_its_run_time(self):
        now = local_epoch(2026, 12, 21, 10, 0)
        self.assertIsNotNone(h.cron_near([{"id": "o", "recurring": False, "next": now - 1800}], now, 15, 60))
        self.assertIsNone(h.cron_near([{"id": "o", "recurring": False, "next": now + 7200}], now, 15, 60))

    def test_unparseable_cron_is_treated_as_near(self):
        self.assertIsNotNone(h.cron_near([{"id": "x", "cron": "bad"}], time.time(), 15, 60))

    def test_a_frequent_cron_leaves_a_gap_between_its_runs(self):
        def near(expr, minute):
            return bool(h.cron_near([{"id": "c", "cron": expr}], local_epoch(2026, 12, 21, 12, minute), 15, 60))

        self.assertEqual([near("0 * * * *", m) for m in (5, 30, 31, 45, 55)], [True, True, False, False, True])
        self.assertEqual([near("*/30 * * * *", m) for m in (0, 15, 20, 26)], [True, True, False, True])
        self.assertTrue(near("0 9,12 * * *", 59))  # three hours apart: the full hour

    def test_run_time_of_a_one_shot(self):
        made = local_epoch(2026, 12, 21, 9, 33)
        self.assertEqual(jobs.run_time("33 9 * * *", made), local_epoch(2026, 12, 22, 9, 33))
        self.assertEqual(jobs.run_time("5 8 3 2 *", made), local_epoch(2027, 2, 3, 8, 5))
        for expr, at in (("bad", made), (None, made), ("5 8 3 2 *", 0)):
            self.assertIsNone(jobs.run_time(expr, at))


class AutoDecision(unittest.TestCase):
    NOW = 1800000000.0
    CONF = dict(h.AUTO_DEFAULTS)

    def facts(self, **kw):
        f = {
            "status": "idle",
            "idle_since": self.NOW - 3600,
            "draft": "",
            "pane_problem": None,
            "client_active_ago": None,
            "background": False,
            "wakeup": False,
            "cron_near": None,
        }
        f.update(kw)
        return f

    def test_quiet_idle_session_goes(self):
        self.assertEqual(h.auto_verdict(self.facts(), self.CONF, self.NOW), (True, "ok"))

    def test_every_reason_to_wait(self):
        cases = {
            "working": dict(status="busy"),
            "background shell": dict(status="shell"),
            "waits for 15 min": dict(idle_since=self.NOW - 300),
            "attached": dict(client_active_ago=120),
            "copy/tree": dict(pane_problem="pane %1 is in copy/tree mode"),
            "no input box": dict(draft=None),
            "unsent text": dict(draft="half a sentence"),
            "background work": dict(background=True),
            "wakeup": dict(wakeup=True),
            "cron c1": dict(cron_near="c1"),
            "next try after": dict(backoff_until=self.NOW + 600, last_result="NOT restarted"),
            "gave up": dict(given_up=True),
            "ended": dict(gone=True),
        }
        for want, kw in cases.items():
            go, why = h.auto_verdict(self.facts(**kw), self.CONF, self.NOW)
            self.assertFalse(go, want)
            self.assertIn(want, why)

    def test_backoff_grows_then_gives_up(self):
        gaps = [h.backoff_after(n, 0) for n in range(1, 5)]
        self.assertEqual(gaps, [1800, 3600, 7200, 14400])
        self.assertIsNone(h.backoff_after(5, 0))


class AutoInstall(unittest.TestCase):
    def test_plist(self):
        import plistlib

        d = plistlib.loads(h.plist_xml(10, "/usr/bin:/bin"))
        self.assertEqual(d["StartInterval"], 600)
        self.assertEqual(d["ProgramArguments"][-1], h.AUTO_SHIM)  # a stable path, not the plugin's versioned folder
        self.assertEqual(d["EnvironmentVariables"]["TENDR_AUTO"], "1")
        self.assertEqual(d["EnvironmentVariables"]["PATH"], "/usr/bin:/bin")

    def test_shim_follows_installed_plugins(self):
        import tempfile

        ns = {}
        exec(compile(h.SHIM_CODE.split("# main")[0], "shim", "exec"), ns)
        with tempfile.TemporaryDirectory() as home:

            def install(ver):
                d = os.path.join(home, ".claude", "plugins", "cache", "m", "tendr", ver)
                os.makedirs(os.path.join(d, "skills", "sessions", "scripts"))
                open(os.path.join(d, ns["REL"]), "w").close()
                return d

            old, new = install("0.1.0"), install("0.2.0")
            saved = os.path.join(home, "checkout.py")
            open(saved, "w").close()
            self.assertEqual(
                ns["pick"](os.path.join(home, ".claude"), saved), saved
            )  # no plugin record: the saved checkout
            os.makedirs(os.path.join(home, ".claude", "plugins"), exist_ok=True)
            with open(os.path.join(home, ".claude", "plugins", "installed_plugins.json"), "w") as fh:
                json.dump(
                    {
                        "plugins": {
                            "tendr@m": [
                                {"installPath": old, "lastUpdated": "2026-12-01"},
                                {"installPath": new, "lastUpdated": "2026-12-20"},
                            ]
                        }
                    },
                    fh,
                )
            self.assertEqual(ns["pick"](os.path.join(home, ".claude"), saved), os.path.join(new, ns["REL"]))
            os.remove(saved)
            os.remove(os.path.join(new, ns["REL"]))
            self.assertEqual(ns["pick"](os.path.join(home, ".claude"), saved), os.path.join(old, ns["REL"]))

    def test_conf_fails_closed(self):
        import tempfile

        keep = auto.AUTO_CONF
        try:
            with tempfile.TemporaryDirectory() as d:
                auto.AUTO_CONF = os.path.join(d, "auto.json")
                with open(auto.AUTO_CONF, "w") as fh:
                    fh.write("{not json")
                with self.assertRaises(h.ConfError):
                    h.auto_conf(strict=True)
                with open(auto.AUTO_CONF, "w") as fh:
                    json.dump({"exclude": "api", "every_min": "5"}, fh)
                c = h.auto_conf(strict=True)
                self.assertEqual(c["exclude"], ["api"])  # a string is one name, never a substring match
                self.assertEqual(c["every_min"], 5)
        finally:
            auto.AUTO_CONF = keep

    def test_restart_outcomes(self):
        self.assertEqual(h.outcome("restarted: api · version 2.1.353"), "ok")
        self.assertEqual(h.outcome("NOT restarted: no new process"), "hard")
        self.assertEqual(h.outcome("relaunched, but waiting on a trust prompt"), "hard")
        self.assertEqual(h.outcome("unsent text in the input box, left alone"), "soft")
        self.assertEqual(h.outcome("the session changed at the last moment"), "soft")


if __name__ == "__main__":
    unittest.main()


class StartRefusalHookTests(unittest.TestCase):
    """0.9.3: the app's Remote Control refusal of another folder becomes the exact tendr command."""

    @classmethod
    def setUpClass(cls):
        import importlib.util

        path = os.path.join(os.path.dirname(__file__), "..", "skills", "sessions", "scripts", "tendr_start_refusal.py")
        spec = importlib.util.spec_from_file_location("tendr_start_refusal", path)
        cls.h = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.h)

    REFUSAL = (
        "Not started: The user is working over Remote Control, and a session in another folder, on an SSH "
        "connection or in a saved environment can't be started that way yet."
    )

    def test_matches_the_refusal_and_small_rewordings(self):
        self.assertTrue(self.h.is_refusal(self.REFUSAL))
        self.assertTrue(self.h.is_refusal("Over Remote Control a session on an SSH connection cannot be started"))

    def test_ignores_other_results(self):
        self.assertFalse(self.h.is_refusal("Started session X (session_id: local_1)"))
        self.assertFalse(self.h.is_refusal("Not started: the folder does not exist"))

    def test_gives_tendr_new_and_keeps_the_brief_for_a_task_the_user_gave(self):
        t = self.h.advice("/p/my project", "결제 API", "/b/x.md", "/t/tendr.py", True, False, "/p")
        self.assertIn("new '/p/my project' '결제 API' --in tmux\n", t)
        self.assertIn("Only if the user gave the new session a task, add: --brief /b/x.md", t)
        self.assertIn("phone link", t)

    def test_uses_herdr_when_only_herdr(self):
        self.assertIn("--in herdr", self.h.advice("/p/a", "a", None, "/t/tendr.py", False, True, "/p"))

    def test_without_tmux_or_herdr_names_the_fallback_and_what_it_loses(self):
        t = self.h.advice("/p/a", "a", None, "/t/tendr.py", False, False, "/p")
        self.assertIn("absolute paths", t)
        self.assertIn("not loaded automatically", t)
        self.assertIn("claude --desktop` does not help remotely", t)

    def test_saves_the_brief_it_was_going_to_send(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            p = self.h.save_brief({"background": "배경", "prompt": "할 일"}, d)
            self.assertEqual(open(p).read(), "배경\n\n할 일\n")
            self.assertIsNone(self.h.save_brief({}, d))

    def test_two_refusals_in_one_second_keep_both_briefs(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            a, b = (self.h.save_brief({"prompt": x}, d) for x in ("one", "two"))
            with open(a) as fa, open(b) as fb:
                self.assertEqual((fa.read(), fb.read()), ("one\n", "two\n"))

    def test_the_words_of_the_brief_are_not_a_refusal(self):
        import contextlib
        import io
        import tempfile
        from unittest import mock

        brief = {"cwd": "/p/a", "prompt": "fix the Remote Control bug on the SSH connection"}
        for answer, told in (
            ({"tool_response": "Started session X"}, False),
            ({"tool_response": [{"type": "text", "text": self.REFUSAL}]}, True),
            ({"error": self.REFUSAL}, True),
        ):
            out = io.StringIO()
            stdin = io.StringIO(json.dumps(dict(answer, tool_name="mcp__ccd_session__start_session", tool_input=brief)))
            with tempfile.TemporaryDirectory() as d, mock.patch.dict(
                os.environ, {"CLAUDE_CONFIG_DIR": d}
            ), mock.patch.object(sys, "stdin", stdin), contextlib.redirect_stdout(out):
                self.h.main()
            self.assertEqual(bool(out.getvalue()), told)


class UpdateOrderTests(unittest.TestCase):
    """0.9.19: one session first; the rest together only when it came back."""

    def run_update(self, results):
        import threading

        shown, calls, now, peak, guard = [], [], [0], [0], threading.Lock()

        def restart(name, shared):
            with guard:
                calls.append((name, shared))
                now[0] += 1
                peak[0] = max(peak[0], now[0])
            time.sleep(0.05)
            with guard:
                now[0] -= 1
            r = results[name]
            if isinstance(r, Exception):
                raise r
            return r

        good = tendr.restart_first_then_rest(list(results), restart, lambda d, r: shown.append(d))
        return good, calls, shown, peak[0]

    def test_first_alone_then_the_rest_together(self):
        good, calls, shown, peak = self.run_update({n: "restarted: x" for n in "abcde"})
        self.assertTrue(good)
        self.assertEqual(calls[0], ("a", False))
        self.assertTrue(all(shared for _, shared in calls[1:]))
        self.assertEqual(sorted(shown), list("abcde"))
        self.assertGreater(peak, 1)

    def test_nothing_else_is_stopped_when_the_first_does_not_come_back(self):
        for bad in ("NOT restarted: no new process", "still running 30s after SIGTERM", RuntimeError("tmux")):
            good, calls, _, _ = self.run_update({"a": bad, "b": "restarted: x", "c": "restarted: x"})
            self.assertFalse(good)
            self.assertEqual(calls, [("a", False)])

    def test_one_left_alone_is_not_the_proof(self):
        good, calls, _, _ = self.run_update({"a": "not idle within 60s", "b": "NOT restarted: x", "c": "restarted: x"})
        self.assertFalse(good)
        self.assertEqual(calls, [("a", False), ("b", False)])

    def test_a_later_failure_is_reported_and_stops_the_waiting_ones(self):
        res = {"a": "restarted: x", "b": "NOT restarted: x"}
        res.update({"n{}".format(i): "restarted: x" for i in range(40)})
        good, calls, _, _ = self.run_update(res)
        self.assertFalse(good)
        self.assertLess(len(calls), len(res))


class LostMessageHookTests(unittest.TestCase):
    """0.9.16: a desktop-app session holds a message from another permission mode, and it expires unseen."""

    ID = "local_00000000-1111-4222-8333-444444444444"
    RESULT = "Forwarded: Delivery to session " + ID + " is not confirmed: that session gave no sign of starting"
    SPAWN = (
        "2026-01-02 10:00:18 [info] [permissionMode] spawn " + ID + " mode=x requested=x effective=bypassPermissions\n"
    )
    LINE = SPAWN + (
        "2026-01-02 10:00:19 [info] [LocalSessionManager] CLI undelivered input aaaa for "
        + ID
        + " without running it - settled (hold=false cycle=true next=false)\n"
    )

    @classmethod
    def setUpClass(cls):
        import importlib.util

        path = os.path.join(os.path.dirname(__file__), "..", "skills", "sessions", "scripts", "tendr_lost_message.py")
        spec = importlib.util.spec_from_file_location("tendr_lost_message", path)
        cls.h = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.h)
        cls.at = time.mktime(time.strptime("2026-01-02 10:00:38", "%Y-%m-%d %H:%M:%S"))

    def run_main(self, log, now, mode="auto", settings=None, no=False, session=None):
        import contextlib
        import io
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "sessions"))
            with open(os.path.join(d, "sessions", "1.json"), "w") as fh:
                json.dump(session or {"hostSessionId": self.ID, "name": "(app) 결제 API"}, fh)
            with open(os.path.join(d, "main.log"), "w") as fh:
                fh.write(log)
            if settings is not None:
                with open(os.path.join(d, "settings.json"), "w") as fh:
                    fh.write(settings)
            if no:
                base.save_json(os.path.join(d, "tendr", "inbound.json"), {"declined_at": 1})
            out = io.StringIO()
            stdin = io.StringIO(json.dumps({"permission_mode": mode, "tool_response": {"message": self.RESULT}}))
            with mock.patch.object(self.h, "LOG", os.path.join(d, "main.log")), mock.patch.dict(
                os.environ, {"CLAUDE_CONFIG_DIR": d}
            ), mock.patch.object(self.h.time, "time", lambda: now), mock.patch.object(sys, "stdin", stdin):
                with contextlib.redirect_stdout(out):
                    self.h.main()
        return out.getvalue()

    def test_names_both_modes_when_the_log_shows_the_hold(self):
        text = json.loads(self.run_main(self.LINE, self.at))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("(app) 결제 API", text)
        self.assertIn("this session: auto, that one: bypassPermissions", text)

    def test_silent_without_proof(self):
        self.assertEqual(self.run_main("", self.at), "")
        self.assertEqual(self.run_main(self.LINE, self.at, "bypassPermissions"), "")
        self.assertEqual(self.run_main(self.LINE, self.at + 600), "")
        self.assertEqual(self.run_main(self.LINE.replace(self.ID, "local_other"), self.at), "")

    def test_offers_the_setting_until_it_is_set_or_declined(self):
        for settings in (None, "", '{"model": "x"}'):
            text = self.run_main(self.LINE, self.at, settings=settings)
            self.assertIn("inbound accept", text)
            self.assertIn("Never run it", text)
            self.assertIn("held because", text)
            self.assertRegex(text, r"`CLAUDE_CONFIG_DIR=\S+ python3 \S+ inbound accept`")
        for value in ("accept", "hold", "refuse"):
            settings = json.dumps({"crossSessionInbound": value})
            text = self.run_main(self.LINE, self.at, settings=settings)
            self.assertIn("was not run", text)
            self.assertIn(value, text)
            self.assertNotIn("inbound accept", text)
            self.assertNotIn("held because", text)
        for quiet in ({"no": True}, {"settings": "{broken"}):
            text = self.run_main(self.LINE, self.at, **quiet)
            self.assertIn("was not run", text)
            self.assertNotIn("inbound accept", text)

    def test_other_modes_of_the_same_class_are_not_blamed(self):
        line = self.LINE.replace("effective=bypassPermissions", "effective=acceptEdits")
        for log, mode in ((line, "auto"), (line, "default"), (self.LINE.replace(self.SPAWN, ""), "auto")):
            text = self.run_main(log, self.at, mode)
            self.assertIn("was not run", text)
            self.assertIn("cause is not known", text)
            self.assertNotIn("inbound accept", text)
        self.assertEqual(
            self.run_main(self.LINE.replace("effective=bypassPermissions", "effective=plan"), self.at, "plan"), ""
        )
        self.assertIn("inbound accept", self.run_main(line, self.at, "bypassPermissions"))

    def test_a_session_without_a_name_is_called_by_its_id(self):
        text = self.run_main(self.LINE, self.at, session={"hostSessionId": self.ID, "sessionId": "abcdef123456"})
        self.assertIn("(no name) abcdef12", text)
        self.assertEqual(self.run_main(self.LINE, self.at, session={"hostSessionId": "local_other"}), "")

    def test_ignores_confirmed_deliveries(self):
        self.assertIsNone(self.h.unconfirmed_target("Message delivered to session " + self.ID))
        self.assertEqual(self.h.unconfirmed_target(self.RESULT), self.ID)


class InboundSettingTests(unittest.TestCase):
    """0.9.25: `inbound accept` changes one entry of the user's settings and nothing else."""

    def setUp(self):
        import tempfile

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "settings.json")

    def write(self, text, path=None):
        with open(path or self.path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def read(self, path=None):
        with open(path or self.path, encoding="utf-8") as fh:
            return fh.read()

    def test_same_class(self):
        self.assertTrue(inbound.same_class("auto", "acceptEdits"))
        self.assertTrue(inbound.same_class("bypassPermissions", "bypassPermissions"))
        self.assertFalse(inbound.same_class("default", "bypassPermissions"))
        self.assertIsNone(inbound.same_class("auto", None))
        self.assertIsNone(inbound.same_class("plan", "auto"))

    def test_keeps_the_other_entries_their_order_and_a_backup(self):
        before = '{"z": "한글", "a": {"b": [1, 2.0]}}'
        self.write(before)
        os.chmod(self.path, 0o600)
        changed, backup = inbound.write_setting(self.path, "accept")
        self.assertTrue(changed)
        self.assertEqual(self.read(backup), before)
        after = json.loads(self.read())
        self.assertEqual(list(after), ["z", "a", inbound.KEY])
        self.assertEqual(after.pop(inbound.KEY), "accept")
        self.assertEqual(after, json.loads(before))
        if os.name != "nt":
            self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(inbound.write_setting(self.path, "accept"), (False, None))
        second = inbound.write_setting(self.path, None)[1]
        self.assertNotEqual(second, backup)
        self.assertEqual(json.loads(self.read()), json.loads(before))

    def run_cmd(self, action, claudecode=""):
        import contextlib
        import io
        from types import SimpleNamespace
        from unittest import mock

        d = os.path.dirname(self.path)
        out = io.StringIO()
        with mock.patch.object(inbound, "CLAUDE_DIR", d), mock.patch.object(
            inbound, "STATE_DIR", os.path.join(d, "tendr")
        ), mock.patch.dict(os.environ, {"CLAUDECODE": claudecode}), contextlib.redirect_stdout(out):
            inbound.cmd_inbound(SimpleNamespace(action=action))
        return out.getvalue()

    def test_accept_refuses_inside_claude_code(self):
        self.write("{}")
        with self.assertRaises(SystemExit):
            self.run_cmd("accept", claudecode="1")
        self.assertEqual(self.read(), "{}")

    def test_default_puts_back_what_accept_replaced(self):
        for before in ({"a": 1}, {inbound.KEY: "hold", "a": 1}):
            self.write(json.dumps(before))
            self.run_cmd("accept")
            self.run_cmd("accept")
            self.run_cmd("keep")
            self.assertEqual(json.loads(self.read())[inbound.KEY], "accept")
            self.run_cmd("default")
            self.assertEqual(json.loads(self.read()), before)
            self.run_cmd("default")
            self.assertEqual(json.loads(self.read()), before)

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "getuid") or os.getuid() == 0, "needs file permissions")
    def test_accept_that_cannot_keep_its_record_changes_nothing(self):
        before = json.dumps({inbound.KEY: "hold"})
        self.write(before)
        state = os.path.join(os.path.dirname(self.path), "tendr")
        os.mkdir(state, 0o500)
        with self.assertRaises(SystemExit) as e:
            self.run_cmd("accept")
        self.assertIn("was not changed", str(e.exception))
        self.assertEqual(self.read(), before)

    def test_status_shows_a_no(self):
        self.assertNotIn("said no", self.run_cmd("status"))
        self.run_cmd("keep")
        self.assertIn("said no", self.run_cmd("status"))

    def test_missing_or_empty_file(self):
        self.assertEqual(inbound.write_setting(self.path, None), (False, None))
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(inbound.write_setting(self.path, "accept"), (True, None))
        self.assertEqual(json.loads(self.read()), {inbound.KEY: "accept"})
        self.write("")
        inbound.write_setting(self.path, "accept")
        self.assertEqual(json.loads(self.read()), {inbound.KEY: "accept"})

    @unittest.skipIf(os.name == "nt", "symlinks need extra rights on Windows")
    def test_symlink_stays_one(self):
        real = self.path + ".real"
        self.write('{"a": 1}', real)
        os.symlink(real, self.path)
        inbound.write_setting(self.path, "accept")
        self.assertTrue(os.path.islink(self.path))
        self.assertEqual(json.loads(self.read(real)), {"a": 1, inbound.KEY: "accept"})

    def test_a_file_it_cannot_parse_is_left_alone(self):
        for text in ('{"a": 1, // note\n}', "[1]"):
            self.write(text)
            with self.assertRaises(inbound.Unreadable):
                inbound.write_setting(self.path, "accept")
            self.assertEqual(self.read(), text)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["settings.json"])


class RcLinkedTests(unittest.TestCase):
    """0.9.3: reconnect <session> said 'already connected' for a session that had no link at all."""

    def test_no_bridge_is_not_linked(self):
        self.assertFalse(sessions.rc_linked({"pid": 1, "sessionId": "s", "entrypoint": "cli"}))

    def test_bridge_on_a_session_others_cannot_read_counts_as_linked(self):
        self.assertTrue(
            sessions.rc_linked(
                {"pid": 1, "sessionId": "s", "entrypoint": "claude-desktop", "bridgeSessionId": "session_x"}
            )
        )

    def test_no_mux_help_names_the_fallback(self):
        t = tendr.NO_MUX_HELP.format(folder="/p/a")
        self.assertIn("/p/a/CLAUDE.md", t)
        self.assertIn("claude --desktop", t)
