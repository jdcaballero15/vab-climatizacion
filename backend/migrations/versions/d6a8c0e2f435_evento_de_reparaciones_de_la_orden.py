"""evento repairs_changed en la línea de tiempo de la orden (E04-16)

Revision ID: d6a8c0e2f435
Revises: c5f7a9b1d324
Create Date: 2026-11-30

Administración agrega o saca reparaciones de una visita, como hace con los materiales. Al
volver atrás, los eventos repairs_changed se borran para que el CHECK anterior valga.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d6a8c0e2f435"
down_revision: str | None = "c5f7a9b1d324"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENTS = "work_order_event"
_CHECK = "ck_work_order_event_type"
_BEFORE = (
    "created",
    "status_change",
    "assigned",
    "unassigned",
    "reassigned",
    "review_approved",
    "review_returned",
    "converted_to_workshop",
    "equipment_changed",
    "materials_changed",
    "invoice_corrected",
    "charges_changed",
    "repair_order_opened",
)
_AFTER = (*_BEFORE, "repairs_changed")


def _condition(event_types: tuple[str, ...]) -> str:
    return "event_type IN ({})".format(", ".join(f"'{t}'" for t in event_types))


def upgrade() -> None:
    op.drop_constraint(_CHECK, _EVENTS, type_="check")
    op.create_check_constraint(_CHECK, _EVENTS, _condition(_AFTER))


def downgrade() -> None:
    op.execute("DELETE FROM work_order_event WHERE event_type = 'repairs_changed'")
    op.drop_constraint(_CHECK, _EVENTS, type_="check")
    op.create_check_constraint(_CHECK, _EVENTS, _condition(_BEFORE))
