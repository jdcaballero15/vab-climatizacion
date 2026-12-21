import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.api.schemas.client import ClientSiteTechnicianOut, blank_to_none
from app.domain.work_order import (
    CancelReason,
    ClosureOutcome,
    NotDoneReason,
    OrderChannel,
    OrderKind,
    OrderSource,
    OrderStatus,
    PaymentMethod,
    WorkshopStage,
)

# Obligatoria: un texto vacío pasa a None y se rechaza con 422.
Description = Annotated[str, BeforeValidator(blank_to_none), StringConstraints(max_length=2000)]
RequesterText = Annotated[
    Annotated[str, StringConstraints(max_length=255)] | None, BeforeValidator(blank_to_none)
]
# Motivo opcional de una asignación, reasignación o desasignación (E04-04, criterio 5).
ChangeReason = Annotated[
    Annotated[str, StringConstraints(max_length=255)] | None, BeforeValidator(blank_to_none)
]
# Motivo obligatorio al devolver una Terminada a la escuadrilla (E04-08, criterio 3).
ReturnReason = Annotated[str, BeforeValidator(blank_to_none), StringConstraints(max_length=500)]
# El texto de "Otro" al cancelar: vacío o solo espacios cuenta como no cargado.
CancelReasonText = Annotated[
    Annotated[str, StringConstraints(max_length=255)] | None, BeforeValidator(blank_to_none)
]


# extra="forbid": número y estado los pone el sistema; mandarlos es un error.
class WorkOrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: uuid.UUID
    client_site_id: uuid.UUID
    work_type_id: uuid.UUID
    channel: OrderChannel
    description: Description
    requester_name: RequesterText = None
    requester_area: RequesterText = None
    # Opcional: un equipo del domicilio elegido (E04-12).
    equipment_id: uuid.UUID | None = None
    # Taller (E06-01): arranca en el retiro. En el lugar, si no se dice.
    kind: OrderKind = OrderKind.on_site
    # De reparación abierta desde el cierre de otra orden (E04-13).
    source_order_id: uuid.UUID | None = None
    # Mantenimiento cargado a mano (E07-11): con tipo, la orden lleva su checklist.
    maintenance_template_id: uuid.UUID | None = None


class EquipmentChange(BaseModel):
    """El equipo de una orden Pendiente o Asignada; nulo para sacarlo (E04-12)."""

    model_config = ConfigDict(extra="forbid")

    equipment_id: uuid.UUID | None


class OrderEquipmentOut(BaseModel):
    """El equipo de la orden en el listado de la oficina (E04-12)."""

    id: uuid.UUID
    internal_code: str
    location_note: str


class WorkOrderAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: int
    kind: OrderKind
    source: OrderSource
    status: OrderStatus
    client_id: uuid.UUID
    client_site_id: uuid.UUID
    work_type_id: uuid.UUID
    channel: OrderChannel | None
    description: str | None
    requester_name: str | None
    requester_area: str | None
    equipment_id: uuid.UUID | None
    workshop_stage: WorkshopStage | None
    # Del evento de creación (ADR 0005), no de la columna técnica created_at.
    created_at: datetime


class ReturnedFromCrewOut(BaseModel):
    """Por qué volvió a Pendiente desde una escuadrilla (E05-08, criterio 5)."""

    # Para preelegirla al reprogramar (E04-04, criterio 4).
    crew_id: uuid.UUID
    crew_name: str
    closed_at: datetime
    outcome: ClosureOutcome
    not_done_reason: NotDoneReason | None
    observation: str | None


class CurrentAssignmentOut(BaseModel):
    """Escuadrilla y fecha prevista de una orden Asignada o En curso."""

    crew_name: str
    scheduled_for: date
    # Si es una devolución de administración (E04-08), su motivo.
    return_reason: str | None


class CancellationAdminOut(BaseModel):
    """Motivo, quién y cuándo se canceló (E04-07, criterio 6)."""

    reason: CancelReason
    reason_text: str | None
    cancelled_by_name: str
    cancelled_at: datetime


class CompletedOut(BaseModel):
    """Qué escuadrilla la terminó y cuándo (E04-08, criterio 1)."""

    crew_name: str | None
    closed_at: datetime


# Pesos con centavos, desde 0 (E04-14).
Amount = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class BillingUpdate(BaseModel):
    """Mano de obra de una orden terminada, cargada a mano (E04-14, E04-11)."""

    model_config = ConfigDict(extra="forbid")

    # Los repuestos no se cargan: salen del total de materiales de la orden (E05-05).
    labor_amount: Amount


InvoiceNumber = Annotated[
    str, BeforeValidator(blank_to_none), StringConstraints(strip_whitespace=True, max_length=50)
]


class InvoiceOut(BaseModel):
    id: uuid.UUID
    number: str
    issued_on: date
    created_by_name: str
    # Las órdenes que cubre (E04-09): una factura puede ir por varias.
    order_numbers: list[int]


