from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("name", name="uq_companies_name"),
        CheckConstraint("length(btrim(name)) > 0", name="ck_companies_name_nonempty"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Credential(Base):
    __tablename__ = "credentials"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_credentials_token_hash"),
        UniqueConstraint("company_id", "identity", name="uq_credentials_company_identity"),
        CheckConstraint("length(btrim(identity)) > 0", name="ck_credentials_identity_nonempty"),
        CheckConstraint("length(btrim(token_hash)) > 0", name="ck_credentials_token_hash_nonempty"),
        CheckConstraint("role IN ('feed', 'operations', 'finance')", name="ck_credentials_role"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    identity: Mapped[str] = mapped_column(String(255), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("company_id", "document_id", name="uq_documents_company_document_id"),
        CheckConstraint("length(btrim(document_id)) > 0", name="ck_documents_document_id_nonempty"),
        CheckConstraint("latest_revision >= 0", name="ck_documents_latest_revision_nonnegative"),
        CheckConstraint("visibility IS NULL OR visibility IN ('operations', 'finance')", name="ck_documents_visibility"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    document_id: Mapped[str] = mapped_column(String(255), nullable=False)
    latest_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    supplier: Mapped[str | None] = mapped_column(String(255), nullable=True)
    visibility: Mapped[str | None] = mapped_column(String(20), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_withdrawn: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("company_id", "event_id", name="uq_events_company_event_id"),
        Index("ix_events_company_document_revision", "company_id", "document_id", "revision"),
        CheckConstraint("length(btrim(event_id)) > 0", name="ck_events_event_id_nonempty"),
        CheckConstraint("length(btrim(document_id)) > 0", name="ck_events_document_id_nonempty"),
        CheckConstraint("revision > 0", name="ck_events_revision_positive"),
        CheckConstraint("operation IN ('upsert', 'withdraw')", name="ck_events_operation"),
        CheckConstraint("length(btrim(status)) > 0", name="ck_events_status_nonempty"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_events_payload_object"),
        CheckConstraint("jsonb_typeof(business_payload) = 'object'", name="ck_events_business_payload_object"),
        CheckConstraint(
            "business_payload - ARRAY['operation', 'supplier', 'visibility', 'excerpt'] = '{}'::jsonb",
            name="ck_events_business_payload_keys",
        ),
        CheckConstraint("business_payload ->> 'operation' = operation", name="ck_events_business_payload_operation"),
        CheckConstraint(
            "(operation = 'upsert' AND business_payload ?& ARRAY['operation', 'supplier', 'visibility', 'excerpt'] "
            "AND jsonb_typeof(business_payload -> 'supplier') = 'string' "
            "AND jsonb_typeof(business_payload -> 'visibility') = 'string' "
            "AND jsonb_typeof(business_payload -> 'excerpt') = 'string' "
            "AND business_payload ->> 'visibility' IN ('operations', 'finance')) "
            "OR (operation = 'withdraw' AND business_payload = '{\"operation\": \"withdraw\"}'::jsonb)",
            name="ck_events_business_payload_fields",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    document_id: Mapped[str] = mapped_column(String(255), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    business_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
