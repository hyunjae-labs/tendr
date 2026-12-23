---
name: sessions
description: Manage the Claude Code sessions running on this computer, wherever they run (tmux, herdr, the Claude desktop app, a plain terminal) — list them with memory, find which run an old version and restart them safely (same conversation, Remote Control link, name and launch flags; session crons carried over), bring back dropped Remote Control links, clear, start, stop, close, restore after a reboot (in tmux or herdr), and name sessions so the phone shows where each runs. Read it BEFORE opening a session in another folder while the user works from the phone (the app refuses that over Remote Control; tendr opens it properly), and before a desktop session ends or archives itself. Use it whenever the user talks about their sessions: "which sessions are running", "restart / update the sessions", "remote control dropped", "open a new session", "close it", "/clear that one", "after reboot", "rename the session", "the phone shows the old name", "login expired", "fork another session", "move it into the app", "open a session in that folder", "end / archive yourself", or Korean "세션", "포크", "앱으로 옮겨", "사이드바", "껐다 켜", "재시작", "업데이트 반영", "원격 끊겼", "세션 열어", "세션 닫아", "되살려", "이름 바꿔", "세션 이름", "접두사", "휴대폰 목록", "로그인 만료", "그 폴더에서 세션 열어", "너 자체를 보관해", "tendr", "텐더".
---

# tendr: sessions

