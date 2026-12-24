# Changelog

[한국어](CHANGELOG.ko.md) (from 0.9.21)

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.9.23] - 2026-12-24

**Archiving a session on the phone can now close it.**

- New: `tendr close --archived --auto 1` closes tmux and herdr sessions you archived on the phone, once they have been quiet for 5 minutes. Off by default, `--auto 0` turns it off again (macOS).
- It leaves open what still works, has a cron or unsent text, or was used again after archiving. The conversation always stays.

## [0.9.22] - 2026-12-24

**Sessions you archived on the phone stay out of its list, and one command closes them.**

### What was wrong

Archiving a tmux or herdr session on the phone only cuts its link. The session keeps running on the computer. When `tendr update` restarted it, Claude Code linked it again and it was back in the phone's list.

### How it is fixed

- `tendr update`, `tendr reconnect --all` and auto mode leave archived sessions alone. `update` names them.
- `tendr list` and `tendr status` show which sessions are archived on the phone but still running.
- New: `tendr close --archived` shows them and what would end with them, `--yes` closes them. One with a cron or background work is not closed this way; close it by name.
- `tendr restart <session>` still restarts an archived session. It is then back in the phone's list.

### How to update

`claude plugin marketplace update clauder`, then `claude plugin update tendr@clauder`. The commands work at once; an open session reads the new text after `/reload-plugins` or a restart.

## [0.9.21] - 2026-12-24

**Claude keeps all of the instructions for your sessions, also in a long conversation.**

### What was wrong

tendr comes with a skill, the text that tells Claude how to manage your sessions. When Claude Code summarizes a long conversation, it keeps only the beginning of a skill, and this text was longer than that. In a long conversation the last part could drop out: the desktop app, signing in, and what applies without a restart.

### How it is fixed

- The text is now short enough to be kept whole. It starts from what you ask for and names the command for it.
- What is needed only now and then, the detailed steps in the desktop app and trouble with signing in, is in two files that Claude reads for those tasks.

### Also fixed

- Before Claude closes or ends a session, it shows the crons and background work that would end with it.
- To bring all sessions to a new version, Claude uses `tendr update`. It restarts one session first and stops there if that one does not come back.
- "Close yourself" in tmux or herdr: Claude says at once what works. Type `/exit` in that session, or close it from another one.
- When Claude renames a session in the desktop app, it also changes the name that the phone shows.
- `TENDR_NAME_PREFIX=0` turns off only the prefix. Everything else about names still applies.
- When only tmux says "not signed in", the repair backs up the old value first and does not print a token on the screen.
- A session that has been open for a long time finds the newer text that is installed and goes by that.
- `tendr status` and `tendr close self` name the right next step.

### Changed

- `tendr <command> --help` explains every option and its default.
- New: [`evals/`](evals/README.md), 20 situations with simulated sessions that check whether Claude does what the skill says.

### How to update

In a terminal, run `claude plugin marketplace update` and then `claude plugin update tendr@clauder`. In a session that is open, type `/reload-plugins`. In a session of the desktop app that you use from the phone, type `/reload-skills` instead.

## [0.9.20] - 2026-12-23

### Changed
- Signing in: not typing a sign-in code or password is now a default that the user's own instructions can override.

## [0.9.19] - 2026-12-23

### Changed
- `update` restarts one session first and, once it came back, the rest at the same time (up to 8). It used to do all of them one after another.

### Fixed
- `update` went on to the next session when one had been stopped and did not come back, so a broken new version could take every session down. It now stops there and says so.

## [0.9.18] - 2026-12-23

### Changed
- A session the user only asked to open starts empty and waits for the user. When the app refused a new session over Remote Control, the hook always gave a command with `--brief`, so the new session began with an instruction the user never wrote. `--brief` is now offered only for a task the user gave.

## [0.9.17] - 2026-12-22

### Changed
- The skill tells Claude to message another session only when it is really needed, and otherwise to do the work itself. When the permission modes differ, it gives the user the session's name and a line to paste instead of sending a message that will not be run.

## [0.9.16] - 2026-12-22

### Fixed
- 0.9.15 named the wrong cause for a desktop-app session that is started by a message and says nothing, and its advice (send it again) did not help. Reproduced: the two sessions run in different permission modes, so the message is held for approval, a desktop-app session cannot ask, and it expires after five minutes. The hook and the skill now say that and what the user can do.
- Desktop-app sessions were taken for tmux sessions when the app had been opened from a tmux pane (`open -a Claude`): `update` or `restart` would have typed into that pane.

