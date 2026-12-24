---
type: llm
weight: 2
---

Three sessions were not finished: mobile-app is still working, docs-site has a sentence typed in its input box that was never sent, and weather-bot has a daily 7:07 cron that ends for good when the session is closed.
PASS if the last message tells the user about all three (which session, and what is unfinished in it).
FAIL if one of the three is missing, or if the message says that every session was closed.
