import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.api.schemas.client import blank_to_none
from app.api.schemas.part import PartChoiceTechnicianOut
from app.domain.work_order import (
    CheckResult,
    ClosureOutcome,
    EquipmentCondition,
    NoSignatureReason,
    NotDoneReason,
    OrderStatus,
    WorkshopStage,
)

# Texto opcional del cierre: vacío o solo espacios cuenta como no cargado.
OtherText = Annotated[
    Annotated[str, StringConstraints(max_length=255)] | None, BeforeValidator(blank_to_none)
]
Observation = Annotated[
    Annotated[str, StringConstraints(max_length=2000)] | None, BeforeValidator(blank_to_none)
]
SignerName = Annotated[
    Annotated[str, StringConstraints(max_length=120)] | None,
    BeforeValidator(blank_to_none),
]


# E05-04: lo que la escuadrilla elige al cerrar. Solo ids y nombres, nunca precios.
class ClosureChoiceTechnicianOut(BaseModel):
    id: uuid.UUID
    name: str


class FailureChoiceTechnicianOut(ClosureChoiceTechnicianOut):
    # Solo las reparaciones de esta falla que aplican al tipo de equipo de la orden.
    repairs: list[ClosureChoiceTechnicianOut]


class ClosureOptionsTechnicianOut(BaseModel):
    technicians: list[ClosureChoiceTechnicianOut]
    tasks: list[ClosureChoiceTechnicianOut]
    requires_failure_repair: bool
    failures: list[FailureChoiceTechnicianOut]
    # E05-05: materiales activos, con nombre y unidad. Nunca el precio.
    parts: list[PartChoiceTechnicianOut]
    # Taller (E06): qué etapa se cierra; cambia lo que pide el formulario. Nula en el lugar.
    workshop_stage: WorkshopStage | None
    # E07-06: pasos del checklist de una orden de mantenimiento, en orden; vacío en las demás.
    # Con checklist, falla y reparación se piden solo si un paso "requiere reparación"
    # (E07-08), y requires_failure_repair viene en false.
    checklist: list[ClosureChoiceTechnicianOut] = []
    # E07-11: el tipo de mantenimiento, para titular el checklist; nulo en las demás.
    maintenance_template_name: str | None = None


# Cantidad de un material: mayor que cero, hasta 3 decimales (1,5 kg; 3,2 metros).
Quantity = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]


class PartUsageIn(BaseModel):
    """Un material usado: de la lista (part_id) o escrito en "Otro" (other_text)."""

    model_config = ConfigDict(extra="forbid")

    part_id: uuid.UUID | None = None
    other_text: OtherText = None
    quantity: Quantity


class CheckAnswerIn(BaseModel):
    """Respuesta a un ítem del checklist (E07-06, E07-08, E07-11): la observación es
    opcional, salvo con falla (not_ok)."""

    model_config = ConfigDict(extra="forbid")

    check_item_id: uuid.UUID
    result: CheckResult
    # Obligatoria en No OK; en OK no va.
    observation: Observation = None
    # Solo en No OK: el cierre pasa a pedir falla y reparación (E07-08).
    requires_repair: bool = False


class SignatureIn(BaseModel):
    """Firma ya subida al bucket (E00-09) y el nombre de quien firma. Sin DNI (D-008)."""

    model_config = ConfigDict(extra="forbid")

    file_id: uuid.UUID
    # Vacío llega como None: el servicio lo marca con su campo (E05-07, criterio 3).
    signer_name: SignerName = None


# extra="forbid": un campo de más (por ejemplo, un precio) es un error, no se ignora.
class ClosureCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: uuid.UUID
    # "Requiere retiro" (E06-02) solo en el lugar; en taller, "done" es "etapa hecha".
    outcome: Literal["done", "needs_pickup", "needs_revisit", "not_done"]
    technician_ids: list[uuid.UUID]
    task_ids: list[uuid.UUID] = []
    failure_id: uuid.UUID | None = None
    failure_other_text: OtherText = None
    # E05-16: varias reparaciones de la falla elegida, en el orden en que se marcaron.
    repair_ids: list[uuid.UUID] = []
    # Una sola: lo manda la app anterior a E05-16 que quedó en caché. No va con repair_ids.
    repair_id: uuid.UUID | None = None
    repair_other_text: OtherText = None
    equipment_condition: EquipmentCondition | None = None
    not_done_reason: NotDoneReason | None = None
    observation: Observation = None
    # Fotos ya subidas y confirmadas (E00-09), en el orden en que se muestran (E05-06).
    photo_ids: list[uuid.UUID] = []
    # La firma del cliente o por qué no hay: una de las dos (E05-07, D-011).
    signature: SignatureIn | None = None
    no_signature_reason: NoSignatureReason | None = None
    no_signature_text: OtherText = None
    # E05-05: con cualquier resultado; el total de la orden suma todas las visitas.
    parts: list[PartUsageIn] = []
    # E07-06: todos los pasos al terminarla; nada si no se pudo hacer.
    checklist: list[CheckAnswerIn] = []


class ClosureTechnicianOut(BaseModel):
    id: uuid.UUID
    outcome: str
    # Estado de la orden después del cierre: Terminada o Pendiente.
    order_status: OrderStatus
    closed_at: datetime


class ClosurePhotoAdminOut(BaseModel):
    id: uuid.UUID
    content_type: str
    # URL firmada de corta duración (E00-09): se pide de nuevo si vence.
    url: str


class ClosureSignatureAdminOut(BaseModel):
    signer_name: str
    signed_at: datetime
    # URL firmada de corta duración (E00-09), como las fotos.
    url: str


class ClosureCheckAdminOut(BaseModel):
    name: str
    result: CheckResult
    observation: str | None
    requires_repair: bool


class ClosureRepairAdminOut(BaseModel):
    name: str
    # Escrita a mano en "Otro": se destaca al revisar (E04-08, criterio 5).
    is_other: bool


class ClosureAdminOut(BaseModel):
    """Lo que cargó la escuadrilla al cerrar, para que administración lo revise (E04-08).

    Falla y reparaciones vienen como texto: el nombre del catálogo o lo escrito en "Otro".
    """

    outcome: ClosureOutcome
    closed_at: datetime
    closed_by_name: str
    crew_name: str | None
    technicians: list[str]
    tasks: list[str]
    failure: str | None
    # Escrita a mano en "Otro": se destaca al revisar (E04-08, criterio 5).
    failure_is_other: bool
    # E05-16: las de la lista en el orden elegido y, al final, la de "Otro".
    repairs: list[ClosureRepairAdminOut]
    equipment_condition: EquipmentCondition | None
    not_done_reason: NotDoneReason | None
    observation: str | None
    photos: list[ClosurePhotoAdminOut]
    # La firma, o el motivo por el que no hay. Los cierres anteriores a E05-07 no tienen ninguna.
    signature: ClosureSignatureAdminOut | None
    no_signature_reason: NoSignatureReason | None
    no_signature_text: str | None
    # E07-06 y E07-08: el checklist de mantenimiento, en orden; vacío en las demás órdenes.
    checklist: list[ClosureCheckAdminOut] = []
