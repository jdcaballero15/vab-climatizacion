import uuid
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Row, and_, func, select, true, update
from sqlalchemy.orm import InstrumentedAttribute, aliased

from app.core.dates import BUSINESS_TZ
from app.db.models.catalog import EquipmentType, Repair, Task, WorkType
from app.db.models.client import Client, ClientSite
from app.db.models.crew import Crew, FieldTechnician
from app.db.models.equipment import Equipment
from app.db.models.signature import Signature
from app.db.models.stored_file import StoredFile
from app.db.models.user import User
from app.db.models.work_order import (
    WorkOrder,
    WorkOrderAssignment,
    WorkOrderCancellation,
    WorkOrderCheckItem,
    WorkOrderClosure,
    WorkOrderClosureCheck,
    WorkOrderClosurePhoto,
    WorkOrderClosureRepair,
    WorkOrderClosureTask,
    WorkOrderClosureTechnician,
    WorkOrderEvent,
)
from app.db.repository import BaseRepository
from app.domain.work_order import (
    CREW_OPEN_STATUSES,
    OrderFilters,
    OrderKind,
    OrderSource,
    OrderStatus,
    WorkOrderEventType,
    WorkshopStage,
)

# Orden abierta de una escuadrilla: orden, fecha prevista, cliente, domicilio, tipo de
# trabajo, equipo y nombre de su tipo (estos dos, nulos sin equipo) y el motivo de la
# devolución de administración (nulo si no la devolvió, E04-08).
type OpenCrewOrderRow = Row[
    WorkOrder, date, str, ClientSite, str, Equipment | None, str | None, str | None
]
# Orden del historial de un cliente: orden, fecha de creación, tipo de trabajo, rótulo y
# dirección del domicilio, equipo (nulo sin equipo), escuadrilla (asignada o la del último
# cierre) y si tiene cierre.
type ClientOrderRow = Row[
    WorkOrder, datetime, str, str | None, str, Equipment | None, str | None, bool
]
# Cierre de una escuadrilla: el cierre, su orden, tipo de trabajo, cliente y dirección.
type CrewClosureRow = Row[WorkOrderClosure, WorkOrder, str, str, str]
# Orden en un estado: orden, fecha de creación, cliente, rótulo y dirección del domicilio,
# tipo de trabajo, su último cierre; fecha, escuadrilla (nombre e id) y fecha prevista de
# su última asignación; su cancelación y quién canceló (nulos si no tiene); su equipo
# (nulo sin equipo, E04-12); y el motivo de devolución de la última asignación (E04-08).
type StatusOrderRow = Row[
    WorkOrder,
    datetime,
    str,
    str | None,
    str,
    str,
    WorkOrderClosure | None,
    datetime | None,
    str | None,
    uuid.UUID | None,
    date | None,
    WorkOrderCancellation | None,
    str | None,
    Equipment | None,
    str | None,
]


