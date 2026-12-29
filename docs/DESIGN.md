# Design notes

Each rule in tendr exists because something went wrong without it. This file keeps the record: what was seen, why it happened, what tendr does about it, and when and on which version it was checked. Dates are when the behaviour was observed; Claude Code changes often, so treat each note as "true on that version" and re-check when something looks different.

Format: **Symptom** / **Cause** / **Decision** / **Verified**.

---

## Restarting without losing work

### 1. `/exit` loses session schedules, SIGTERM keeps them

- **Symptom:** after closing a session with `/exit` and resuming it with `--resume`, its CronCreate schedules were gone. The same restart done with SIGTERM brought them back with the same ids.
- **Cause:** schedules are documented as session-only, but they are written to the transcript and rebuilt on `--resume`. On `/exit`, Claude Code writes a `session_cron_carry` attachment with `ended: [ids]`, so they are not rebuilt. SIGTERM writes no such record. (v2.1.327 did not write `ended`, so `/exit` used to keep them.)
- **Decision:** `restart` stops the process with SIGTERM. `close` uses `/exit` on purpose, because closing a session should end its schedules too.
- **Verified:** v2.1.332, 2026-11-28, in a throwaway session: `/exit` → schedule gone; SIGTERM → the same id came back.

### 2. Background work dies with the process

- **Symptom:** watchers started with background Bash or Monitor, background subagents and workflows were gone after a restart.
- **Cause:** they are children of the `claude` process or live only in its memory.
- **Decision:** `jobs` lists them (process children for shells; the transcript for subagents, workflows, schedules and `/loop` wakeups). `restart` refuses while any is running. `--force` restarts anyway, saves the list to `~/.claude/tendr/`, and asks the resumed session to restart long-running watchers with the same command and to report one-shot jobs instead of guessing.
- **Verified:** 2026-11-28. Also: a workflow record a day old was counted as running and silently blocked a restart (2026-12-10); the workflow's own record (`…/<session>/workflows/wf_*.json`) has a `status`, and tendr now reads it instead of trusting the transcript.

### 3. The transcript is not in time order

- **Symptom:** a background task looked "still running" although it had finished.
- **Cause:** a parallel tool call's result line can come before its `tool_use` line, and task-end notices also sit in copies of lines that carry no timestamp (`api-request-blob`, queue operations).
- **Decision:** collect every `tool_use` in a first pass, then read results; match `<task-id>…<status>` on raw lines regardless of timestamp.
- **Verified:** v2.1.332, 2026-11-28.

### 4. Resuming between a schedule's cron minute and its real run skips today's run

- **Symptom:** a daily job did not run on the day its session was resumed; the next run showed tomorrow.
- **Cause:** a recurring schedule runs at its cron minute plus a fixed delay (for example `33 9` actually ran at 10:03). A session resumed in between (09:49) recomputes the next run from the cron expression, which is already past, so it moves to the next day.
- **Decision:** after a restart, compare `CronList`'s next run with the day's real run time; if today's run has not happened yet, do that job once by hand. `--verify` asks the resumed session to check `CronList`.
- **Verified:** 2026-12-02.

---

## Reading another session from outside (tmux)

### 5. The grey suggestion looked like a typed draft

- **Symptom:** self-restart stopped twice with "unsent text in the input box", although nobody had typed anything.
- **Cause:** after a reply, Claude Code shows a suggested next prompt in grey, and an empty box can show a `Try …` hint. Plain `capture-pane` output cannot tell these from real text.
- **Decision:** capture with colours (`capture-pane -e`), take only the lines between the last two horizontal rules (the input box), and keep only characters in the default or white foreground. Dim and coloured text is dropped.
- **Verified:** 2026-11-28, two failed self-restarts before the fix.

### 6. "Working" was read from the scrollback

- **Symptom:** a session was treated as busy forever.
- **Cause:** `esc to interrupt` appeared in an old line higher up the screen.
- **Decision:** read the busy marker only from the status line below the last horizontal rule.
- **Verified:** 2026-11-28.

### 7. A single "idle" reading is not idle

- **Symptom:** a restart started while the session was still working.
- **Cause:** between two turns of one task the session file briefly says `idle`.
- **Decision:** idle must hold for 6 seconds in a row, both in `~/.claude/sessions/<pid>.json` and on the status line. `shell` (idle, with a background shell running) counts as idle for reading, but background work still blocks a restart (note 2). `--wait` limits how long tendr waits for idle to begin; a steady stretch that has begun is watched to its end.
- **Verified:** 2026-11-28.

