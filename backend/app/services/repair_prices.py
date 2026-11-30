"""Precio de venta de las reparaciones (E02-12). Funciona como la lista de materiales.

Una reparación sin ningún precio cargado vale 0: así arrancan las nuevas y las que ya
existían, sin tocar el alta del catálogo (que también usan "Otro" y el CSV).
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.catalog import RepairAdminOut
from app.api.schemas.part import PartPriceUpdate, PriceAdjustment
from app.db.models.catalog import Repair, RepairPrice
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
