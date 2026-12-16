"""mantenimiento preventivo y anual (E07-10)

Revision ID: 61bf3bd380c4
Revises: d6a8c0e2f435
Create Date: 2026-12-16

Cada plan es preventivo o anual, y cada tipo tiene su checklist. Los planes de cada 12
meses pasan a anual y el resto a preventivo; el checklist que había queda como preventivo y
el anual arranca con una copia de sus pasos activos, para que ninguna orden anual salga sin
pasos. La orden de mantenimiento guarda el tipo con que se generó.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "61bf3bd380c4"
down_revision: str | None = "d6a8c0e2f435"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KIND = postgresql.ENUM("preventive", "annual", name="maintenance_kind", create_type=False)
OPEN_PLAN_WHERE = sa.text("ends_on IS NULL AND deleted_at IS NULL")


def upgrade() -> None:
    KIND.create(op.get_bind())
    op.add_column(
        "maintenance_plan",
        sa.Column("kind", KIND, server_default="preventive", nullable=False),
    )
    op.add_column(
        "maintenance_check_step",
        sa.Column("kind", KIND, server_default="preventive", nullable=False),
    )
    op.add_column("work_order", sa.Column("maintenance_kind", KIND, nullable=True))
    op.execute("UPDATE maintenance_plan SET kind = 'annual' WHERE every_months = 12")
    op.execute(
        """
        UPDATE work_order SET maintenance_kind = p.kind
        FROM maintenance_plan p
        WHERE work_order.maintenance_plan_id = p.id
        """
    )

    op.drop_index("uq_maintenance_plan_open_equipment", table_name="maintenance_plan")
    op.create_index(
        "uq_maintenance_plan_open_equipment",
        "maintenance_plan",
        ["equipment_id", "kind"],
        unique=True,
        postgresql_where=OPEN_PLAN_WHERE,
    )
    op.drop_index("uq_maintenance_check_step_name", table_name="maintenance_check_step")
    op.create_index(
        "uq_maintenance_check_step_name",
        "maintenance_check_step",
        ["kind", sa.text("lower(name)")],
        unique=True,
    )
    op.execute(
        """
        INSERT INTO maintenance_check_step (id, kind, name, position, is_active)
        SELECT gen_random_uuid(), 'annual', name,
               row_number() OVER (ORDER BY position, name) - 1, true
        FROM maintenance_check_step
        WHERE kind = 'preventive' AND is_active AND deleted_at IS NULL
        """
    )


def downgrade() -> None:
    # Si un equipo ya tiene un plan abierto de cada tipo, el índice viejo no se puede
    # recrear y el downgrade falla: hay que terminar uno de los dos planes antes.
    # Los pasos anuales no existían antes: se quitan, y las órdenes que los copiaron
    # conservan el nombre en su copia (step_id admite nulo).
    op.execute(
        """
        UPDATE work_order_check_item SET step_id = NULL
        WHERE step_id IN (SELECT id FROM maintenance_check_step WHERE kind = 'annual')
        """
    )
    op.execute("DELETE FROM maintenance_check_step WHERE kind = 'annual'")
    op.drop_index("uq_maintenance_check_step_name", table_name="maintenance_check_step")
    op.create_index(
        "uq_maintenance_check_step_name",
        "maintenance_check_step",
        [sa.text("lower(name)")],
        unique=True,
    )
    op.drop_index("uq_maintenance_plan_open_equipment", table_name="maintenance_plan")
    op.create_index(
        "uq_maintenance_plan_open_equipment",
        "maintenance_plan",
        ["equipment_id"],
        unique=True,
        postgresql_where=OPEN_PLAN_WHERE,
    )
    op.drop_column("work_order", "maintenance_kind")
    op.drop_column("maintenance_check_step", "kind")
    op.drop_column("maintenance_plan", "kind")
    KIND.drop(op.get_bind())