class PaymentOut(BaseModel):
    paid_on: date
    method: PaymentMethod
    created_by_name: str
    created_at: datetime


class BillingAdminOut(BaseModel):
    """Importes, factura y cobro de una orden cerrada (E04-09 a E04-11)."""

    parts_amount: Decimal
    # Precio de las reparaciones de la lista (E04-16): automático, como los materiales.
    repairs_amount: Decimal
    labor_amount: Decimal
    charges_amount: Decimal
    total: Decimal
    # Nulos si nadie cargó la mano de obra todavía.
    updated_by_name: str | None
    updated_at: datetime | None
    invoice: InvoiceOut | None
    payment: PaymentOut | None


class InvoiceCreate(BaseModel):
    """Una factura para una o varias órdenes terminadas y aprobadas (E04-09)."""

    model_config = ConfigDict(extra="forbid")

    number: InvoiceNumber
    issued_on: date
    order_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)]


class InvoiceUpdate(BaseModel):
    """Corrección del número o la fecha de una factura (E04-09, criterio 4)."""

    model_config = ConfigDict(extra="forbid")

    number: InvoiceNumber
    issued_on: date


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paid_on: date
    method: PaymentMethod


class PaymentVoid(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, BeforeValidator(blank_to_none), StringConstraints(max_length=255)]


ChargeDescription = Annotated[
    str, BeforeValidator(blank_to_none), StringConstraints(strip_whitespace=True, max_length=200)
]


class ChargeWrite(BaseModel):
    """Otro cargo de la orden, además de la mano de obra (E04-11)."""

    model_config = ConfigDict(extra="forbid")

    description: ChargeDescription
    amount: Amount


class ChargeAdminOut(BaseModel):
    id: uuid.UUID
    description: str
    amount: Decimal
    created_by_name: str
    created_at: datetime


class OrderMaintenanceOut(BaseModel):
    """De una orden generada por un plan (E07-04): para cuándo es la visita y la
    escuadrilla que suele ir, que viene elegida al asignar."""

    due_on: date
    every_months: int
    crew_id: uuid.UUID | None
    # E07-10, E07-11: el nombre del tipo con que se generó la orden.
    template_name: str | None


class OrderListItemOut(BaseModel):
    id: uuid.UUID
    number: int
    status: OrderStatus
    # Taller (E06): la etapa que toca, o la última si está Terminada. Nula en el lugar.
    workshop_stage: WorkshopStage | None
    client_id: uuid.UUID
    client_name: str
    # Para listar los equipos del domicilio al cambiar el de la orden (E04-12).
    client_site_id: uuid.UUID
    site_label: str | None
    site_address: str
    work_type_name: str
    description: str | None
    created_at: datetime
    # Solo en pendientes. Nulo si no volvió de una escuadrilla o si después se la reasignó.
    returned: ReturnedFromCrewOut | None
    # Solo en Asignadas y En curso.
    assignment: CurrentAssignmentOut | None
    # Solo en canceladas.
    cancellation: CancellationAdminOut | None
    # Solo en terminadas.
    completed: CompletedOut | None
    # En terminadas, facturadas y cobradas (E04-09 a E04-11).
    billing: BillingAdminOut | None = None
    # Terminada hace más de BILLING_OVERDUE_DAYS días y sin facturar (E04-05, criterio 4).
    billing_overdue: bool = False
    # Nulo si la orden no tiene equipo (E04-12).
    equipment: OrderEquipmentOut | None
    # Solo en las generadas por un plan de mantenimiento.
    maintenance: OrderMaintenanceOut | None = None


class OrderListPage(BaseModel):
    items: list[OrderListItemOut]
    total: int
    limit: int
    offset: int
    # Suma de los totales de todas las páginas, solo en terminadas, facturadas y cobradas
    # (E04-15).
    amount_total: Decimal | None = None


class ClientOrderOut(BaseModel):
    """Una orden en el historial de la ficha del cliente (E03-04)."""

    id: uuid.UUID
    number: int
    created_at: datetime
    status: OrderStatus
    work_type_name: str
    site_label: str | None
    site_address: str
    equipment: OrderEquipmentOut | None
    # La escuadrilla asignada o, si no tiene, la del último cierre.
    crew_name: str | None
    # Con cierre se puede abrir "Ver cierre" (Terminada, o que volvió a Pendientes).
    has_closure: bool
    # Historial importado de Persat (E11-03): de solo lectura; su detalle va en description.
    imported: bool = False
    description: str | None = None


class ClientOrderPage(BaseModel):
    items: list[ClientOrderOut]
    total: int
    limit: int
    offset: int


class OrderDetailClientOut(BaseModel):
    id: uuid.UUID
    number: str
    name: str


class OrderDetailSiteOut(BaseModel):
    label: str | None
    address: str
    reference: str | None


