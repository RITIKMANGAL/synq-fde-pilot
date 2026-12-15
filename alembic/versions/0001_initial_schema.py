"""Create the initial Synq backend schema."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("name", name="uq_companies_name"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_companies_name_nonempty"),
    )
    op.create_table(
        "credentials",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("identity", sa.String(length=255), nullable=False),
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("token_hash", name="uq_credentials_token_hash"),
        sa.UniqueConstraint("company_id", "identity", name="uq_credentials_company_identity"),
        sa.CheckConstraint("length(btrim(identity)) > 0", name="ck_credentials_identity_nonempty"),
        sa.CheckConstraint("length(btrim(token_hash)) > 0", name="ck_credentials_token_hash_nonempty"),
        sa.CheckConstraint("role IN ('feed', 'operations', 'finance')", name="ck_credentials_role"),
    )
    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.String(length=255), nullable=False),
        sa.Column("latest_revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column("supplier", sa.String(length=255), nullable=True),
        sa.Column("visibility", sa.String(length=20), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("is_withdrawn", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("company_id", "document_id", name="uq_documents_company_document_id"),
        sa.CheckConstraint("length(btrim(document_id)) > 0", name="ck_documents_document_id_nonempty"),
        sa.CheckConstraint("latest_revision >= 0", name="ck_documents_latest_revision_nonnegative"),
        sa.CheckConstraint("visibility IS NULL OR visibility IN ('operations', 'finance')", name="ck_documents_visibility"),
    )
    op.create_table(
        "events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column("document_id", sa.String(length=255), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(length=20), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("business_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("company_id", "event_id", name="uq_events_company_event_id"),
        sa.CheckConstraint("length(btrim(event_id)) > 0", name="ck_events_event_id_nonempty"),
        sa.CheckConstraint("length(btrim(document_id)) > 0", name="ck_events_document_id_nonempty"),
        sa.CheckConstraint("revision > 0", name="ck_events_revision_positive"),
        sa.CheckConstraint("operation IN ('upsert', 'withdraw')", name="ck_events_operation"),
        sa.CheckConstraint("length(btrim(status)) > 0", name="ck_events_status_nonempty"),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_events_payload_object"),
        sa.CheckConstraint("jsonb_typeof(business_payload) = 'object'", name="ck_events_business_payload_object"),
        sa.CheckConstraint(
            "business_payload - ARRAY['operation', 'supplier', 'visibility', 'excerpt'] = '{}'::jsonb",
            name="ck_events_business_payload_keys",
        ),
        sa.CheckConstraint("business_payload ->> 'operation' = operation", name="ck_events_business_payload_operation"),
        sa.CheckConstraint(
            "(operation = 'upsert' AND business_payload ?& ARRAY['operation', 'supplier', 'visibility', 'excerpt'] "
            "AND jsonb_typeof(business_payload -> 'supplier') = 'string' "
            "AND jsonb_typeof(business_payload -> 'visibility') = 'string' "
            "AND jsonb_typeof(business_payload -> 'excerpt') = 'string' "
            "AND business_payload ->> 'visibility' IN ('operations', 'finance')) "
            "OR (operation = 'withdraw' AND business_payload = '{\"operation\": \"withdraw\"}'::jsonb)",
            name="ck_events_business_payload_fields",
        ),
    )
    op.create_index("ix_events_company_document_revision", "events", ["company_id", "document_id", "revision"])


def downgrade() -> None:
    op.drop_index("ix_events_company_document_revision", table_name="events")
    op.drop_table("events")
    op.drop_table("documents")
    op.drop_table("credentials")
    op.drop_table("companies")
