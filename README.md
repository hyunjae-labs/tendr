# tendr

**A plugin that lets Claude manage your other Claude Code sessions for you.** It opens new sessions, restarts them onto a new version, shows what would be lost before anything is closed, brings dropped Remote Control links back, and restores sessions after a reboot. Whether a session runs in tmux, herdr or the Claude desktop app, you ask the same way, at your Mac or from your phone over Remote Control.

**For macOS and Linux. Windows is not supported yet.**

[한국어 README](README.ko.md) · [Changelog](CHANGELOG.md) · [Design notes](docs/DESIGN.md)

---

## Just say it

You never need to know a command, or where a session runs. Tell Claude:

- **"Which sessions are running?"**
- **"Restart this session."** It comes back with the same conversation (tmux and herdr). In the desktop app, Claude opens a copy of the session with the whole conversation instead; go on there and archive the old one. The phone does not show the earlier messages in the copy, but Claude remembers them.
- **"Open a new session in <project folder>."**

The rest of this page is for when you want more.

---

## At a glance

- **Opens sessions.** "Open a new session in <project folder>" starts a named session with Remote Control on and prints the phone link.
- **Restarts them.** When a restart is needed to pick up a new Claude Code version or reread MCP settings, the session keeps its conversation, its phone link, its name and launch options, and its session crons.
- **Tells you when a new version is out.** If a session runs an older version, Claude asks once: this session only / every idle session / later / automatically from now on. Choose automatic and it is not asked again: sessions are restarted after each update by themselves (desktop-app sessions are already updated by the app).
- **Shows everything at once.** Every running session with where it runs, its state, version and memory (its MCP servers included), and what would be lost if it stopped (crons, `/loop`, background shells and subagents).
- **Works across environments.** For each session it first finds out whether it runs in tmux, herdr, the desktop app or a plain terminal, and uses what works there. What the desktop app blocks is done through tmux or herdr (below).
- **Easy to drive from the phone.** It relinks dropped Remote Control links without anyone at the computer, and starts session names with `(tmux)`, `(herdr)` or `(app)` so the phone's list shows where each one runs.
- **Breaks nothing.** A session that is working, has unsent text in its input box, or has background work running is left alone.

You use it by asking Claude in plain words.

> Open a new session in <project folder> · Restart every session on an old version · How much memory are the sessions using? · What would I lose if I closed <session name>? · Reconnect the sessions whose remote link dropped · I rebooted, bring my sessions back

---

## Architecture

<img src="docs/architecture-en.png" width="520" alt="Claude Code follows the sessions skill and runs tendr.py, which reads session files, kernel data and the screen, then restarts with SIGTERM and claude --resume">

| Part | What it does | Built with |
|---|---|---|
| `sessions` skill | turns plain words into the right command | Claude Code plugin |
| `tendr.py` | finds sessions, checks that they are idle, restarts, restores | Python standard library |
| 3 hooks | tell about an old version, a refused session, a message that was not run | `UserPromptSubmit`, `PostToolUse` |
| Terminal | reads the screen and types | tmux, herdr CLI |

- **Where a session runs is decided from process data**: `~/.claude/sessions/<pid>.json` together with the launch options and environment read from the kernel (`KERN_PROCARGS2` on macOS, `/proc` on Linux).
- **SIGTERM instead of `/exit`.** `/exit` marks a session's crons as ended, and `--resume` does not bring them back.
- **Success is a new session file.** The screen may still show what was there before, so a restart counts only when a file with the same `sessionId` and a new PID appears.
- **A session can restart itself.** The worker runs in a tmux session of its own, so it outlives the session it restarts.

---

## Install

In Claude Code:

```
/plugin marketplace add hyunjae-labs/clauder
/plugin install tendr@clauder
```