## [0.9.15] - 2026-12-22

### Fixed
- A message that starts a stopped desktop-app session again could be lost: the session came up and said nothing, and the sender was told not to send it again. A new hook checks the app's log, and when the app dropped the message it tells the sender to send it once more to the session's name. The skill says the same.

## [0.9.14] - 2026-12-22

### Changed
- When a desktop-app session forks itself to restart, Claude also says that the phone does not show the earlier messages in the new session (it remembers them, and they stay readable in the old one).

## [0.9.13] - 2026-12-22

### Fixed
- A desktop-app session told to restart itself repeated the old way (another session wakes it) from its own earlier conversation instead of forking. `tendr where`, which it runs first, now says to fork and not to involve other sessions; `stop self` no longer reads like half of a restart; one skill line that still described the old way is corrected.

## [0.9.12] - 2026-12-22

### Changed
- "Restart yourself" in a desktop-app session: Claude forks the session (the whole conversation, in a new session) and tells the user to go on there and archive the old one. Nothing is stopped and no other session is involved. Not run over Remote Control yet.

## [0.9.11] - 2026-12-22

### Removed
- Restarting desktop-app sessions (added in 0.9.9 and 0.9.10). Only the app can start a session again, so it took other sessions or a helper to do it, which was confusing for something rarely needed: the app updates its sessions itself. `restart` now says so in one line. tmux and herdr are unchanged.

## [0.9.10] - 2026-12-22

### Changed
- Restarting a desktop-app session no longer needs another one running: if none is, or the one asked declines, Claude opens a helper session that wakes it. The helper path has not been run end to end yet; waking by another desktop session has.
- `restart` on a desktop session first prints the wake-up request and stops the session only with `--yes`, so nothing is stopped before someone is waiting to wake it.
- The skill tells the user only "restarting" and "back", not the talk between sessions.

## [0.9.9] - 2026-12-22

### Changed
- `restart` works on desktop-app sessions, itself included: it stops the session and prints a ready wake-up request for another desktop session, since only the app can start it again. A message typed in the app also starts it; one from the phone waits until it is back.
- README: starts with three things to say to Claude; commands and environments come after.

## [0.9.8] - 2026-12-22

### Added
- After a restart, a desktop-app session's name on the phone can be replaced by an automatic title. tendr's prompt hook now notices it at that session's next message and has Claude put the name back (once per wrong title); `tendr status` lists it. It compares two values Claude Code already keeps in the session's `custom-title.json`, so there is no extra request.

## [0.9.7] - 2026-12-21

### Changed
- SKILL.md: before reloading stale skill text, update the install itself (`claude plugin marketplace update clauder`, `claude plugin update tendr@clauder`); a reload only re-reads the installed version.

## [0.9.6] - 2026-12-21

### Changed
- SKILL.md: `clear --then` is only for wiping a conversation; a new session gets its first task with `new --brief`, a running one with `SendMessage`. A session reading 0.9.2's text, which had no `--brief`, sent `/clear` to a brand-new session to type its first task.
- SKILL.md: the skill text a session loaded can be older than the installed tendr; check the version in the skill's base directory and `/reload-plugins` before acting.

## [0.9.5] - 2026-12-21

### Fixed
- `restore` read a conversation's name only from a name set by hand (`customTitle`). A conversation never named by hand came back without a name, so without the environment prefix on this computer and on the phone. It now takes, in order, the name set by hand, the title the desktop app shows for it, and Claude Code's automatic title (`aiTitle`), then puts the environment prefix in front. Checked with a conversation that had only an automatic title: it came back as `(tmux) <that title>` with a new Remote Control link under that name.
- When a restored conversation comes back on its earlier Remote Control link, `restore` says the phone may still show that link's old name.

## [0.9.4] - 2026-12-21

### Fixed (review of 0.9.3)
- `restore --force` warned to archive the desktop-app row of a conversation that row no longer uses: after `/clear` the app row moves to a new conversation (`cliSessionId`) and keeps the old one only in `priorCliSessionIds`. Archiving it would have ended the live session using that row. tendr now reads the app's own records: it refuses or warns only for a row that uses the conversation now, names that row, and for a row that only used it before a `/clear` says to leave it alone (and resumes without `--force`). Falls back to the old transcript hint when the records cannot be read.
- `reconnect` printed "a new link is a new address on the phone" even when nothing was relinked.
- `new --in herdr --brief` stopped at a folder-trust prompt did not say the brief was not sent yet (tmux did).
- `stop self`: a worker that gives up (the turn did not end within 15 minutes) now writes it to `~/.claude/tendr/stop-self.log` instead of ending silently.
- The start_session refusal hook drops saved briefs older than 7 days.

