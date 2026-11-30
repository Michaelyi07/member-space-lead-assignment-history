"""crm_lead + crm_change_log (stub schema)

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crm_lead",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("org_id", pg.UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("site_id", pg.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("owner_user_id", pg.UUID(as_uuid=True), nullable=True),
        sa.Column("follow_up_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("initial_score", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("source_detail", sa.String(length=255), nullable=True),
        sa.Column("company_name", sa.String(length=255), nullable=True),
        sa.Column("contact_name", sa.String(length=255), nullable=True),
        sa.Column("mobile_masked", sa.String(length=32), nullable=True),
        sa.Column("mobile_digest", sa.String(length=64), nullable=True, index=True),
        sa.Column("disqualify_reason", sa.String(length=255), nullable=True),
        sa.Column("company_id", pg.UUID(as_uuid=True), nullable=True),
        sa.Column("contact_id", pg.UUID(as_uuid=True), nullable=True),
        sa.Column("converted_opportunity_id", pg.UUID(as_uuid=True), nullable=True),
    )
    op.create_table(
        "crm_change_log",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("object_type", sa.String(length=64), nullable=False),
        sa.Column("object_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("before", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("after", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("actor", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("operation_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_crm_change_log_object_time",
        "crm_change_log",
        ["object_type", "object_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_crm_change_log_object_time", table_name="crm_change_log")
    op.drop_table("crm_change_log")
    op.drop_table("crm_lead")
