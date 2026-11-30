"""precio de venta de las reparaciones (E02-12)

Revision ID: b4e6d8f0a213
Revises: a7d3e9f1b520
Create Date: 2026-11-30

repair_price funciona como part_price: nunca se edita una fila, se agrega una nueva y el
vigente es el último. Una reparación sin filas vale 0.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4e6d8f0a213"
down_revision: str | None = "a7d3e9f1b520"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repair_price",
        sa.Column("repair_id", sa.Uuid(), nullable=False),
        sa.Column("list_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column(
            "valid_from",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint("list_price >= 0", name="ck_repair_price_list_price"),
        sa.ForeignKeyConstraint(["created_by"], ["app_user.id"]),
        sa.ForeignKeyConstraint(["repair_id"], ["repair.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_repair_price_repair_id", "repair_price", ["repair_id"])


def downgrade() -> None:
    op.drop_index("ix_repair_price_repair_id", table_name="repair_price")
    op.drop_table("repair_price")