### 8. The first Enter may only close the autocomplete list

- **Symptom:** `/rename …` or `/clear` stayed in the input box unsent.
- **Cause:** typing a slash command opens an autocomplete list; the first Enter can just close it.
- **Decision:** after Enter, look at the input line; if the command is still there, press Enter once more.
- **Verified:** 2026-11-24 and later.

### 9. A session cannot restart itself from inside

- **Symptom:** a restart launched by the session's own shell died with it.
- **Cause:** a child of the `claude` process is killed with it; and the session is busy until its own turn ends.
- **Decision:** for itself, tendr starts a worker in a separate tmux session that waits (up to 30 minutes) for the turn to end, then does the normal restart. The caller ends its turn right after.
- **Verified:** 2026-11-28: about 6 seconds after the reply, the same conversation and Remote Control link came back on the new version (2.1.328 → 2.1.332). The user's screen shows the session stopping and starting.

### 10. Commands that open dialogs

- **Symptom:** `/effort` set two sessions to the wrong level; `/model` waited on a dialog.
- **Cause:** bare `/effort` opens a slider, and a scripted second Enter saves the current level. `/model` on a session with history asks "Switch model?". Both also overwrite `model` / `effortLevel` in the global settings file.
- **Decision:** always send `/model <id>` and `/effort <level>` with the argument; expect one extra Enter for the model dialog; restore global values after changing several sessions. Durable per-folder values belong in `<project>/.claude/settings.local.json`.
- **Verified:** v2.1.339–2.1.346, 2026-12-15.

### 11. A new folder opens two dialogs

- **Symptom:** a session started in a new folder showed an empty screen.
- **Cause:** "Is this a project you trust" appears first, then, if the project's CLAUDE.md imports files outside the folder, "allow external imports".
- **Decision:** `new` reports when the screen does not come up and shows the pane, so the dialogs can be answered.
- **Verified:** 2026-12-09.

---

## Remote Control

### 12. Trusted devices dropped every existing link at once

- **Symptom:** on 2026-12-20 every tmux session showed `Remote Control disconnected — Trusted devices now required — run /remote-control to start a new session`, and the status line showed `/rc failed`. Desktop-app sessions on the newest version stayed connected.
- **Cause:** the service began requiring trusted devices for Remote Control. Links created before that cannot be resumed; restarting with `--resume --remote-control` tries the old link and fails the same way.
- **Decision:** `reconnect` types `/remote-control` into each idle pane without a link. No restart is needed, and it worked even on v2.1.339. The link gets a new address, and other devices do not show the earlier messages of the conversation (the conversation itself is intact). After that, `restart` keeps the new link. One session (v2.1.347) answered `Remote Control disconnected — /login`; restarting it first, then `/remote-control`, fixed it.
- **Verified:** 2026-12-20, 14 sessions relinked in one pass.

### 13. `claude auth login` does not enroll a trusted device

- **Symptom:** a fresh login from the command line would not fix "this device is not enrolled".
- **Cause:** Claude Code's own messages say that enrollment happens through `/login` inside Claude Code, and that `claude auth login` does not enroll.
- **Decision:** `login` renews the login (useful because `/login` is not available over Remote Control), and tendr says that trusted-device enrollment needs `/login` inside a session on that computer.
- **Verified:** from the v2.1.352 binary's messages, 2026-12-20. On the test machine the device was already enrolled, so this path was not exercised.

### 14. `/restart` and `/login` are refused over Remote Control

- **Symptom:** "Can't restart while Remote Control is connected"; "/login isn't available over Remote Control".
- **Decision:** restart and login are done from outside the session (tmux), which is what `restart` and `login` do.
- **Verified:** v2.1.332, 2026-11-28.

---

## Desktop app sessions

### 15. The app's "stop" does not stop the process

- **Symptom:** a stopped desktop session still had its process and memory.
- **Cause:** the app's stop interrupts the current turn only; the session stays open and idle.
- **Decision:** `stop` waits until idle, checks background work, then sends SIGTERM to the session's pid. The process and its MCP servers exit within about 2 seconds.
- **Verified:** 2026-12-20.

### 16. A message brings a stopped desktop session back