[clauder](https://github.com/hyunjae-labs/clauder) is the author's collection of Claude Code plugins. If you have already added it, run only the second line.

Requirements:

- macOS or Linux (Windows is not supported yet: the commands refuse to run there rather than report a false all-clear)
- Claude Code
- `python3` 3.8 or later (standard library only)
- To restart or open sessions: `tmux` or [herdr](https://herdr.dev)

The skill can be called directly as `/tendr:sessions`. To run the tool yourself: `python3 <skill folder>/scripts/tendr.py <command>`.

---

## What can be done depends on where a session runs

It is the same `claude` program everywhere, but who holds the process decides what can be done from outside. tendr finds this out for each session and does only what is safe there.

| | tmux · herdr | Claude desktop app | Plain terminal |
|---|---|---|---|
| Closing the window | the session keeps running | quitting the app stops it | the session stops |
| A new Claude Code version | old version until restarted | the app applies it | old version until restarted |
| Another session reads its screen and types into it | yes | no (the app's session tools instead) | no |
| A new Remote Control link without anyone at the computer | yes | no (an approval box appears on the computer) | no |
| **What tendr does** | **nearly everything** | helps list, check memory, stop and revive | look and stop only |

So tendr is most useful with tmux or herdr. The desktop app does much by itself, and a plain terminal allows almost nothing from outside its window. Even if you work in a plain terminal, every session tendr opens is managed as long as tmux is installed.

> **Mixing is fine.** Each session runs in one place, and tendr judges each session on its own. To fill in what the desktop app blocks, tmux or herdr just needs to be installed (next section).

---

## If you only use the desktop app

The desktop app applies new versions, keeps Remote Control up and remembers sessions by itself. But when Claude tries to manage **other** sessions, the app blocks some things, because its session tools are built for a person managing their own sessions.

| Asking Claude to… | At the Mac | Over Remote Control | With tendr |
|---|---|---|---|
| Open a session in another folder | works | **refused** (and the refusal does not mention tendr: tendr's hook adds the exact `new` command to it) | open it in tmux or herdr (`new`); with neither, the session can only open it in its own folder and say what that loses |
| `/clear` another session | **refused** (only sessions it started) | **refused** | works for tmux/herdr sessions (`clear`) |
| Fork another session | **refused** (only itself) | **refused** | Claude asks the original session to fork itself (skill procedure) |
| Wake a session the user stopped | **refused** (the user has to write to it) | **refused** | tell the user, or continue it in tmux/herdr (`restore`) |
| Keep 9 or more sessions running | **no** (the app stops idle ones) | **no** | no limit for tmux/herdr sessions |
| End or archive itself | works | **refused** while the phone is attached | `stop self --yes` ends it after the current answer; archiving is a click in the sidebar |
| Rename a session | only the app's list changes | the phone's list does **not** | the skill renames both; `status` finds misses |

**When the app stops a session itself, tendr cannot prevent it.** The app stops idle sessions to install an update or when more than 8 run; while a session is stopped its crons (CronCreate) do not fire and its background work is gone. A recurring job that must run on time belongs in the app's scheduled tasks or the OS scheduler (launchd, cron), not in a session cron.

tendr is still useful with the app alone: memory of every session (`list --mem`), what stopping would lose (`jobs`), a clean stop after checking background work (`stop`) and revival by message, and one check for login, MCP settings and names (`status`).

> In December 2026 the author switched to the desktop app only, and came back within a day to the current setup (the app day to day, tmux or herdr for what it blocks) because of the blocked items above.

---

## Session names

Sessions tendr opens start their name with where they run. The phone's list cuts the end of long names, so the prefix goes first.

```
(tmux) <session name>
(herdr) <session name>
(app) <session name>      ← added by Claude when it opens a desktop-app session
```

- Restored somewhere else, the prefix follows.
- `tendr status` finds sessions without a prefix and says how to fix each.
- Set `TENDR_NAME_PREFIX=0` to keep names exactly as given.
- **The phone's list has to be renamed separately.** Renaming a session in the app does not change the name the phone shows, which was set when the Remote Control link was made. The skill tells Claude to rename both.
- **A desktop-app session's name on the phone can change again by itself.** After a desktop session was restarted, a message the user then sent replaced its phone title with an automatic one made from the message (seen in two sessions on 2026-12-22). It looks like Claude Code's automatic titling, not tendr, which never writes phone titles. Only the title shown changes: the conversation, the link and the name in the app stay. tendr notices it at the session's next message and has Claude put the name back; `tendr status` lists it too. You can also rename it in the phone's list.
- **If the name on the phone matters, open the session in tmux or herdr.** tendr gives those sessions their name when the link is made and passes the same name again at every restart.

---

## Commands

A session is named by its name, tmux session name, pid or the start of its session id. If more than one matches, the tool stops and lists them.

**Looking**

| Command | What it does |
|---|---|
| `where` | where this session runs and what can be done here |
| `list [--mem]` | every running session: environment, state, version, Remote Control; `--mem` adds memory (its MCP servers included) |
| `status` | not signed in or login expiring, sessions on an old version, dropped links, `.mcp.json` changed after start, names without a prefix |
| `jobs <s>` | what is lost if this session stops |
| `notice [--later]` | what the update notice would say in this session; `--later` stops asking about the installed version |

**tmux · herdr sessions**

| Command | What it does |
|---|---|
| `restart <s>` | waits until idle, restarts with the same conversation, link, name and options; works on itself too (after this turn). Not for desktop-app sessions |
| `update` | restarts every idle session on an old version: one first, then the rest together once it came back; itself last. Sessions you archived on the phone are left out, so they do not come back to its list |
| `reconnect <s>` · `reconnect --all` | reopens dropped Remote Control links |
| `clear <s> [--then text]` | `/clear`, optionally followed by a first message |
| `new <folder> <name> [--in tmux\|herdr] [--brief file]` | opens a named session with Remote Control on, checks the link and prints it; `--brief` makes it read a file first and checks the line was submitted |
| `restore [--run id …] [--in tmux\|herdr]` | after a reboot: lists sessions used recently that are not running, and resumes the chosen ones with the same conversation, name (the one set by hand, else the app's or the automatic title, with the environment prefix) and Remote Control, printing the phone link. A conversation a desktop-app row still uses is left to the app (that row is named); one from the app's archive gets a new phone address. `--run` also finds conversations older than the list |
| `close <s> --yes [--kill]` | shows what would be lost, then closes it |
| `close --archived [--yes] [--kill]` | the same for every session you archived on the phone: archiving there only hides it, it keeps running. One with a cron or background work is left for you to close by name |
| `close --archived --auto 1` · `0` | `1`: archived sessions are closed by themselves from now on. `0` is the default ("Archive means close") |
| `auto on\|off\|status` | auto mode ("When a new version is out") |

**Desktop-app · plain-terminal sessions**

| Command | What it does |
|---|---|
| `stop <s> --yes` | ends the process when it is idle and has no background work; a desktop session comes back with the same conversation on its next message. `stop self --yes`: a desktop session ends itself after the current answer |

**Messages between sessions**

| Command | What it does |
|---|---|
| `inbound` | Claude Code holds a message when only one of the two sessions bypasses permission prompts, and in the desktop app it expires after 5 minutes. This shows whether that applies to you |
| `inbound accept` | for you to run in your own terminal, refused inside Claude Code: delivers such messages from now on (`crossSessionInbound` in your user settings, with a backup). tendr never sets this by itself: it lifts a safeguard, since a session that asks before it acts can then give work to one that does not ask. Checked between desktop-app sessions on macOS |
| `inbound default` · `keep` | `default` undoes it. `keep` changes nothing and stops Claude from offering it |

`tendr shim` puts a `tendr` command in `~/.local/bin` that always runs the newest installed version. State and logs are kept in `~/.claude/tendr/`.

---

## When a new version is out

Desktop-app sessions get new Claude Code versions from the app. tmux and herdr sessions have nobody doing that and keep running the old version until restarted. tendr handles this in two steps.

### Default: Claude tells you and lets you choose

A hook in the plugin compares this session's version with the installed one on every message (0.05 s, no model call). If they match, it does nothing. If this session is older, Claude asks **once**, at the end of its answer:

> By the way, a new Claude Code (2.1.360) is installed, but this session and 2 others still run the old version.
> 1. Restart only this session
> 2. Restart every idle session (working ones when they finish)
> 3. Later (not asked again until the next version)
> 4. Automatically from now on (restart after every update without asking)
>
> A restart keeps the conversation, the phone link, the name and session crons.

- Asked once per session per version. A session already restarted from another session runs the new version and is not asked.
- Desktop-app sessions are not asked. A plain-terminal session is told to type `/restart` in its window.

### Auto mode: without asking

Choose 4 or run `tendr auto on` (off by default). While it is on, the notice above is not shown.

A macOS launchd job watches the `claude` executable. **When Claude Code is updated**, it restarts tmux and herdr sessions on the older version, **only when it is safe**, with the same conversation and link. Sessions that have to wait are checked again every 10 minutes until none is left; between updates nothing runs.

It waits (skips the session) if any of these holds:

- the session is working
- it was used in the last 15 minutes (phone messages included), or someone was active in an attached tmux client within that time
- background shells, subagents or workflows are running, or a `/loop` wakeup is pending
- one of its crons is about to run or has just run
- the input box has unsent text, or no input box is visible

It runs without a person, so it is more careful:

- **One first.** After a new version it restarts one session first and does the rest once that one is back on the new version.
- **Stops on failure.** If a session does not come back, auto mode pauses for an hour; that session is retried at growing intervals and then given up with a note.
- **Does nothing when unsure.** If it cannot read the state, it skips the pass and writes why.

```
tendr auto on [--only <session name>]   # --only: try it on one session first
tendr auto status                       # what each session is waiting for right now
tendr auto exclude <session name>       # never touch this session
tendr auto off                          # back to the notice
```

Linux has no launchd: `auto on` prints a cron line instead (cron cannot watch a file, so it checks every 10 minutes; with no session on an old version a pass only reads the session files and exits).

---

## Safety

- **Working sessions are never touched.** A session counts as idle only after 6 seconds of idle in both its session file and the status line under its input box.
- **Unsent text belongs to the user.** If the input box holds text, the tool stops and shows it. Grey "next prompt" suggestions are not taken for typed text. With no input box on screen (a dialog, a menu), nothing is done.
- **No restart that would kill background work.** It shows what would die and stops.
- **Crons survive.** `/exit` ends a session's crons, so restarts stop the process with SIGTERM instead; `--resume` then brings the crons back under the same ids.
- **No guessing at options.** The original launch options are read exactly from the kernel and passed on; unknown ones are reported. Skipping permissions is only turned on when asked.
- **The desktop app's environment does not leak.** tmux or herdr started from inside a desktop-app session carries the app's settings; a Claude started there would, for example, run with crons off. tendr removes just those values before starting Claude.
- **Nothing is typed over a shell that is asking something.**

---

## What tendr does not do

- **Signing in.** Claude does not type sign-in codes for the user unless the user's own instructions allow it. When the login is empty, `tendr status` says so, and the user runs `claude auth login` in a terminal.
- **Opening desktop-app sessions, changing their name or model, archiving them.** That is done with the app's session tools; the skill tells Claude how.

---

## Support and testing

| | macOS | Linux | Windows |
|---|---|---|---|
| Supported | ✅ | ✅ | ❌ not yet: commands refuse to run, the hook stays silent (CI checks this) |
| Unit tests (Python 3.8 · 3.12) | ✅ the author's Mac, before a release | ✅ CI | — |
| Real-session test (tmux · herdr) | ✅ the author's Mac | ✅ CI | — |
| Update notice (hook) | ✅ checked with a real session | ✅ CI (unit tests) | — |
| Remote Control (phone) | ✅ used daily | not checked | — |
| Auto mode | ✅ launchd | prints a cron line (not checked) | — |
| Desktop app | ✅ | not applicable | — |

The real-session test (`tests/e2e/run_e2e.py`) starts an actual Claude Code session and goes through open → answer a first message → restart (same conversation) → close → restore (same conversation), checking the session files Claude Code writes rather than tendr's output. It runs in GitHub Actions on Linux whenever the scripts change; macOS there is started by hand (its runners are often not available).

What Claude does with the skill is measured in [`evals/`](evals/README.md): situations from real use, each played through in a real Claude Code session, with the results.

tendr reads Claude Code's screen (the status line, the rules around the input box, text colours), which can change between versions. What it reads is kept in one place, with the version each part was checked on. Last checked: Claude Code 2.1.353, herdr 0.9.5, tmux 3.6.

---

## Why it exists

With several Claude Code sessions open, you start wanting Claude to manage the sessions themselves too: open a new one, restart them for an update, tidy up. Even more so when you leave the Mac and carry on from the phone. Trying that, a lot got in the way:

- **Every environment works differently.** tmux sessions are driven by typing into their screen, desktop-app sessions through the app's session tools, herdr through herdr's commands. Claude kept mixing them up.
- **The desktop app alone cannot do some of it.** That is the table in "If you only use the desktop app".
- **Restarting loses work easily.** `/exit` ends a session's crons, and background work dies with the process. A session that looks idle may be between two turns, and text in the input box may be only a grey suggestion.
- **Updates do not reach running sessions.** A new version is installed but tmux sessions keep the old one until restarted, and `/restart` is refused while Remote Control is connected.
- **Remote Control links drop.** When trusted devices arrived in December 2026, every link made before then dropped at once and had to be made again.

tendr puts this into one tool and a guide Claude reads. Most rules come from failures that actually happened, with when and on which version it was seen, in [docs/DESIGN.md](docs/DESIGN.md).

**How it differs from what exists.** Claude Code's `/restart` restarts only the session it is typed in, and only without Remote Control. `claude respawn --all` is for background (`--bg`) sessions. [hivemux](https://github.com/hivemux/hivemux) and [claude-mux](https://github.com/christinoleo/claude-mux) resume idle tmux sessions after an update. tendr is built for **Claude opening, restarting and tidying sessions across environments for you**, the same at the Mac and from the phone.

---

## Archive means close

On the phone, archiving a tmux or herdr session only hides it. If you want it to end there too, turn this on once (macOS):

```
tendr close --archived --auto 1    # 0 turns it off, which is the default
```

Every 5 minutes it looks for sessions that you archived and that have been quiet for 5 minutes, and closes them with their pane. The conversation stays, and `tendr restore` can bring it back. Deleting a session in the list counts as archiving. It leaves open:

- one that is working, has background work, a wakeup or any cron
- one with unsent text, or whose tmux window someone is using
- one that you wrote to at the computer after archiving it
- one named with `tendr auto exclude`

`~/.claude/tendr/auto.log` says what was closed.

---

## Development

```
skills/sessions/SKILL.md            the guide Claude reads (when and how to use it, what to keep)
skills/sessions/references/         steps for rare work: the desktop app's sessions, sign-in repairs
skills/sessions/scripts/tendr.py    the command line
skills/sessions/scripts/tendr_lib/  base → process → terminal → sessions → jobs → restart → auto → archived · notice
skills/sessions/scripts/tendr_notice.py  entry the update-notice hook runs
skills/sessions/scripts/claude-clean     starts claude without the desktop app's settings
skills/sessions/scripts/fork_session.py  fallback for forking another desktop-app session
hooks/hooks.json                    the update-notice hook (UserPromptSubmit) and the hook that turns the app's
                                    Remote Control refusal of another folder into the `new` command (start_session), and the
                                    one that notices when a desktop-app session held a message and will not run it, and says how
                                    the user can have such messages delivered (`tendr inbound accept`)
tests/                              unit tests
tests/e2e/run_e2e.py                real-session test
evals/                              what Claude does with the guide, one folder per situation
docs/DESIGN.md                      each rule with the failure behind it and the version it was checked on
```

Python 3.8 or later, standard library only. `ruff check`, `ruff format --check` and `python3 -m unittest discover -s tests` must pass. The real-session test runs with `python3 tests/e2e/run_e2e.py --in tmux --parent <an already-trusted folder>` (it costs two short turns).

## License

MIT
