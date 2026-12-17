# Operations

Use the setup steps in [README.md](README.md) for a new checkout. These commands assume the local Compose database is named `synq` and its user is `synq`; use the values in your private `.env` if you changed them.

## Deployment and environment

The reported deployment uses the GitHub repository as the source for a Docker-based Render service with Neon PostgreSQL. Confirm the active source commit and environment settings in Render before relying on them; this review could not access that dashboard. See [deployment evidence](evidence/neon-deployment.md) for verification status.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | **Required by the code.** FastAPI and Alembic both read it through `app/config.py`. Render should supply the pooled Neon URL for the running API. |
| `NEON_POOLED_URL` | Optional private operator label for the pooled endpoint. The code does not read it automatically; set `DATABASE_URL` from it for application runtime. |
| `NEON_DIRECT_URL` | Optional private operator label for the direct endpoint. Set `DATABASE_URL` from it for a migration or backup process. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local Docker Compose database setup only. Compose constructs the container API's `DATABASE_URL` from these values. |
| `TEST_DATABASE_URL` | Dedicated local PostgreSQL test database. Tests use it and truncate its application tables. Never point it at Neon production. |

Neon [recommends pooled connections for web apps and direct connections for migrations](https://neon.com/docs/connect/connection-pooling). Alembic does not choose a direct URL by itself: the operator must supply it as `DATABASE_URL` when running the migration. Keep URLs in private environment settings, not commands, Markdown, logs, or screenshots. Verify the target branch and database before any migration. The repository has one revision, `0001_initial_schema`; rehearse it on a separate Neon branch before applying a future schema change to production.

For a **read-only** revision check in an operator shell where `NEON_DIRECT_URL` is already set privately:

```powershell
$env:DATABASE_URL = $env:NEON_DIRECT_URL
python -m alembic current
```

Afterward, remove or restore that shell variable before running local commands. The direct and pooled connection values must refer to the intended Neon branch and database; this repository does not validate that choice for you.

## Start, stop, and check

```powershell
docker compose up -d db api
docker compose ps
docker compose exec -T db pg_isready -U synq -d synq
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
docker compose run --rm -T api python -m alembic current
```

Stop both services with `docker compose stop api db`. The live endpoint checks the process. The ready endpoint runs `SELECT 1` against PostgreSQL; check Alembic separately. Do not remove the database volume to stop or roll back the application.

For the reported Render deployment, check `https://synq-fde-pilot-eni9.onrender.com/health/live` and `/health/ready`. A successful ready response proves that the deployed process can query its configured PostgreSQL database; it does not reveal which Neon branch is configured or prove its schema is current. Inspect Render deployment and runtime logs for startup errors, then verify the branch and connection setting privately in Render and Neon. Keep bearer tokens and database URLs out of shared logs.

## Diagnose a problem

| Result | Check |
| --- | --- |
| `401` | Missing or invalid bearer token. Check the saved token privately; never paste it into logs. |
| `403` | Wrong role. Feed credentials ingest; Operations and Finance credentials answer. |
| `409` | Reused event ID with changed JSON, or different business fields at an already recorded document revision. The last Alder fixture event intentionally returns `409`. |
| `422` | Invalid fields, revision, or operation-specific body. Do not send `company_id`. |
| Repeated `5xx` | Check `docker compose logs --tail 100 api db`, readiness, database connectivity, and migration version. Keep tokens and restricted excerpts out of shared logs. |

For ingestion issues, run `docker compose run --rm -T api python -m scripts.report_db_state`. It prints company, document ID, current revision, withdrawal flag, and event counts/statuses without secrets or excerpts. Confirm that a stale event stayed in history without replacing the current document. Retry a failed request with the same event ID and unchanged JSON.

For an answer, check the reader's company and role, then verify that every cited document is current, not withdrawn, and visible to that role. Compare each cited line with the source. When visible lines disagree, the service returns `conflicting_evidence` instead of choosing a value.

If a one-time credential token is lost, its hash cannot recover it. Verify the exact company, identity, and role before revoking only that credential, then use `scripts/provision_demo_credentials.ps1` to create a replacement and save its new token. The local finalization script has an automated recovery path **only** for the known Alder `alder_feed` lost-token case; it preserves all other identities. Do not clear companies, documents, events, or the entire credentials file.

## Backup and safe recovery

Before a schema change, create a PostgreSQL custom-format backup and copy it to the ignored secrets directory. These commands avoid PowerShell 5.1 binary output redirection:

```powershell
docker compose exec -T db pg_dump -U synq -d synq -Fc -f /tmp/synq-backup.dump
docker compose cp db:/tmp/synq-backup.dump .local-secrets/synq-backup.dump
```

Keep the backup in protected storage. Rehearse restoring into a **new** disposable database, never over the live one:

```powershell
docker compose exec -T db createdb -U synq synq_recovery
docker compose cp .local-secrets/synq-backup.dump db:/tmp/synq-backup.dump
docker compose exec -T db pg_restore -U synq -d synq_recovery /tmp/synq-backup.dump
```

After a restore, check its Alembic revision, counts, and representative answers before any cutover. For a bad application release, stop new ingestion, keep PostgreSQL and its volume, and redeploy the last compatible app image. Check pending event IDs before resuming. Do not delete newly ingested records or use a destructive migration downgrade as an application rollback. Rehearse schema changes on a disposable copy first.

For Render, use the last compatible deployment while retaining the Neon database. Confirm application and schema compatibility before routing requests back. Check failed or queued event IDs, then resume ingestion; unchanged retries are safe. Never reset a Neon branch that holds newly ingested records as a release rollback.

## Why the database behaves this way

- A credential supplies company and role. Event and document IDs are unique **within a company**, so the two companies can share IDs and supplier names. See [isolation tests](tests/test_events.py) and [answer tests](tests/test_answers.py).
- `events.payload` keeps the complete normalized JSON for same-ID retries. `events.business_payload` keeps operation and applicable supplier, visibility, and excerpt for same-document, same-revision comparisons. PostgreSQL JSONB comparison ignores key order. Historical stale events remain available for conflict checks.
- Keeping historical events is a deliberate choice: [the stale-revision conflict test](tests/test_events.py) would catch a change that compared only the current document.
- One transaction records an event and updates the document. A transaction-scoped advisory lock serializes feed requests per company; the current document row also uses `FOR UPDATE`. The [concurrency test](tests/test_events.py) checks simultaneous requests on separate PostgreSQL connections. This design does not depend on connection session state between transactions.
- Answers use only each document's latest state. They cite exact supporting lines and abstain if terms are missing or conflicting. See [answer tests](tests/test_answers.py).

## Limits and next verification work

The pilot handles only the literal payment-terms question and exact `Payment terms: net N days.` lines. It has no UI or external connector. Readiness checks database connectivity, not schema version. Render [Free web services can sleep after inactivity](https://render.com/docs/free), so allow for a slow first request if this service is on that plan. The reported Neon migration rehearsal, deployed commit, live database read, and remote answer checks need saved output or independent re-verification; see [deployment evidence](evidence/neon-deployment.md).
