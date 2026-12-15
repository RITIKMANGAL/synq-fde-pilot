# AI usage: speaking notes

Use these notes for a short, honest submission video. Say only what you personally did and can demonstrate.

- I used Codex to help draft and review the FastAPI endpoints, SQLAlchemy models, Alembic migration, PostgreSQL tests, fixture replay, PowerShell setup scripts, and documentation. I am responsible for understanding and checking the submitted work.
- The recorded local workflow verified six credential identities and hashes, replayed the fixture with one expected `409`, checked final database state, and reported 17 passing PostgreSQL integration tests. The later continuation produced [local evidence](evidence/local-verification.md) without rerunning replay or tests. These automated runs are **not** a claim that I personally performed every check.
- Before recording, add the exact commands and behavior **I personally ran and observed**: [fill in after doing them]. If I have not done a check, I will say so.
- I should be ready to explain why an event stores both its full JSON and its business fields, why old events remain, how company and role come from a bearer credential, and how the transaction lock protects simultaneous requests.
- I should also be ready to trace an answer citation to the latest visible document and explain why missing or conflicting terms produce an abstention. The [event tests](tests/test_events.py) and [answer tests](tests/test_answers.py) show these cases.
- The local application and tests are implemented. Neon deployment, a real Neon smoke check, the submission video, and final submission are still pending. I will not claim them complete until they happen.

For the live coding portion, I will explain and test my own change with generative tools and AI autocomplete turned off, as the exercise requires.
