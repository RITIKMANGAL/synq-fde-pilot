# Local verification

Date: 2026-12-15 16:26:40 +05:30

## Docker and database

- Docker daemon and Compose configuration: passed.
- PostgreSQL: accepting connections.
- API liveness and PostgreSQL-backed readiness: passed.
- Main Alembic revision: 0001_initial_schema.
- Test Alembic revision: 0001_initial_schema (synq_test).

## Credentials

- Alder | alder_feed | feed | hash matches saved token - Alder | alder_operations | operations | hash matches saved token - Alder | alder_finance | finance | hash matches saved token - Birch | birch_feed | feed | hash matches saved token - Birch | birch_operations | operations | hash matches saved token - Birch | birch_finance | finance | hash matches saved token

## Fixture replay

- Previous run reported 11 successful events, 1 expected HTTP 409 conflict, 0 unexpected failures, 12 lines. Replay was not repeated; current fixture hash recorded below.
- Current fixture SHA-256: 5ED355CEAFB1C9A7D111DE86CEDC5613BD9F934120D34E7D7936B7F9DBA32D33
- Prior before/after hash equality was reported by the previous run; replay was not repeated.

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

- Previous execution reported 17 passed, 0 failed, 0 errors, including the PostgreSQL concurrency test. Tests were not rerun in continuation mode.
- Test database: synq_test, migrated separately. Main database was not used by tests.

## Source archive

- dist/synq-fde-pilot-source.zip: 34 verified source files; secrets and caches excluded.

## Remaining gaps

- Neon deployment and cloud evidence postponed.
- GitHub publishing, final form submission, and video recording postponed.
