"""Add booking location metadata and employee_locations table

Revision ID: 0010_location_tracking
Revises: 0009_add_file_objects_table
Create Date: 2026-11-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010_location_tracking"
down_revision: Union[str, Sequence[str], None] = "0009_add_file_objects_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("location_accuracy_meters", sa.Float(), nullable=True))
    op.add_column("bookings", sa.Column("location_source", sa.String(length=30), nullable=True))
    op.add_column("bookings", sa.Column("location_confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "bookings",
        sa.Column("tracking_consent", sa.Boolean(), server_default=sa.true(), nullable=False),
    )

    op.create_table(
        "employee_locations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("employee_id", sa.String(length=36), nullable=False),
        sa.Column("booking_id", sa.String(length=36), nullable=False),
        sa.Column("assignment_id", sa.String(length=36), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("accuracy", sa.Float(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assignment_id"], ["booking_assignments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_id"),
    )
    op.create_index(op.f("ix_employee_locations_employee_id"), "employee_locations", ["employee_id"], unique=False)
    op.create_index(op.f("ix_employee_locations_booking_id"), "employee_locations", ["booking_id"], unique=True)
    op.create_index(op.f("ix_employee_locations_recorded_at"), "employee_locations", ["recorded_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_employee_locations_recorded_at"), table_name="employee_locations")
    op.drop_index(op.f("ix_employee_locations_booking_id"), table_name="employee_locations")
    op.drop_index(op.f("ix_employee_locations_employee_id"), table_name="employee_locations")
    op.drop_table("employee_locations")
    op.drop_column("bookings", "tracking_consent")
    op.drop_column("bookings", "location_confirmed_at")
    op.drop_column("bookings", "location_source")
    op.drop_column("bookings", "location_accuracy_meters")
