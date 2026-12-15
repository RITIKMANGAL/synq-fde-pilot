import hashlib
import re

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy import select

from app.auth import AuthenticatedCredential, require_feed, require_reader
from app.answer_schemas import AnswerRequest
from app.database import SessionLocal, engine
from app.event_schemas import EventRequest
from app.models import Document, Event

app = FastAPI(title="Synq AI FDE Assessment")
PAYMENT_TERMS_LINE = re.compile(r"Payment terms: net ([1-9][0-9]*) days\.")


@app.get("/health/live", tags=["health"])
def live() -> dict[str, str]:
    return {"status": "live"}


@app.get("/health/ready", tags=["health"])
def ready() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


def _company_lock_key(company_id) -> int:
    """Return a stable signed 64-bit advisory-lock key for a company."""
    digest = hashlib.sha256(company_id.bytes).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


def _new_event(
    request: EventRequest,
    credential: AuthenticatedCredential,
    status_value: str,
) -> Event:
    return Event(
        company_id=credential.company_id,
        event_id=request.event_id,
        document_id=request.document_id,
        revision=request.revision,
        operation=request.operation,
        payload=request.full_payload(),
        business_payload=request.business_payload(),
        status=status_value,
    )


@app.post("/events", tags=["events"])
def ingest_event(
    request: EventRequest,
    credential: AuthenticatedCredential = Depends(require_feed),
) -> dict[str, str]:
    full_payload = request.full_payload()
    business_payload = request.business_payload()

    with SessionLocal() as session:
        with session.begin():
            # Serializing ingestion per company keeps duplicate checks and document
            # revision updates atomic, including when the first document row is absent.
            session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": _company_lock_key(credential.company_id)},
            )

            existing = session.scalar(
                select(Event).where(
                    Event.company_id == credential.company_id,
                    Event.event_id == request.event_id,
                )
            )
            if existing is not None:
                if existing.payload != full_payload:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="event_id was already used with different contents",
                    )
                return {"status": "retry"}

            revision_events = session.scalars(
                select(Event).where(
                    Event.company_id == credential.company_id,
                    Event.document_id == request.document_id,
                    Event.revision == request.revision,
                )
            ).all()
            if revision_events:
                if any(event.business_payload != business_payload for event in revision_events):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="document revision already has different business fields",
                    )
                session.add(_new_event(request, credential, "duplicate_revision"))
                return {"status": "duplicate_revision"}

            document = session.scalar(
                select(Document)
                .where(
                    Document.company_id == credential.company_id,
                    Document.document_id == request.document_id,
                )
                .with_for_update()
            )

            if document is not None and request.revision == document.latest_revision:
                state_matches = (
                    document.is_withdrawn
                    if request.operation == "withdraw"
                    else not document.is_withdrawn
                    and document.supplier == request.supplier
                    and document.visibility == request.visibility
                    and document.excerpt == request.excerpt
                )
                if not state_matches:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="document revision already has different business fields",
                    )
                session.add(_new_event(request, credential, "duplicate_revision"))
                return {"status": "duplicate_revision"}

            if document is not None and request.revision < document.latest_revision:
                session.add(_new_event(request, credential, "stale"))
                return {"status": "stale"}

            if document is None:
                document = Document(
                    company_id=credential.company_id,
                    document_id=request.document_id,
                    latest_revision=request.revision,
                )
                session.add(document)

            document.latest_revision = request.revision
            if request.operation == "withdraw":
                document.supplier = None
                document.visibility = None
                document.excerpt = None
                document.is_withdrawn = True
            else:
                document.supplier = request.supplier
                document.visibility = request.visibility
                document.excerpt = request.excerpt
                document.is_withdrawn = False

            session.add(_new_event(request, credential, "applied"))
            return {"status": "applied"}


@app.post("/answers", tags=["answers"])
def answer_question(
    request: AnswerRequest,
    credential: AuthenticatedCredential = Depends(require_reader),
) -> dict:
    if request.question.strip().casefold() != "what are the payment terms?":
        raise HTTPException(status_code=400, detail="Unsupported question")

    query = select(Document).where(
        Document.company_id == credential.company_id,
        Document.is_withdrawn.is_(False),
        Document.latest_revision > 0,
        Document.visibility.in_(("operations", "finance") if credential.role == "finance" else ("operations",)),
    )
    with SessionLocal() as session:
        documents = session.scalars(query).all()

    citations = []
    terms = set()
    supplier = request.supplier.strip().casefold()
    for document in documents:
        if document.supplier is None or document.supplier.strip().casefold() != supplier:
            continue
        for line in (document.excerpt or "").splitlines():
            match = PAYMENT_TERMS_LINE.fullmatch(line)
            if match:
                terms.add(int(match.group(1)))
                citations.append({"document_id": document.document_id, "revision": document.latest_revision, "line": line})

    citations.sort(key=lambda citation: (citation["document_id"], citation["revision"], citation["line"]))
    if not citations:
        return {"status": "insufficient_evidence", "net_days": None, "citations": [], "reason": "No accessible supporting payment terms."}
    if len(terms) > 1:
        return {"status": "conflicting_evidence", "net_days": None, "citations": citations, "reason": "Visible supporting payment terms disagree."}
    return {"status": "answered", "net_days": terms.pop(), "citations": citations}
