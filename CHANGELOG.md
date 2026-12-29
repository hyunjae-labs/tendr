# Changelog

[한국어](CHANGELOG.ko.md) (from 0.9.21)

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.9.27] - 2026-12-29

**Auto mode stops when you turn it off, and closing or restoring checks once more before it acts.**

### Fixed

- `tendr auto off` ends every waiting check. Before, one could stay behind and go on restarting sessions.
- A failed `auto on` or `close --archived --auto 1` no longer turns itself on at the next login. If one failed for you earlier, run `tendr auto off` or `tendr close --archived --auto 0` once.
- Auto mode also updates sessions with an hourly or half-hourly cron, between two runs.
- `close --yes` looks again after waiting and leaves a session open if a cron or background work was started meanwhile. One herdr error no longer stops the sessions after it.
- `restore --run` refuses a short id that fits several conversations, never starts one twice, keeps names with quotes whole, and uses Remote Control only for sessions that had it.
- Names that end in `-app`, `-tmux` or `-herdr`, such as `mobile-app`, stay whole.
- With Claude Code from npm under nvm, the update notice no longer takes Node's version for Claude Code's.
- With `CLAUDE_CONFIG_DIR` set, `new`, `restore` and `restart` start Claude in that profile.
- `reconnect` recognises a link that came back under its old address, `stop self --force` also ends a session with a background shell, and a small `--wait` works.
- When the app starts a session, Claude is no longer told by mistake that it was refused, and two refused ones no longer share one brief.

### How to update

`claude plugin marketplace update clauder`, then `claude plugin update tendr@clauder`.

## [0.9.26] - 2026-12-29

**The notice about a held message names a cause only when it is known, and `tendr inbound` is stricter.**

- When a session's mode is unknown or may have changed, or you set `crossSessionInbound` yourself, Claude still tells you the message was not run, without a guessed cause or an offer.
- `tendr inbound accept` refuses to run inside Claude Code, so only you can turn it on, in your own terminal.
- `tendr inbound default` puts back the value you had before `accept`, such as `hold`. 0.9.25 removed it: if you used both there, check the setting.
- With `CLAUDE_CONFIG_DIR` set, the command Claude shows you changes that profile's settings.
- After `tendr inbound keep`, `tendr inbound` shows that you declined, so Claude does not offer it again.
- The offer says that a message held in the last 5 minutes can still be delivered once you accept.

Update: `claude plugin marketplace update clauder`, then `claude plugin update tendr@clauder`.

## [0.9.25] - 2026-12-29

**When a message between two sessions is held, tendr now says why and how you can have it delivered.**

### What was wrong

Claude Code holds a message when only one of the two sessions bypasses permission prompts. A desktop-app session cannot ask for approval, so the message expired after 5 minutes. tendr advised setting both sessions to the same mode, which does not last: a session opened from the phone gets a lower mode again.

### How it is fixed

- Claude explains the hold and asks once whether such messages should be delivered from now on. If you want that, run `tendr inbound accept`. It sets `crossSessionInbound` in your user settings and keeps a backup.
- tendr never turns this on by itself, because it lifts a safeguard: a session that asks before it acts can then give work to one that does not ask. `tendr inbound default` undoes it, `tendr inbound keep` stops the offer.
- Checked between desktop-app sessions on macOS. For tmux, herdr and Linux, Claude Code's documentation says the same.

### Also fixed

- The notice no longer blames the permission mode for sessions in `auto`, `acceptEdits` or `default`, which do reach each other.

### How to update

`claude plugin marketplace update clauder`, then `claude plugin update tendr@clauder`.

## [0.9.24] - 2026-12-26

**A session you archived in the desktop app shows up in the list again after `tendr restore`.**

### What was wrong

A session restored from the app's archive into tmux or herdr kept its old phone address. The app ties that address to the archived entry, so it left the session out of its list and opened its link as archived. Unarchiving it there started a second process on the same conversation.

### How it is fixed

- `tendr restore` gives such a session a new phone address. The conversation stays the same; the phone shows no earlier messages at the new address.
- It also names the archived entry. Leave that one archived, or unarchive it instead of using `restore`.

### Also fixed

- `tendr restore --run <id>` finds conversations of any age, not only those of the last 48 hours.
- `tendr reconnect` says "new address" only when the address really changed.

### How to update

`claude plugin marketplace update clauder`, then `claude plugin update tendr@clauder`.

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

## Older versions

- [0.9](changelog/0.9.md)
- [0.8](changelog/0.8.md)
- [0.7](changelog/0.7.md)
- [0.6](changelog/0.6.md)
- [0.5](changelog/0.5.md)
- [0.4](changelog/0.4.md)
- [0.3](changelog/0.3.md)
- [0.2](changelog/0.2.md)
- [0.1](changelog/0.1.md)
