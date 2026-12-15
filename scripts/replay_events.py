"""Replay events.jsonl in order through authenticated POST /events."""

import json
import os
import sys
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = PROJECT_ROOT / "events.jsonl"
ALLOWED_SUCCESS_STATUSES = {"applied", "stale", "retry", "duplicate_revision"}


def main() -> int:
    base_url = os.getenv("SYNQ_API_URL", "http://localhost:8000").rstrip("/")
    feed_tokens = {
        "alder_feed": os.getenv("ALDER_FEED_TOKEN"),
        "birch_feed": os.getenv("BIRCH_FEED_TOKEN"),
    }
    missing = [feed for feed, token in feed_tokens.items() if not token]
    if missing:
        print(f"Missing feed token environment variable(s): {', '.join(missing)}", file=sys.stderr)
        return 2

    records: list[tuple[int, dict | None, str | None]] = []
    for line_number, line in enumerate(FIXTURE_PATH.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError("line must contain a JSON object")
            records.append((line_number, record, None))
        except (json.JSONDecodeError, ValueError) as exc:
            records.append((line_number, None, str(exc)))

    last_alder_index = max(
        (index for index, (_, record, _) in enumerate(records) if record and record.get("feed") == "alder_feed"),
        default=-1,
    )
    successful = 0
    expected_conflicts = 0
    failed = 0

    # One client and one request at a time preserve fixture file order.
    with httpx.Client(base_url=base_url, timeout=20.0) as client:
        for index, (line_number, record, parse_error) in enumerate(records):
            if record is None:
                print(f"FAIL line={line_number}: invalid JSON fixture record ({parse_error})")
                failed += 1
                continue

            feed = record.get("feed")
            event = record.get("event")
            if not isinstance(feed, str) or feed not in feed_tokens or not isinstance(event, dict):
                print(f"FAIL line={line_number}: missing or invalid feed/event wrapper")
                failed += 1
                continue

            event_id = event.get("event_id", "unknown")
            try:
                response = client.post(
                    "/events",
                    headers={"Authorization": f"Bearer {feed_tokens[feed]}"},
                    json=event,
                )
            except httpx.HTTPError as exc:
                print(f"FAIL line={line_number} feed={feed} event={event_id}: request failed ({type(exc).__name__})")
                failed += 1
                continue

            if index == last_alder_index:
                if response.status_code == 409:
                    print(f"EXPECTED-CONFLICT line={line_number} feed={feed} event={event_id} HTTP 409")
                    expected_conflicts += 1
                else:
                    print(f"FAIL line={line_number} feed={feed} event={event_id}: expected HTTP 409, got {response.status_code}")
                    failed += 1
                continue

            try:
                response_body = response.json()
            except ValueError:
                response_body = {}
            response_status = response_body.get("status") if isinstance(response_body, dict) else None
            if 200 <= response.status_code < 300 and response_status in ALLOWED_SUCCESS_STATUSES:
                print(f"PASS line={line_number} feed={feed} event={event_id} HTTP {response.status_code} status={response_status}")
                successful += 1
            else:
                print(f"FAIL line={line_number} feed={feed} event={event_id}: HTTP {response.status_code} status={response_status}")
                failed += 1

    total = len(records)
    print(f"Replay complete: {successful} successful, {expected_conflicts} expected conflicts, {failed} failed, {total} lines")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
