"""Add license_number and tax_id to organizations

Revision ID: 0016_org_license_tax
Revises: 0015_orgs_from_to
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0016_org_license_tax"
down_revision: Union[str, Sequence[str], None] = "0015_orgs_from_to"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("license_number", sa.String(length=100), nullable=True))
    op.add_column("organizations", sa.Column("tax_id", sa.String(length=50), nullable=True))


def downgrade() -> None:
    op.drop_column("organizations", "tax_id")
    op.drop_column("organizations", "license_number")
