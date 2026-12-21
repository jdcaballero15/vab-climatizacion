"""Comprobantes de retiro, devolución (E09-01, E09-02) y visita (E09-08), e informe mensual
(E09-04).

Los comprobantes se guardan en el bucket la primera vez y después se devuelve el mismo
archivo. El informe mensual se arma al pedirlo: el mismo período da el mismo contenido.
Sin precios en ninguno (Gonza, 2026-11-10). Retiro y devolución llevan nombre y firma, sin
DNI (decisión del 2026-11-03).
"""

import calendar
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.core.dates import BUSINESS_TZ
from app.core.storage import ObjectStorage
from app.db.models.catalog import Failure, WorkType
from app.db.models.client import Client, ClientSite
from app.db.models.crew import Crew, FieldTechnician
from app.db.models.document import DocumentKind, OrderDocument
from app.db.models.equipment import Equipment
from app.db.models.part import Part, PartUsage
from app.db.models.signature import Signature
from app.db.models.stored_file import StoredFile
from app.db.models.user import User
from app.db.models.work_order import (
    WorkOrder,
    WorkOrderAssignment,
    WorkOrderClosure,
    WorkOrderClosureTechnician,
    WorkOrderEvent,
)
from app.db.repositories.work_order import WorkOrderClosureRepository
from app.domain.work_order import (
    NO_SIGNATURE_REASON_LABELS,
    ClosureOutcome,
    EquipmentCondition,
    OrderStatus,
    WorkOrderEventType,
    WorkshopStage,
    repairs_text,
)
from app.services import pdf

_STAGES = {
    DocumentKind.pickup_receipt: (WorkshopStage.pickup, "Comprobante de retiro"),
    DocumentKind.delivery_receipt: (WorkshopStage.delivery, "Comprobante de devolución"),
}
_CONDITIONS = {
    EquipmentCondition.working: "Funcionando bien",
    EquipmentCondition.working_with_notes: "Funcionando con observaciones",
    EquipmentCondition.not_working: "No funciona",
}
PDF = "application/pdf"


class OrderNotFoundError(Exception):
    pass


class StageNotDoneError(Exception):
    code = "stage_not_done"

    def __init__(self, kind: DocumentKind) -> None:
        stage = "el retiro" if kind == DocumentKind.pickup_receipt else "la devolución"
        self.message = f"El comprobante sale cuando la escuadrilla cierra {stage} con firma."
        super().__init__(self.message)


class VisitNotDoneError(Exception):
    """El comprobante de visita sale solo con el trabajo hecho (Gonza, 2026-12-21)."""

    code = "visit_not_done"
    message = "El comprobante de visita sale cuando la escuadrilla cierra con el trabajo hecho."


class ClientNotFoundError(Exception):
    pass


class EmptyReportError(Exception):
    """Sin trabajos en el mes no hay informe (E09-04, criterio 2)."""

    code = "empty_report"
    message = "El cliente no tiene trabajos en ese mes: no hay informe."


async def receipt_url(
    session: AsyncSession,
    storage: ObjectStorage,
    order_id: uuid.UUID,
    kind: DocumentKind,
    actor: User,
) -> str:
    """URL firmada del comprobante; lo arma y lo guarda solo la primera vez."""
    order = await session.scalar(
        select(WorkOrder).where(WorkOrder.id == order_id, WorkOrder.deleted_at.is_(None))
    )
    if order is None:
        raise OrderNotFoundError
    existing = await session.scalar(
        select(StoredFile.object_key)
        .join(OrderDocument, OrderDocument.file_id == StoredFile.id)
        .where(
            OrderDocument.work_order_id == order.id,
            OrderDocument.kind == kind,
            OrderDocument.deleted_at.is_(None),
        )
    )
    if existing is not None:
        return storage.download_url(existing)
    company = pdf.company_header(get_settings())
    if kind == DocumentKind.visit_receipt:
        content = pdf.build_visit_receipt(await _visit_data(session, storage, order), company)
    else:
        content = pdf.build_receipt(await _receipt_data(session, storage, order, kind), company)
    file = StoredFile(
        purpose=kind.value,
        object_key=f"documents/{order.id}/{kind.value}-{uuid.uuid4()}.pdf",
        content_type=PDF,
        size_bytes=len(content),
        uploaded_by=actor.id,
        confirmed_at=datetime.now(BUSINESS_TZ),
    )
    await storage.put_bytes(file.object_key, content, PDF)
    session.add(file)
    await session.flush()
    session.add(
        OrderDocument(work_order_id=order.id, kind=kind, file_id=file.id, created_by=actor.id)
    )
    await session.commit()
    return storage.download_url(file.object_key)


