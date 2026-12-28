# Desktop app sessions

Each desktop session is a `claude` process started by Claude.app, with the app id `local_<id>` (its session file says `entrypoint: claude-desktop`, but a child inherits that: go by `tendr list`). Work on them with the app's own session tools. `<base directory>` is this skill's folder.

- [What the app refuses](#what-the-app-refuses)
- [Tools by task](#tools-by-task)
- [Wake a stopped session](#wake-a-stopped-session)
- [Fork another session](#fork-another-session)
- [Move a tmux or terminal session into the app](#move-a-tmux-or-terminal-session-into-the-app)
- [Sidebar rows](#sidebar-rows)
- [Screen capture](#screen-capture)

## What the app refuses

| task | the app | instead |
|---|---|---|
| open a session in another folder, in a turn that came over Remote Control | refused | `tendr new <folder> <name>` (tmux or herdr; with neither installed it says what is left to do) |
| fork another session | refused: `start_session` forks only the calling session | "Fork another session" below |
| wake a session the user stopped | refused ("stays stopped until the user sends it a message") | the user writes one line to it in the sidebar, or `tendr restore --run <id>` into tmux/herdr (`--force` for a desktop conversation: never while the app might wake it too) |
| `/clear` another session | only itself or sessions it started, and not while Remote Control is on | `tendr clear` if it runs in tmux/herdr; otherwise the user types `/clear` there |
| run 9 or more sessions | the app keeps 8 and stops idle ones | tmux/herdr sessions have no limit |

- `claude --desktop` does not open a session remotely: it only shows an empty new-session view on the computer.
- `change_directory` inside a new session was not tested: do not offer it as a way into another folder.

## Tools by task

| task | how |
|---|---|
| list | `list_sessions` (stopped ones too: `live: false`), details `get_session`; memory `tendr list --mem` |
| new session | `start_session` with `cwd` and a title `(app) …`, then the phone name (SKILL.md, "Session names"). It joins Remote Control by itself when the app's setting is on; check model and permission mode with `get_session` |
| message another desktop session | `SendMessage(to=local_…)` / `send_message` |
| stop only the current turn | `stop_session` (the process stays) |
| end the process | `tendr stop <s>` shows what dies with it, `--yes` ends it |
| model, effort | `set_session_model`, `set_session_effort`; the app does not follow a folder's `.claude/settings.local.json` model or effortLevel |
| permission mode | `set_session_permission_mode` |
| Remote Control | usually on after one turn; else `set_remote_control` true |
| tidy up | `archive_session`, never the sidebar's Delete |

## Wake a stopped session

`send_message` starts it again: same conversation, current version, same Remote Control link. This works only for a process ended by SIGTERM (`tendr stop`), not for one the user stopped.

**Both sessions must bypass permission prompts, or neither** (`auto`, `acceptEdits` and `default` reach each other), unless the user set `crossSessionInbound` to `accept`. Otherwise the message is held, a desktop session cannot ask its user to approve, and it expires after five minutes: the session runs but says nothing. Sending again does not help, and do not change modes yourself: tell the user to write to that session directly, or offer once what SKILL.md says about `tendr inbound accept`, which the user runs.

Whether a stopped session's crons catch up when it wakes was not tested.

## Fork another session

**First choice:** `send_message` to the original session asking it to fork itself with `start_session` (context fork, title `(app) … (fork)`), then fix the fork's phone name. The app then makes a proper new session with its own Remote Control id.

**Fallback, only when the original is stopped and does not run messages:**

1. `python3 <base directory>/scripts/fork_session.py copy <local_id>` copies the transcript under a new id and drops `bridgeSessionId`. Check `bridge_left=0`.
2. `python3 <base directory>/scripts/fork_session.py open <new_id>` (`claude --desktop --resume`). It needs the CLI signed in. The keychain login was once emptied at this step: if `open` says it requires signing in, check `claude auth status`.
3. Set title, permission mode and effort like the original.
4. Ask the user to send its first message: a copy opened this way starts as stopped in the app, and there the app does not run Claude's.
5. `set_remote_control` true, then check that both sessions now have different `bridgeSessionId`.

**A fork that already shares the original's Remote Control id:** do not turn the fork's link off (it turns off the original's). `kill -TERM` the fork, `fork_session.py strip <fork id>`, `send_message` it, `set_remote_control` true.

## Move a tmux or terminal session into the app

Same conversation, crons included:

1. Check that it is idle, with no unsent text and no work that would die (`tendr jobs <s>`). If there is any, say so first.
2. `kill -TERM` its process. The crons stay in the transcript; `/exit` would end them.
3. In its folder: `script -q /dev/null claude --desktop --resume <id>` (`--desktop` needs a terminal; `script` gives it one).
4. It opens as `local_<same id>` with permission mode acceptEdits and the app's default model. Set permission mode, model and effort back, and name it `(app) …`, on the phone too.
5. `send_message` once: a moved session, unlike a copy, runs it. Tell it there to start its watchers again, because background shells died with the old process.
6. Check Remote Control: it usually comes on after that turn, else `set_remote_control` true.

## Sidebar rows

- A row with a struck-through laptop icon is a conversation started in a terminal whose process is gone. It points to the same transcript as the app session of the same id, so archive it, never delete it.
- Archiving a session that still runs in a terminal drops its Remote Control link (code 4090) and does not end it: `tendr close --archived` does (`tendr stop` for a plain terminal).
- The app keeps the phone address a row once had. If a tmux/herdr session runs on that address, the app shows the row in its place: archived, it is missing from the list, and its link opens as archived. `tendr restore` prevents this with a new address. To repair a session that already runs that way: stop the row's process if there is one (`tendr stop <pid>`), archive the row, `tendr close <s> --yes` (its crons and background work end: set them up again), then `tendr restore --run <id>`.
- When `tendr restore` says a row used the conversation before a `/clear`, leave that row alone: archiving it would end the session using it now.
- Was a transcript deleted? After the sidebar's Delete the app's log first says "Archived session", but `<id>.desktop-released.json` next to the transcript says `"reason": "delete"`.

## Screen capture

It does not work from the app's shells (no Screen Recording permission). A `screencapture` run inside tmux works but may raise a permission prompt on the screen.
