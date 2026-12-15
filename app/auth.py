import hashlib
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Credential

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedCredential:
    credential_id: UUID
    company_id: UUID
    identity: str
    role: str


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_credential(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedCredential:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    with SessionLocal() as session:
        credential = session.scalar(
            select(Credential).where(Credential.token_hash == hash_token(credentials.credentials))
        )
        if credential is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return AuthenticatedCredential(
            credential_id=credential.id,
            company_id=credential.company_id,
            identity=credential.identity,
            role=credential.role,
        )


def require_feed(
    credential: AuthenticatedCredential = Depends(get_credential),
) -> AuthenticatedCredential:
    if credential.role != "feed":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Feed credentials required")
    return credential


def require_reader(
    credential: AuthenticatedCredential = Depends(get_credential),
) -> AuthenticatedCredential:
    if credential.role not in ("operations", "finance"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Reader credentials required")
    return credential
