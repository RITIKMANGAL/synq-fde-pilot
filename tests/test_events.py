from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Barrier, Lock
from time import monotonic, sleep

from fastapi.testclient import TestClient
from sqlalchemy import event as sqlalchemy_event
from sqlalchemy import func, select, text

from app.database import SessionLocal, engine
from app.main import _company_lock_key, app
from app.models import Credential, Document, Event


def upsert(event_id: str, revision: int, **changes) -> dict:
    event = {
        "event_id": event_id,
        "document_id": "terms-01",
        "revision": revision,
        "operation": "upsert",
        "supplier": "Kite Bearings",
        "visibility": "operations",
        "excerpt": "Payment terms: net 30 days.",
    }
    event.update(changes)
    return event


def post(client, headers, event):
    return client.post("/events", headers=headers, json=event)


def test_feed_authentication_and_invalid_token(client, add_credential):
    feed_headers, token = add_credential("feed", "alder_feed")
    assert post(client, feed_headers, upsert("evt-1", 1)).json() == {"status": "applied"}
    assert post(client, {"Authorization": "Bearer invalid-token"}, upsert("evt-2", 2)).status_code == 401
    assert post(client, {}, upsert("evt-3", 3)).status_code == 401
    with SessionLocal() as session:
        credential = session.scalar(select(Credential))
        assert credential.token_hash != token
        assert len(credential.token_hash) == 64


def test_malformed_event_and_request_company_field_are_rejected_without_state_change(client, add_credential):
    headers, _ = add_credential("feed", "alder_feed")
    assert post(client, headers, upsert("evt-1", 0)).status_code == 422
    with_company = upsert("evt-2", 1, company_id="other-company")
    assert post(client, headers, with_company).status_code == 422
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 0


def test_reader_role_cannot_ingest(client, add_credential):
    reader_headers, _ = add_credential("operations", "alder_ops")
    response = post(client, reader_headers, upsert("evt-1", 1))
    assert response.status_code == 403


def test_same_payload_retry_ignores_json_key_order(client, add_credential):
    headers, _ = add_credential("feed", "alder_feed")
    first = upsert("evt-1", 1)
    second = dict(reversed(list(first.items())))
    assert post(client, headers, first).json() == {"status": "applied"}
    assert post(client, headers, second).json() == {"status": "retry"}
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 1


def test_same_event_id_with_changed_payload_conflicts(client, add_credential):
    headers, _ = add_credential("feed", "alder_feed")
    assert post(client, headers, upsert("evt-1", 1)).status_code == 200
    changed = upsert("evt-1", 1, excerpt="Changed contents.")
    assert post(client, headers, changed).status_code == 409


def test_stale_revision_is_recorded_without_replacing_current_state(client, add_credential):
    headers, _ = add_credential("feed", "alder_feed")
    assert post(client, headers, upsert("evt-new", 3, excerpt="New content.")).json() == {"status": "applied"}
    assert post(client, headers, upsert("evt-old", 2, excerpt="Old content.")).json() == {"status": "stale"}
    with SessionLocal() as session:
        document = session.scalar(select(Document))
        assert (document.latest_revision, document.excerpt) == (3, "New content.")
        assert session.scalar(select(func.count()).select_from(Event)) == 2


def test_withdrawal_stale_update_and_higher_revision_restoration(client, add_credential):
    headers, _ = add_credential("feed", "alder_feed")
    assert post(client, headers, upsert("evt-1", 1)).json() == {"status": "applied"}
    withdrawal = {
        "event_id": "evt-4",
        "document_id": "terms-01",
        "revision": 4,
        "operation": "withdraw",
    }
    assert post(client, headers, withdrawal).json() == {"status": "applied"}
    assert post(client, headers, upsert("evt-3", 3)).json() == {"status": "stale"}
    with SessionLocal() as session:
        document = session.scalar(select(Document))
        assert document.latest_revision == 4
        assert document.is_withdrawn is True
        assert document.supplier is document.visibility is document.excerpt is None

    restored = upsert("evt-5", 5, excerpt="Restored content.")
    assert post(client, headers, restored).json() == {"status": "applied"}
    with SessionLocal() as session:
        document = session.scalar(select(Document))
        assert (document.latest_revision, document.is_withdrawn, document.excerpt) == (
            5,
            False,
            "Restored content.",
        )


