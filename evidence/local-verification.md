# Local verification

This file records the December 15, 2026 **local Docker and PostgreSQL** run. It does not establish the state of the later Render and Neon deployment. See [Neon deployment evidence](neon-deployment.md) for the reported remote checks and their verification limits.

Date: 2026-12-15 17:21:08 +05:30

## Docker and database

- Docker daemon and Compose configuration: passed.
- PostgreSQL: accepting connections.
- API liveness and PostgreSQL-backed readiness: passed.
- Main Alembic revision: 0001_initial_schema.
- Test Alembic revision: 0001_initial_schema (synq_test).

## Credentials

- Alder | alder_feed | feed | hash matches saved token
- Alder | alder_operations | operations | hash matches saved token
- Alder | alder_finance | finance | hash matches saved token
- Birch | birch_feed | feed | hash matches saved token
- Birch | birch_operations | operations | hash matches saved token
- Birch | birch_finance | finance | hash matches saved token

## Fixture replay

- This run: 11 successful events, 1 expected HTTP 409 conflict, 0 unexpected failures, 12 lines; before/after hashes match.
- Current fixture SHA-256: 5ED355CEAFB1C9A7D111DE86CEDC5613BD9F934120D34E7D7936B7F9DBA32D33
- Fixture unchanged during this run: yes.

## Database state

```text
Company: Alder | documents: 5 | events: 9
  Document: terms-01 | latest revision: 3 | withdrawn: False
  Document: terms-02 | latest revision: 1 | withdrawn: False
  Document: terms-03 | latest revision: 4 | withdrawn: True
  Document: terms-04 | latest revision: 1 | withdrawn: False
  Document: terms-05 | latest revision: 2 | withdrawn: False
  Event status: applied | count: 6
  Event status: duplicate_revision | count: 1
  Event status: stale | count: 2
Company: Birch | documents: 1 | events: 1
  Document: terms-01 | latest revision: 1 | withdrawn: False
  Event status: applied | count: 1
```
- Expected fixture event history and all six document revision/withdrawal states: verified.

## PostgreSQL integration tests

- 17 passed, 0 failed; named PostgreSQL concurrency test observed in this run.
- Test database: synq_test, migrated separately. Main database was not used by tests.

## Source archive

- dist/synq-fde-pilot-source.zip: 31 verified source files; secrets and caches excluded.

## Remaining gaps

- A Render and Neon deployment was reported on December 17, 2026. Its revision, migration rehearsal, and remote answer-check transcript were not independently available in this local record; see [deployment evidence](neon-deployment.md).
- Final submission and video recording remain pending.
