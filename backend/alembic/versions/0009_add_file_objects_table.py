"""Add file_objects table and link document tables

Revision ID: 0009_add_file_objects_table
Revises: 0008_add_hiring_and_audit_tables
Create Date: 2026-11-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_add_file_objects_table"
down_revision: Union[str, Sequence[str], None] = "0008_add_hiring_and_audit_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "file_objects",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_user_id", sa.String(length=36), nullable=True),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("document_type", sa.String(length=50), nullable=False),
        sa.Column("bucket_name", sa.String(length=100), nullable=False),
        sa.Column("object_key", sa.String(length=500), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("upload_status", sa.String(length=20), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("admin_remarks", sa.String(length=500), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("object_key"),
    )
    op.create_index(op.f("ix_file_objects_owner_user_id"), "file_objects", ["owner_user_id"], unique=False)
    op.create_index(op.f("ix_file_objects_entity_type"), "file_objects", ["entity_type"], unique=False)
    op.create_index(op.f("ix_file_objects_entity_id"), "file_objects", ["entity_id"], unique=False)
    op.create_index(op.f("ix_file_objects_object_key"), "file_objects", ["object_key"], unique=True)
    op.create_index(op.f("ix_file_objects_upload_status"), "file_objects", ["upload_status"], unique=False)
    op.create_index(op.f("ix_file_objects_verification_status"), "file_objects", ["verification_status"], unique=False)

    op.add_column("employee_documents", sa.Column("file_object_id", sa.String(length=36), nullable=True))
    op.create_foreign_key(
        "fk_employee_documents_file_object_id",
        "employee_documents",
        "file_objects",
        ["file_object_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("employee_application_documents", sa.Column("file_object_id", sa.String(length=36), nullable=True))
    op.create_foreign_key(
        "fk_employee_application_documents_file_object_id",
        "employee_application_documents",
        "file_objects",
        ["file_object_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_employee_application_documents_file_object_id",
        "employee_application_documents",
        type_="foreignkey",
    )
    op.drop_column("employee_application_documents", "file_object_id")
    op.drop_constraint("fk_employee_documents_file_object_id", "employee_documents", type_="foreignkey")
    op.drop_column("employee_documents", "file_object_id")
    op.drop_index(op.f("ix_file_objects_verification_status"), table_name="file_objects")
    op.drop_index(op.f("ix_file_objects_upload_status"), table_name="file_objects")
    op.drop_index(op.f("ix_file_objects_object_key"), table_name="file_objects")
    op.drop_index(op.f("ix_file_objects_entity_id"), table_name="file_objects")
    op.drop_index(op.f("ix_file_objects_entity_type"), table_name="file_objects")
    op.drop_index(op.f("ix_file_objects_owner_user_id"), table_name="file_objects")
    op.drop_table("file_objects")
