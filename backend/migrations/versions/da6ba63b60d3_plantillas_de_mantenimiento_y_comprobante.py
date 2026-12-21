"""plantillas de mantenimiento y comprobante de visita (E07-11, E09-08)

Revision ID: da6ba63b60d3
Revises: 61bf3bd380c4
Create Date: 2026-12-21

El tipo de mantenimiento deja de ser un enum y pasa a la tabla maintenance_template, para
sumar tipos sin tocar código. Preventivo pasa a PREV_MENSUAL y anual a PREV_ANUAL, en
planes, pasos y órdenes; cada orden guarda además el nombre del tipo. Se cargan los
checklists reales del cliente y los pasos genéricos quedan inactivos (las órdenes viejas
conservan su copia). El checklist suma "No aplica", la observación pasa a ser opcional en
OK y se agrega el comprobante de visita a los PDF de la orden.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "da6ba63b60d3"
down_revision: str | None = "61bf3bd380c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KIND = postgresql.ENUM("preventive", "annual", name="maintenance_kind", create_type=False)
OPEN_PLAN_WHERE = sa.text("ends_on IS NULL AND deleted_at IS NULL")

MONTHLY = [
    "Limpieza de filtros",
    "Limpieza de carcasa unidad interior",
    "Control de vibraciones",
    "Control de descarga",
    "Control de funcionamiento general",
]
TEMPLATES = [
    ("PREV_MENSUAL", "Mantenimiento preventivo mensual", MONTHLY),
    (
        "PREV_ANUAL",
        "Mantenimiento preventivo anual",
        [
            *MONTHLY,
            "Control de capacitor de compresor",
            "Control de capacitor de placa",
            "Lavado de unidad evaporadora",
            "Lavado de unidad condensadora",
            "Control de gas refrigerante",
            "Control de compresor",
            "Control de forzador",
            "Control de aspas y turbina",
        ],
    ),
]


def upgrade() -> None:
    op.create_table(
        "maintenance_template",
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.alter_column("maintenance_template", "created_at", nullable=False)
    op.alter_column("maintenance_template", "updated_at", nullable=False)
    bind = op.get_bind()
    for position, (code, name, _) in enumerate(TEMPLATES):
        bind.execute(
            sa.text(
                "INSERT INTO maintenance_template (id, code, name, position, is_active) "
                "VALUES (gen_random_uuid(), :code, :name, :position, true)"
            ),
            {"code": code, "name": name, "position": position},
        )

    _template_fk("maintenance_plan", "template_id")
    _template_fk("maintenance_check_step", "template_id")
    _template_fk("work_order", "maintenance_template_id")
    op.add_column(
        "work_order", sa.Column("maintenance_template_name", sa.String(length=120), nullable=True)
    )
    # Preventivo pasa a PREV_MENSUAL y anual a PREV_ANUAL.
    op.execute(
        "UPDATE maintenance_plan SET template_id = t.id FROM maintenance_template t "
        "WHERE t.code = CASE maintenance_plan.kind WHEN 'annual' THEN 'PREV_ANUAL' "
        "ELSE 'PREV_MENSUAL' END"
    )
    op.execute(
        "UPDATE maintenance_check_step SET template_id = t.id FROM maintenance_template t "
        "WHERE t.code = CASE maintenance_check_step.kind WHEN 'annual' THEN 'PREV_ANUAL' "
        "ELSE 'PREV_MENSUAL' END"
    )
    op.alter_column("maintenance_plan", "template_id", nullable=False)
    op.alter_column("maintenance_check_step", "template_id", nullable=False)
    op.execute(
        "UPDATE work_order SET maintenance_template_id = t.id, "
        "maintenance_template_name = t.name FROM maintenance_template t "
        "WHERE work_order.maintenance_kind IS NOT NULL AND t.code = CASE "
        "work_order.maintenance_kind WHEN 'annual' THEN 'PREV_ANUAL' ELSE 'PREV_MENSUAL' END"
    )
    # Una orden de plan sin tipo estampado no debería existir; por las dudas, mensual.
    op.execute(
        "UPDATE work_order SET maintenance_template_id = t.id, "
        "maintenance_template_name = t.name FROM maintenance_template t "
        "WHERE t.code = 'PREV_MENSUAL' AND work_order.maintenance_template_id IS NULL "
        "AND work_order.maintenance_plan_id IS NOT NULL"
    )
    op.create_index(
        op.f("ix_maintenance_check_step_template_id"),
        "maintenance_check_step",
        ["template_id"],
    )

    op.drop_index("uq_maintenance_plan_open_equipment", table_name="maintenance_plan")
    op.create_index(
        "uq_maintenance_plan_open_equipment",
        "maintenance_plan",
        ["equipment_id", "template_id"],
        unique=True,
        postgresql_where=OPEN_PLAN_WHERE,
    )
    op.drop_index("uq_maintenance_check_step_name", table_name="maintenance_check_step")
    op.create_index(
        "uq_maintenance_check_step_name",
        "maintenance_check_step",
        ["template_id", sa.text("lower(name)")],
        unique=True,
    )
    op.drop_column("work_order", "maintenance_kind")
    op.drop_column("maintenance_check_step", "kind")
    op.drop_column("maintenance_plan", "kind")
    KIND.drop(bind)

    _load_real_checklists()

    op.drop_constraint(
        "ck_work_order_closure_check_observation", "work_order_closure_check", type_="check"
    )
    op.create_check_constraint(
        "ck_work_order_closure_check_observation",
        "work_order_closure_check",
        "result <> 'not_ok' OR observation IS NOT NULL",
    )
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE check_result ADD VALUE IF NOT EXISTS 'not_applicable'")
        op.execute("ALTER TYPE document_kind ADD VALUE IF NOT EXISTS 'visit_receipt'")


def _template_fk(table: str, column: str) -> None:
    op.add_column(table, sa.Column(column, sa.Uuid(), nullable=True))
    op.create_foreign_key(f"{table}_{column}_fkey", table, "maintenance_template", [column], ["id"])


def _load_real_checklists() -> None:
    """Los pasos del cliente, en su orden. Los que había quedan inactivos; si uno se llama
    igual que un paso real, se reactiva con la posición nueva en vez de duplicarlo."""
    bind = op.get_bind()
    op.execute("UPDATE maintenance_check_step SET is_active = false WHERE is_active")
    for code, _, steps in TEMPLATES:
        for position, name in enumerate(steps):
            params = {"code": code, "name": name, "position": position}
            updated = bind.execute(
                sa.text(
                    "UPDATE maintenance_check_step s SET name = :name, position = :position, "
                    "is_active = true, deleted_at = NULL FROM maintenance_template t "
                    "WHERE s.template_id = t.id AND t.code = :code "
                    "AND lower(s.name) = lower(:name)"
                ),
                params,
            )
            if updated.rowcount == 0:
                bind.execute(
                    sa.text(
                        "INSERT INTO maintenance_check_step "
                        "(id, template_id, name, position, is_active) "
                        "SELECT gen_random_uuid(), t.id, :name, :position, true "
                        "FROM maintenance_template t WHERE t.code = :code"
                    ),
                    params,
                )


def downgrade() -> None:
    bind = op.get_bind()
    # El esquema viejo no puede guardar "No aplica" ni una observación en un OK: antes de
    # volver atrás hay que decidir qué hacer con esas respuestas.
    incompatible = bind.scalar(
        sa.text(
            "SELECT count(*) FROM work_order_closure_check "
            "WHERE result::text = 'not_applicable' "
            "OR (result::text = 'ok' AND observation IS NOT NULL)"
        )
    )
    if incompatible:
        raise RuntimeError(
            f"{incompatible} respuestas del checklist con 'No aplica' u observación en OK: "
            "el esquema anterior no las admite."
        )

    # Postgres no saca valores de un enum: se rearman los tipos sin los valores nuevos. Los
    # comprobantes de visita se dan de baja, porque el tipo viejo no los representa.
    op.execute(
        "UPDATE order_document SET deleted_at = now(), kind = 'pickup_receipt' "
        "WHERE kind = 'visit_receipt'"
    )
    _rebuild_enum("document_kind", "order_document", "kind", ["pickup_receipt", "delivery_receipt"])
    # Las dos reglas comparan result con un literal: se sacan mientras se rearma el tipo.
    for name in ("observation", "repair"):
        op.drop_constraint(
            f"ck_work_order_closure_check_{name}", "work_order_closure_check", type_="check"
        )
    _rebuild_enum("check_result", "work_order_closure_check", "result", ["ok", "not_ok"])
    op.create_check_constraint(
        "ck_work_order_closure_check_observation",
        "work_order_closure_check",
        "(result = 'not_ok') = (observation IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_work_order_closure_check_repair",
        "work_order_closure_check",
        "result = 'not_ok' OR NOT requires_repair",
    )

    # Los pasos que quedaron activos siguen activos; los genéricos que se desactivaron al
    # subir no se reactivan (no se sabe cuáles estaban activos antes).
    KIND.create(bind)
    for table in ("maintenance_plan", "maintenance_check_step"):
        op.add_column(table, sa.Column("kind", KIND, server_default="preventive", nullable=False))
    op.execute(
        "UPDATE maintenance_plan SET kind = 'annual' FROM maintenance_template t "
        "WHERE t.id = maintenance_plan.template_id AND t.code = 'PREV_ANUAL'"
    )
    op.execute(
        "UPDATE maintenance_check_step SET kind = 'annual' FROM maintenance_template t "
        "WHERE t.id = maintenance_check_step.template_id AND t.code = 'PREV_ANUAL'"
    )
    op.add_column("work_order", sa.Column("maintenance_kind", KIND, nullable=True))
    op.execute(
        "UPDATE work_order SET maintenance_kind = CASE t.code WHEN 'PREV_ANUAL' "
        "THEN 'annual'::maintenance_kind ELSE 'preventive'::maintenance_kind END "
        "FROM maintenance_template t WHERE t.id = work_order.maintenance_template_id"
    )
    op.drop_index("uq_maintenance_check_step_name", table_name="maintenance_check_step")
    op.create_index(
        "uq_maintenance_check_step_name",
        "maintenance_check_step",
        ["kind", sa.text("lower(name)")],
        unique=True,
    )
    op.drop_index("uq_maintenance_plan_open_equipment", table_name="maintenance_plan")
    op.create_index(
        "uq_maintenance_plan_open_equipment",
        "maintenance_plan",
        ["equipment_id", "kind"],
        unique=True,
        postgresql_where=OPEN_PLAN_WHERE,
    )
    op.drop_index(
        op.f("ix_maintenance_check_step_template_id"), table_name="maintenance_check_step"
    )
    op.drop_column("work_order", "maintenance_template_name")
    for table, column in (
        ("work_order", "maintenance_template_id"),
        ("maintenance_check_step", "template_id"),
        ("maintenance_plan", "template_id"),
    ):
        op.drop_constraint(f"{table}_{column}_fkey", table, type_="foreignkey")
        op.drop_column(table, column)
    op.drop_table("maintenance_template")


def _rebuild_enum(name: str, table: str, column: str, values: list[str]) -> None:
    op.execute(f"ALTER TYPE {name} RENAME TO {name}_old")
    listed = ", ".join(f"'{value}'" for value in values)
    op.execute(f"CREATE TYPE {name} AS ENUM ({listed})")
    op.execute(
        f"ALTER TABLE {table} ALTER COLUMN {column} TYPE {name} USING {column}::text::{name}"
    )
    op.execute(f"DROP TYPE {name}_old")