class WorkOrderRepository(BaseRepository[WorkOrder]):
    model = WorkOrder

    async def update_status_if(
        self, order_id: uuid.UUID, *, expected: OrderStatus, new: OrderStatus
    ) -> bool:
        """Cambia el estado solo si sigue siendo el leído. False si otro lo cambió antes."""
        stmt = (
            update(self.model)
            .where(
                self.model.id == order_id,
                self.model.status == expected,
                self.model.deleted_at.is_(None),
            )
            .values(status=new)
            .returning(self.model.id)
            .execution_options(synchronize_session=False)
        )
        return await self.session.scalar(stmt) is not None

    async def update_equipment_if(
        self,
        order_id: uuid.UUID,
        equipment_id: uuid.UUID | None,
        *,
        statuses: frozenset[OrderStatus],
        only_if_empty: bool = False,
    ) -> bool:
        """Cambia el equipo solo si la orden sigue en uno de esos estados (E04-12) y, con
        only_if_empty, si todavía no tiene equipo (E05-15)."""
        conditions = [
            self.model.id == order_id,
            self.model.status.in_(statuses),
            self.model.deleted_at.is_(None),
        ]
        if only_if_empty:
            conditions.append(self.model.equipment_id.is_(None))
        stmt = (
            update(self.model)
            .where(*conditions)
            .values(equipment_id=equipment_id)
            .returning(self.model.id)
            .execution_options(synchronize_session=False)
        )
        return await self.session.scalar(stmt) is not None

    async def created_at(self, order_id: uuid.UUID) -> datetime | None:
        """Cuándo se creó la orden: su evento de creación (ADR 0005)."""
        stmt = select(WorkOrderEvent.occurred_at).where(
            WorkOrderEvent.work_order_id == order_id,
            WorkOrderEvent.event_type == WorkOrderEventType.created,
        )
        return await self.session.scalar(stmt)

    def add_event(self, event: WorkOrderEvent) -> None:
        self.session.add(event)

    async def list_by_status_page(
        self,
        status: OrderStatus | None,
        *,
        in_workshop: bool = False,
        filters: OrderFilters | None = None,
        limit: int,
        offset: int,
    ) -> tuple[Sequence[StatusOrderRow], int]:
        """Órdenes en un estado, en el orden en que se las trabaja.

        Pendientes, de la más vieja a la más nueva según su evento de creación; Asignadas
        y En curso, por fecha prevista; terminadas y canceladas, la última primero.

        Cada fila trae además el último cierre de la orden y su última asignación (para
        saber si volvió de una escuadrilla, E05-08, o a quién está asignada) y su
        cancelación (E04-07).
        """
        # En el galpón (E06-07): de taller, con el retiro hecho y sin devolver todavía.
        scope = (
            and_(
                self.model.kind == OrderKind.workshop,
                self.model.workshop_stage.in_([WorkshopStage.workshop, WorkshopStage.delivery]),
                self.model.status.in_(
                    [OrderStatus.pending, OrderStatus.assigned, OrderStatus.in_progress]
                ),
            )
            if in_workshop
            else self.model.status == status
        )
        # El historial de Persat no entra en el panel (E11-03, criterio 3).
        scope = and_(scope, self.model.source != OrderSource.persat)
        panel = self._panel_filters(filters)
        filtered = self._select().where(scope, *panel)
        total = await self.session.scalar(select(func.count()).select_from(filtered.subquery()))
        last_closure = (
            select(WorkOrderClosure)
            .where(WorkOrderClosure.work_order_id == self.model.id)
            .order_by(WorkOrderClosure.closed_at.desc())
            .limit(1)
            .lateral()
        )
        closure = aliased(WorkOrderClosure, last_closure)
        last_assignment = (
            select(
                WorkOrderAssignment.assigned_at,
                WorkOrderAssignment.crew_id,
                WorkOrderAssignment.scheduled_for,
                WorkOrderAssignment.return_reason,
            )
            .where(WorkOrderAssignment.work_order_id == self.model.id)
            .order_by(WorkOrderAssignment.assigned_at.desc())
            .limit(1)
            .lateral()
        )
        cancelled_by = aliased(User)
        order_by: tuple[ColumnElement[Any] | InstrumentedAttribute[Any], ...]
        if in_workshop:
            order_by = (self.model.workshop_stage, self.model.number)
        elif status in CREW_OPEN_STATUSES:
            order_by = (last_assignment.c.scheduled_for, self.model.number)
        elif status == OrderStatus.cancelled:
            order_by = (WorkOrderCancellation.cancelled_at.desc(), self.model.number.desc())
        elif status == OrderStatus.done:
            order_by = (closure.closed_at.desc(), self.model.number.desc())
        else:
            order_by = (WorkOrderEvent.occurred_at, self.model.number)
        stmt = (
            select(
                self.model,
                WorkOrderEvent.occurred_at,
                Client.name,
                ClientSite.label,
                ClientSite.address,
                WorkType.name,
                closure,
                last_assignment.c.assigned_at,
                Crew.name,
                last_assignment.c.crew_id,
                last_assignment.c.scheduled_for,
                WorkOrderCancellation,
                cancelled_by.full_name,
                Equipment,
                last_assignment.c.return_reason,
            )
            .join(
                WorkOrderEvent,
                (WorkOrderEvent.work_order_id == self.model.id)
                & (WorkOrderEvent.event_type == WorkOrderEventType.created),
            )
            .join(Client, Client.id == self.model.client_id)
            .join(ClientSite, ClientSite.id == self.model.client_site_id)
            .join(WorkType, WorkType.id == self.model.work_type_id)
            .outerjoin(closure, true())
            .outerjoin(last_assignment, true())
            .outerjoin(Crew, Crew.id == last_assignment.c.crew_id)
            .outerjoin(
                WorkOrderCancellation,
                (WorkOrderCancellation.work_order_id == self.model.id)
                & WorkOrderCancellation.deleted_at.is_(None),
            )
            .outerjoin(cancelled_by, cancelled_by.id == WorkOrderCancellation.cancelled_by)
            # Un equipo dado de baja después sigue siendo el de la orden.
            .outerjoin(Equipment, Equipment.id == self.model.equipment_id)
            .where(scope, self.model.deleted_at.is_(None))
            .where(*panel)
            .order_by(*order_by)
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return result.all(), total or 0

    async def ids_by_status(
        self, status: OrderStatus, *, filters: OrderFilters | None = None
    ) -> list[uuid.UUID]:
        """Todas las órdenes del panel en ese estado, sin paginar, para sumarlas (E04-15)."""
        stmt = select(self.model.id).where(
            self.model.status == status,
            self.model.source != OrderSource.persat,
            self.model.deleted_at.is_(None),
            *self._panel_filters(filters),
        )
        return list((await self.session.scalars(stmt)).all())

    def _panel_filters(self, filters: OrderFilters | None) -> list[ColumnElement[bool]]:
        """Filtros del panel (E04-05): la escuadrilla es la de la última asignación y el
        período, días de Argentina sobre el evento de creación."""
        if filters is None:
            return []
        out: list[ColumnElement[bool]] = []
        if filters.client_id is not None:
            out.append(self.model.client_id == filters.client_id)
        if filters.work_type_id is not None:
            out.append(self.model.work_type_id == filters.work_type_id)
        if filters.crew_id is not None:
            assignment = aliased(WorkOrderAssignment)
            last_crew = (
                select(assignment.crew_id)
                .where(assignment.work_order_id == self.model.id)
                .order_by(assignment.assigned_at.desc())
                .limit(1)
                .correlate(self.model)
                .scalar_subquery()
            )
            out.append(last_crew == filters.crew_id)
        if filters.created_from is not None or filters.created_to is not None:
            # Alias propio: el listado ya une el evento de creación y lo correlacionaría.
            event = aliased(WorkOrderEvent)
            created = (
                select(event.occurred_at)
                .where(
                    event.work_order_id == self.model.id,
                    event.event_type == WorkOrderEventType.created,
                )
                .limit(1)
                .correlate(self.model)
                .scalar_subquery()
            )
            if filters.created_from is not None:
                out.append(created >= _day_start(filters.created_from))
            if filters.created_to is not None:
                out.append(created < _day_start(filters.created_to + timedelta(days=1)))
        return out

    async def repair_orders_of(self, order_id: uuid.UUID) -> Sequence[WorkOrder]:
        """Las órdenes de reparación abiertas desde el cierre de esta (E04-13)."""
        return (
            await self.session.scalars(
                select(self.model)
                .where(self.model.source_order_id == order_id, self.model.deleted_at.is_(None))
                .order_by(self.model.number)
            )
        ).all()

    async def list_for_client_page(
        self,
        client_id: uuid.UUID,
        *,
        equipment_id: uuid.UUID | None,
        work_type_id: uuid.UUID | None,
        created_from: date | None,
        created_to: date | None,
        limit: int,
        offset: int,
    ) -> tuple[Sequence[ClientOrderRow], int]:
        """Historial del cliente, la más nueva primero (E03-04).

        Las fechas del período son días de Argentina, sobre el evento de creación.
        La escuadrilla es la asignada o, si no hay, la que hizo el último cierre.
        """
        created = (
            select(WorkOrderEvent.occurred_at)
            .where(
                WorkOrderEvent.work_order_id == self.model.id,
                WorkOrderEvent.event_type == WorkOrderEventType.created,
            )
            .limit(1)
            .lateral()
        )
        filters: list[ColumnElement[bool]] = [
            self.model.client_id == client_id,
            self.model.deleted_at.is_(None),
        ]
        if equipment_id is not None:
            filters.append(self.model.equipment_id == equipment_id)
        if work_type_id is not None:
            filters.append(self.model.work_type_id == work_type_id)
        if created_from is not None:
            filters.append(created.c.occurred_at >= _day_start(created_from))
        if created_to is not None:
            filters.append(created.c.occurred_at < _day_start(created_to + timedelta(days=1)))

        base = select(self.model.id).select_from(self.model).join(created, true()).where(*filters)
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))

        last_closure = (
            select(WorkOrderClosure.closed_at)
            .where(
                WorkOrderClosure.work_order_id == self.model.id,
                WorkOrderClosure.deleted_at.is_(None),
            )
            .order_by(WorkOrderClosure.closed_at.desc())
            .limit(1)
            .lateral()
        )
        current_crew = (
            select(Crew.name)
            .join(WorkOrderAssignment, WorkOrderAssignment.crew_id == Crew.id)
            .where(
                WorkOrderAssignment.work_order_id == self.model.id,
                WorkOrderAssignment.unassigned_at.is_(None),
                WorkOrderAssignment.deleted_at.is_(None),
            )
            .limit(1)
            .scalar_subquery()
        )
        # Como en crew_name: la última asignación anterior al cierre es la que lo hizo.
        closure_crew = (
            select(Crew.name)
            .join(WorkOrderAssignment, WorkOrderAssignment.crew_id == Crew.id)
            .where(
                WorkOrderAssignment.work_order_id == self.model.id,
                WorkOrderAssignment.assigned_at <= last_closure.c.closed_at,
                WorkOrderAssignment.deleted_at.is_(None),
            )
            .order_by(WorkOrderAssignment.assigned_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        stmt = (
            select(
                self.model,
                created.c.occurred_at,
                WorkType.name,
                ClientSite.label,
                ClientSite.address,
                Equipment,
                func.coalesce(current_crew, closure_crew),
                last_closure.c.closed_at.is_not(None),
            )
            .select_from(self.model)
            .join(created, true())
            .join(WorkType, WorkType.id == self.model.work_type_id)
            .join(ClientSite, ClientSite.id == self.model.client_site_id)
            .outerjoin(Equipment, Equipment.id == self.model.equipment_id)
            .outerjoin(last_closure, true())
            .where(*filters)
            .order_by(created.c.occurred_at.desc(), self.model.number.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return result.all(), total or 0

    async def list_open_for_crew(
        self, crew_id: uuid.UUID, *, order_id: uuid.UUID | None = None
    ) -> Sequence[OpenCrewOrderRow]:
        """Órdenes Asignada y En curso con la asignación vigente de la escuadrilla.

        Por fecha prevista y número. Cada fila trae la orden, la fecha prevista, el nombre
        del cliente, el domicilio, el nombre del tipo de trabajo, el equipo y el nombre de
        su tipo (estos dos, nulos si la orden no tiene equipo). Con order_id, solo esa orden
        (vacío si no es una orden abierta de la escuadrilla).
        """
        stmt = (
            select(
                self.model,
                WorkOrderAssignment.scheduled_for,
                Client.name,
                ClientSite,
                WorkType.name,
                Equipment,
                EquipmentType.name,
                WorkOrderAssignment.return_reason,
            )
            .join(WorkOrderAssignment, WorkOrderAssignment.work_order_id == self.model.id)
            .join(Client, Client.id == self.model.client_id)
            .join(ClientSite, ClientSite.id == self.model.client_site_id)
            .join(WorkType, WorkType.id == self.model.work_type_id)
            .outerjoin(Equipment, Equipment.id == self.model.equipment_id)
            .outerjoin(EquipmentType, EquipmentType.id == Equipment.equipment_type_id)
            .where(
                WorkOrderAssignment.crew_id == crew_id,
                WorkOrderAssignment.unassigned_at.is_(None),
                WorkOrderAssignment.deleted_at.is_(None),
                self.model.status.in_(CREW_OPEN_STATUSES),
                self.model.deleted_at.is_(None),
            )
            .order_by(WorkOrderAssignment.scheduled_for, self.model.number)
        )
        if order_id is not None:
            stmt = stmt.where(self.model.id == order_id)
        result = await self.session.execute(stmt)
        return result.all()

    async def list_closures_for_crew(
        self, crew_id: uuid.UUID, *, since: datetime
    ) -> Sequence[CrewClosureRow]:
        """Cierres de la escuadrilla desde `since`, el más reciente primero (E05-14).

        La escuadrilla de un cierre es la de la última asignación anterior a él, como en
        `crew_name`: cuenta el cierre aunque después la orden se reasigne o se cancele.
        """
        closure_crew = (
            select(WorkOrderAssignment.crew_id)
            .where(
                WorkOrderAssignment.work_order_id == WorkOrderClosure.work_order_id,
                WorkOrderAssignment.assigned_at <= WorkOrderClosure.closed_at,
                WorkOrderAssignment.deleted_at.is_(None),
            )
            .order_by(WorkOrderAssignment.assigned_at.desc())
            .limit(1)
            .correlate(WorkOrderClosure)
            .scalar_subquery()
        )
        stmt = (
            select(WorkOrderClosure, self.model, WorkType.name, Client.name, ClientSite.address)
            .join(self.model, self.model.id == WorkOrderClosure.work_order_id)
            .join(WorkType, WorkType.id == self.model.work_type_id)
            .join(Client, Client.id == self.model.client_id)
            .join(ClientSite, ClientSite.id == self.model.client_site_id)
            .where(
                WorkOrderClosure.closed_at >= since,
                WorkOrderClosure.deleted_at.is_(None),
                self.model.deleted_at.is_(None),
                closure_crew == crew_id,
            )
            .order_by(WorkOrderClosure.closed_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.all()

    async def timeline(self, order_id: uuid.UUID) -> Sequence[Row[WorkOrderEvent, str | None]]:
        """Los eventos de la orden con el nombre de quién los hizo, del más viejo al más nuevo."""
        stmt = (
            select(WorkOrderEvent, User.full_name)
            .outerjoin(User, User.id == WorkOrderEvent.actor_id)
            .where(
                WorkOrderEvent.work_order_id == order_id,
                WorkOrderEvent.deleted_at.is_(None),
            )
            .order_by(WorkOrderEvent.occurred_at, WorkOrderEvent.id)
        )
        return (await self.session.execute(stmt)).all()

    async def has_closure(self, order_id: uuid.UUID) -> bool:
        stmt = select(WorkOrderClosure.id).where(
            WorkOrderClosure.work_order_id == order_id, WorkOrderClosure.deleted_at.is_(None)
        )
        return await self.session.scalar(stmt.limit(1)) is not None

    async def current_assignment(self, order_id: uuid.UUID) -> WorkOrderAssignment | None:
        stmt = select(WorkOrderAssignment).where(
            WorkOrderAssignment.work_order_id == order_id,
            WorkOrderAssignment.unassigned_at.is_(None),
            WorkOrderAssignment.deleted_at.is_(None),
        )
        return await self.session.scalar(stmt)

    async def check_items(self, order_id: uuid.UUID) -> list[WorkOrderCheckItem]:
        """Los pasos del checklist que se copiaron a la orden, en orden (E07-01)."""
        stmt = (
            select(WorkOrderCheckItem)
            .where(
                WorkOrderCheckItem.work_order_id == order_id,
                WorkOrderCheckItem.deleted_at.is_(None),
            )
            .order_by(WorkOrderCheckItem.position)
        )
        return list(await self.session.scalars(stmt))

    async def end_current_assignment(self, order_id: uuid.UUID) -> None:
        """Deja la orden sin escuadrilla: la asignación vigente pasa a histórica."""
        stmt = (
            update(WorkOrderAssignment)
            .where(
                WorkOrderAssignment.work_order_id == order_id,
                WorkOrderAssignment.unassigned_at.is_(None),
                WorkOrderAssignment.deleted_at.is_(None),
            )
            .values(unassigned_at=func.now())
            .execution_options(synchronize_session=False)
        )
        await self.session.execute(stmt)


class WorkOrderClosureRepository(BaseRepository[WorkOrderClosure]):
    model = WorkOrderClosure

    async def get_by_idempotency_key(self, key: uuid.UUID) -> WorkOrderClosure | None:
        stmt = self._select().where(self.model.idempotency_key == key)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def last_for_order(self, order_id: uuid.UUID) -> WorkOrderClosure | None:
        stmt = (
            self._select()
            .where(self.model.work_order_id == order_id)
            .order_by(self.model.closed_at.desc())
            .limit(1)
        )
        return await self.session.scalar(stmt)

    async def repair_names(self, closure_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
        """Las reparaciones de la lista de cada cierre, en el orden en que se eligieron."""
        if not closure_ids:
            return {}
        stmt = (
            select(WorkOrderClosureRepair.closure_id, Repair.name)
            .join(Repair, Repair.id == WorkOrderClosureRepair.repair_id)
            .where(
                WorkOrderClosureRepair.closure_id.in_(closure_ids),
                WorkOrderClosureRepair.deleted_at.is_(None),
            )
            .order_by(WorkOrderClosureRepair.position, WorkOrderClosureRepair.created_at)
        )
        names: dict[uuid.UUID, list[str]] = {}
        for closure_id, name in await self.session.execute(stmt):
            names.setdefault(closure_id, []).append(name)
        return names

    async def technician_names(self, closure_id: uuid.UUID) -> list[str]:
        stmt = (
            select(FieldTechnician.full_name)
            .join(
                WorkOrderClosureTechnician,
                WorkOrderClosureTechnician.field_technician_id == FieldTechnician.id,
            )
            .where(WorkOrderClosureTechnician.closure_id == closure_id)
            .order_by(FieldTechnician.full_name)
        )
        return list(await self.session.scalars(stmt))

    async def task_names(self, closure_id: uuid.UUID) -> list[str]:
        stmt = (
            select(Task.name)
            .join(WorkOrderClosureTask, WorkOrderClosureTask.task_id == Task.id)
            .where(WorkOrderClosureTask.closure_id == closure_id)
            .order_by(Task.name)
        )
        return list(await self.session.scalars(stmt))

    async def checks(
        self, closure_id: uuid.UUID
    ) -> Sequence[Row[WorkOrderCheckItem, WorkOrderClosureCheck]]:
        stmt = (
            select(WorkOrderCheckItem, WorkOrderClosureCheck)
            .join(
                WorkOrderClosureCheck,
                WorkOrderClosureCheck.check_item_id == WorkOrderCheckItem.id,
            )
            .where(WorkOrderClosureCheck.closure_id == closure_id)
            .order_by(WorkOrderCheckItem.position)
        )
        return (await self.session.execute(stmt)).all()

    async def photos(self, closure_id: uuid.UUID) -> list[StoredFile]:
        stmt = (
            select(StoredFile)
            .join(WorkOrderClosurePhoto, WorkOrderClosurePhoto.file_id == StoredFile.id)
            .where(WorkOrderClosurePhoto.closure_id == closure_id)
            .order_by(WorkOrderClosurePhoto.position)
        )
        return list(await self.session.scalars(stmt))

    async def signature(self, closure_id: uuid.UUID) -> tuple[Signature, StoredFile] | None:
        """La firma del cliente del cierre con su imagen (E05-07)."""
        stmt = (
            select(Signature, StoredFile)
            .join(StoredFile, StoredFile.id == Signature.image_file_id)
            .where(Signature.closure_id == closure_id, Signature.deleted_at.is_(None))
        )
        row = (await self.session.execute(stmt)).first()
        return (row[0], row[1]) if row else None

    async def signature_file_used(self, file_id: uuid.UUID) -> bool:
        """El archivo ya es la firma de algún cierre."""
        stmt = select(Signature.id).where(Signature.image_file_id == file_id)
        return (await self.session.scalar(stmt)) is not None

    async def used_photo_ids(self, file_ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
        """Los archivos de la lista que ya son foto de algún cierre."""
        stmt = select(WorkOrderClosurePhoto.file_id).where(
            WorkOrderClosurePhoto.file_id.in_(file_ids)
        )
        return set(await self.session.scalars(stmt))

    async def crew_name(self, closure: WorkOrderClosure) -> str | None:
        """La escuadrilla de la última asignación anterior al cierre: la que lo hizo."""
        stmt = (
            select(Crew.name)
            .join(WorkOrderAssignment, WorkOrderAssignment.crew_id == Crew.id)
            .where(
                WorkOrderAssignment.work_order_id == closure.work_order_id,
                WorkOrderAssignment.assigned_at <= closure.closed_at,
            )
            .order_by(WorkOrderAssignment.assigned_at.desc())
            .limit(1)
        )
        return await self.session.scalar(stmt)


def _day_start(day: date) -> datetime:
    """El comienzo de un día de Argentina, para comparar con fechas guardadas en UTC."""
    return datetime.combine(day, time.min, tzinfo=BUSINESS_TZ)
