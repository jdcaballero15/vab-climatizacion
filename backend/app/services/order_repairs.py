"""Reparaciones de una orden en administración: precio, correcciones y estampado (E04-16).

Mientras la orden no está aprobada, cada reparación toma el precio vigente de la lista (sin
precio, 0). Al aprobarla se estampa en work_order_closure_repair.unit_price y ya no cambia,
como los materiales (ADR 0005). Una orden aprobada antes de E04-16 no tiene precio
estampado: sus reparaciones valen 0, así su total no cambia (decisión del 2026-11-30).
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.order_repairs import (
    OrderRepairsAdminOut,
    OtherRepairAdminOut,
    RepairLineAdminOut,
    RepairLineCreate,
    RepairVisitAdminOut,
)
from app.db.models.catalog import Failure, Repair
from app.db.models.user import User
from app.db.models.work_order import (
    WorkOrder,
    WorkOrderClosure,
    WorkOrderClosureRepair,
    WorkOrderEvent,
)
from app.db.repositories.catalog import RepairRepository
from app.db.repositories.work_order import WorkOrderRepository
from app.domain.work_order import WorkOrderEventType
from app.services import order_materials
from app.services.work_orders import get_work_order

ZERO = Decimal("0.00")


class RepairLineNotFoundError(Exception):
    """No existe esa reparación en la orden."""


class RepairLineInvalidError(Exception):
    """La visita no es de la orden, o la reparación no corresponde, está o ya está."""

    def __init__(self, code: str, field: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.field = field
        self.message = message


async def get_repairs(session: AsyncSession, order_id: uuid.UUID) -> OrderRepairsAdminOut:
    order = await get_work_order(session, order_id)
    return await _repairs(session, order)


async def repairs_totals(
    session: AsyncSession, order_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    """El total de reparaciones de muchas órdenes con pocas consultas, para los listados."""
    rows = (
        await session.execute(
            select(WorkOrderClosure.work_order_id, WorkOrderClosureRepair)
            .join(WorkOrderClosure, WorkOrderClosure.id == WorkOrderClosureRepair.closure_id)
            .where(
                WorkOrderClosure.work_order_id.in_(order_ids),
                WorkOrderClosure.deleted_at.is_(None),
                WorkOrderClosureRepair.deleted_at.is_(None),
            )
        )
    ).all()
    approved = await _approved(session, list({order_id for order_id, _ in rows}))
    prices = await _list_prices(session, [line.repair_id for _, line in rows])
    totals = dict.fromkeys(order_ids, ZERO)
    for order_id, line in rows:
        totals[order_id] += _price(line, order_id in approved, prices)
    return {order_id: total.quantize(ZERO) for order_id, total in totals.items()}


async def add_line(
    session: AsyncSession, order_id: uuid.UUID, data: RepairLineCreate, actor: User
) -> OrderRepairsAdminOut:
    order = await order_materials.editable_order(session, order_id)
    closure = await session.get(WorkOrderClosure, data.closure_id)
    if closure is None or closure.work_order_id != order.id or closure.deleted_at is not None:
        raise RepairLineInvalidError(
            "closure_not_in_order", "closure_id", "Esa visita no es de esta orden."
        )
    repair = await RepairRepository(session).get(data.repair_id)
    if repair is None or not repair.is_active or repair.failure_id != closure.failure_id:
        raise RepairLineInvalidError(
            "repair_not_available",
            "repair_id",
            "La reparación no corresponde a la falla de esa visita.",
        )
    lines = await _closure_lines(session, closure.id)
    if any(line.repair_id == repair.id for line in lines):
        raise RepairLineInvalidError(
            "repair_repeated", "repair_id", "Esa reparación ya está en esa visita."
        )
    session.add(
        WorkOrderClosureRepair(
            closure_id=closure.id,
            repair_id=repair.id,
            position=max((line.position for line in lines), default=-1) + 1,
            created_by=actor.id,
        )
    )
    return await _commit_change(session, order, actor, f"Se agregó {repair.name}.")


async def remove_line(
    session: AsyncSession, order_id: uuid.UUID, line_id: uuid.UUID, actor: User
) -> OrderRepairsAdminOut:
    order = await order_materials.editable_order(session, order_id)
    line = await session.get(WorkOrderClosureRepair, line_id)
    closure = await session.get(WorkOrderClosure, line.closure_id) if line else None
    if line is None or line.deleted_at is not None or closure is None:
        raise RepairLineNotFoundError
    if closure.work_order_id != order.id:
        raise RepairLineNotFoundError
    line.deleted_at = datetime.now(UTC)
    repair = await session.get(Repair, line.repair_id)
    return await _commit_change(session, order, actor, f"Se sacó {repair.name if repair else ''}.")


async def stamp_prices(session: AsyncSession, order_id: uuid.UUID) -> None:
    """Estampa el precio vigente en cada reparación de la orden. Sin commit: va con la
    aprobación de order_materials.approve."""
    lines = await _order_lines(session, order_id)
    prices = await _list_prices(session, [line.repair_id for line in lines])
    for line in lines:
        line.unit_price = prices.get(line.repair_id, ZERO)


async def _repairs(session: AsyncSession, order: WorkOrder) -> OrderRepairsAdminOut:
    approved = await order_materials.is_approved(session, order.id)
    rows = (
        await session.execute(
            select(WorkOrderClosureRepair, Repair.name, WorkOrderClosure.closed_at, User.full_name)
            .join(Repair, Repair.id == WorkOrderClosureRepair.repair_id)
            .join(WorkOrderClosure, WorkOrderClosure.id == WorkOrderClosureRepair.closure_id)
            .join(User, User.id == WorkOrderClosureRepair.created_by)
            .where(
                WorkOrderClosure.work_order_id == order.id,
                WorkOrderClosure.deleted_at.is_(None),
                WorkOrderClosureRepair.deleted_at.is_(None),
            )
            .order_by(
                WorkOrderClosure.closed_at,
                WorkOrderClosureRepair.position,
                WorkOrderClosureRepair.created_at,
            )
        )
    ).all()
    prices = await _list_prices(session, [line.repair_id for line, *_ in rows])
    lines = [
        RepairLineAdminOut(
            id=line.id,
            repair_id=line.repair_id,
            name=name,
            closure_id=line.closure_id,
            visit_closed_at=closed_at,
            unit_price=_price(line, approved, prices),
            added_by_name=added_by,
        )
        for line, name, closed_at, added_by in rows
    ]
    others = [
        OtherRepairAdminOut(
            closure_id=closure.id, visit_closed_at=closure.closed_at, text=closure.repair_other_text
        )
        for closure in await session.scalars(
            select(WorkOrderClosure)
            .where(
                WorkOrderClosure.work_order_id == order.id,
                WorkOrderClosure.deleted_at.is_(None),
                WorkOrderClosure.repair_other_text.is_not(None),
            )
            .order_by(WorkOrderClosure.closed_at)
        )
        if closure.repair_other_text
    ]
    visits = [
        RepairVisitAdminOut(
            closure_id=closure_id,
            visit_closed_at=closed_at,
            failure_id=failure_id,
            failure_name=failure_name,
        )
        for closure_id, closed_at, failure_id, failure_name in await session.execute(
            select(WorkOrderClosure.id, WorkOrderClosure.closed_at, Failure.id, Failure.name)
            .join(Failure, Failure.id == WorkOrderClosure.failure_id)
            .where(
                WorkOrderClosure.work_order_id == order.id,
                WorkOrderClosure.deleted_at.is_(None),
            )
            .order_by(WorkOrderClosure.closed_at)
        )
    ]
    total = sum((line.unit_price for line in lines), ZERO)
    return OrderRepairsAdminOut(
        approved=approved, visits=visits, lines=lines, others=others, total=total.quantize(ZERO)
    )


def _price(
    line: WorkOrderClosureRepair, approved: bool, prices: dict[uuid.UUID, Decimal]
) -> Decimal:
    if approved:
        # Aprobada antes de E04-16, sin precio estampado: vale 0 (decisión del 2026-11-30).
        return (line.unit_price if line.unit_price is not None else ZERO).quantize(ZERO)
    return prices.get(line.repair_id, ZERO).quantize(ZERO)


async def _list_prices(
    session: AsyncSession, repair_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    prices = await RepairRepository(session).current_prices(list(set(repair_ids)))
    return {repair_id: price.list_price for repair_id, price in prices.items()}


async def _approved(session: AsyncSession, order_ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
    if not order_ids:
        return set()
    result = await session.scalars(
        select(WorkOrderEvent.work_order_id).where(
            WorkOrderEvent.work_order_id.in_(order_ids),
            WorkOrderEvent.event_type == WorkOrderEventType.review_approved,
            WorkOrderEvent.deleted_at.is_(None),
        )
    )
    return set(result.all())


async def _closure_lines(
    session: AsyncSession, closure_id: uuid.UUID
) -> list[WorkOrderClosureRepair]:
    result = await session.scalars(
        select(WorkOrderClosureRepair).where(
            WorkOrderClosureRepair.closure_id == closure_id,
            WorkOrderClosureRepair.deleted_at.is_(None),
        )
    )
    return list(result.all())


async def _order_lines(session: AsyncSession, order_id: uuid.UUID) -> list[WorkOrderClosureRepair]:
    result = await session.scalars(
        select(WorkOrderClosureRepair)
        .join(WorkOrderClosure, WorkOrderClosure.id == WorkOrderClosureRepair.closure_id)
        .where(
            WorkOrderClosure.work_order_id == order_id,
            WorkOrderClosure.deleted_at.is_(None),
            WorkOrderClosureRepair.deleted_at.is_(None),
        )
    )
    return list(result.all())


async def _commit_change(
    session: AsyncSession, order: WorkOrder, actor: User, note: str
) -> OrderRepairsAdminOut:
    WorkOrderRepository(session).add_event(
        WorkOrderEvent(
            work_order_id=order.id,
            event_type=WorkOrderEventType.repairs_changed,
            actor_id=actor.id,
            note=note,
        )
    )
    await session.commit()
    return await _repairs(session, order)