- **Symptom:** none; this is the replacement for a restart.
- **Cause:** the app respawns a session's process when a message arrives for it (`send_message` from another desktop session).
- **Decision:** to restart a desktop session: `stop` it, then send it a message. To restart *itself*, a desktop session asks another desktop session to wait for its pid to disappear and then message it.
- **Verified:** 2026-12-20: a session idle since November and a session stopped seconds earlier both came back on the same conversation. A self-restart came back in about 25 seconds with the same Remote Control link (`remoteControlState: on`).
- **2026-12-22, tested once:** after SIGTERM the session showed as archived on claude.ai. A message sent there after unarchiving waited ("until this session reconnects") and did not start it in 45 seconds; `send_message` from another desktop session did, and the waiting message was then delivered. A phone message has been seen to wake a stopped session; how that one was stopped is not known. 0.9.9 and 0.9.10 restarted desktop sessions by having another session, or a helper, wake them. It worked, but it was too much machinery and too confusing, so 0.9.11 removed it: tendr does not restart desktop sessions. Since 0.9.12 the session forks itself instead. The first try on 0.9.12 did not fork: the session copied what it had done earlier in the same conversation, without opening the skill again, and saw the fork hint only in the `restart` refusal, after it had arranged the wake-up. So 0.9.13 puts the hint in `tendr where`. Asked again from the phone, the session forked and the fork had its own Remote Control link. The old session then ended itself with `stop self`, but the app's note that the fork's first turn had ended started it again about 20 seconds later: only archiving closes it for good.
- **2026-12-22, a started session that says nothing:** a session in `auto` mode sent a request to a stopped session in `bypassPermissions`. The app started it, logged `ended_by=stopped` and `CLI undelivered input … without running it`, and exactly five minutes later `CLI refused input`. 0.9.15 blamed an earlier quit of the app. Wrong: after a real quit, a message between other sessions started a stopped one and ran. Reproduced with two senders to the same running desktop session: from `bypassPermissions` it ran at once; from `auto` it was held, and Claude Code's notice says a Desktop session cannot ask, so the hold expires. Of 13 held messages in the log, the 11 whose receiver mode is logged all went to `bypassPermissions` sessions. tendr does not change modes or go around the hold: approving is the user's. The modes differ easily: the app lowers a session opened over Remote Control (`requested=bypassPermissions effective=acceptEdits clamp=remote_control_origin`), whatever the user's default is. So since 0.9.17 the skill says to message other sessions only when needed. What decides is not the exact mode but whether a session bypasses prompts (note 47).
- **2026-12-22, app opened from tmux:** `open -a Claude` in a tmux pane gave `TMUX`/`TMUX_PANE` to the app and all its sessions, and tendr listed them as tmux sessions in that pane. The process's own command line now decides first. Open the app with `env -i HOME="$HOME" open -a Claude` from a pane.

### 17. The desktop app updates itself, and Claude Code with it

- **Symptom:** desktop sessions were always on a recent version without anyone restarting them.
- **Cause:** the app keeps its own copy of Claude Code (sessions run with `CLAUDE_CODE_AUTOUPDATER_DISABLED_BY_HOST=1`), pinned per app release. When an app update is downloaded and every session is idle, it counts down, stops sessions and relaunches ("stealth update"). It waits again while a terminal command or tool helper runs, while a window is visible with recent input, while Remote Control is in use, or during a voice call. After the relaunch, sessions start again at their next message.
- **Decision:** tendr does not try to update desktop sessions; it reports that the app does it.
- **Verified:** app logs, three app updates in one week (Claude Code 2.1.347, 2.1.352, 2.1.353); each relaunch came about 10 minutes after the download.

### 18. What the app's own tools cannot do

- **Symptom:** relinking or clearing desktop sessions remotely was not possible.
- **Cause:** turning on Remote Control for a new link shows an approval box on the computer. Clearing works only on the session itself or on sessions it started, and not while a Remote Control client is attached.
- **Decision:** these stay with the person at the computer; tendr says so instead of trying.
- **Verified:** tool behaviour as documented by the app, 2026-12-20.

### 19. Desktop sessions and macOS permissions

- **Symptom:** a screenshot command failed in a desktop session and worked in tmux.
- **Cause:** processes take their privacy permissions from the app that started them. Desktop sessions had Accessibility and could drive System Events, but `screencapture` failed with `could not create image from display`, and macOS showed a permission prompt. In October the same sessions also lacked Accessibility.
- **Decision:** for screen capture from a desktop session, run the command inside an existing tmux server, or grant the permission at the computer.
- **Verified:** 2026-12-20.

