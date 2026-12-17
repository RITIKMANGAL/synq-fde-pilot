# Neon deployment evidence

This record separates repository and local evidence from results visible in operator-provided dashboard and terminal screenshots dated December 17, 2026. Codex did not independently rerun the deployment, migration, or remote checks while preparing this document.

## 1. Deployment overview

| Item | Recorded information | Verification |
| --- | --- | --- |
| Deployment date | December 17, 2026 | Operator-provided deployment evidence |
| Service and host | `synq-fde-pilot` on Render | Dashboard screenshot showed **Live** and **Deploy succeeded** |
| Deployment duration | 47.4 seconds | Dashboard screenshot |
| Runtime | Docker | Repository Dockerfile inspected; deployment described as Docker-based |
| Database | Neon PostgreSQL | Operator-provided deployment context and remote readiness result |
| Region | AWS Asia Pacific (Singapore) | Indicated by the supplied endpoint region; Neon dashboard not checked |
| API | https://synq-fde-pilot-eni9.onrender.com | Operator-provided Render dashboard |
| Swagger | https://synq-fde-pilot-eni9.onrender.com/docs | URL supplied for the deployed service; not reopened here |
| Deployed commit | `f71a8ef` | Render dashboard screenshot; commit also exists locally |

## 2. Production database configuration

The application reads `DATABASE_URL` through [app/config.py](../app/config.py). [SQLAlchemy](../app/database.py) creates an engine with connection health checks. [Alembic](../alembic/env.py) reads the same variable and uses a new connection for each migration run. `NEON_POOLED_URL` and `NEON_DIRECT_URL` are operator labels; the application does **not** read them automatically. To use either endpoint, supply its value as `DATABASE_URL` to that process.

The deployment is reported to use a **pooled** Neon endpoint for the Render application. A **direct** connection is the appropriate choice for schema migrations and backups because those operations can require one continuous session. Neon's [connection guide](https://neon.com/docs/connect/connection-pooling) documents this distinction. The supplied screenshots do not establish which endpoint the migration process used, and Codex did not inspect Render's secret settings. No connection string or password belongs in this record.

Each ingestion request uses one database transaction to record an event and update current document state. The code takes a transaction-scoped PostgreSQL advisory lock for the authenticated company and locks an existing document row with `FOR UPDATE`. These locks end with the transaction and do not rely on session state surviving a pooled connection.

## 3. Schema and migration evidence

The repository has one migration, `0001_initial_schema`, which defines `companies`, `credentials`, `documents`, and `events`. Alembic records the applied revision in `alembic_version`. The [local verification record](local-verification.md) shows that revision on both the local development and `synq_test` databases.

The operator-provided rehearsal output shows an initially empty table list, migration revision `0001_initial_schema (head)`, and the final tables `alembic_version`, `companies`, `credentials`, `documents`, and `events`. It also reports no new upgrade operations on a subsequent check. These are **rehearsal branch** results. A separate production migration transcript, production `alembic current` result, and production table list were not supplied, so those production details remain unverified here.

## 4. Neon migration rehearsal

