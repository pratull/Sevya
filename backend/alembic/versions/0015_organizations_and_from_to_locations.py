"""Add organizations table, organization_id FKs, and From/To destination fields

Revision ID: 0015_orgs_from_to
Revises: 0014_booking_service_details
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0015_orgs_from_to"
down_revision: Union[str, Sequence[str], None] = "0014_booking_service_details"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("registration_number", sa.String(length=100), nullable=True),
        sa.Column("contact_person", sa.String(length=150), nullable=False),
        sa.Column("contact_mobile", sa.String(length=15), nullable=False),
        sa.Column("contact_email", sa.String(length=255), nullable=True),
        sa.Column("address", sa.String(length=255), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("state", sa.String(length=100), nullable=True),
        sa.Column("pincode", sa.String(length=10), nullable=True),
        sa.Column("service_categories", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="approved", nullable=False),
        sa.Column("admin_remarks", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("owner_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_organizations_organization_code", "organizations", ["organization_code"], unique=True)
    op.create_index("ix_organizations_contact_mobile", "organizations", ["contact_mobile"], unique=True)
    op.create_index("ix_organizations_owner_user_id", "organizations", ["owner_user_id"], unique=True)
    op.create_index("ix_organizations_status", "organizations", ["status"], unique=False)
    op.create_index("ix_organizations_is_active", "organizations", ["is_active"], unique=False)

    op.add_column("employees", sa.Column("organization_id", sa.String(length=36), nullable=True))
    op.create_index("ix_employees_organization_id", "employees", ["organization_id"], unique=False)
    op.create_foreign_key(
        "fk_employees_organization_id",
        "employees",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("bookings", sa.Column("organization_id", sa.String(length=36), nullable=True))
    op.create_index("ix_bookings_organization_id", "bookings", ["organization_id"], unique=False)
    op.create_foreign_key(
        "fk_bookings_organization_id",
        "bookings",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("bookings", sa.Column("destination_name", sa.String(length=200), nullable=True))
    op.add_column("bookings", sa.Column("destination_address", sa.String(length=255), nullable=True))
    op.add_column("bookings", sa.Column("destination_city", sa.String(length=100), nullable=True))
    op.add_column("bookings", sa.Column("destination_state", sa.String(length=100), nullable=True))
    op.add_column("bookings", sa.Column("destination_pincode", sa.String(length=10), nullable=True))
    op.add_column("bookings", sa.Column("destination_latitude", sa.Numeric(9, 6), nullable=True))
    op.add_column("bookings", sa.Column("destination_longitude", sa.Numeric(9, 6), nullable=True))


def downgrade() -> None:
    op.drop_column("bookings", "destination_longitude")
    op.drop_column("bookings", "destination_latitude")
    op.drop_column("bookings", "destination_pincode")
    op.drop_column("bookings", "destination_state")
    op.drop_column("bookings", "destination_city")
    op.drop_column("bookings", "destination_address")
    op.drop_column("bookings", "destination_name")
    op.drop_constraint("fk_bookings_organization_id", "bookings", type_="foreignkey")
    op.drop_index("ix_bookings_organization_id", table_name="bookings")
    op.drop_column("bookings", "organization_id")

    op.drop_constraint("fk_employees_organization_id", "employees", type_="foreignkey")
    op.drop_index("ix_employees_organization_id", table_name="employees")
    op.drop_column("employees", "organization_id")

    op.drop_index("ix_organizations_is_active", table_name="organizations")
    op.drop_index("ix_organizations_status", table_name="organizations")
    op.drop_index("ix_organizations_owner_user_id", table_name="organizations")
    op.drop_index("ix_organizations_contact_mobile", table_name="organizations")
    op.drop_index("ix_organizations_organization_code", table_name="organizations")
    op.drop_table("organizations")