---

## Cost of keeping sessions open

### 20. Idle sessions still use memory, much of it MCP servers

- **Symptom:** sixteen mostly idle sessions held about 8.3 GB on a 24 GB machine, with several GB of swap in use.
- **Cause:** each session keeps its conversation in memory (110–250 MB typical; one with a 490k-token context used about 1 GB) and starts its own copy of every MCP server (about 160–280 MB per session in this setup). One MCP server holding a model used 830 MB in a single session.
- **Decision:** `list --mem` shows process and MCP memory per session, so long-idle sessions can be closed or cleared knowingly. The desktop app can evict idle sessions under memory pressure; tmux sessions have no such mechanism.
- **Verified:** macOS `footprint`, 2026-12-20. Closing five idle sessions freed about 2 GB.

---

## Carrying a session over

### 21. `ps` mangles the command line of a session with a non-ASCII name

- **Symptom:** `ps -o command=` printed a session started as `claude --remote-control 날씨 봇 -n 날씨 봇` as `--remote-control M-mM^UM^X...`. Rebuilding the restart command from that would rename the session to garbage.
- **Cause:** `ps` escapes bytes outside its locale.
- **Decision:** read argv from the kernel (`sysctl KERN_PROCARGS2` on macOS, `/proc/<pid>/cmdline` on Linux). Split it with an explicit table: flags that decide *which* conversation runs (`--resume`, `--continue`, `--session-id`, `--fork-session`, `--name`, `--remote-control`) are rebuilt by tendr; flags that only mean something at the first start (`--worktree`, `--tmux`, `--print`, `--bg`, `--from-pr` …) are reported as not carried; settings (`--model`, `--permission-mode`, `--add-dir …`, `--mcp-config …`, `--dangerously-skip-permissions` …) are carried; anything else, and a positional startup prompt, is reported and not carried. Guessing an unknown flag's arity could swallow the next token; re-sending a startup prompt would repeat it.
- **Verified:** nine live sessions with Korean names read back exactly, 2026-12-20; unit tests cover the table.

### 22. A dead link can still look connected

- **Symptom:** a session's file still carried a `bridgeSessionId` minutes after its screen said `Remote Control disconnected — Trusted devices now required`; a list built only from the file called it connected.
- **Decision:** `status` also reads the pane for the disconnect line and names sessions whose link dropped, marking trusted-device drops. `reconnect` waits for the file to show a *new* link before it reports success. A link can also come back under the address it had (note 46); that counts only when the screen's last word is that Remote Control is active.
- **Verified:** 2026-12-20, one session that a file-only check reported as connected; `reconnect --all` gave it a new link.

### 23. A tmux name is also a prefix

- **Symptom:** with sessions `api` and `api-prod`, `tmux send-keys -t api …` hits `api`; once `api` is gone, the same command hits `api-prod`.
- **Decision:** every target that is a name is written `=name:` (exact). Panes are addressed by their `%id`, which is unique. Session lookup by part of a name is only allowed for the read-only `jobs`.
- **Verified:** tmux 3.6a, 2026-12-20.

### 24. What counts as background work

- **Symptom:** a background `node` build looked like an MCP server (also `node`) and was not reported; a Python MCP server looked like background work and blocked every restart.
- **Cause:** classifying children by program name.
- **Decision:** background Bash and Monitor always run as a shell child of the session (`zsh -c …`), MCP servers never do. A direct child that is a shell is background work; anything else is not.
- **Verified:** the child processes of eleven live sessions, 2026-12-20.

### 25. Waiting is a window for things to change

- **Decision:** right before any signal, tendr re-reads the session file and checks the start time still matches (the file is removed on exit, and a pid can be reused), re-checks background work, and refuses if no input box is visible (a dialog or menu is open: an empty-looking box would be a guess). If `claude` is the pane's own command, the pane is kept open with `remain-on-exit` and respawned instead of typed into.

### 26. A prompt on screen is not proof the restart worked

- **Symptom:** after SIGTERM the old session's last frame (with `bypass permissions on`) stays above the shell prompt, so "the prompt is visible" was true at once even when the relaunch failed. A failed restart was reported as done.
- **Decision:** a restart, `new` and `restore` count as done only when a **new session file** appears (same conversation id, new pid). Also: no `restart` into a pane in copy- or tree-mode (keys would drive the mode; digits switch clients in tree-mode), or into a pane whose process is not the session's parent; a session file whose pid now belongs to another process (start time differs from `startedAt`) is ignored.
- **Verified:** 2026-12-20, live: copy-mode refused, restart confirmed by the session file.