def test_duplicate_and_conflicting_revision_including_stale_history(client, add_credential):
    headers, _ = add_credential("feed", "alder_feed")
    first = upsert("evt-3a", 3, excerpt="Historical content.")
    assert post(client, headers, first).json() == {"status": "applied"}
    same_revision = upsert("evt-3b", 3, excerpt="Historical content.")
    assert post(client, headers, same_revision).json() == {"status": "duplicate_revision"}
    assert post(client, headers, upsert("evt-5", 5, excerpt="Latest content.")).json() == {"status": "applied"}

    stale_same_revision = upsert("evt-2", 2, excerpt="Stale content.")
    assert post(client, headers, stale_same_revision).json() == {"status": "stale"}
    changed_stale_revision = upsert("evt-2b", 2, excerpt="Conflicting stale content.")
    assert post(client, headers, changed_stale_revision).status_code == 409
    changed_current_revision = upsert("evt-3c", 3, excerpt="Different historical content.")
    assert post(client, headers, changed_current_revision).status_code == 409


def test_company_scope_separates_shared_ids_and_supplier_names(client, add_credential):
    alder_headers, _ = add_credential("feed", "alder_feed", "Alder")
    birch_headers, _ = add_credential("feed", "birch_feed", "Birch")
    alder_event = upsert("evt-1", 1, excerpt="Alder terms.")
    birch_event = upsert("evt-1", 1, excerpt="Birch terms.")
    assert post(client, alder_headers, alder_event).json() == {"status": "applied"}
    assert post(client, birch_headers, birch_event).json() == {"status": "applied"}
    with SessionLocal() as session:
        docs = session.scalars(select(Document).order_by(Document.document_id)).all()
        assert len(docs) == 2
        assert {doc.excerpt for doc in docs} == {"Alder terms.", "Birch terms."}


def test_supplied_fixture_replay_statuses(client, add_credential):
    alder_headers, _ = add_credential("feed", "alder_feed", "Alder")
    birch_headers, _ = add_credential("feed", "birch_feed", "Birch")
    credentials = {"alder_feed": alder_headers, "birch_feed": birch_headers}
    observed = []

    for line in Path("events.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        response = post(client, credentials[record["feed"]], record["event"])
        observed.append((response.status_code, response.json().get("status")))

    assert observed == [
        (200, "applied"),
        (200, "applied"),
        (200, "applied"),
        (200, "stale"),
        (200, "retry"),
        (200, "duplicate_revision"),
        (200, "applied"),
        (200, "applied"),
        (200, "stale"),
        (200, "applied"),
        (200, "applied"),
        (409, None),
    ]


def test_concurrent_same_revision_conflict_uses_separate_postgres_connections(add_credential):
    headers, _ = add_credential("feed", "alder_feed")
    candidates = [
        upsert("evt-left", 7, excerpt="Payment terms: net 30 days."),
        upsert("evt-right", 7, excerpt="Payment terms: net 90 days."),
    ]

    with SessionLocal() as session:
        credential = session.scalar(select(Credential))
        company_id = credential.company_id

    # Hold the same transaction-level lock used by the endpoint. Both requests
    # must reach that lock concurrently and hold separate checked-out PG sessions.
    blocker = engine.connect()
    blocker_transaction = blocker.begin()
    lock_key = _company_lock_key(company_id)
    blocker.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})
    blocker_pid = blocker.execute(text("SELECT pg_backend_pid()")).scalar_one()

    lock_pids: set[int] = set()
    pids_guard = Lock()

    def capture_lock_connection(connection, cursor, statement, parameters, context, executemany):
        if "pg_advisory_xact_lock" in statement:
            pid = connection.connection.driver_connection.execute("SELECT pg_backend_pid()").fetchone()[0]
            with pids_guard:
                lock_pids.add(pid)

    sqlalchemy_event.listen(engine, "before_cursor_execute", capture_lock_connection)
    barrier = Barrier(2)

    def send(candidate):
        with TestClient(app) as isolated_client:
            barrier.wait(timeout=5)
            return post(isolated_client, headers, candidate)

    executor = ThreadPoolExecutor(max_workers=2)
    futures = [executor.submit(send, candidate) for candidate in candidates]
    deadline = monotonic() + 10
    try:
        while monotonic() < deadline:
            with pids_guard:
                if len(lock_pids) == 2 and engine.pool.checkedout() >= 3:
                    break
            sleep(0.01)
        with pids_guard:
            assert len(lock_pids) == 2, f"expected two request connections, got {lock_pids}"
            assert blocker_pid not in lock_pids
        assert engine.pool.checkedout() >= 3, "expected lock holder plus two concurrent request connections"
    finally:
        blocker_transaction.commit()
        blocker.close()
        executor.shutdown(wait=True)
        sqlalchemy_event.remove(engine, "before_cursor_execute", capture_lock_connection)

    responses = [future.result(timeout=10) for future in futures]

    assert sorted(response.status_code for response in responses) == [200, 409]
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 1
        document = session.scalar(select(Document))
        assert document.latest_revision == 7
        assert document.excerpt in {candidate["excerpt"] for candidate in candidates}
