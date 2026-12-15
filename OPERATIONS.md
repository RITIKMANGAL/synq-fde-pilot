# Local operations

## Start and check

Copy `.env.example` to `.env`, replace its disposable password for your local instance, then run `docker compose up --build -d db api`. Apply the schema with `docker compose run --rm api alembic upgrade head` on a fresh database. `GET /health/live` checks the API process. `GET /health/ready` executes `SELECT 1` against PostgreSQL; it does not check the migration version. Check `docker compose ps` and `docker compose exec db pg_isready -U synq -d synq`. Check `alembic current` against the same `DATABASE_URL` used by the API.

## Diagnose requests

- `401`: missing or invalid bearer token. Confirm the correct token was supplied without printing it; re-provision only if recovery of the original token is impossible.
- `403`: credential role is wrong. Feed credentials ingest; Operations and Finance credentials read.
- `409`: the event ID has changed contents, or a document revision conflicts with recorded business fields. The last Alder fixture event is an expected `409`. Compare event ID, document ID, revision, and allowed business fields within the correct company.
- `422`: malformed event or answer body. Check required fields, positive revision, operation-specific fields, and absence of `company_id`.
- Repeated `5xx`: check `docker compose logs --tail 100 api db`, readiness, migration version, and database connectivity. Do not log bearer tokens or restricted excerpts while investigating.

For ingestion diagnosis, run `python -m scripts.report_db_state` with `DATABASE_URL` set to the intended database. The report includes company names, document IDs and revision state, and counts; it excludes token hashes, suppliers, excerpts, and event JSON. Check whether a stale event was retained without replacing the latest document state. A failed transaction can be retried using the same event ID and unchanged JSON.

## Verify an answer with the customer

Use the reader role the customer uses. For every citation, locate the current document ID and revision, verify it is not withdrawn and is visible to that role, and compare the cited `line` byte for byte with the source excerpt. Confirm all visible supporting lines agree. Treat `insufficient_evidence` and `conflicting_evidence` as abstentions; do not pick a term from an older or hidden revision.

## Backup, recovery, and rollback

Before a schema change, take a database backup to a protected location, for example `docker compose exec -T db pg_dump -U synq -d synq -Fc > local-backup.dump`. Keep the dump outside source control and the Docker build context. Rehearse restoration into a **new** disposable database with `pg_restore`, then verify migration version, counts, and representative answers before considering any cutover. Never restore over the live database without a reviewed recovery plan.

If a release behaves badly, stop new ingestion at the API entry point, preserve PostgreSQL and its volume, and redeploy the last compatible application image. Check the queued or failed event IDs before resuming ingestion; retries are safe for unchanged payloads. Do not run a destructive Alembic downgrade or delete event rows to roll back an application release. If the schema is incompatible with the previous image, prepare a forward compatibility fix and rehearse it on a disposable copy.

Apply migrations explicitly before routing traffic to a new image. Rehearse against a disposable database or branch, check the generated DDL and application compatibility, and keep app and migration `DATABASE_URL` pointed to the intended database. The app uses SQLAlchemy's default connection pool; Alembic uses a `NullPool`. Ingestion uses transaction-scoped PostgreSQL advisory locks and row locks, so correctness does not depend on connection session state between transactions. A future Neon deployment must verify the chosen direct or pooled URL and behavior on Neon; this has not been done locally.

## Known limits and next priority

This pilot supports only the literal payment-terms question and exact `Payment terms: net N days.` lines. It has no UI, external connectors, or model account. Readiness checks connectivity rather than schema version. The next priority after local evidence is a disposable Neon migration rehearsal and real Neon smoke check, followed by a documented deployment and recovery drill.
