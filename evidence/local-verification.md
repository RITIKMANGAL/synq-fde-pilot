# Local verification

Recorded by the automated local workflow on **2026-12-15 16:26:40 +05:30**. This document preserves that run's sanitized results. The continuation mode produced the report after a previous run completed replay and tests; it **did not rerun** those two steps. This documentation cleanup has not rerun them either.

During cleanup on **2026-12-15 17:01 +05:30**, a continuation attempt stopped at the Docker daemon check (native exit code 1). No later phase ran in that attempt. The Docker, database, credential, replay, and test results below are from the earlier run, not a fresh health check.

## Docker, database, and migrations

- The workflow reported Docker daemon and Compose configuration checks passed.
- PostgreSQL accepted connections; API liveness and PostgreSQL-backed readiness passed.
- Main and `synq_test` databases both reported Alembic revision `0001_initial_schema`.

## Credentials

The workflow checked each saved token against its database hash. Token values and hashes are not included here.

| Company | Identity | Role | Result |
| --- | --- | --- | --- |
| Alder | `alder_feed` | feed | hash matched |
| Alder | `alder_operations` | operations | hash matched |
| Alder | `alder_finance` | finance | hash matched |
| Birch | `birch_feed` | feed | hash matched |
| Birch | `birch_operations` | operations | hash matched |
| Birch | `birch_finance` | finance | hash matched |

## Fixture replay

- The prior run reported **11 successful events, 1 expected HTTP 409 conflict, 0 unexpected failures, 12 lines**.
- The continuation did not replay events. It recorded the fixture's current SHA-256 as `5ED355CEAFB1C9A7D111DE86CEDC5613BD9F934120D34E7D7936B7F9DBA32D33`.
- Matching before/after fixture hashes were reported by the prior run, not independently recalculated around a replay during continuation.

## Database state after replay

The continuation ran the sanitized state reporter and verified the expected historical statuses and document revisions:

| Company | Documents | Events | Current documents |
| --- | ---: | ---: | --- |
| Alder | 5 | 9 | `terms-01` rev 3; `terms-02` rev 1; `terms-03` rev 4 **withdrawn**; `terms-04` rev 1; `terms-05` rev 2 |
| Birch | 1 | 1 | `terms-01` rev 1 |

Alder's event statuses were 6 applied, 2 stale, and 1 duplicate revision. Birch had 1 applied event. The expected fixture event history was verified without exposing suppliers or excerpts.

## PostgreSQL integration tests

The prior execution reported **17 passed, 0 failed, 0 errors**, including the separate-connection concurrency test. The continuation verified the test database's migration revision but **did not rerun tests**. Tests use `synq_test`, which truncates its application tables; the development database was not used by the suite.

## Archive and remaining work

The earlier continuation reported a verified 34-file source archive. Documentation cleanup removed three files and retained this evidence file. The refreshed archive is built from a 32-file source list and excludes secrets, caches, and the removed documents; it is checked separately from Docker.

Neon deployment, a Neon migration rehearsal and read smoke check, the submission video, and final submission are pending. GitHub publishing is separate from these local checks.
