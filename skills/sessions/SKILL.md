---
name: sessions
description: >-
  Manage the Claude Code sessions running on this computer (tmux, herdr, the Claude desktop app, a plain terminal): list them with memory, safely restart the ones on an old version, bring back dropped Remote Control links, clear, start, stop, close, restore after a reboot, and name them so the phone shows where each runs. Read it BEFORE opening a session in another folder while the user works from the phone (the app refuses that), before renaming a session with the app's own tools, and before a desktop session ends or archives itself. Use it whenever the user talks about sessions: "which sessions are running", "update the sessions", "remote control dropped", "open a new session", "close it", "/clear that one", "after reboot", "rename the session", "the phone shows the old name", "login expired", "fork another session", "move it into the app", or Korean "세션", "포크", "앱으로 옮겨", "사이드바", "껐다 켜", "재시작", "업데이트 반영", "원격 끊겼", "세션 열어", "세션 닫아", "되살려", "세션 이름 바꿔", "접두사", "휴대폰 목록", "로그인 만료", "너 자체를 보관해", "tendr", "텐더".
---

# tendr: sessions

Run `tendr <command>` if `command -v tendr` finds it, else `python3 <base directory>/scripts/tendr.py <command>`. The base directory is the path printed as "Base directory for this skill" when this skill loads; do not hunt for the cache folder. `shim` puts a `tendr` in `~/.local/bin` that always runs the newest installed version. Output is English; tell the user in their language. Every option: `tendr <command> --help`.

- `<s>` below is an exact name, tmux session name, pid, session-id prefix (4+ characters), or `self`.
- **This text can be stale.** A session keeps the text of the tendr version it loaded (shown in the base directory path). If `~/.claude/plugins/installed_plugins.json` names a newer one, go by the `SKILL.md` in `skills/sessions` under its `installPath`, with that folder as the base directory: otherwise newer commands are missing and older ones misused.
- **Windows is not supported yet:** every command but `where` refuses to run. Say so; do not try workarounds.

## Where does each session run?

Run `tendr where` (this session) and `tendr list` (all of them) first. What you may do depends on the kind:

