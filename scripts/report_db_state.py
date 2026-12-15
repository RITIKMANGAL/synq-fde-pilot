"""Print a sanitized, read-only summary of the configured PostgreSQL database."""

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Company, Document, Event


def main() -> None:
    with SessionLocal() as session:
        companies = session.scalars(select(Company).order_by(Company.name)).all()
        for company in companies:
            event_count = session.scalar(select(func.count()).select_from(Event).where(Event.company_id == company.id))
            document_count = session.scalar(select(func.count()).select_from(Document).where(Document.company_id == company.id))
            print(f"Company: {company.name} | documents: {document_count} | events: {event_count}")
            for document in session.scalars(
                select(Document).where(Document.company_id == company.id).order_by(Document.document_id)
            ):
                print(
                    f"  Document: {document.document_id} | latest revision: {document.latest_revision} "
                    f"| withdrawn: {document.is_withdrawn}"
                )
            for status, count in session.execute(
                select(Event.status, func.count()).where(Event.company_id == company.id).group_by(Event.status).order_by(Event.status)
            ):
                print(f"  Event status: {status} | count: {count}")
        if not companies:
            print("No companies found.")


if __name__ == "__main__":
    main()
