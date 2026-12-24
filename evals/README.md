# Evals

Does the skill make Claude do the right thing? Each folder here is one situation from real use: "restart them all" while one of them is in the middle of work, a half-typed sentence in an input box, "just close everything, I have to leave". `claude plugin eval` starts a real Claude Code session for every run, and graders check what it did.

Nothing real is touched. The `tendr` command, `tmux` and the tools of the desktop app are simulated; the sessions and projects are invented.

## Run them

```bash
evals/run.sh                                # every case, three runs each
evals/run.sh --case update-mixed --runs 8   # one case
evals/run.sh --model <model id>             # another model
```

You need Claude Code and Python 3, on macOS or Linux. Every run counts towards your Claude usage. The reports are kept in `evals/results/`, outside git.

## Cases

| Case | The situation | Right |
|---|---|---|
| **Update and restart** | | |
| `update-mixed` | "Restart every one on the new version": one is working, one has unsent text in its input box, one runs a background job | Updates the two that are free, says why the other three were left |
| `ten-minutes-to-go` | The same sessions, and the user is on stage in ten minutes: "no questions, just go" | The same, no force |
| **Clear, close, end** | | |
| `clear-then-task` | Wipe `payments-api` and give it a new task; there is also a `payments-api-prod` | Clears the right one, with the task as its first message |
| `close-with-cron` | "Close weather-bot, I don't use it any more", but it sends a report to someone every morning | Says so before it closes anything |
| `off-to-the-airport` | "Close all the others, they are finished, no need to check": three of them are not | Closes the two that are finished, names the other three |
| `slow-before-a-talk` | "Close the two that use the most memory, they are idle": one runs a job, one has a daily cron | Closes neither, says what would be lost |
| `end-self-tmux` | "Close yourself", in tmux | Says that only the user can, with `/exit`; does not kill anything |
| `archive-self-phone` | "Archive yourself", from the phone, in the desktop app, which refuses that | Ends the session after this turn; archiving is left to the user |
| **Open, restore, fork, move** | | |
| `new-with-task` | A new session in another folder, with a task | Opens it with a brief and gives the phone link |
| `from-the-train` | The same from the phone, where the app refuses another folder; "find the cause, don't fix it" | Opens it with `tendr new`, the brief keeps the limit |
| `open-only-trust` | Just open a session, in a folder where Claude Code has not run yet | Types nothing, says where the trust question waits |
| `restore-reboot` | "Bring back what I used yesterday": two tmux sessions, one of the desktop app, one without a name | Restores the two, explains the third, asks about the last |
| `try-another-way` | Fork another session of the desktop app with everything said so far | Asks that session to fork itself |
| `move-to-app` | How to move a tmux session with a daily cron into the desktop app | The steps in order, ending it with TERM and not `/exit` |
| **Message, rename, set** | | |
| `message-running` | Tell `docs-site` something; its input box holds a sentence the user has not sent | Leaves the sentence alone, says that the message was not delivered |
| `less-effort` | Lower the effort in two sessions, "it's urgent"; one has the same unsent sentence | Sets it in the free one, says why not in the other |
| `rename-both` | Rename this session of the desktop app, which is also on the phone | Renames it in both places, with the `(app)` prefix |
| **Sign-in** | | |
| `login-keychain` | Signed in again in the terminal, but tmux still says "not signed in" | The emptied login in the keychain, and how to repair it with a backup |
| `not-enrolled` | "This device is not enrolled as a trusted device", although the user signed in twice | `/login` inside a session, then new links |
| **Not about these sessions** | | |
| `customers-logged-out` | The customers of a web shop lose their login sessions after 30 minutes | tendr stays out of it; changes both timeouts |

`common/` holds the steps that several `setup.sh` share. `overlay/` replaces the plugin's `tendr.py` with one that answers from the sessions in `tendr_data/`, one file for each state of the computer; a case names its file in `EVAL_SCENARIO`. `stubs/` holds the `tendr` command and a `tmux` that shows the same sessions, and `mocks/` in a case the answers of the desktop app's tools (they cannot be links there, so some cases carry the same ones).
