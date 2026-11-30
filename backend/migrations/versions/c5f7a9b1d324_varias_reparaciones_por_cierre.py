"""varias reparaciones por cierre (E05-16)

Revision ID: c5f7a9b1d324
Revises: b4e6d8f0a213
Create Date: 2026-11-30

Las reparaciones de la lista pasan de work_order_closure.repair_id (una) a
work_order_closure_repair (varias). La de cada cierre existente se copia; el downgrade
vuelve a poner en repair_id la primera.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5f7a9b1d324"
down_revision: str | None = "b4e6d8f0a213"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "work_order_closure_repair",
        sa.Column("closure_id", sa.Uuid(), nullable=False),
        sa.Column("repair_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["closure_id"], ["work_order_closure.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["app_user.id"]),
        sa.ForeignKeyConstraint(["repair_id"], ["repair.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_work_order_closure_repair_closure_id", "work_order_closure_repair", ["closure_id"]
    )
    op.create_index(
        "uq_work_order_closure_repair",
        "work_order_closure_repair",
        ["closure_id", "repair_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute(
        "INSERT INTO work_order_closure_repair (id, closure_id, repair_id, created_by, "
        "created_at) SELECT gen_random_uuid(), id, repair_id, closed_by, closed_at "
        "FROM work_order_closure WHERE repair_id IS NOT NULL AND deleted_at IS NULL"
    )
    op.drop_column("work_order_closure", "repair_id")


def downgrade() -> None:
    op.add_column("work_order_closure", sa.Column("repair_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "work_order_closure_repair_id_fkey", "work_order_closure", "repair", ["repair_id"], ["id"]
    )
    op.execute(
        "UPDATE work_order_closure c SET repair_id = first.repair_id FROM ("
        "SELECT DISTINCT ON (closure_id) closure_id, repair_id FROM work_order_closure_repair "
        "WHERE deleted_at IS NULL ORDER BY closure_id, position, created_at, id"
        ") AS first WHERE first.closure_id = c.id"
    )
    op.drop_index("uq_work_order_closure_repair", table_name="work_order_closure_repair")
    op.drop_index("ix_work_order_closure_repair_closure_id", table_name="work_order_closure_repair")
    op.drop_table("work_order_closure_repair")
