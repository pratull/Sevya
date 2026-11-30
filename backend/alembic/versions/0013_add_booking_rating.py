"""Add customer_rating, customer_feedback, and rated_at to bookings

Revision ID: 0013_add_booking_rating
Revises: 0012_add_notifications
Create Date: 2026-11-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0013_add_booking_rating"
down_revision: Union[str, Sequence[str], None] = "0012_add_notifications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("customer_rating", sa.Integer(), nullable=True))
    op.add_column("bookings", sa.Column("customer_feedback", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("rated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("bookings", "rated_at")
    op.drop_column("bookings", "customer_feedback")
    op.drop_column("bookings", "customer_rating")