The operator-provided terminal output identifies branch `migration-rehearsal` and database `synq_rehearsal`. A separate [Neon branch](https://neon.com/docs/introduction/branching) isolates rehearsal writes from its parent, protecting production data while a migration is tested.

| Rehearsal step | Operator-provided terminal result |
| --- | --- |
| Before migration | `[]` (no tables listed) |
| Migration | `0001_initial_schema (head)` |
| After migration | `alembic_version`, `companies`, `credentials`, `documents`, `events` |
| Follow-up upgrade check | No new upgrade operations detected |
| Final result | `SUCCESS: Neon migration rehearsal completed.` |

Codex did not rerun the migration or independently inspect this Neon branch. The screenshot supports the rehearsal result, not the production database's migration status.

## 5. Demo credentials

| Company | Identity | Role |
| --- | --- | --- |
| Alder | `alder_feed` | feed |
| Alder | `alder_operations` | operations |
| Alder | `alder_finance` | finance |
| Birch | `birch_feed` | feed |
| Birch | `birch_operations` | operations |
| Birch | `birch_finance` | finance |

The operator-provided terminal screenshot reports **all six Neon credentials verified** for the identities and roles above. It states that token values were not printed in the verification output. This is an aggregate operator-observed result; Codex did not independently query Neon credentials. The separate [local record](local-verification.md) verifies the six local identities. The provisioner stores token hashes in PostgreSQL and saves one-time bearer tokens in ignored `.local-secrets/` files. Do not put tokens, hashes, or database secrets in Git, evidence, screenshots, or logs.

## 6. Fixture replay and idempotency

The [local replay evidence](local-verification.md) records **11 successful operations, one expected HTTP `409`, zero unexpected failures, and 12 fixture lines**. It records an unchanged fixture SHA-256 around that local replay. The fixture is sent in order through authenticated `POST /events`; the final Alder conflict is intentional.

The implementation treats an unchanged event ID and JSON payload as a retry, records stale and duplicate-revision events, rejects changed business fields at an already recorded revision, and keeps the highest document revision current. JSON key order does not change retry equality. These behaviors are covered by [event tests](../tests/test_events.py). A separate Neon replay log was not available, so the local counts are **not** evidence of a production replay.

## 7. Database state

The sanitized **local** state report recorded:

| Company | Documents | Historical events |
| --- | ---: | ---: |
| Alder | 5 | 9 |
| Birch | 1 | 1 |

Alder had six applied, two stale, and one duplicate-revision event; Birch had one applied event. Alder `terms-03` remained withdrawn at revision 4, and a delayed revision 3 did not restore it. These figures come from [local verification](local-verification.md). No production row counts were supplied, so Neon state is **not independently verified**.

## 8. Automated tests

The local evidence records **17 PostgreSQL integration tests passed, zero failed**, including the test that uses two simultaneous requests on separate PostgreSQL connections. The suite covers feed and reader authentication, role and company isolation, retries, stale and conflicting revisions, withdrawals and restoration, citations, missing evidence, and conflicting answers. See [event tests](../tests/test_events.py) and [answer tests](../tests/test_answers.py).

Seven additional local answer checks were reported for this task, but their individual output was not supplied here. They are distinct from the 17-test suite and from checks against the Render deployment.

## 9. Remote verification

The operator-provided terminal screenshot shows **`PASS: Remote liveness`** and **`PASS: Remote Neon readiness`**. The implementation makes `/health/ready` execute `SELECT 1` against the configured PostgreSQL database. The screenshot records a successful remote readiness check; it does not reveal the configured Neon branch or connection URL.

The same operator-provided evidence shows `SUCCESS: All 8 remote answer checks passed.` with `Verified at: 2026-12-17T22:27:42.9186981+05:30`. This is an **aggregate** observed result. Individual response bodies, status codes, citations, and role cases were not captured in the supplied evidence, so they are not described here. Codex did not rerun these requests; the public endpoints were inaccessible from its review environment.

## 10. Known limitations

- The operator-provided Render dashboard screenshot showed a **Free** instance and an inactivity spin-down warning. Render [documents idle spin-down and cold starts](https://render.com/docs/free). Codex did not independently recheck the current plan.
- The pilot supports the structured payment-terms question and exact supporting lines. It has no UI, external document connector, or model account.
- Readiness checks database connectivity, not whether the schema revision matches the code.

## 11. Recovery and operations

Check the public `/health/live` and `/health/ready` URLs, then inspect the service's Render logs and Neon connection status if readiness fails. Confirm that Render supplies a valid `DATABASE_URL` without printing its value. Compare the app's deployed revision with the intended Git commit in the Render dashboard. For a repeatable offline demonstration, use the Docker Compose procedure in [README.md](../README.md).

For a bad application release, stop new ingestion, retain the Neon database and event history, and return to the last compatible application image. Rehearse schema changes on an isolated branch before a production migration. See [OPERATIONS.md](../OPERATIONS.md) for the local backup and recovery procedure. This document contains no destructive production commands.

## 12. Deployment summary

| Component or check | Status | Basis |
| --- | --- | --- |
| Source, Dockerfile, API routes, and migration | Inspected | Repository and configuration review only |
| Local migration, fixture replay, state, and 17 tests | Passed historically | [Recorded local evidence](local-verification.md) |
| Render Live deployment and revision `f71a8ef` | Observed in supplied screenshot | Dashboard showed successful deploy in 47.4 seconds; not rerun |
| Remote liveness and Neon readiness | Observed in supplied screenshot | Terminal showed two PASS results; not rerun |
| Neon `migration-rehearsal` / `synq_rehearsal` | Observed in supplied terminal output | Empty before, five tables and head revision after; not rerun |
| Production migration revision and table state | Not independently reverified | Rehearsal output does not establish production schema |
| Six Neon demo credentials | Observed in supplied screenshot | Aggregate verification, no tokens printed; not rerun |
| Eight remote answer checks | Observed in supplied screenshot | Aggregate success at the timestamp above; individual responses unavailable |
| Render Free plan | Observed in supplied screenshot | Free instance and spin-down warning shown then; current plan not rechecked |
| Frontend or model account | Not applicable | Neither is required by the exercise |
