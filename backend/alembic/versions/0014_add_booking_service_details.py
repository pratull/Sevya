"""Add service_details JSON column to bookings

Revision ID: 0014_booking_service_details
Revises: 0013_add_booking_rating
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0014_booking_service_details"
down_revision: Union[str, Sequence[str], None] = "0013_add_booking_rating"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("service_details", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("bookings", "service_details")
