# Synq AI FDE pilot

This service helps a procurement team find current supplier payment terms and show the exact document line behind an answer. It handles duplicate and out-of-order feed events, withdrawn documents, two companies with overlapping IDs, and documents restricted to Finance.

The local service is implemented and a Render deployment backed by Neon was reported on December 17, 2026. See [local verification](evidence/local-verification.md) and [deployment evidence](evidence/neon-deployment.md) for what was recorded and what still needs independent confirmation.

## Live deployment

- API: https://synq-fde-pilot-eni9.onrender.com
- Swagger documentation: https://synq-fde-pilot-eni9.onrender.com/docs
- Hosting: Render Docker service; database: Neon PostgreSQL.
- Deployment source revision reported as `f71a8ef`. The commit exists in this repository; its association with the running Render service has not been independently verified here.

The Render free instance may sleep after inactivity, so its first request can take longer. The endpoints and reported remote checks are described in [Neon deployment evidence](evidence/neon-deployment.md). The live service could not be reached from this workspace during this documentation review.

## What it does

- `POST /events` accepts one event from a feed credential. It records history and keeps the highest document revision current. An unchanged retry succeeds; changed contents or conflicting business fields return `409`.
- `POST /answers` reads only the authenticated company's current, visible documents. It answers the supported payment-terms question with exact citations or abstains when evidence is missing or contradictory.
- Alder and Birch each have one feed, one Operations reader, and one Finance reader. Company and role come from the bearer credential, never the request body.
- PostgreSQL transactions and a per-company transaction lock protect simultaneous ingestion. The integration suite uses real PostgreSQL connections.

The stack is Python 3.12, FastAPI, PostgreSQL 16, SQLAlchemy 2, Psycopg 3, Alembic, Docker Compose, and pytest. The API reads `DATABASE_URL`; Alembic uses the same setting. Compose connects to `db:5432`; host commands use `localhost:5433`.

```text
app/                 API, authentication, schemas, database models
alembic/             versioned database migration
scripts/             credential setup, fixture replay, state report, local finalization
tests/               PostgreSQL integration tests
events.jsonl         supplied feed fixture; keep unchanged
evidence/            sanitized local verification record
```

## Start locally

From a clean checkout, with Docker running:

```powershell
Copy-Item .env.example .env
# Edit .env: choose a local password and update both database URLs to match it.
docker compose up -d db
docker compose run --rm -T api python -m alembic upgrade head
docker compose up -d --build api
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
```

`/health/live` checks the API process. `/health/ready` executes `SELECT 1` against PostgreSQL; it does not check the migration version. The API never creates tables on startup. Stop the app with `docker compose stop api`; stop both services with `docker compose stop api db`. Do not use `docker compose down -v` on a database whose records you need.

`.env` and `.local-secrets/` are excluded from Git and Docker builds. `.env.example` contains disposable example values, not production secrets. Keep bearer tokens out of shared commands, logs, screenshots, and the source archive.

## Credentials and fixture replay

For a new local database, `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\provision_demo_credentials.ps1` creates or verifies these six identities and saves tokens privately in `.local-secrets/demo-credentials.txt`:

| Company | Feed | Operations | Finance |
| --- | --- | --- | --- |
| Alder | `alder_feed` | `alder_operations` | `alder_finance` |
| Birch | `birch_feed` | `birch_operations` | `birch_finance` |

The provisioner uses `app.provision_credential`, stores only token hashes in PostgreSQL, and skips an existing identity only when its saved token matches. If an identity exists but its plaintext token is lost, stop and follow the targeted recovery guidance in [OPERATIONS.md](OPERATIONS.md); do not clear the database or credentials file.

The complete **local** workflow is `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\finalize_local.ps1`. Run it only with a local Compose database and API. It checks health, provisions or verifies credentials, replays the fixture, verifies state, runs tests in `synq_test`, and writes a sanitized report and source archive. The tests **truncate application tables in `synq_test` only**; dedicate that database to tests. `-ResumeAfterTests` rechecks existing local state and completes packaging without provisioning, replaying, or rerunning tests. Failures create `evidence/finalize-local-diagnostic.log` with redacted diagnostics.

To replay separately, install the pinned Python dependencies (`python -m pip install -r requirements.txt`), then load the two saved feed tokens without displaying them:

```powershell
$saved = Import-Csv .local-secrets/demo-credentials.txt -Delimiter '|' -Header Company,Identity,Role,Token
$env:ALDER_FEED_TOKEN = ($saved | Where-Object Identity -eq alder_feed).Token
$env:BIRCH_FEED_TOKEN = ($saved | Where-Object Identity -eq birch_feed).Token
Get-FileHash events.jsonl -Algorithm SHA256
python scripts/replay_events.py
Get-FileHash events.jsonl -Algorithm SHA256
Remove-Item Env:ALDER_FEED_TOKEN, Env:BIRCH_FEED_TOKEN
```