async def _receipt_data(
    session: AsyncSession, storage: ObjectStorage, order: WorkOrder, kind: DocumentKind
) -> pdf.ReceiptData:
    stage, title = _STAGES[kind]
    closure = await session.scalar(
        select(WorkOrderClosure)
        .where(
            WorkOrderClosure.work_order_id == order.id,
            WorkOrderClosure.workshop_stage == stage,
            WorkOrderClosure.outcome == ClosureOutcome.done,
            WorkOrderClosure.deleted_at.is_(None),
        )
        .order_by(WorkOrderClosure.closed_at.desc())
        .limit(1)
    )
    signature = (
        await session.scalar(
            select(Signature).where(
                Signature.closure_id == closure.id, Signature.deleted_at.is_(None)
            )
        )
        if closure is not None
        else None
    )
    if closure is None or signature is None:
        raise StageNotDoneError(kind)
    image = await session.get(StoredFile, signature.image_file_id)
    header = await _header(session, order, closure)
    return pdf.ReceiptData(
        title=title,
        order_number=order.number,
        client_name=header.client_name,
        client_number=header.client_number,
        site=header.site,
        equipment=header.equipment,
        done_at=closure.closed_at.astimezone(BUSINESS_TZ),
        crew=header.crew,
        technicians=header.technicians,
        condition=_CONDITIONS.get(closure.equipment_condition)
        if closure.equipment_condition
        else None,
        signer_name=signature.signer_name,
        signature_png=await storage.get_bytes(image.object_key) if image else None,
        work_lines=(
            await _work_lines(session, order) if kind == DocumentKind.delivery_receipt else []
        ),
    )


@dataclass(frozen=True)
class _Header:
    client_name: str
    client_number: str
    site: str
    equipment: str | None
    crew: str | None
    technicians: list[str]


async def _header(session: AsyncSession, order: WorkOrder, closure: WorkOrderClosure) -> _Header:
    """Cliente, domicilio y equipo de la orden; escuadrilla y técnicos del cierre."""
    client = await session.get(Client, order.client_id)
    site = await session.get(ClientSite, order.client_site_id)
    equipment = await session.get(Equipment, order.equipment_id) if order.equipment_id else None
    crew = await session.scalar(
        select(Crew.name)
        .join(WorkOrderAssignment, WorkOrderAssignment.crew_id == Crew.id)
        .where(
            WorkOrderAssignment.work_order_id == order.id,
            WorkOrderAssignment.assigned_at <= closure.closed_at,
        )
        .order_by(WorkOrderAssignment.assigned_at.desc())
        .limit(1)
    )
    technicians = (
        await session.scalars(
            select(FieldTechnician.full_name)
            .join(
                WorkOrderClosureTechnician,
                WorkOrderClosureTechnician.field_technician_id == FieldTechnician.id,
            )
            .where(WorkOrderClosureTechnician.closure_id == closure.id)
            .order_by(FieldTechnician.full_name)
        )
    ).all()
    return _Header(
        client_name=client.name if client else "",
        client_number=client.number if client else "",
        site=(site.label + " · " if site and site.label else "") + (site.address if site else ""),
        equipment=(f"{equipment.internal_code} · {equipment.location_note}" if equipment else None),
        crew=crew,
        technicians=list(technicians),
    )


async def _visit_data(
    session: AsyncSession, storage: ObjectStorage, order: WorkOrder
) -> pdf.VisitReceiptData:
    """El último cierre en el lugar, si fue con el trabajo hecho. El checklist sale de la
    copia guardada en la orden (nombre de cada ítem), nunca de la plantilla (E07-11)."""
    closure = await session.scalar(
        select(WorkOrderClosure)
        .where(
            WorkOrderClosure.work_order_id == order.id,
            WorkOrderClosure.workshop_stage.is_(None),
            WorkOrderClosure.deleted_at.is_(None),
        )
        .order_by(WorkOrderClosure.closed_at.desc())
        .limit(1)
    )
    if closure is None or closure.outcome != ClosureOutcome.done:
        raise VisitNotDoneError
    repo = WorkOrderClosureRepository(session)
    header = await _header(session, order, closure)
    checks = [
        pdf.CheckLine(name=item.name, result=answer.result.value, observation=answer.observation)
        for item, answer in await repo.checks(closure.id)
    ]
    signed = await repo.signature(closure.id)
    reason = closure.no_signature_reason
    return pdf.VisitReceiptData(
        order_number=order.number,
        client_name=header.client_name,
        client_number=header.client_number,
        site=header.site,
        equipment=header.equipment,
        done_at=closure.closed_at.astimezone(BUSINESS_TZ),
        crew=header.crew,
        technicians=header.technicians,
        maintenance=order.maintenance_template_name,
        checks=checks,
        work_lines=[
            *await _failure_lines(session, closure),
            *await _material_lines(session, order),
        ],
        observation=closure.observation,
        photos=[await storage.get_bytes(file.object_key) for file in await repo.photos(closure.id)],
        signer_name=signed[0].signer_name if signed else None,
        signature_png=await storage.get_bytes(signed[1].object_key) if signed else None,
        no_signature=(
            (closure.no_signature_text or NO_SIGNATURE_REASON_LABELS[reason]) if reason else None
        ),
    )


