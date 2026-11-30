import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

# Reparaciones de una orden para administración (E04-16). Llevan precios: nunca al técnico.


class RepairLineAdminOut(BaseModel):
    id: uuid.UUID
    repair_id: uuid.UUID
    name: str
    # La visita (cierre) en que se hizo.
    closure_id: uuid.UUID
    visit_closed_at: datetime
    # El estampado si la orden está aprobada; si no, el vigente de la lista.
    unit_price: Decimal
    added_by_name: str


class OtherRepairAdminOut(BaseModel):
    """Reparación escrita a mano en "Otro": sin precio, no suma (E02-07 la pasa a la lista)."""

    closure_id: uuid.UUID
    visit_closed_at: datetime
    text: str


class RepairVisitAdminOut(BaseModel):
    """Una visita con falla: a ella se le pueden agregar reparaciones de esa falla."""

    closure_id: uuid.UUID
    visit_closed_at: datetime
    failure_id: uuid.UUID
    failure_name: str


class OrderRepairsAdminOut(BaseModel):
    approved: bool
    visits: list[RepairVisitAdminOut]
    lines: list[RepairLineAdminOut]
    others: list[OtherRepairAdminOut]
    total: Decimal


class RepairLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # La visita a la que se agrega: la reparación tiene que ser de su falla.
    closure_id: uuid.UUID
    repair_id: uuid.UUID