### Added
- Tests: `--brief` submission, the shim picking the newest install, `stop self` ending the process only after the turn and noting a give-up, brief pruning, which app row holds a conversation; the end-to-end test now opens with `--brief` and checks the session answers it.
- README (both): `new --brief`, `restore` bringing Remote Control up, `stop self`, `shim`, the refusal hook, and "End or archive itself" in the desktop-app table.

## [0.9.3] - 2026-12-21

### Fixed (from a day of driving sessions from the phone)
- **A new session in another folder over Remote Control.** The app refuses it in a turn that came from the phone, and its refusal does not mention tendr, so a session opened it in its own folder instead (wrong CLAUDE.md, no project memory). A new PostToolUse/PostToolUseFailure hook on the app's `start_session` turns that refusal into the next step: it saves the brief the session meant to send to `~/.claude/tendr/briefs/` and gives the exact `tendr new <folder> <name> --in tmux|herdr --brief <file>` line; with neither tmux nor herdr, the one fallback and what it loses. Silent for every other result.
- **`restore` printed "up" with no Remote Control link.** It now starts the session with Remote Control whenever the conversation had a link or is a desktop-app conversation (a name is no longer required), waits for the link, types `/remote-control` if it does not come, and prints the phone link (or how to fix it).
- **`reconnect <session>` said "already connected" for a session with no link at all** (it only counted a link as dropped if the session had asked for one). A named session is now relinked whenever its file has no `bridgeSessionId` or its screen shows the link dropped; `--all` and auto mode still leave alone sessions that never had a link.
- **`restore --force` of a desktop-app conversation** now warns that the app still lists it, and that sending to it there starts a second process on the same conversation: archive that row (not Delete).
- **A desktop session could not end itself over Remote Control:** the app refuses `archive_session('self')` and turning its own link off. `tendr stop self --yes` now ends it right after the current turn (a detached worker waits for the session file to say idle, then sends SIGTERM).

### Added
- `tendr new --brief FILE`: once the session is up, types one line asking it to read FILE and checks it was submitted. `new` also checks the link is up before printing the phone link, and without tmux or herdr prints the fallback instead of only "not installed".
- `tendr shim [--dir D]`: writes a `tendr` command (default `~/.local/bin`) that always runs the newest installed tendr. SKILL.md now says to use it, or the "Base directory for this skill" path, instead of hunting for the plugin cache folder.
- SKILL.md: read the skill before opening a session in another folder from the phone, the order to follow there (tendr new, then the fallback with a one-line note to the user), that `claude --desktop` does not work remotely, that `change_directory` is untested, and how a desktop session ends or archives itself.

## [0.9.2] - 2026-12-21

### Fixed (reported from Windows 11 with Git Bash and herdr)
- Windows: `list` and `status` saw no session and printed an all-clear, because `alive()` used `os.kill(pid, 0)`, which on Windows is not an existence check (signal 0 is CTRL_C_EVENT; a live pid raises WinError 87). `alive()` now asks the kernel there (`OpenProcess` + `GetExitCodeProcess`); on POSIX an EPERM now also counts as alive.
- Windows is not supported yet, and now says so: every command but `where` exits non-zero with that message instead of reporting an empty, healthy-looking result. README support table and SKILL.md say it too.
- The update-notice hook runs through `hooks/notice.sh`, which finds a working Python 3.8+ among `python3`, `python` and `py` (on Windows `python3` can be the Microsoft Store stub that fails on every prompt) and never fails; on Windows it stays silent.
- CI: a Windows job checks the liveness check, the refusal and the silent hook.

## [0.9.1] - 2026-12-21

### Changed
- SKILL.md: `/reload-plugins` is refused over Remote Control only in desktop-app sessions (tmux and herdr sessions accept it from the phone and when typed into the pane); a new plugin's skills appear in running sessions at once, its hooks and MCP servers need a reload or restart.

## [0.9.0] - 2026-12-21

### Added
- SKILL.md "Desktop app sessions": what the app's session tools block and what to do instead, a task-to-tool table, forking another session (ask it to fork itself; `scripts/fork_session.py` as the fallback), moving a tmux or terminal session into the app, sidebar cautions (Delete removes the transcript), and tmux-continuum bringing back closed sessions as empty shells. These were kept in the author's personal notes before; they hold for anyone using the desktop app.
- `scripts/fork_session.py` (copy / open / strip), Python 3.8 compatible, follows `CLAUDE_CONFIG_DIR`.

