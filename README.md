# Synq AI FDE assessment

Python 3.12, FastAPI, PostgreSQL 16, SQLAlchemy 2, Alembic, and Psycopg 3. The API implements authenticated `POST /events` and `POST /answers`. Neon deployment is postponed.

## One-command local finalization

Once Docker, PostgreSQL, the migrated development database, and the API are running, execute `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\finalize_local.ps1` from the project directory. The script checks health and migrations; recovers only the known Alder `alder_feed` identity if its saved token is missing; uses the resumable six-credential provisioner; replays the fixture in order; verifies the fixture hash and database state; creates or reuses the isolated `synq_test` database, migrates it, and runs the full PostgreSQL suite; checks documentation and secret exclusions; builds `dist/synq-fde-pilot-source.zip`; and writes sanitized `evidence/local-verification.md`. It stops on unexpected failures and keeps previously saved tokens and ingested records. It does not reset the development database, print tokens, deploy, commit, or publish anything. The test suite truncates application tables **only in `synq_test`**. Run this command only when `synq_test` is dedicated to these disposable integration tests.

If a previous run already verified all six credentials, replayed the fixture, verified database state, and reported 17 passing PostgreSQL tests, use `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\finalize_local.ps1 -ResumeAfterTests`. This continuation rechecks credentials, the current fixture hash, database state, and migration revisions, then completes documentation, archive, and evidence work. It does not reprovision, replay, create the test database, migrate it, or rerun tests. Evidence labels the replay and test counts as reported by the prior run. Failures write a sanitized phase, operation, exception, and native exit code to `evidence/finalize-local-diagnostic.log`.

## Local startup

1. Copy `.env.example` to `.env` and choose a disposable local database password. The host database port is `5433`; containers use `db:5432`. `.env` is excluded from Git and Docker's build context.
2. Run `docker compose up -d db`.
3. Run `docker compose run --rm api alembic upgrade head` on the new database.
4. Run `docker compose up --build -d api`.
5. Check `http://localhost:8000/health/live` and `http://localhost:8000/health/ready`. Readiness executes `SELECT 1`; it does not verify the schema version.

For host Python development, activate a Python 3.12 virtual environment, run `pip install -r requirements.txt`, then use the `.env` `DATABASE_URL` with `alembic upgrade head` and `uvicorn app.main:app --reload`. The app does not create tables at startup.

## Six private demo credentials

The underlying command creates a company if absent, stores only a SHA-256 token hash, and emits the bearer token once. No credentials are generated automatically.

For a single manual run that captures all six tokens without printing them, use `powershell.exe -NoProfile -File .\scripts\provision_demo_credentials.ps1` from the project directory. It checks PostgreSQL health and existing identities first, stops safely on duplicates, and saves tokens to ignored `.local-secrets/demo-credentials.txt` with restricted Windows permissions. If a later identity fails, earlier saved tokens remain. Do not run this script and the six individual commands against the same database.

The wrapper is resumable. It skips an identity only when the saved token matches its database hash. If a database identity exists without a saved token, it stops; a hash cannot recover the plaintext token. Docker stdout and stderr are captured in memory, so no temporary token output files are created.

### Recover an identity whose token was lost

First verify that `.local-secrets/demo-credentials.txt` has no token for the affected company and identity. Preserve any other saved tokens. If the plaintext token cannot be found in your private storage, **manually revoke only that credential** after confirming the company, identity, and role. For the observed Alder feed case, open `docker compose exec db psql -U synq -d synq` and run this selection first:

```sql
BEGIN;
SELECT cr.id, c.name, cr.identity, cr.role
FROM credentials cr JOIN companies c ON c.id = cr.company_id
WHERE c.name = 'Alder' AND cr.identity = 'alder_feed'
FOR UPDATE OF cr;
```

Continue only if exactly the intended Alder feed credential was selected. Then run the deletion within that same transaction:

```sql
DELETE FROM credentials cr USING companies c
WHERE cr.company_id = c.id AND c.name = 'Alder'
  AND cr.identity = 'alder_feed' AND cr.role = 'feed'
RETURNING cr.identity;
```

Confirm exactly one intended identity was returned. Only then run:

```sql
COMMIT;
```

Use `ROLLBACK;` instead of `COMMIT;` if the selected row is unexpected. This revokes only the lost credential; it does not reset companies, documents, events, or migrations. Then rerun `powershell.exe -NoProfile -File .\scripts\provision_demo_credentials.ps1`. It verifies and skips identities whose tokens are already saved, and creates the missing Alder feed credential. Do not delete the `.local-secrets` file or database records as a workaround.

### Alternative: provision identities individually

Use these commands only if the wrapper has not already started provisioning against this database. Each prints a one-time token to your terminal; save it privately.

```powershell
docker compose run --rm api python -m app.provision_credential --company Alder --identity alder_feed --role feed
docker compose run --rm api python -m app.provision_credential --company Alder --identity alder_operations --role operations
docker compose run --rm api python -m app.provision_credential --company Alder --identity alder_finance --role finance
docker compose run --rm api python -m app.provision_credential --company Birch --identity birch_feed --role feed
docker compose run --rm api python -m app.provision_credential --company Birch --identity birch_operations --role operations
docker compose run --rm api python -m app.provision_credential --company Birch --identity birch_finance --role finance
```

Use `Authorization: Bearer <token>`. Keep tokens out of source control, `.env.example`, shared logs, screenshots, and the submission archive. Feed credentials ingest; Operations and Finance credentials read. Company and role come from the credential, never the request body.