Tool: `tendr <command>` if `command -v tendr` finds it, else `python3 <this skill's base directory>/scripts/tendr.py <command>`, where the base directory is the path printed as "Base directory for this skill" when this skill loads (do not hunt for the plugin's cache folder). `python3 <that path>/scripts/tendr.py shim` puts a `tendr` command in `~/.local/bin` that always runs the newest installed version. Output is English; tell the user in their language.

**Windows is not supported yet:** every command but `where` refuses to run there (an empty list would read as "all fine"), and the update-notice hook stays silent. Say so instead of trying workarounds.

## First: where does each session run?

Run `tendr where` once (this session) and `tendr list` (all of them). Every session is one of four kinds, and what you may do depends on the kind:

| kind | who holds the process | a new Claude Code version | Remote Control link dropped | other sessions can type into it |
|---|---|---|---|---|
| `tmux` / `herdr` | the tmux or herdr server (a herdr session's pane and server come from the process's own `HERDR_*` environment) | installed on disk, but the running process keeps the old one until restarted → `tendr update` / `tendr restart` | `tendr reconnect` (types `/remote-control`) | yes (tmux `send-keys`, herdr `pane send-text`) |
| `desktop` | the Claude desktop app | the app updates itself when every session is idle, and a stopped session starts on the new version with its next message | turn it on in the app; a **new** link asks for approval on the computer | no (use the app's session tools) |
| `terminal` | its terminal window | restart by hand | `/remote-control` by hand | no |

## Commands

| command | what it does |
|---|---|
| `tendr where` | kind of this session and what works here |
| `tendr list [--mem]` | every running session (the app keeps at most 8 running; the ones it stopped are only in its `list_sessions`): kind, idle/busy, folder, id, remote, version (OLD if behind), memory incl. its MCP servers |
| `tendr status` | not signed in / login expiry, sessions on an old version, dropped remote links, `.mcp.json` changed after start, and names without their environment prefix with how to fix each (app id and phone id included) |
| `tendr notice [--later]` | what the update-notice hook would say in this session; `--later`: do not ask about the installed version again |
| `tendr jobs <s> [--full]` | what dies or carries over if it stops: crons, `/loop` wakeup, background shells/agents/workflows |
| `tendr restart <s> [--wait N] [--force] [--verify]` | tmux and herdr only. Waits for idle, refuses if background work would die, SIGTERM, `--resume` in the same pane with the same name, link and launch flags |
| `tendr update [--dry-run]` | restarts every idle tmux/herdr session on an old version: one first, then the rest at the same time once it came back (if one does not come back, no more are stopped); this session last |
| `tendr reconnect <s> \| --all` | tmux/herdr sessions without a working Remote Control link: types `/remote-control` and waits for the link. A named session is relinked whenever it has no link (also one started without); `--all` only those that had one and lost it |
| `tendr clear <s> [--then TEXT]` | `/clear` a tmux/herdr session (this one after the turn ends), then optionally a first message. Only for wiping a conversation the user wants wiped: to give a **new** session its first task use `new --brief`, and to send a running session a message use `SendMessage(to=<its name>)`; `clear --then` is not a way to send text |
| `tendr new <folder> <name> [--in tmux\|herdr] [--tmux T] [--no-rc] [--skip-permissions] [--brief FILE]` | new tmux session or herdr workspace with Remote Control and a name starting with `(tmux)` / `(herdr)`; checks the link is up and prints the phone link. `--brief`: once it is up, types one line asking it to read FILE and checks it was submitted (write the brief to a file; never paste a long brief through send-keys). With neither tmux nor herdr it prints the one fallback (below) |
| `tendr close <s> --yes [--kill]` | tmux/herdr: `/exit` (ends its crons too); `--kill` also closes its pane (the tmux session too if that was its only pane) |
| `tendr stop <s> --yes` | desktop/terminal: SIGTERM when idle. A desktop session comes back on its next message. `stop self --yes` in a desktop session: ends this session right after the current turn (see "end or archive itself" below) |
| `tendr restore [--hours H] [--run ID ...] [--in tmux\|herdr]` | after a reboot: recent sessions not running; `--run` resumes them in tmux or herdr under their name (set by hand, else the desktop app's title for it, else Claude Code's automatic title; the environment prefix is put in front), brings Remote Control up (typing `/remote-control` if needed) and prints the phone link. A conversation a desktop-app row uses now (its `cliSessionId` in the app's records) is refused: wake it with `send_message`; with `--force` tendr names that row: archive it, or a message there starts a second process on the same conversation. A row that only used it before a `/clear` (`priorCliSessionIds`) does not hold it: tendr resumes it without `--force` and says to leave that row alone (archiving it would end the session using it now) |
| `tendr shim [--dir D]` | writes a `tendr` command (default `~/.local/bin/tendr`) that runs the newest installed tendr |
| `tendr auto on [--every M] [--quiet M] [--only a,b] [--no-reconnect]` / `off` / `status` / `run --dry-run` / `exclude <name>` / `include <name>` | auto mode (macOS): a launchd job watching the `claude` executable restarts stale tmux/herdr sessions by itself when Claude Code is updated and it is safe, like the desktop app (see below) |

`<s>` is an exact name, tmux session name, pid, session-id prefix (4+ characters), or `self`. Part of a name works only for `jobs`, so `close api` can never hit `api-prod`. If two match, the tool stops and lists them.

## How to work

- **Update notice.** The plugin's UserPromptSubmit hook (`hooks/hooks.json` → `scripts/tendr_notice.py`) compares this session's version with the installed one on every prompt (0.05 s, prints nothing when equal). When this tmux/herdr session is older, it tells you once per version to offer, after answering: (1) restart this session, (2) every idle one (`update`), (3) later (`notice --later`), (4) from now on automatically (`auto on`; then say they will not be asked again). Silent for desktop-app sessions and while auto mode is on. Without the hook (a manual install), do the same whenever `list` or `status` shows sessions on an old version.
- **This text can be stale.** A session keeps the skill text of the tendr version it loaded; after tendr is updated, a long-running session still reads the old one (the "Base directory for this skill" path shows the version). If that version is older than `tendr notice` or `~/.claude/plugins/installed_plugins.json` says, first bring the install up to date (`claude plugin marketplace update clauder`, then `claude plugin update tendr@clauder`: reloading only re-reads what is installed), then run `/reload-plugins` (or `/reload-skills`) before acting, or a newer command such as `new --brief` will be missing and an older one will be misused (2026-12-21: a session on 0.9.2 text used `clear --then` to brief a new session).
- **Show before you stop anything.** `restart`, `close` and `stop` print what dies with the session. If a cron or background job matters, say so before acting.
- **Message another session only when it is really needed:** the user asked for that session to do it, or only it can (its running work, something only its conversation knows). Otherwise do the work here; to learn what it did, read its transcript. Opening, waking or finding a session is no reason to message it: when the user only asked to open one, run `tendr new` without `--brief` and let the user write the first message (2026-12-23). When a message is needed and the two permission modes differ, it will not be run: give the user that session's name and one line to paste there instead. A session opened from the phone starts in a lower mode than the user's default (2026-12-22).
- **Busy sessions are never touched.** The tool waits for idle (6 s in a row) and gives up after `--wait`. Do not loop it for more than a few minutes in the foreground: the user's messages queue behind your turn.
- **Unsent text is the user's.** If the input box holds typed text, the tool stops and shows it. Never send or clear it. (Grey suggestion text is recognised and ignored.) If no input box is visible at all (a dialog or menu is open), the tool also leaves the session alone.
- **Restarting this session:** `tendr restart self` (or `tendr update`) starts a worker outside this session (its own tmux session, or a detached process for herdr) that waits for this turn to end. Call it, then end your reply right away. The log path is printed.
- **Many sessions:** run `tendr update` with `run_in_background`; read its output once when it finishes. Do not stream it through a Monitor.
- **After `update`/`restart` with crons:** crons carry over under the same ids. With `--verify` (or when a wakeup or background job existed) the tool asks the restarted session to check CronList and re-create only what is missing, and reports `crons alive: n/n`.
- **A recurring cron can skip today's run** if the session was restarted between the cron's minute and its actual (delayed) run. If CronList shows the next run tomorrow and today's real time has not passed, do that run's work once by hand.
- **tmux remembers old layouts:** with tmux-continuum (`@continuum-restore on`), the first tmux start after a reboot recreates the last saved sessions as empty shells (their commands do not run). A session that was closed on purpose can come back as an empty shell: close it and save the layout again (`~/.tmux/plugins/tmux-resurrect/scripts/save.sh quiet`).
- **A new shell that asks something** (oh-my-zsh's `Would you like to update? [Y/n]`): `tendr new`/`tendr restore` stop and quote it instead of typing over it. Tell the user; do not answer it for them.
- **New folder:** the first `tendr new` in a folder stops at Claude Code's folder-trust prompt (and a second one if CLAUDE.md imports files outside the folder). The tool reports it; the user answers it in the pane (`tmux attach -t <name>`, or open herdr).
- **Remote links after 2026-12 (trusted devices):** links made before trusted devices can't be reused. `tendr reconnect --all` makes new ones without a restart; after that, restarts keep the new link. The phone gets a new address and shows no earlier messages; the conversation itself is intact. `claude auth login` does not enroll the computer as a trusted device; `/login` inside a session does.

## Auto mode

- `tendr auto on` turns it on; ask the user before turning it on (it will restart their idle stale sessions within the next passes). `--only <name>` tries it on one session first.
- `tendr auto status` answers "is it on / what is it doing / why hasn't X updated": the last pass, and for each stale session what it waits for right now (working, used N min ago, unsent text, background work, a wakeup, a cron due soon or just run, attached and active, backoff, given up).
- A session the user never wants restarted: `tendr auto exclude <name>`.
- After a new version, one session goes first; the rest follow on later passes. If a session does not come back, auto mode pauses an hour and `status` shows it; look at that pane before turning anything else on.
- `auto.log` in `~/.claude/tendr/` records only changes and actions. `auto.launchd.log` holds only crashes.

## Session names (do this every time you open or rename one)

Every session name starts with where it runs: `(tmux) `, `(herdr) `, `(app) ` for the desktop app, so a phone's session list (which cuts long names) still shows it. A user who does not want this sets `TENDR_NAME_PREFIX=0`; then tendr adds no prefix and `status` does not ask for one, and you skip this section.
- `tendr new` / `restore` name tmux and herdr sessions themselves, and the phone gets that name from the start.
- **Tell the environment from `tendr list`'s kind column**, not from the session file's `entrypoint`, which a child inherits (a session started in a herdr pane wrote `claude-desktop`).
- **A name lives in up to two places.** Rename every place that exists:
  1. **The session itself.** Desktop app: `start_session` with a title starting `(app) `, or the app's `set_session_title` after (only in the desktop app, where those session tools exist). tmux / herdr: type `/rename (tmux) ...` in its pane, only when it is idle and its input box is empty. Plain terminal: the user types `/rename` there.
  2. **The phone (Remote Control), only if the session has a link** (`bridgeSessionId` in `~/.claude/sessions/<pid>.json`). Renaming the session does **not** reach it: the phone lists the claude.ai Remote Control session, titled when its link was made. After a desktop session is restarted, Claude Code can replace that title with an automatic one made from the user's next message (2026-12-22). If you have the remote-sessions tools (`set_session_title` / `list_sessions` that take `session_...` ids), rename that id; their `list_sessions` (mine, not archived) is exactly what the phone shows, and its titles can differ from the app's. Without those tools, click the title at `https://claude.ai/code/<session_...>` in a signed-in browser, or tell the user to rename it in the phone's list.
- `tendr status` lists running sessions whose name lacks the prefix, with the session id, the phone id and the fix. It also lists sessions the phone shows under another name. Run it after opening or renaming sessions. In a desktop session, tendr's prompt hook reports such a name once by itself: put it back as it says.

## Not tendr commands on purpose

Claude does these right without a script, or a script could not do them. Do them as written:
- **Signing in:** by default Claude does not type a sign-in code or password for the user; if the user's own instructions (their CLAUDE.md, or what they say now) allow it, follow those. When `tendr status` says not signed in, the user runs `claude auth login` in a plain terminal (not one inside the desktop app); tmux, herdr and plain terminals share that login.
- **Signed in but tmux still says not signed in (macOS):** the new login went to `~/.claude/.credentials.json` while the keychain item `Claude Code-credentials` holds an emptied `claudeAiOauth`, which the CLI reads first. Back up the keychain value (`security find-generic-password -s "Claude Code-credentials" -w`), put the file's `claudeAiOauth` into that JSON (keep the other keys, such as `mcpOAuth`), write it with `security add-generic-password -U -a "$USER" -s "Claude Code-credentials" -w '<json>'`, then check `claude auth status` from a tmux shell.
- **Desktop open, model, effort, permission mode, archive, sidebar:** the app's own session tools. Fork works only on the calling session itself: ask the original session to fork itself.
- **Seeing every desktop session:** `tendr list` shows running processes; the app keeps at most 8 running, so stopped ones are only in the app's `list_sessions`.

## Desktop app sessions

Each desktop session is a `claude` process started by Claude.app (`entrypoint: claude-desktop` in `~/.claude/sessions/<pid>.json`, app id `local_<id>`). The app's session tools manage them; tendr adds what they lack. Talk between desktop sessions with `SendMessage(to=local_…)` / `send_message`.

**What the app blocks, and what to do instead** (the app's tools are built for a person managing their own sessions):

| task | with the app's tools | instead |
|---|---|---|
| new session in another folder | works from the computer; **refused in a turn that came over Remote Control** (the refusal does not mention tendr; tendr's hook adds the next step to it) | 1. `tendr new <folder> <name>` in tmux or herdr; `--brief <file>` only when the user gave it a task. 2. Neither installed: open it in the calling session's folder and make the brief's first line "work in <folder> by absolute paths; read <folder>/CLAUDE.md and the project memory first", and tell the user in one line that this is the only way left and what it loses (that folder's CLAUDE.md and memory do not load by themselves). 3. `claude --desktop` does not work remotely: it only opens an empty new-session view on the computer (prompt refused: "--desktop doesn't take a prompt yet"), 2026-12-21. 4. `change_directory` inside the new session was not tested: do not offer it as working |
| fork another session | refused (`start_session` forks only the calling session) | ask the original session to fork itself (below) |
| wake a session the user stopped | refused ("stays stopped until the user sends it a message") | tell the user to write one line to it in the sidebar, or `tendr restore --run <id>` into tmux/herdr (`--force` for a desktop conversation: never while the app might wake it too) |
| `/clear` another session | only itself or sessions it started, and not while Remote Control is on | `tendr clear` if it runs in tmux/herdr; otherwise the user types `/clear` there |
| end or archive itself | over Remote Control `archive_session('self')` is refused ("a Remote Control client") and so is `set_remote_control(self, false)` ("started from your phone … To end it, end the session") | `tendr stop self --yes`, then end your reply: the session ends after this turn and its link with it. It stays in the sidebar as stopped (a message wakes it); archiving it is the user's click in the sidebar. tmux/herdr sessions: `tendr close` |
| 9 or more sessions running | the app keeps 8 and stops idle ones | tmux/herdr sessions have no limit |

**Task → tool**

| task | how |
|---|---|
| list | `list_sessions` (stopped ones too: `live: false`), details `get_session`; memory `tendr list --mem` |
| new session | `start_session` (cwd; title `(app) …`, then the phone name: "Session names"). New sessions join Remote Control by themselves when the app's setting is on; check model and permission mode with `get_session` |
| stop only the current turn | `stop_session` (the process stays) |
| end the process | `tendr stop <s> --yes` (checks idle and background work, then SIGTERM) |
| revive | `send_message`: same conversation, current version, same Remote Control link; only for a process ended by SIGTERM, not one the user stopped. **Both sessions must be in the same permission mode.** Otherwise the message is held, a desktop-app session cannot ask its user to approve, and it expires after five minutes: the session runs but says nothing. Sending again does not help, and do not change modes yourself: tell the user to write to that session directly or to set both to the same mode |
| restart this session ("restart yourself") | it cannot start itself again, so fork it, without asking first: `start_session` with `context: "fork"`, `initiation: "user_asked"`, this session's title, and a prompt that says it continues this session and lists the crons and background work to set up again (`tendr jobs self`). Then one line to the user: "I opened a copy that remembers the whole conversation; go on there and archive this one. On the phone the new one does not show the earlier messages; they stay readable in this one." Say it, do not ask about it: nothing is lost. Do not stop this session or ask another one to wake it, even if this conversation did that before (0.9.10 and older). If the fork is refused, say why in one line. No restart is needed for Claude Code updates (the app applies them) |
| model, effort | `set_session_model`, `set_session_effort`; the app does not follow a folder's `.claude/settings.local.json` model or effortLevel |
| permission mode | `set_session_permission_mode` |
| Remote Control | usually on after one turn; else `set_remote_control` true |
| tidy up | `archive_session` (can be restored). **Never the sidebar's Delete**: it removes the transcript (`.jsonl`) for good, although the app's log first says "Archived session"; `<id>.desktop-released.json` next to the transcript says `"reason": "delete"` afterwards |
| rename | both the app and the phone: "Session names" |

**Fork another session.** First choice: `send_message` to the original session asking it to fork itself with `start_session` (context fork, title `(app) … (fork)`), then fix the fork's phone name. The app then makes a proper new session with its own Remote Control id. Fallback, only when the original is stopped and does not run messages: `python3 <this skill's base directory>/scripts/fork_session.py copy <local_id>` (copies the transcript under a new id and drops `bridgeSessionId`; check `bridge_left=0`), then `fork_session.py open <new_id>` (`claude --desktop --resume`, needs the CLI signed in), then set title, permission mode and effort like the original, send one message, `set_remote_control` true, and check both sessions now have different `bridgeSessionId`. A session opened this way starts as stopped in the app: the user has to send its first message. Seen 2026-12-21: the keychain login was emptied the moment the first `--desktop --resume` started (cause not isolated; check `claude auth status` if `open` says it requires signing in). A fork that already shares the original's Remote Control id: do not turn the fork's link off (it turns off the original's); `kill -TERM` the fork, `fork_session.py strip <fork id>`, `send_message` it, `set_remote_control` true.

**Move a tmux or terminal session into the app** (same conversation): check it is idle with no unsent text, `kill -TERM` its process (crons stay in the transcript; `/exit` would end them), then in its folder `script -q /dev/null claude --desktop --resume <id>` (`--desktop` needs a terminal; `script` gives it one). It opens as `local_<same id>` with permission mode acceptEdits and the app's default model: set permission mode, model and effort back, name it `(app) …` (and the phone), then `send_message` once to start it and check Remote Control. Background shells died with the old process: tell it to start its watchers again.

**Sidebar:** a row with a struck-through laptop icon is a conversation started in a terminal whose process is gone; it points to the same transcript as the app session of the same id, so archive it, never delete it. Archiving a session that still runs in a terminal drops its Remote Control link (code 4090).

**Crons and background work:** the app itself stops idle sessions (to install an update, or when more than 8 run). While a session is stopped its session crons (CronCreate) do not fire and its background shells and agents are gone; tendr cannot prevent this. A job that must run on time belongs in the app's scheduled tasks or the OS scheduler, not in a desktop session's cron. Whether a stopped session's crons catch up when it wakes was not tested.

**Can't from here:** make a new Remote Control link without someone at the computer, screen capture (no Screen Recording permission for the app's shells; a `screencapture` run inside tmux works but may raise a permission prompt on the screen).

## What applies without a restart

| changed | applies | action |
|---|---|---|
| hooks, CLAUDE.md | next message (also after `/clear`) | none |
| a skill's SKILL.md | at once | `/reload-skills` if it does not show |
| plugins | a newly installed plugin's skills showed up in a running desktop session at once; its hooks and MCP servers need `/reload-plugins` or a restart | `/reload-plugins`. Over Remote Control (from the phone) it is refused in **desktop-app sessions only**; in tmux and herdr sessions it works from the phone and when typed into the pane (2026-12-21). For a desktop session over Remote Control, fork it ("restart this session" above). `/reload-skills` works everywhere |
| MCP servers added/changed | not until restart | `tendr restart` |
| Claude Code version | not until restart (tmux/terminal) | `tendr update` |
| `/model`, `/effort` | — | type them **with an argument** (`/effort medium`); without one they open a picker and the second Enter saves the current value. They also overwrite the global default in `~/.claude/settings.json` |

Design notes and the evidence behind each rule: `docs/DESIGN.md` in the plugin.
