# Submission checklist

## Local deliverables prepared

- [x] FastAPI source, pinned dependencies, Docker configuration, PostgreSQL schema and Alembic migration.
- [x] Authenticated feed and reader endpoints, fixture replay command, and PostgreSQL integration tests.
- [x] README, operations guidance, engineering decisions, sanitized state reporter, evidence checklist, and AI disclosure draft.
- [x] Local Git repository and source exclusions (verify `git status` before any commit).

## Manual local evidence still pending

- [ ] Provision the six demo credentials and store tokens privately.
- [ ] Run a clean local fixture replay, capture the expected final `409`, fixture hash, and sanitized final database state.
- [ ] Capture current test output, live readiness, and representative reader answers without exposing secrets or restricted excerpts.
- [ ] Review source and staged file list for secrets, then prepare a private repository or source archive.

## Neon deployment and evidence postponed

- [ ] Create disposable Neon database or branch and select direct or pooled connection URL.
- [ ] Rehearse the migration there, deploy the container, and run a real Neon read smoke check.
- [ ] Document the production secret path, safe release rollback, temporary demo access, and offline fallback.

## Video and final submission pending

- [ ] Personally run the checks described in `AI_USAGE_DISCLOSURE.md`, record the 60–90 second video, and disclose Codex use accurately.
- [ ] Submit the private repository link or source archive, run commands, test/replay evidence, operations note, known gaps, and deployment evidence when available.