The replay sends the 12 lines in file order. Expected result: **11 successful responses, one intentional final Alder `409`, zero unexpected failures**. A repeat can return `retry`. Compare the two fixture hashes and never edit `events.jsonl`. `docker compose run --rm -T api python -m scripts.report_db_state` prints a sanitized state summary.

## API examples

Send `Authorization: Bearer <token>` with each POST. Feed tokens can ingest; Operations and Finance tokens can read. Invalid tokens return `401`; the wrong role returns `403`; invalid event or answer fields return `422`. The body must not contain `company_id`.

`POST /events` accepts one event, without the fixture's outer `feed` wrapper:

```json
{"event_id":"manual-001","document_id":"manual-terms","revision":1,"operation":"upsert","supplier":"Kite Bearings","visibility":"operations","excerpt":"Payment terms: net 30 days."}
```

A new accepted event returns `{"status":"applied"}` with HTTP `200`. Other successful statuses are `stale`, `retry`, and `duplicate_revision`. A withdrawal contains only `event_id`, `document_id`, a positive `revision`, and `"operation":"withdraw"`; a higher-revision upsert can restore it. A new event ID with different business fields at an already recorded document revision returns `409`, even if that revision is stale.

`POST /answers` accepts:

```json
{"supplier":"Kite Bearings","question":"What are the payment terms?"}
```

For Alder Operations after the fixture replay, the HTTP `200` response is:

```json
{"status":"answered","net_days":30,"citations":[{"document_id":"terms-02","revision":1,"line":"Payment terms: net 30 days."}]}
```

Finance sees both Finance and Operations documents. Alder Finance therefore gets `conflicting_evidence` for Kite Bearings, with citations for the visible net 45 and net 30 lines and no chosen `net_days`. Missing, withdrawn, or inaccessible evidence returns `insufficient_evidence`, `net_days: null`, empty citations, and a generic reason. Only the literal payment-terms question is supported, ignoring case and surrounding whitespace; another question returns `400`.

Example requests with tokens already loaded privately in PowerShell variables:

```powershell
$saved = Import-Csv .local-secrets/demo-credentials.txt -Delimiter '|' -Header Company,Identity,Role,Token
$feedToken = ($saved | Where-Object Identity -eq alder_feed).Token
$readerToken = ($saved | Where-Object Identity -eq alder_operations).Token
$event = @{ event_id='manual-001'; document_id='manual-terms'; revision=1; operation='upsert'; supplier='Kite Bearings'; visibility='operations'; excerpt='Payment terms: net 30 days.' } | ConvertTo-Json
Invoke-RestMethod http://localhost:8000/events -Method Post -Headers @{ Authorization="Bearer $feedToken" } -ContentType application/json -Body $event
$question = @{ supplier='Kite Bearings'; question='What are the payment terms?' } | ConvertTo-Json
Invoke-RestMethod http://localhost:8000/answers -Method Post -Headers @{ Authorization="Bearer $readerToken" } -ContentType application/json -Body $question
```

Use a separate disposable database for manual event examples if you need the fixture's exact final state.

## PostgreSQL tests

The full suite uses real PostgreSQL, including a race between simultaneous requests on separate connections. `synq_test` must be a dedicated disposable database: each test truncates its application tables. The finalization script creates it if missing, applies Alembic, and runs the suite. To run tests directly after installing dependencies, create `synq_test` once with `docker compose exec -T db createdb -U synq synq_test` (skip that command if it already exists), then:

```powershell
$line = Get-Content .env | Where-Object { $_ -like 'TEST_DATABASE_URL=*' } | Select-Object -First 1
$env:TEST_DATABASE_URL = ($line -split '=', 2)[1]
$env:DATABASE_URL = $env:TEST_DATABASE_URL
python -m alembic upgrade head
python -m pytest -v tests
```

The `.env` test URL must point to `synq_test` on `localhost:5433`. The suite rejects SQLite and database names without `test`.

## Status and next step

Local ingestion, answers, migrations, fixture replay, and PostgreSQL tests are implemented; see [recorded evidence](evidence/local-verification.md) for what was actually run. The pilot supports only the structured payment-terms question and exact `Payment terms: net N days.` lines. It has no UI, external document connector, or model account.

The Render and Neon deployment is reported in [deployment evidence](evidence/neon-deployment.md). Its revision, Neon migration rehearsal, and remote answer checks still need supporting output or independent re-verification before they are presented as verified facts. The submission video and final submission remain pending. Ingestion uses transaction-scoped advisory and row locks, so it does not rely on connection session state between transactions. Keep new records when rolling back a bad application release; see [OPERATIONS.md](OPERATIONS.md).
