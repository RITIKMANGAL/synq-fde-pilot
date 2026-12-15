import json
from pathlib import Path

def ask(client, headers, supplier="Kite Bearings", question="What are the payment terms?"):
    return client.post("/answers", headers=headers, json={"supplier": supplier, "question": question})


def load_fixture(client, add_credential):
    alder_feed, _ = add_credential("feed", "alder_feed", "Alder")
    birch_feed, _ = add_credential("feed", "birch_feed", "Birch")
    feeds = {"alder_feed": alder_feed, "birch_feed": birch_feed}
    for line in Path("events.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        client.post("/events", headers=feeds[record["feed"]], json=record["event"])


def test_fixture_answers_respect_reader_role_company_and_exact_citations(client, add_credential):
    load_fixture(client, add_credential)
    alder_ops, _ = add_credential("operations", "alder_ops", "Alder")
    alder_finance, _ = add_credential("finance", "alder_finance", "Alder")
    birch_ops, _ = add_credential("operations", "birch_ops", "Birch")
    birch_finance, _ = add_credential("finance", "birch_finance", "Birch")

    assert ask(client, alder_ops, "  kite bearings  ", "  WHAT ARE THE PAYMENT TERMS?  ").json() == {
        "status": "answered",
        "net_days": 30,
        "citations": [{"document_id": "terms-02", "revision": 1, "line": "Payment terms: net 30 days."}],
    }
    finance = ask(client, alder_finance).json()
    assert finance == {
        "status": "conflicting_evidence",
        "net_days": None,
        "citations": [
            {"document_id": "terms-01", "revision": 3, "line": "Payment terms: net 45 days."},
            {"document_id": "terms-02", "revision": 1, "line": "Payment terms: net 30 days."},
        ],
        "reason": "Visible supporting payment terms disagree.",
    }
    for reader in (birch_ops, birch_finance):
        assert ask(client, reader).json() == {
            "status": "answered",
            "net_days": 90,
            "citations": [{"document_id": "terms-01", "revision": 1, "line": "Payment terms: net 90 days."}],
        }


def test_inaccessible_absent_withdrawn_and_missing_terms_share_abstention(client, add_credential):
    load_fixture(client, add_credential)
    ops, _ = add_credential("operations", "alder_ops", "Alder")
    finance, _ = add_credential("finance", "alder_finance", "Alder")
    expected = {
        "status": "insufficient_evidence", "net_days": None,
        "citations": [], "reason": "No accessible supporting payment terms.",
    }
    assert ask(client, ops, "Wren Plastics").json() == expected
    assert ask(client, ops, "Unknown Supplier").json() == expected
    assert ask(client, finance, "Finch Metals").json() == expected
    assert ask(client, finance, "Cedar Components").json() == expected
    assert ask(client, finance, "Wren Plastics").json() == {
        "status": "answered", "net_days": 75,
        "citations": [{"document_id": "terms-05", "revision": 2, "line": "Payment terms: net 75 days."}],
    }


def test_latest_revision_replaces_older_evidence_and_restoration_works(client, add_credential):
    feed, _ = add_credential("feed", "feed")
    reader, _ = add_credential("operations", "reader")
    base = {"document_id": "shared", "supplier": "Kite Bearings", "visibility": "operations", "operation": "upsert"}
    for event_id, revision, excerpt in (("one", 1, "Payment terms: net 30 days."), ("three", 3, "Payment terms: net 60 days.")):
        assert client.post("/events", headers=feed, json={**base, "event_id": event_id, "revision": revision, "excerpt": excerpt}).status_code == 200
    assert ask(client, reader).json()["net_days"] == 60
    assert client.post("/events", headers=feed, json={"event_id": "four", "document_id": "shared", "revision": 4, "operation": "withdraw"}).status_code == 200
    assert ask(client, reader).json()["status"] == "insufficient_evidence"
    assert client.post("/events", headers=feed, json={**base, "event_id": "five", "revision": 5, "excerpt": "Payment terms: net 75 days."}).status_code == 200
    assert ask(client, reader).json()["citations"] == [{"document_id": "shared", "revision": 5, "line": "Payment terms: net 75 days."}]


def test_auth_request_scope_and_unsupported_question(client, add_credential):
    feed, _ = add_credential("feed", "feed")
    reader, _ = add_credential("operations", "reader")
    assert ask(client, {},).status_code == 401
    assert ask(client, {"Authorization": "Bearer invalid"}).status_code == 401
    assert ask(client, feed).status_code == 403
    assert client.post("/answers", headers=reader, json={"supplier": "Kite Bearings", "question": "What are the payment terms?", "company_id": "Birch"}).status_code == 422
    assert ask(client, reader, question="What is the price?").status_code == 400


def test_conflicting_lines_within_visible_excerpt_do_not_choose_value(client, add_credential):
    feed, _ = add_credential("feed", "feed")
    reader, _ = add_credential("operations", "reader")
    event = {"event_id": "one", "document_id": "terms", "revision": 1, "operation": "upsert", "supplier": "Kite Bearings", "visibility": "operations", "excerpt": "Payment terms: net 30 days.\nPayment terms: net 45 days."}
    assert client.post("/events", headers=feed, json=event).status_code == 200
    answer = ask(client, reader).json()
    assert answer["status"] == "conflicting_evidence"
    assert answer["net_days"] is None
    assert [citation["line"] for citation in answer["citations"]] == ["Payment terms: net 30 days.", "Payment terms: net 45 days."]


def test_only_exact_positive_payment_terms_lines_support_answer(client, add_credential):
    feed, _ = add_credential("feed", "feed")
    reader, _ = add_credential("operations", "reader")
    event = {"event_id": "one", "document_id": "terms", "revision": 1, "operation": "upsert", "supplier": "Kite Bearings", "visibility": "operations", "excerpt": "Payment terms: net 0 days.\nSome Payment terms: net 30 days.\nPayment terms: net 30 days. later"}
    assert client.post("/events", headers=feed, json=event).status_code == 200
    assert ask(client, reader).json()["status"] == "insufficient_evidence"