| kind | a new Claude Code version | Remote Control link dropped | typing into it from outside |
|---|---|---|---|
| `tmux` / `herdr` | the running process keeps the old one until restarted: `tendr update` / `tendr restart` | `tendr reconnect` | yes (tmux `send-keys`, herdr `pane send-text`) |
| `desktop` (the Claude app holds it) | the app updates itself when every session is idle, and a stopped session starts on the new version with its next message (one the user stopped wakes only when the user writes to it) | turn it on in the app; a **new** link needs someone at the computer to approve it | no (use the app's session tools) |
| `terminal` (its window holds it) | restart by hand | `/remote-control` by hand | no |

## Request → command

| the user wants | do |
|---|---|
| which sessions run, memory | `tendr list [--mem]`. The app keeps at most 8 running; the ones it stopped are only in its own `list_sessions` |
| a check of everything | `tendr status`: login, old versions, dropped links, `.mcp.json` changed after start, names to fix and how |
| what would be lost | `tendr jobs <s>`: crons, `/loop` wakeup, background shells, agents, workflows |
| the new version everywhere | `tendr update` |
| one session restarted | `tendr restart <s>` (tmux/herdr only; this session: "This session itself" below) |
| a dropped link back | `tendr reconnect <s>` or `--all` |
| a new session | `tendr new <folder> <name> [--brief FILE]` |
| a conversation wiped | `tendr clear <s> [--then "first message"]` (tmux/herdr only) |
| a tmux/herdr session closed | `tendr close <s>` shows what ends with it, `--yes` closes it. It types `/exit`, so its crons end too; `--kill` also closes the pane (the tmux session too if that was its only pane). `--archived` instead of `<s>`: all the user archived on the phone; `--auto 1`: by itself from now on (`0`, the default: not) |
| a desktop/terminal process ended | `tendr stop <s>` shows what dies with it, `--yes` ends it (SIGTERM, when idle). A desktop session comes back on its next message |
| sessions back after a reboot, or an older one | `tendr restore`, then `tendr restore --run <id> ...` |
| updates without being asked | `tendr auto on` |
| anything else with a **desktop** session: open, wake, `/clear`, stop only its current turn, move into the app, model or mode, a row in the sidebar, a screen capture, fork (message it to fork itself); or only asks about it | read [references/desktop-app.md](references/desktop-app.md) before you act or answer: the app refuses some of this, and the order of steps matters |
| help because tmux says "not signed in" after a sign-in, or Remote Control asks for a trusted device | read [references/sign-in.md](references/sign-in.md) first |

**`update`** restarts every idle tmux/herdr session on an old version: one first, the rest together once it came back (if one does not come back, no more are stopped), this session last. It leaves out sessions that are busy, hold unsent text or run background work, and says why. Also those **archived on the phone**: that only cuts the link; a restart would put them back in the list. Name them and offer `tendr close --archived`. For more than one session use it instead of one `restart` after another. Run it with `run_in_background` and read its output once at the end, not through a Monitor.

**`restart`** waits for idle, refuses if background work would die, and comes back in the same pane with the same conversation, name, link and launch flags.

**When the user did not ask about versions:** a hook tells you once per version that this tmux/herdr session is behind (without the hook, a manual install, go by `list` or `status`). After answering, offer: restart this session, every idle one (`update`), later (`notice --later`: this version is not brought up again), or from now on automatically (`auto on`; then say they will not be asked again).

**`new`** turns Remote Control on, checks the link and prints it: give it to the user.
- Only asked to open a session: no `--brief`; the user writes the first message. With a task: write it to a file and pass `--brief` (tendr has the new session read it and checks that this was sent); never paste a long brief through `send-keys`.
- In a turn that came over Remote Control, the app's `start_session` refuses another folder. Use `tendr new` there; without tmux and herdr it says what is left to do.

**`clear`** is only for a conversation the user wants wiped; `--then` types the first message after that. Without a wipe it is not a way to send text: a new session gets its first task with `new --brief`, a running one gets a message with `SendMessage(to=<its name>)`.

**`reconnect`** types `/remote-control` and waits for the link, without a restart. A named session is linked even if it never had a link; `--all` takes only those that lost theirs. A session that answers with `/login` is restarted instead (`--no-restart` prevents that). On a new address the phone shows no earlier messages; tell the user the conversation is intact.

**`restore`** resumes conversations in tmux or herdr and prints the phone links. It refuses one that a desktop-app row uses now: a message there wakes it. `--force` resumes it anyway: archive the row it names, or a message there starts a second process on the same conversation. One from the app's archive gets a new phone address; unarchiving its row starts a second process too. To have it in the app, only `unarchive_session` it.

**`auto`** (macOS) restarts stale tmux/herdr sessions by itself after a Claude Code update, when it is safe. Ask the user before turning it on; `--only <name>` tries it on one session first. `auto status` says why one has not updated yet; `auto exclude <name>` is for a session never to be restarted. If it paused because a session did not come back, look at that pane before turning anything else on.

## Before you stop a session or type into one

- **Show before you stop anything.** Without `--yes`, `close` and `stop` only print what dies with the session. If a cron or background job matters, say so before you go on. `restart` refuses when background work would die; `--force` on `restart` or `stop` kills it: only when the user said that is fine.
- **Busy sessions are never touched.** The tool waits for idle (6 s in a row) and gives up after `--wait`; tell the user what was skipped and why. Do not loop it for more than a few minutes in the foreground: the user's messages queue behind your turn.
- **Unsent text is the user's.** Never send or clear what an input box holds. `tendr` checks this itself; before your own `send-keys`, look at the pane (`tmux capture-pane -ep`). Grey suggestion text does not count. If no input box is visible (a dialog or menu is open), leave the session alone.
- **Message another session only when it is really needed:** the user asked for that session to do it, or only it can (its running work, something only its conversation knows). Otherwise do the work here; to learn what it did, read its transcript. Opening, waking or finding a session is no reason to message it.
- **A message is held when only one of the two sessions bypasses permission prompts** (`auto`, `acceptEdits` and `default` reach each other). A desktop session cannot ask, so it expires; sending again does not help. Do not change modes yourself: give the user that session's name and one line to paste there. A session opened from the phone may not bypass even if the user's default does. The user can lift this for good with `tendr inbound accept`: run `tendr inbound` first; unless it says they declined, ask once, say what it lifts and let them run it in their own terminal, never you. If they say no: `tendr inbound keep`.
- **Tidy up desktop sessions with `archive_session`** (can be restored). **Never the sidebar's Delete:** it removes the transcript (`.jsonl`) for good.
- **Signing in:** by default do not type a sign-in code or password for the user; if the user's own instructions (their CLAUDE.md, or what they say now) allow it, follow those. When `status` says not signed in, the user runs `claude auth login` in a plain terminal (not one inside the desktop app); tmux, herdr and plain terminals share that login.

## This session itself

- **Restart, tmux/herdr** (`restart self`, or `update`; `clear self` works the same way): a worker outside the session waits for this turn to end. Call it, then end your reply right away. The log path is printed.
- **Restart, desktop ("restart yourself"):** it cannot start itself again, so fork it, without asking first: `start_session` with `context: "fork"`, `initiation: "user_asked"`, this session's title, and a prompt that says it continues this session and lists the crons and background work to set up again (`tendr jobs self`). Then one line to the user: "I opened a copy that remembers the whole conversation; go on there and archive this one. On the phone the new one does not show the earlier messages; they stay readable in this one." Say it, do not ask about it: nothing is lost. Do not stop this session or ask another one to wake it, even if this conversation did that before. If the fork is refused, say why in one line. Claude Code updates need no restart here (the app applies them).
- **End, tmux/herdr:** not possible from inside; `close self` and `stop self` both refuse. The user types `/exit` in it, or runs `tendr close <s> --yes` from another session or terminal.
- **End or archive, desktop:** over Remote Control the app refuses `archive_session('self')` and `set_remote_control(self, false)`. Run `tendr stop self`; if a cron it shows matters, ask first. Then `tendr stop self --yes`, and end your reply: the session and its link end after this turn. It stays in the sidebar as stopped (a message wakes it); archiving it is the user's click.

## Session names (every time you open or rename one)

Every name starts with where the session runs, `(tmux) `, `(herdr) ` or `(app) `, because a phone's list cuts long names. With `TENDR_NAME_PREFIX=0` leave the prefix out; the rest still holds. Take the kind from `tendr list`, not from the session file's `entrypoint`, which a child inherits. `tendr new` and `restore` name their sessions themselves, on the phone too, unless they say otherwise.

**A name lives in up to two places. Rename every place that exists:**
1. **The session itself.** Desktop: `start_session` with a title starting `(app) `, or the app's `set_session_title`. tmux/herdr: type `/rename (tmux) ...` in its pane, only when it is idle and its input box is empty. Terminal: the user types `/rename`.
2. **The phone, if the session has a link** (`remote` in `tendr list`; its id is `bridgeSessionId` in `~/.claude/sessions/<pid>.json`). Renaming the session does **not** reach it, and after a desktop session is restarted an automatic title can replace the phone's. Rename that `session_...` id too, with the remote-sessions tools (the `set_session_title` / `list_sessions` that take `session_...` ids; their list, mine and not archived, is exactly what the phone shows). Without them, click the title at `https://claude.ai/code/<session_...>` in a signed-in browser, or tell the user to rename it in the phone's list.

Then run `tendr status`: it lists names without the prefix and names the phone shows differently, each with the fix. In a desktop session a hook reports a changed phone name once: put it back as it says.

## When a command stops or reports

- **Folder-trust prompt:** the first `new` in a folder stops there (with a second prompt if CLAUDE.md imports files outside the folder). The user answers it in the pane: `tmux attach -t <tmux name>` (by default the folder's name, as printed), or open herdr.
- **A new shell that asks something** (oh-my-zsh's `Would you like to update? [Y/n]`): `new` and `restore` stop and quote it. Tell the user; do not answer it.
- **Crons after a restart** carry over under the same ids. With `--verify` (or when a wakeup or background job existed) the tool asks the restarted session to check CronList and re-create only what is missing, and reports `crons alive: n/n`.

## Gotchas

- **A recurring cron can skip today's run** if its session was restarted between the cron's minute and its actual (delayed) run. If CronList shows the next run tomorrow and today's real time has not passed, do that run's work once by hand.
- **The app stops idle sessions** (to install an update, or when more than 8 run). Meanwhile their crons do not fire and their background work is gone; tendr cannot prevent this. A job that must run on time belongs in the app's scheduled tasks or the OS scheduler.
- **tmux-continuum** (`@continuum-restore on`) recreates the last saved sessions after a reboot as empty shells. If one had been closed on purpose, close its shell and save the layout again (`~/.tmux/plugins/tmux-resurrect/scripts/save.sh quiet`).
- **`/model` and `/effort`: type them with an argument** (`/effort medium`). Without one they open a picker, and the second Enter saves the current value. They also overwrite the global default in `~/.claude/settings.json`.

## What applies without a restart

| changed | applies |
|---|---|
| hooks, CLAUDE.md | with the next message (also after `/clear`) |
| a skill's SKILL.md, a newly installed plugin's skills | at once; `/reload-skills` if it does not show |
| a plugin's hooks and MCP servers | after `/reload-plugins` or a restart. Over Remote Control only desktop sessions refuse it: fork this session (above). `/reload-skills` works everywhere. Both only re-read what is installed; tendr itself: `claude plugin marketplace update clauder`, then `claude plugin update tendr@clauder` |
| MCP servers added or changed | after a restart: `tendr restart`; another desktop session: `tendr stop`, it loads them with its next message; this one: "This session itself" above |

Design notes and the evidence behind each rule: `docs/DESIGN.md` in the plugin.
