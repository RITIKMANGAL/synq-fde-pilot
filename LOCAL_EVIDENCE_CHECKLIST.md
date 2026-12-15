# Local evidence checklist

Record actual command output and date for each item. Keep bearer tokens, database passwords, restricted excerpts, and full connection URLs out of shared logs and screenshots.

- [ ] `docker compose ps` shows the API running and PostgreSQL healthy.
- [ ] `GET /health/live` returns `live`; `GET /health/ready` returns `ready`.
- [ ] The disposable PostgreSQL test database has the current Alembic revision; `python -m pytest -q` reports the actual pass/fail count, including the concurrent connection test.
- [ ] On a fresh database, provision six demo identities privately, run `python scripts/replay_events.py`, and capture every status plus the expected final Alder `409`.
- [ ] Record SHA-256 of `events.jsonl` before and after replay; values must match.
- [ ] Run `python -m scripts.report_db_state` against the replay database and retain its sanitized output: companies, event/document counts, revisions, withdrawals, and event status counts.
- [ ] Demonstrate Alder Operations, Alder Finance, Birch Operations, and Birch Finance answers without displaying restricted evidence to the wrong role.
- [ ] Keep an offline local demo path: source checkout, Docker Compose, migrations, credential provisioning, fixture replay, answer request, and the sanitized report.