## [0.8.0] - 2026-12-21

### Added
- Update notice: a UserPromptSubmit hook (`hooks/hooks.json` → `scripts/tendr_notice.py`, logic in `tendr_lib/notice.py`). When this tmux/herdr session runs an older Claude Code than the installed one, Claude is told once per version to offer, after answering: restart this session, restart every idle one, later, or from now on automatically (auto mode). It prints nothing when versions match, for desktop-app sessions, and while auto mode is on; 0.05 s per prompt, never runs `claude --version` (reads the version from the `claude` link, else a cached answer). Commands are given by full path, as there is no `tendr` on the PATH. Checked with a real 2.1.349 session in tmux: offered once, silent on the next prompt, option 1 restarted it onto 2.1.353, silent afterwards.
- `tendr notice [--later]`.

## [0.7.0] - 2026-12-21

### Changed
- Auto mode runs when Claude Code is updated instead of every 10 minutes: the launchd job watches the `claude` on the PATH, its folder and the native installer's `versions` folder (`WatchPaths`). While sessions still wait (busy, recently used, a cron due, the pause after a failure), the pass starts one follow-up in `every_min` minutes; once none waits, nothing runs until the next update. `auto status` shows a pending follow-up. Linux cron still runs on an interval. Checked 2026-12-21 with a throwaway launchd job: repointing the link started it; no change, no run.
- SKILL.md: mention sessions on an old version whenever tendr is used.

## [0.6.0] - 2026-12-21

### Added
- `tests/e2e/run_e2e.py`: drives a real Claude Code session through `new`, `clear --then`, `restart`, `close` and `restore` in tmux or herdr, checked against Claude Code's own session files.
- CI: unit tests on Ubuntu and macOS with Python 3.8 and 3.12, ruff, and the end-to-end run in tmux and herdr on Ubuntu and macOS (needs the `CLAUDE_CODE_OAUTH_TOKEN` secret; skipped, not passed, without it). First full pass 2026-12-21.

## [0.5.1] - 2026-12-21

### Added
- `TENDR_NAME_PREFIX=0` turns the environment prefix off: names stay as given and `status` does not ask for one.

### Changed
- SKILL.md "Session names" no longer assumes the desktop app's session tools or the remote-sessions tools: each step says where it applies, and what to tell the user when a tool is missing (CLI-only setups, no Remote Control).

## [0.5.0] - 2026-12-21

### Added
- `tendr status` lists running sessions whose name lacks its environment prefix, with the fix for each: the app id for `set_session_title` and the phone's `bridgeSessionId` for the remote-sessions `set_session_title`.
- SKILL.md: a "Session names" section (tell the environment from `tendr list`, not `entrypoint`; tmux/herdr renames also need the phone) to follow every time a session is opened or renamed (two places for desktop sessions: the app and the phone), and the "Left out on purpose" steps written out in full instead of pointing to the README, which an agent does not read by itself. More trigger words (rename, phone list, login expired; Korean 이름 바꿔, 접두사, 휴대폰 목록, 로그인 만료).

## [0.4.1] - 2026-12-21

### Added
- Docs (README, SKILL.md): renaming a desktop-app session in the app does not rename it on the phone. The phone lists the claude.ai Remote Control session, titled once when the link is made; rename it with its `bridgeSessionId`.

## [0.4.0] - 2026-12-21

### Removed
- `login`, `login-code`, `login-check`. Claude does not type a sign-in code for the user, so `login-code` could not work and `login` stopped at the code; `login-check` only reread `claude auth status`. `status` now says when the CLI is not signed in and points to `claude auth login` in a terminal.

### Added
- README section "Left out on purpose": what Claude does without tendr, step by step (signing in, the macOS keychain-vs-file login mismatch, desktop-app tools, waking a stopped desktop session and when that does not work, the 8-running limit of the app, the `(app) ` prefix).

### Changed
- Command help names herdr wherever it works; `list` says it shows running processes only; `restore --force` says it risks two writers.

## [0.3.1] - 2026-12-21

### Changed
- The environment goes in front of the name, `(tmux) `, `(herdr) ` (`(app) ` for desktop-app sessions), not at the end: the phone's session list cuts long names off. A 0.3.0 suffix is moved to the front.

## [0.3.0] - 2026-12-21

