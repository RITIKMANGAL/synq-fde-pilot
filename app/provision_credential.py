"""Create one credential and print its bearer token once for local setup."""

import argparse
import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import hash_token
from app.database import SessionLocal
from app.models import Company, Credential


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", required=True, help="Company name to assign the credential to")
    parser.add_argument("--identity", required=True, help="Feed or reader identity label")
    parser.add_argument("--role", required=True, choices=("feed", "operations", "finance"))
    args = parser.parse_args()
    if not args.company.strip() or not args.identity.strip():
        parser.error("company and identity must not be empty")

    token = secrets.token_urlsafe(32)
    try:
        with SessionLocal.begin() as session:
            company = session.scalar(select(Company).where(Company.name == args.company))
            if company is None:
                company = Company(name=args.company)
                session.add(company)
                session.flush()
            session.add(
                Credential(
                    company_id=company.id,
                    identity=args.identity,
                    role=args.role,
                    token_hash=hash_token(token),
                )
            )
    except IntegrityError:
        parser.error("company/identity already has a credential, or the credential could not be stored")

    print(f"Identity: {args.identity}")
    print(f"Company: {args.company}")
    print(f"Role: {args.role}")
    print(f"Bearer token (save it now; it is not stored in plaintext): {token}")


if __name__ == "__main__":
    main()
