"""Add service booking rules, multi-day bookings, and strict interview fields

Revision ID: 0011_services_interview_rules
Revises: 0010_location_tracking
Create Date: 2026-11-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0011_services_interview_rules"
down_revision: Union[str, Sequence[str], None] = "0010_location_tracking"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("services", sa.Column("includes_driver", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("services", sa.Column("requires_live_tracking", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("services", sa.Column("min_booking_days", sa.Integer(), server_default="1", nullable=False))
    op.add_column("services", sa.Column("booking_unit", sa.String(length=20), server_default="visit", nullable=False))

    op.add_column("bookings", sa.Column("booking_days", sa.Integer(), server_default="1", nullable=False))
    op.add_column("bookings", sa.Column("scheduled_end_date", sa.Date(), nullable=True))

    op.add_column("employee_applications", sa.Column("interview_scheduled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("employee_applications", sa.Column("interview_status", sa.String(length=20), server_default="pending", nullable=False))
    op.add_column("employee_applications", sa.Column("interview_score", sa.Integer(), nullable=True))
    op.add_column("employee_applications", sa.Column("interview_notes", sa.Text(), nullable=True))
    op.add_column("employee_applications", sa.Column("interviewed_by", sa.String(length=36), nullable=True))
    op.create_foreign_key(
        "fk_employee_applications_interviewed_by",
        "employee_applications",
        "users",
        ["interviewed_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_employee_applications_interviewed_by", "employee_applications", type_="foreignkey")
    op.drop_column("employee_applications", "interviewed_by")
    op.drop_column("employee_applications", "interview_notes")
    op.drop_column("employee_applications", "interview_score")
    op.drop_column("employee_applications", "interview_status")
    op.drop_column("employee_applications", "interview_scheduled_at")

    op.drop_column("bookings", "scheduled_end_date")
    op.drop_column("bookings", "booking_days")

    op.drop_column("services", "booking_unit")
    op.drop_column("services", "min_booking_days")
    op.drop_column("services", "requires_live_tracking")
    op.drop_column("services", "includes_driver")
