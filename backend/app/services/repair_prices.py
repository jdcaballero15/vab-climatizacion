"""Precio de venta de las reparaciones (E02-12). Funciona como la lista de materiales.

Una reparación sin ningún precio cargado vale 0: así arrancan las nuevas y las que ya
existían, sin tocar el alta del catálogo (que también usan "Otro" y el CSV).
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.catalog import RepairAdminOut
from app.api.schemas.part import PartPriceUpdate, PriceAdjustment
from app.db.models.catalog import Failure, Repair, RepairPrice
from app.db.models.user import User
from app.db.repositories.catalog import RepairRepository
from app.services import catalog as catalog_service
from app.services.prices import adjusted


async def with_prices(session: AsyncSession, repairs: Sequence[Repair]) -> list[RepairAdminOut]:
    prices = await RepairRepository(session).current_prices([repair.id for repair in repairs])
    return [_out(repair, prices.get(repair.id)) for repair in repairs]


async def with_price(session: AsyncSession, repair: Repair) -> RepairAdminOut:
    return (await with_prices(session, [repair]))[0]


async def set_price(
    session: AsyncSession, repair_id: uuid.UUID, data: PartPriceUpdate, actor: User
) -> RepairAdminOut:
    """Agrega un precio vigente desde ahora; los anteriores se conservan."""
    repair = await catalog_service.get_repair(session, repair_id)
    price = RepairPrice(repair_id=repair.id, list_price=data.list_price, created_by=actor.id)
    session.add(price)
    await session.commit()
    await session.refresh(repair)
    await session.refresh(price)
    return _out(repair, price)


async def adjust_prices(session: AsyncSession, data: PriceAdjustment, actor: User) -> int:
    """Aplica el porcentaje a las activas con precio, como E02-11. Las que están en 0 siguen."""
    repairs = await RepairRepository(session).list_filtered(
        equipment_type_id=None, include_specific=True, include_inactive=False, extra_filters=()
    )
    prices = await RepairRepository(session).current_prices([repair.id for repair in repairs])
    now = datetime.now(UTC)
    new_prices = [
        RepairPrice(
            repair_id=price.repair_id,
            list_price=adjusted(price.list_price, data.percent),
            valid_from=now,
            created_by=actor.id,
        )
        for price in prices.values()
        if price.list_price > 0
    ]
    session.add_all(new_prices)
    await session.commit()
    return len(new_prices)


def _out(repair: Repair, price: RepairPrice | None) -> RepairAdminOut:
    return RepairAdminOut(
        id=repair.id,
        name=repair.name,
        equipment_type_id=repair.equipment_type_id,
        failure_id=repair.failure_id,
        is_active=repair.is_active,
        list_price=price.list_price if price else Decimal("0.00"),
        price_updated_at=price.valid_from if price else repair.created_at,
    )


@dataclass(frozen=True)
class RepairImportResult:
    failures_created: int
    repairs_created: int
    repairs_reused: int
    prices_set: int
    deactivated: int


async def import_repairs(
    session: AsyncSession, rows: Iterable[tuple[str, str, Decimal]]
) -> RepairImportResult:
    """Deja la lista de reparaciones igual al CSV (falla, reparación, precio), en un solo paso.

    Las fallas y reparaciones quedan genéricas y activas. Una reparación que ya existe con ese
    nombre (sin distinguir mayúsculas ni espacios) se reutiliza, aunque sea de un tipo de
    equipo; las otras copias con el mismo nombre y todo lo que no está en el CSV se
    desactivan. Nada se borra: las órdenes viejas siguen leyendo lo que eligieron. Solo se
    agrega un precio si cambió, así que se puede correr varias veces.
    """
    failures = list((await session.scalars(select(Failure))).all())
    repairs = list((await session.scalars(select(Repair))).all())
    prices = await RepairRepository(session).current_prices([repair.id for repair in repairs])
    failures_created = repairs_created = repairs_reused = prices_set = 0
    kept_failures: set[uuid.UUID] = set()
    kept_repairs: set[uuid.UUID] = set()

    for failure_name, repair_name, list_price in rows:
        failure_name, repair_name = _normalize(failure_name), _normalize(repair_name)
        failure = _pick(failures, failure_name)
        if failure is None:
            failure = Failure(name=failure_name)
            session.add(failure)
            failures.append(failure)
            failures_created += 1
        failure.name = failure_name
        failure.equipment_type_id = None
        failure.is_active = True
        await session.flush()
        kept_failures.add(failure.id)

        repair = _pick(repairs, repair_name)
        if repair is None:
            repair = Repair(name=repair_name)
            session.add(repair)
            repairs.append(repair)
            repairs_created += 1
        elif repair.id not in kept_repairs:
            repairs_reused += 1
        repair.name = repair_name
        repair.failure_id = failure.id
        repair.equipment_type_id = None
        repair.is_active = True
        await session.flush()
        kept_repairs.add(repair.id)

        current = prices.get(repair.id)
        if (current.list_price if current else Decimal("0")) != list_price:
            price = RepairPrice(repair_id=repair.id, list_price=list_price)
            session.add(price)
            prices[repair.id] = price
            prices_set += 1

    deactivated = 0
    for item in [*failures, *repairs]:
        if item.id not in kept_failures | kept_repairs and item.is_active:
            item.is_active = False
            deactivated += 1
    await session.commit()
    return RepairImportResult(
        failures_created, repairs_created, repairs_reused, prices_set, deactivated
    )


def _normalize(name: str) -> str:
    return " ".join(name.split())


def _pick[ModelT: (Failure, Repair)](items: Sequence[ModelT], name: str) -> ModelT | None:
    """El que se reutiliza para ese nombre: el genérico si hay, si no el primero."""
    matches = [item for item in items if item.name.lower() == name.lower()]
    matches.sort(key=lambda item: item.equipment_type_id is not None)
    return matches[0] if matches else None