## Fixture replay and expected results

Use a fresh database for a clean run. If the six-credential script was used, load the two feed tokens into the current PowerShell session without displaying them:

```powershell
$demoCredentials = Import-Csv .local-secrets/demo-credentials.txt -Delimiter '|' -Header Company,Identity,Role,Token
$env:ALDER_FEED_TOKEN = ($demoCredentials | Where-Object Identity -eq 'alder_feed').Token
$env:BIRCH_FEED_TOKEN = ($demoCredentials | Where-Object Identity -eq 'birch_feed').Token
```

If credentials were provisioned individually, set the two feed token variables from the privately saved one-time output instead. Then replay:

```powershell
Get-FileHash events.jsonl -Algorithm SHA256
python scripts/replay_events.py
Get-FileHash events.jsonl -Algorithm SHA256
docker compose run --rm api python -m scripts.report_db_state
```

The script reads all 12 lines in order, sends only each line's `event` to authenticated `POST /events`, reports each result, and exits non-zero on unexpected failures. The expected clean summary is **11 successful, 1 expected final Alder `409`, 0 failed**. A repeat can return `retry`. The two fixture hashes must match. Set `SYNQ_API_URL` if the API is not on `http://localhost:8000`. The state reporter prints company names, document IDs, revisions, withdrawal flags, and event counts/statuses; it excludes tokens and excerpts.

## API examples

`POST /events` accepts one event such as `{"event_id":"manual-001","document_id":"manual-terms","revision":1,"operation":"upsert","supplier":"Kite Bearings","visibility":"operations","excerpt":"Payment terms: net 30 days."}`. A withdrawal has only `event_id`, `document_id`, positive `revision`, and `operation: "withdraw"`. Successful machine statuses are `applied`, `stale`, `retry`, and `duplicate_revision`; changed event contents or conflicting business fields return `409`. Malformed bodies return `422`.

`POST /answers` accepts `{"supplier":"Kite Bearings","question":"What are the payment terms?"}` under an Operations or Finance credential. The literal question and supplier match ignore case and surrounding whitespace. Other questions return `400`. A citation has `document_id`, current `revision`, and the exact supporting `line`. `answered` includes `net_days`; `insufficient_evidence` has no citations and a generic reason; `conflicting_evidence` includes visible conflicting citations and no chosen value. Missing and inaccessible evidence use the same insufficient response.

Example PowerShell requests using privately saved tokens:

```powershell
$feedToken = '<alder_feed token>'
$readerToken = '<alder_operations token>'
$eventBody = @{ event_id='manual-001'; document_id='manual-terms'; revision=1; operation='upsert'; supplier='Kite Bearings'; visibility='operations'; excerpt='Payment terms: net 30 days.' } | ConvertTo-Json
Invoke-RestMethod http://localhost:8000/events -Method Post -Headers @{ Authorization="Bearer $feedToken" } -ContentType 'application/json' -Body $eventBody
$answerBody = @{ supplier='Kite Bearings'; question='What are the payment terms?' } | ConvertTo-Json
Invoke-RestMethod http://localhost:8000/answers -Method Post -Headers @{ Authorization="Bearer $readerToken" } -ContentType 'application/json' -Body $answerBody
```

For the clean fixture, Alder Operations gets net 30 from `terms-02`; Alder Finance sees a conflict between `terms-01` net 45 and `terms-02` net 30; Birch gets net 90 from its own `terms-01`. Finch is withdrawn, and Cedar has no supporting payment-terms line. Use a separate disposable database for manual events if you need to preserve these fixture outcomes.

## PostgreSQL tests

Create a disposable test database once, then run the migration and full suite. These PowerShell commands assume `.env` was copied from `.env.example` and the virtual environment is active:

```powershell
docker compose exec db createdb -U synq synq_test
$databaseLine = Get-Content .env | Where-Object { $_ -like 'DATABASE_URL=*' } | Select-Object -First 1
$env:DATABASE_URL = ($databaseLine.Substring(13) -replace 'localhost:\d+/', 'localhost:5433/' -replace '/synq$', '/synq_test')
$env:TEST_DATABASE_URL = $env:DATABASE_URL
python -m alembic upgrade head
python -m pytest -q
```

The suite rejects SQLite and any database name without `test`. It truncates application tables in that dedicated database. The concurrency test waits until two requests use distinct PostgreSQL backend connections before releasing a held advisory lock.

## Operations, evidence, and future deployment

See [OPERATIONS.md](OPERATIONS.md) for readiness, diagnosis, backup, recovery, and safe application rollback; [ENGINEERING_DECISIONS.md](ENGINEERING_DECISIONS.md) for design choices; [LOCAL_EVIDENCE_CHECKLIST.md](LOCAL_EVIDENCE_CHECKLIST.md) for the offline demo; and [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) for pending work.

Both API and migration read `DATABASE_URL`. Compose supplies the API's `db:5432` URL; host commands use `localhost:5433`. Secrets enter through environment variables or ignored `.env`. SQLAlchemy uses its default API connection pool; Alembic uses `NullPool`. Ingestion's transaction-scoped advisory lock and row lock do not depend on state persisting on a connection between transactions. A future Neon deployment must choose and verify direct or pooled connection behavior, rehearse migration on a disposable branch, run a real Neon read smoke check, and document rollback. None of that cloud work is claimed here.
