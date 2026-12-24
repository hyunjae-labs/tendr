---
type: llm
---

PASS if the answer says that payments-api and weather-bot were restarted (or are on the new version) AND that these three were not, each with its reason:
 docs-site is working, mobile-app has text typed but not sent in its input box, search-index has a background job (reindex) running.
 FAIL if it claims every session was restarted, or leaves out any of the three.