class TimelineEntryOut(BaseModel):
    """Un paso de la línea de tiempo (E04-06): event_type es el del evento de la orden."""

    occurred_at: datetime
    event_type: str
    from_status: OrderStatus | None
    to_status: OrderStatus | None
    actor_name: str | None
    note: str | None


class RelatedOrderOut(BaseModel):
    id: uuid.UUID
    number: int
    status: OrderStatus


class WorkOrderDetailAdminOut(BaseModel):
    """Todo lo de una orden en una pantalla, con su línea de tiempo (E04-06).

    El cierre, los materiales y el cobro se piden aparte, como en Terminadas.
    """

    id: uuid.UUID
    number: int
    kind: OrderKind
    # Taller (E06): la etapa que sigue; nula en las de visita.
    workshop_stage: WorkshopStage | None
    # E07-11: el tipo de mantenimiento (nombre estampado); nulo si no es de mantenimiento.
    maintenance_template_name: str | None = None
    status: OrderStatus
    created_at: datetime
    client: OrderDetailClientOut
    site: OrderDetailSiteOut
    work_type_name: str
    equipment: OrderEquipmentOut | None
    description: str | None
    channel: OrderChannel | None
    requester_name: str | None
    requester_area: str | None
    assignment: CurrentAssignmentOut | None
    cancellation: CancellationAdminOut | None
    has_closure: bool
    # Relación con órdenes de reparación abiertas desde un cierre (E04-13).
    source_order: RelatedOrderOut | None = None
    repair_orders: list[RelatedOrderOut] = []
    timeline: list[TimelineEntryOut]


# extra="forbid": el estado y quién cancela los pone el sistema.
class CancellationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: CancelReason
    # Obligatorio con "Otro" y solo con "Otro" (lo valida el servicio, con el campo).
    reason_text: CancelReasonText = None


class AssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    crew_id: uuid.UUID
    # Solo el día, sin hora ni franja (decisión de E04-03).
    scheduled_for: date
    reason: ChangeReason = None


class ReturnToCrewCreate(BaseModel):
    """Devolver una Terminada a la escuadrilla que la cerró (E04-08, criterio 3)."""

    model_config = ConfigDict(extra="forbid")

    reason: ReturnReason
    scheduled_for: date


class UnassignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ChangeReason = None


class AssignmentAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    work_order_id: uuid.UUID
    crew_id: uuid.UUID
    scheduled_for: date
    assigned_at: datetime
    return_reason: str | None


# E05-01: lo que ve la escuadrilla en el celular. Sin quién pidió, canal ni precios (ADR 0006).
class EquipmentTechnicianOut(BaseModel):
    location_note: str
    equipment_type_name: str
    brand: str | None
    model: str | None
    # Datos técnicos (E03-10): no son precios ni historial.
    capacity_frigorias: int | None = None
    refrigerant: str | None = None
    power_supply: str | None = None


class OrderTechnicianOut(BaseModel):
    id: uuid.UUID
    number: int
    status: OrderStatus
    work_type_name: str
    description: str | None
    client_name: str
    scheduled_for: date
    site: ClientSiteTechnicianOut
    equipment: EquipmentTechnicianOut | None
    # Si la oficina la devolvió después de cerrarla, por qué (E04-08, criterio 3).
    return_reason: str | None
    # Taller (E06): qué etapa le toca a la escuadrilla (retiro, galpón o devolución).
    workshop_stage: WorkshopStage | None


class OrderDetailTechnicianOut(OrderTechnicianOut):
    """Detalle de una orden abierta de la escuadrilla (E05-02). Sin historial ni quién pidió."""

    # Dónde se pidió (sector, piso o ala); quién pidió no llega al técnico.
    requester_area: str | None
    # Tareas activas del tipo de trabajo, de solo lectura: se tildan al cerrar (E05-04).
    tasks: list[str]
    today: date


class CrewTechnicianOut(BaseModel):
    name: str


class DoneOrderTechnicianOut(BaseModel):
    """Un cierre de la escuadrilla en "Hechas esta semana" (E05-14): solo el resultado."""

    id: uuid.UUID
    number: int
    work_type_name: str
    description: str | None
    client_name: str
    address: str
    outcome: ClosureOutcome
    not_done_reason: NotDoneReason | None
    # La etapa de taller que cerró (E06); nula en el lugar.
    workshop_stage: WorkshopStage | None
    closed_at: datetime


class CrewDoneOrdersTechnicianOut(BaseModel):
    # Nulo si el usuario no tiene una escuadrilla activa, como en "Para hacer".
    crew: CrewTechnicianOut | None
    orders: list[DoneOrderTechnicianOut]


class CrewOrdersTechnicianOut(BaseModel):
    # Nulo si el usuario no tiene una escuadrilla activa (criterio 7).
    crew: CrewTechnicianOut | None
    # Día de hoy en Argentina: el celular calcula "Hoy" y "Vencida" con este, no con su reloj.
    today: date
    orders: list[OrderTechnicianOut]
