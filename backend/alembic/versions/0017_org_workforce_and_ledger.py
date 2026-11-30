"""Extend organizations, employees, and add memberships & financial ledger

Revision ID: 0017_org_workforce_ledger
Revises: 0016_org_license_tax
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0017_org_workforce_ledger"
down_revision: Union[str, Sequence[str], None] = "0016_org_license_tax"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("organization_type", sa.String(length=60), server_default="care_agency", nullable=False))
    op.add_column("organizations", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("organizations", sa.Column("logo_object_key", sa.String(length=500), nullable=True))
    op.add_column("organizations", sa.Column("terms_accepted", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("organizations", sa.Column("commission_rate_percent", sa.Numeric(precision=5, scale=2), server_default="15.00", nullable=False))
    op.add_column("organizations", sa.Column("employee_share_percent", sa.Numeric(precision=5, scale=2), server_default="70.00", nullable=False))
    op.add_column("organizations", sa.Column("approved_by", sa.String(length=36), nullable=True))
    op.add_column("organizations", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key("fk_organizations_approved_by", "organizations", "users", ["approved_by"], ["id"], ondelete="SET NULL")

    op.add_column("employees", sa.Column("department", sa.String(length=100), nullable=True))
    op.add_column("employees", sa.Column("experience", sa.String(length=100), nullable=True))
    op.add_column("employees", sa.Column("skills", sa.String(length=300), nullable=True))
    op.add_column("employees", sa.Column("languages", sa.String(length=200), nullable=True))
    op.add_column("employees", sa.Column("compensation_notes", sa.String(length=255), nullable=True))
    op.add_column("employees", sa.Column("account_status", sa.String(length=20), server_default="active", nullable=False))
    op.create_index("ix_employees_account_status", "employees", ["account_status"], unique=False)

    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("membership_role", sa.String(length=30), server_default="employee", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_org_membership_org_user"),
    )
    op.create_index("ix_organization_memberships_organization_id", "organization_memberships", ["organization_id"], unique=False)
    op.create_index("ix_organization_memberships_user_id", "organization_memberships", ["user_id"], unique=False)
    op.create_index("ix_organization_memberships_status", "organization_memberships", ["status"], unique=False)

    op.create_table(
        "financial_ledger_entries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("employee_id", sa.String(length=36), nullable=False),
        sa.Column("booking_id", sa.String(length=36), nullable=False),
        sa.Column("booking_reference", sa.String(length=30), nullable=False),
        sa.Column("entry_type", sa.String(length=30), server_default="booking_earning", nullable=False),
        sa.Column("gross_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=10, scale=2), server_default="0.00", nullable=False),
        sa.Column("adjustment_amount", sa.Numeric(precision=10, scale=2), server_default="0.00", nullable=False),
        sa.Column("platform_commission_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("organization_share_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("employee_payable_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("settlement_reference", sa.String(length=60), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_financial_ledger_entries_organization_id", "financial_ledger_entries", ["organization_id"], unique=False)
    op.create_index("ix_financial_ledger_entries_employee_id", "financial_ledger_entries", ["employee_id"], unique=False)
    op.create_index("ix_financial_ledger_entries_booking_id", "financial_ledger_entries", ["booking_id"], unique=False)
    op.create_index("ix_financial_ledger_entries_booking_reference", "financial_ledger_entries", ["booking_reference"], unique=False)
    op.create_index("ix_financial_ledger_entries_status", "financial_ledger_entries", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_financial_ledger_entries_status", table_name="financial_ledger_entries")
    op.drop_index("ix_financial_ledger_entries_booking_reference", table_name="financial_ledger_entries")
    op.drop_index("ix_financial_ledger_entries_booking_id", table_name="financial_ledger_entries")
    op.drop_index("ix_financial_ledger_entries_employee_id", table_name="financial_ledger_entries")
    op.drop_index("ix_financial_ledger_entries_organization_id", table_name="financial_ledger_entries")
    op.drop_table("financial_ledger_entries")

    op.drop_index("ix_organization_memberships_status", table_name="organization_memberships")
    op.drop_index("ix_organization_memberships_user_id", table_name="organization_memberships")
    op.drop_index("ix_organization_memberships_organization_id", table_name="organization_memberships")
    op.drop_table("organization_memberships")

    op.drop_index("ix_employees_account_status", table_name="employees")
    op.drop_column("employees", "account_status")
    op.drop_column("employees", "compensation_notes")
    op.drop_column("employees", "languages")
    op.drop_column("employees", "skills")
    op.drop_column("employees", "experience")
    op.drop_column("employees", "department")

    op.drop_constraint("fk_organizations_approved_by", "organizations", type_="foreignkey")
    op.drop_column("organizations", "approved_at")
    op.drop_column("organizations", "approved_by")
    op.drop_column("organizations", "employee_share_percent")
    op.drop_column("organizations", "commission_rate_percent")
    op.drop_column("organizations", "terms_accepted")
    op.drop_column("organizations", "logo_object_key")
    op.drop_column("organizations", "description")
    op.drop_column("organizations", "organization_type")