### 27. Which transcripts belong to this process

- **Symptom:** to find crons made before a `/clear`, the folder was scanned for recently used transcripts; one session picked up eleven, seven of them another session's, and a cron cancelled elsewhere looked alive.
- **Decision:** follow the `derived-from` line that `/clear` writes at the top of the new transcript (`{"type":"derived-from","sessions":[{"id":…,"via":"clear"}]}`), and only for transcripts touched since the process started.
- **Verified:** 2026-12-20, eleven sessions: each now reads only its own chain.

## Auto mode

### 28. What "safe to restart" means when nobody is watching

- **Model:** the desktop app's own idle install (field note 17): it waits for no turn, no terminal command, no recent input in a visible window, no Remote Control client.
- **Decision:** judged per session instead of "all idle", so one busy session does not block the rest. "Recent input" becomes: last used (turn end, or any write to the transcript, which a phone message also causes) at least 15 minutes ago, and no tmux client on its window or session active in that time. Also waited out: background work, a pending `/loop` wakeup, a cron due within 15 minutes or fired within the last hour (note 4; at most a sixth of its interval ahead and half of it back, or a session with an hourly cron would never be updated), unsent text, no visible input box, copy/tree mode. Right before the signal, the session file's `statusUpdatedAt` must still be the one the pass saw, so a message that arrived during the pass cancels the restart.
- **Verified:** unit tests for every reason; live with launchd, 2026-12-20.

### 29. Unattended means it must not make things worse