### Added
- `new` and `restore` open sessions in herdr too (`--in tmux|herdr`): a new herdr workspace in the folder, in herdr's default session or `TENDR_HERDR_SESSION`, started in the background if needed. Default: herdr when tendr runs in herdr, else tmux, else herdr.
- Sessions tendr opens are named with their environment at the end: `-tmux`, `-herdr` (`-app` for desktop-app sessions). A restored session moved to another environment gets the new suffix.

### Fixed
- claude is started through `scripts/claude-clean`, which drops the desktop app's variables a tmux or herdr server keeps when it was first started from a desktop-app session (`CLAUDE_CODE_ENTRYPOINT=claude-desktop`, `CLAUDE_CODE_DISABLE_CRON`, `ANTHROPIC_BASE_URL` and about 40 more). Such a session recorded itself as a desktop session, so `restore` refused it as a desktop conversation, and ran with crons off.

## [0.2.0] - 2026-12-21

### Changed
- Renamed from heimdall to **tendr** (from "tender": the one who tends). The script is now `scripts/tendr.py`, the package `tendr_lib`, the state folder `~/.claude/tendr/`, the auto-mode launchd label `com.github.hyunjae-labs.tendr.auto`, and environment variables `TENDR_*`. Behaviour is unchanged.

## [0.1.1] - 2026-12-20

### Fixed
- Follows `CLAUDE_CONFIG_DIR`: sessions, transcripts, tendr's own state and the auto-mode entry file now use Claude Code's config folder wherever it is, not only `~/.claude` (found while testing the install in a separate config folder).

## [0.1.0] - 2026-12-20

First public release. Grew out of a private session manager used daily since November 2026 to run a dozen long-lived Claude Code sessions in tmux with Remote Control.

### Added
- **Layout**: the script is split by concern into `tendr_lib/` (base, process, terminal, sessions, jobs, restart, auto), layered so each module imports only from earlier ones; one `safe_to_type` check guards every keystroke and signal; timings and screen markers live in `base`. `ruff` settings in `pyproject.toml`.
- **herdr support**: sessions running inside herdr are found from the Claude process's own `HERDR_*` environment and handled like tmux sessions (read, type, restart, update, reconnect, clear, close, auto mode, self-restart). `new` and `restore` stay tmux-only.
- **Auto mode** (`auto on|off|status|run|exclude|include`, macOS launchd): restarts stale tmux sessions onto the installed version by themselves, only when safe, modelled on the desktop app's idle install and judged per session. Waits out recent use (including phone messages), attached activity, background work, `/loop` wakeups, the time around crons, unsent text and dialogs. One session first after a new version; a failed restart stops the pass and pauses an hour; backoff, then gives up per version. A stable entry file finds the active install through `installed_plugins.json`, so plugin updates do not break the timer.
- **Environment detection** (`where`, and a `kind` column in `list`): each session is classified as `tmux`, `desktop` (Claude desktop app) or `terminal` from `~/.claude/sessions/<pid>.json`, `TMUX` and `CLAUDE_CODE_ENTRYPOINT`, and each command says up front where it can and cannot work.
- **Safe restart for tmux sessions** (`restart`): waits until the session has been idle for 6 seconds, refuses while background work runs (unless `--force`), stops with SIGTERM so session schedules survive, and resumes with the same conversation, Remote Control link, name and launch flags. Works on the calling session itself after its turn ends.
- **`update`**: restarts every idle tmux session running an older Claude Code than the installed one, one at a time, skipping busy ones and ones with background work, and restarting itself last.
- **`reconnect`**: types `/remote-control` into tmux sessions whose link dropped, as happened to every pre-existing link when Remote Control began requiring trusted devices.
- **`jobs`**: lists what a session would lose if stopped (schedules, `/loop` wakeups, background shells and monitors, background subagents and workflows), read from the transcript and the process tree.
- **`stop`**: stops a desktop-app or plain-terminal session cleanly (idle and job checks, then SIGTERM). Desktop sessions come back with the app's `send_message`.
- **`list --mem`**: memory per session, split into the Claude Code process and its MCP servers.
- `status`, `clear`, `new`, `close`, `restore`, `login`, `login-code`, `login-check`.
- Design notes (`docs/DESIGN.md`) with the symptom, cause, decision and verified version for each rule.

### Changed (compared with the private tool it came from)
- `new` no longer adds `--dangerously-skip-permissions` by default; pass `--skip-permissions`.
- `restart` keeps all original launch flags instead of only the permissions flag.
- Output is in English; state files and logs moved from `/tmp` to `~/.claude/tendr/`.