async def _work_lines(session: AsyncSession, order: WorkOrder) -> list[str]:
    """Lo hecho en el galpón y los materiales, sin precios (decisión del 2026-11-10)."""
    lines: list[str] = []
    workshop = await session.scalar(
        select(WorkOrderClosure)
        .where(
            WorkOrderClosure.work_order_id == order.id,
            WorkOrderClosure.workshop_stage == WorkshopStage.workshop,
            WorkOrderClosure.outcome == ClosureOutcome.done,
            WorkOrderClosure.deleted_at.is_(None),
        )
        .order_by(WorkOrderClosure.closed_at.desc())
        .limit(1)
    )
    if workshop is not None:
        lines.extend(await _failure_lines(session, workshop))
        if workshop.observation:
            lines.append(f"Observación: {workshop.observation}")
    return lines + await _material_lines(session, order)


async def _failure_lines(session: AsyncSession, closure: WorkOrderClosure) -> list[str]:
    lines: list[str] = []
    failure = await session.get(Failure, closure.failure_id) if closure.failure_id else None
    names = (await WorkOrderClosureRepository(session).repair_names([closure.id])).get(
        closure.id, []
    )
    repairs = repairs_text(names, closure.repair_other_text)
    if failure or closure.failure_other_text:
        lines.append(f"Falla: {failure.name if failure else closure.failure_other_text}")
    if repairs:
        count = len(names) + (1 if closure.repair_other_text else 0)
        lines.append(f"{'Reparación' if count == 1 else 'Reparaciones'}: {repairs}")
    return lines


async def _material_lines(session: AsyncSession, order: WorkOrder) -> list[str]:
    lines: list[str] = []
    rows = await session.execute(
        select(Part.name, PartUsage.other_text, PartUsage.quantity, Part.unit)
        .outerjoin(Part, Part.id == PartUsage.part_id)
        .where(PartUsage.work_order_id == order.id, PartUsage.deleted_at.is_(None))
        .order_by(PartUsage.created_at)
    )
    for name, other, quantity, unit in rows.all():
        amount = f"{quantity.normalize():f}"
        lines.append(f"Material: {name or other} x {amount}" + (f" {unit}" if unit else ""))
    return lines


async def monthly_report(
    session: AsyncSession, client_id: uuid.UUID, year: int, month: int
) -> bytes:
    """Informe del mes del cliente: sus trabajos terminados, con fecha, equipo, tipo, falla
    y reparación (E09-04). Solo órdenes de ese cliente y del sistema nuevo."""
    client = await session.get(Client, client_id)
    if client is None:
        raise ClientNotFoundError
    start = datetime.combine(date(year, month, 1), time.min, tzinfo=BUSINESS_TZ)
    last_day = calendar.monthrange(year, month)[1]
    end = start + timedelta(days=last_day)
    closure = aliased(WorkOrderClosure)
    finished = (
        select(WorkOrderEvent.work_order_id, WorkOrderEvent.occurred_at)
        .where(
            WorkOrderEvent.event_type == WorkOrderEventType.status_change,
            WorkOrderEvent.to_status == OrderStatus.done,
            WorkOrderEvent.occurred_at >= start,
            WorkOrderEvent.occurred_at < end,
        )
        .subquery()
    )
    rows = (
        await session.execute(
            select(WorkOrder, finished.c.occurred_at, WorkType.name, Equipment, closure)
            .join(finished, finished.c.work_order_id == WorkOrder.id)
            .join(WorkType, WorkType.id == WorkOrder.work_type_id)
            .outerjoin(Equipment, Equipment.id == WorkOrder.equipment_id)
            .outerjoin(
                closure,
                (closure.work_order_id == WorkOrder.id)
                & (closure.outcome == ClosureOutcome.done)
                & closure.deleted_at.is_(None),
            )
            .where(WorkOrder.client_id == client.id, WorkOrder.deleted_at.is_(None))
            .order_by(finished.c.occurred_at, WorkOrder.number)
        )
    ).all()
    lines: list[pdf.ReportLine] = []
    seen: set[uuid.UUID] = set()
    repair_names = await WorkOrderClosureRepository(session).repair_names(
        [last.id for *_, last in rows if last is not None]
    )
    for order, finished_at, work_type, equipment, last in rows:
        if order.id in seen:
            continue
        seen.add(order.id)
        failure = await session.get(Failure, last.failure_id) if last and last.failure_id else None
        lines.append(
            pdf.ReportLine(
                date=f"{finished_at.astimezone(BUSINESS_TZ):%d/%m/%Y}",
                number=order.number,
                equipment=(
                    f"{equipment.internal_code} {equipment.location_note}" if equipment else "-"
                ),
                work_type=work_type,
                failure=(failure.name if failure else (last.failure_other_text if last else ""))
                or "",
                repair=(
                    repairs_text(repair_names.get(last.id, []), last.repair_other_text)
                    if last
                    else None
                )
                or "",
            )
        )
    if not lines:
        raise EmptyReportError
    return pdf.build_monthly_report(
        pdf.MonthlyReportData(
            client_name=client.name,
            client_number=client.number,
            period=f"{_MONTHS[month - 1]} de {year}",
            lines=lines,
            generated_for=end,
        ),
        pdf.company_header(get_settings()),
    )


_MONTHS = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)