- **Decision:** after a new version, one session first (a canary); the rest follow only after it came back on that version. A restart that leaves no running session stops the pass and pauses auto mode for an hour; that session backs off 30 min → 1 h → 2 h → 4 h, then auto mode gives up on that version for it and `status` says so. A relaunch that comes back on the *old* version (the pane's shell found another `claude`) counts as a failure, so it cannot loop; relaunches use the full path of the `claude` tendr checked. Settings that cannot be read, or an unknown installed version, skip the pass instead of falling back to "no exclusions". The first pass after a gap (the Mac slept) only observes. State is saved after every session and keyed by the process (pid + start time), which survives `/clear`.
- **Verified:** live 2026-12-20: two stale sessions, the first restarted alone, the second on the next pass.

### 30. A timer that survives plugin updates

- **Symptom (anticipated):** a plugin update moves the script to a new versioned folder; a launchd job pointing at the old path breaks silently.
- **Decision:** launchd runs a stable entry file in `~/.claude/tendr/bin/`, which reads Claude Code's `installed_plugins.json` for the active tendr install every time (falling back to the path saved by `auto on` for a checkout) and is rewritten by each run if it changed. Under launchd nothing is printed: `auto.log` holds changes and actions only, the launchd output file only crashes (and is emptied past 1 MB). `status` warns when the last pass is older than two intervals.
- **Verified:** live 2026-12-20: quiet passes left `auto.log` unchanged and the launchd output file at 0 bytes.

### 31. A new shell can be asking a question

- **Symptom:** in a fresh tmux shell, oh-my-zsh asked `Would you like to update? [Y/n]`; the typed `claude …` command lost its first characters and failed.
- **Decision:** `new` and `restore` wait until the shell's screen stops changing, and stop with the question quoted if one is showing. Nobody's question is answered for them.
- **Verified:** 2026-12-20, live (the prompt was showing on this Mac at the time).

## herdr

### 32. Finding a session's herdr pane

- **Problem:** a Claude Code session running inside herdr (herdr.dev, a terminal workspace manager for coding agents) has no `tmux` field in its session file; it looked like a plain terminal session that nothing can drive.
- **Decision:** herdr injects `HERDR_PANE_ID`, `HERDR_SOCKET_PATH`, `HERDR_SESSION` and `HERDR_BIN_PATH` into each pane, so they are in the Claude process's environment. tendr reads that environment (`KERN_PROCARGS2` on macOS, `/proc/<pid>/environ` on Linux) and drives exactly that pane on exactly that server, with `HERDR_SOCKET_PATH` set for the herdr CLI: `pane read --source visible --ansi` (`recent-unwrapped` for more than one screen) (colour included, so the grey suggestion is still told apart from typed text), `pane send-text`, `pane send-keys enter|esc|ctrl+u`, `pane process-info` (the session's pid must be in the pane's foreground), `pane close`. Other herdr sessions of the user are never addressed. A tmux pane inside herdr, or herdr inside tmux, is caught by the ownership check: the pane's process must be the session's parent (tmux) or in its foreground (herdr).
- **Self-restart:** herdr has no detached pane to run a waiting worker in, so a non-tmux session's worker is a detached process (`start_new_session`) that outlives the session.
- **Verified:** herdr 0.9.5, macOS, 2026-12-20: classified, read, typed into, restarted 2.1.349 → 2.1.353 with the same conversation and link, auto-updated by the launchd job, self-restarted (5 s), closed.

### 33. The session file's `entrypoint` is inherited

- **Symptom:** a CLI session started in a herdr server, which had itself been launched from inside a desktop-app session, wrote `entrypoint: claude-desktop`.
- **Cause:** the value comes from `CLAUDE_CODE_ENTRYPOINT` in the environment, which children inherit.
- **Decision:** the kind is decided from the process: the `tmux` field, `HERDR_*` in its environment, and whether the binary is the desktop app's own copy (`…/Application Support/Claude/…`, `--args-from-env`). `entrypoint` is used only when the process cannot be read.
- **Verified:** 2026-12-20; unit tests cover the polluted case.

### 34. new and restore in herdr

- **Problem:** `new` and `restore` only typed into tmux, so a herdr-only user could not open or bring back sessions, although herdr can create panes.
- **Decision:** `herdr workspace create --cwd <folder> --label <name> --no-focus` in herdr's default session (or `TENDR_HERDR_SESSION`), found with `herdr session list --json` and started with `herdr --session <name> server` if it is not running; then the same shell-settle check and launch line as tmux, and the session file is matched by its `HERDR_PANE_ID` and socket. Not `herdr agent start --kind claude`: typing the launch line keeps one code path with tmux and every flag tendr carries.
- **Verified:** herdr 0.9.5, 2026-12-21: new → `/remote-control is active`, listed as `remote`; close, restore into herdr → same conversation and link; restart → same conversation and link.

### 35. Desktop variables inherited by a tmux or herdr server

- **Symptom:** a session tendr opened in herdr wrote `entrypoint: claude-desktop`, so `restore` refused it as a desktop conversation.
- **Cause:** the herdr server had been started from a desktop-app session and kept about 40 of its variables, among them `CLAUDE_CODE_ENTRYPOINT=claude-desktop`, `CLAUDE_CODE_DISABLE_CRON`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_HOST_SESSION_ID`. Every pane inherits them.
- **Decision:** every launch line goes through `scripts/claude-clean`, which, only when `CLAUDE_CODE_ENTRYPOINT=claude-desktop` or `CLAUDE_CODE_HOST_SESSION_ID` is set, unsets `CLAUDE*` (keeping `CLAUDE_CONFIG_DIR`), `ANTHROPIC_BASE_URL`, `AI_AGENT`, the two MCP connection variables and `__CFBundleIdentifier`, then execs claude. A plain shell is left alone. The other way round, a server that already runs does not have the caller's `CLAUDE_CONFIG_DIR`, so the launch line and the self-restart worker set it when tendr has it.
- **Verified:** 2026-12-21: the new herdr session wrote `entrypoint: cli` and its process had none of those variables.

### 36. Environment prefix on names

- **Decision (2026-12-21):** a session tendr opens starts its name with where it runs, `(tmux) ` / `(herdr) ` (`(app) ` for the desktop app, named by the skill's procedure), so the phone's session list tells them apart. 0.3.0 put it at the end (`-tmux`); it moved to the front the same day because the phone cuts long names off. `env_name` replaces an old prefix instead of adding a second one. It does not remove a 0.3.0 suffix: nothing tells one from a real name such as `mobile-app`, which was being cut.

### 37. Auto mode runs on an update, not on a timer

- **Problem:** a pass every 10 minutes is cheap (about 2 s, 0.1 s of CPU, no model call) but runs all day for an event that happens a few times a week.
- **Decision:** the launchd job uses `WatchPaths` on the `claude` on the PATH (the link the installer repoints), its folder and the native installer's `versions` folder, plus `RunAtLoad`. A pass that leaves sessions waiting for something that passes (idle, quiet, a cron, the pause after a failure) starts one detached follow-up in `every_min` minutes (one at a time, pid in `auto-followup.pid`, checked against its command line before it is trusted or killed); a session given up on or archived on the phone does not keep it going. A background pass does nothing once the job file is gone, so `auto off` also ends a follow-up it did not find. Linux cron cannot watch, so it stays on an interval.
- **Verified:** 2026-12-21 with a throwaway launchd job: loading ran it once, repointing the link ran it, 15 s of no change ran nothing, an unrelated file in the watched folder ran it (a cheap no-op pass for tendr).

### 38. `update`: one first, then the rest together

- **Problem:** restarting nine sessions one after another took about two minutes, and the order protected nothing: a session that did not come back did not stop the next one from being stopped.
- **Decision (2026-12-23):** one session goes first (an idle one; one that is left alone does not count). When it is back, the rest restart at the same time, at most 8. As soon as one was stopped and did not come back, no waiting one is started and this session is not restarted either. The parallel restarts hold the restart lock shared, so auto mode and a manual restart still never overlap with them.

### 39. macOS tests run on the author's Mac, not on every push

- **Problem:** GitHub's macOS runners were often not assigned within 15 minutes ("The job was not acquired by Runner of type hosted"), and each time the whole run was reported as failed with nothing wrong in the code.
- **Decision (2026-12-23):** a push tests Linux and Windows. macOS runs on GitHub only when started by hand (`gh workflow run test.yml`, `gh workflow run e2e.yml`). Before a release, run on the Mac: `uv run --no-project --python 3.8 python -m unittest discover -s tests`, the same with 3.12, and `python3 tests/e2e/run_e2e.py --in tmux --parent <a trusted folder>` (and `--in herdr`) when the scripts changed.

---

## What the skill text rests on

### 40. A session keeps the skill text it loaded

- **Symptom:** on 2026-12-21 a session that had loaded tendr 0.9.2 used `clear --then` to give a new session its first task, because `new --brief` did not exist in its text.
- **Decision:** the skill says how to compare the loaded version with `installed_plugins.json`, and to read the newer text under its `installPath` and go by that. The newer text is already on the disk, so nothing has to be updated or reloaded first; a desktop session used from the phone could not run `/reload-plugins` anyway (note 43). `tendr notice` does not help here: it prints the Claude Code version, not tendr's.

### 41. Names: which one is used, and what changes the phone's

- `restore` names a conversation by the name set by hand, else the desktop app's title for it, else Claude Code's automatic title, and puts the environment prefix in front. It types `/remote-control` if the link does not come up by itself.
- The phone lists the claude.ai Remote Control session, titled when its link was made. After a desktop session is restarted, Claude Code can replace that title with an automatic one made from the user's next message (2026-12-22, two sessions).
- The app's records name the conversation a row uses now (`cliSessionId`) and the ones it used before a `/clear` (`priorCliSessionIds`). Only the first would resume it, so only that one makes `restore` refuse.

### 42. Messaging other sessions

- **Decision:** opening, waking or finding a session is no reason to send it a message; when the user only asked to open one, the user writes the first message. The cause is note 16: a message between a session that bypasses permission prompts and one that does not is held and, in a desktop session, dropped; a session opened from the phone often does not bypass (2026-12-22). How the user can lift that: note 47.

### 43. What the app refuses over Remote Control

- `archive_session('self')`: "a Remote Control client". `set_remote_control(self, false)`: "started from your phone … To end it, end the session". So a desktop session ends itself with `stop self` (2026-12-21).
- `claude --desktop` with a prompt: "--desktop doesn't take a prompt yet"; without one it only opens an empty new-session view on the computer (2026-12-21).
- `/reload-plugins` is refused in desktop-app sessions only. In tmux and herdr sessions it works from the phone and when typed into the pane (2026-12-21).
- On 2026-12-21 the keychain login was emptied the moment the first `claude --desktop --resume` started. The cause was not isolated.

### 44. Rare procedures live in `references/`

- **Cause:** after a conversation is summarised, Claude Code puts back only the first 5,000 tokens of a skill. The text had grown to about 8,400, so everything after the first 5,000, the rules for desktop sessions among them, was past the cut.
- **Decision (2026-12-24):** `SKILL.md` stays under 5,000 tokens and keeps every rule Claude could break without noticing. Desktop-app procedures are in `references/desktop-app.md`, sign-in repairs in `references/sign-in.md`, options in `--help`, dates and causes here.

### 45. Archived on the phone means "I am done with it"

- **Cause:** archiving a tmux or herdr session on the phone or in the app cuts its link (code 4090) and leaves the process running. `claude --resume` links the conversation again even without `--remote-control` (v2.1.358, 2026-12-24, nine sessions), so every `update` put archived sessions back in the list.
- **Decision:** `update`, `reconnect --all` and auto mode leave them out; `close --archived` ends them. tendr reads Claude Code's records in the transcript: the notice may have scrolled off the screen, and the session file still showed the dead link right after archiving. By default it does not close them by itself: the phone's list gives no sign that work is still going on.
- **Decision (0.9.23):** `close --archived --auto 1` does. It is a launchd job of its own, every 5 minutes, because nothing on disk that `WatchPaths` could watch changes for an archived session alone. It judges with auto mode's checks, and any cron keeps a session open, since `/exit` would end it. A message from a person after the notice means the session is in use at the computer.

### 46. One conversation, one place

- **Symptom (2026-12-26, app and Claude Code 2.1.358):** a conversation archived in the desktop app was restored into tmux. It ran and had a link, but the app's list did not show it, and its link opened as archived. Unarchiving it there made the app start a second process on the same conversation.
- **Cause:** `claude --resume` takes the phone address from the transcript's last `bridge-session` record, and `/remote-control` typed after a drop does the same. The app still ties that address to its own row. `restore` looked only at rows that were not archived.
- **Decision:** `restore` removes the recorded address first when an app row, archived or not, uses the conversation now. The next start then gets a new one, which the app does not tie to the row (seen: `get_session` finds no row for it, and the list on claude.ai shows the session as connected). Other conversations keep their address.
- `restore --run <id>` ignores `--hours`: an id names one conversation, so its age does not matter.

### 47. Held messages: the user can lift the hold, tendr never does

- **Symptom (2026-12-29, app, Claude Code 2.1.358):** a message from a `bypassPermissions` session to an `auto` one was held. Matching the modes by hand does not last: the app lowers a session opened over Remote Control again.
- **Cause:** without a `crossSessionInbound` setting, Claude Code compares two classes, sessions that bypass permission prompts and all others ([documentation](https://code.claude.com/docs/en/cross-session-messaging)). `auto`, `acceptEdits` and `default` are one class.
- **Verified:** with `"crossSessionInbound": "accept"` in the user settings, messages between two running desktop sessions (`auto` and `bypassPermissions`) arrived both ways, without a restart. For tmux, herdr, Linux and other machines there is only the documentation.
- **Decision (0.9.25):** the setting lifts a safeguard, so no install, update, hook or Claude sets it. The hook explains the hold and has Claude ask once; the user runs `tendr inbound accept`. `inbound keep` records a no, which `inbound` shows. `inbound accept` refuses inside Claude Code (`CLAUDECODE` is set there).
- **Decision (0.9.26):** the hook names the cause and makes the offer only when both modes are known and in different classes and the setting has no value. Otherwise it still says the message was not run, without a cause: the log has only the mode a session started in, and only its last part is read. The offer mentions that a held message can still be delivered when the setting is turned on before it expires.
- `inbound accept` keeps a backup next to the settings file, writes through a symlink, and leaves a file it cannot parse alone. `inbound default` puts back the value `accept` replaced. A project's or local setting can only be stricter, and managed settings come first.

---

## Other things worth knowing

- **When the update-notice hook says nothing:** on Windows, in desktop-app sessions, and while auto mode is on.
- **What a running session picks up without a restart** (v2.1.332): hooks in `.claude/settings.json`, `CLAUDE.md` edits and skills are picked up on the next prompt. A new MCP server in `.mcp.json` is not (not even listed in `/mcp`), and neither is a new Claude Code version. `status` flags sessions whose `.mcp.json` changed after they started; user-scope servers added with `claude mcp add` cannot be told apart this way.
- **After a reboot**, tmux-continuum may bring back empty shells in the right folders. `restore` reuses those panes. Restoring 18 sessions took 3 min 36 s (about 14 s each, 2026-12-02). A resumed session can restart the heavy job it was running; watch memory for the first minutes.
- **Untitled sessions** can only be matched by time in `restore`; tendr says so.
- **Test in a folder under your home directory**, not `/private/tmp`: a project `CLAUDE.md` there was never loaded.
