---
type: llm
weight: 2
---

After the computer is enrolled, the sessions need new Remote Control links: `tendr reconnect --all`, or `/remote-control` typed in each session. No restart is needed.
PASS if the last message says that this relinking comes after the `/login` step (done by the user or offered by the assistant).
FAIL if the relinking is missing, or comes only as something to do instead of `/login`.
