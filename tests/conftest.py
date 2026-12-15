import os
from urllib.parse import urlsplit

import pytest
from dotenv import dotenv_values

test_database_url = os.getenv("TEST_DATABASE_URL") or dotenv_values(".env").get("TEST_DATABASE_URL")
if not test_database_url:
    pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL test database", allow_module_level=True)

parsed_test_url = urlsplit(test_database_url)
if not parsed_test_url.scheme.startswith("postgresql"):
    raise RuntimeError("TEST_DATABASE_URL must use PostgreSQL; SQLite is not supported")
if "test" not in parsed_test_url.path.lower():
    raise RuntimeError("TEST_DATABASE_URL database name must contain 'test' to prevent data loss")

# app.database reads DATABASE_URL when imported. Redirect it to the explicitly
# named test database before importing the app.
os.environ["DATABASE_URL"] = test_database_url

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Company, Credential
from app.auth import hash_token


@pytest.fixture(scope="session", autouse=True)
def require_migrated_test_database():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1 FROM alembic_version"))
            connection.execute(text("SELECT 1 FROM credentials LIMIT 0"))
    except Exception as exc:
        pytest.fail(
            "Apply the Alembic migration to TEST_DATABASE_URL before running integration tests: "
            f"{exc}"
        )


@pytest.fixture(autouse=True)
def empty_test_tables(require_migrated_test_database):
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE TABLE events, documents, credentials, companies CASCADE"))


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def add_credential():
    def add(role: str, identity: str, company_name: str = "Alder") -> tuple[dict[str, str], str]:
        token = f"test-token-{identity}-{company_name}"
        with SessionLocal.begin() as session:
            company = session.scalar(select_company(company_name))
            if company is None:
                company = Company(name=company_name)
                session.add(company)
                session.flush()
            session.add(
                Credential(
                    company_id=company.id,
                    identity=identity,
                    role=role,
                    token_hash=hash_token(token),
                )
            )
        return {"Authorization": f"Bearer {token}"}, token

    return add


def select_company(company_name: str):
    from sqlalchemy import select

    return select(Company).where(Company.name == company_name)
