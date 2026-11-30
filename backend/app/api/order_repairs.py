import uuid
from collections.abc import Awaitable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep, require_role
from app.api.schemas.order_repairs import OrderRepairsAdminOut, RepairLineCreate
from app.db.models.user import User, UserRole
from app.services import order_materials as materials_service
from app.services import order_repairs as repairs_service
from app.services import work_orders as work_orders_service

router = APIRouter(prefix="/admin/orders", tags=["órdenes"])

# Solo administración ve el precio de cada reparación y las corrige (regla 1, E04-16).
# Dirección ve el total en "Importes y cobro".
AdminOnly = Annotated[User, Depends(require_role(UserRole.admin))]

_CONFLICTS = (materials_service.OrderApprovedError, materials_service.OrderNotEditableError)


@router.get("/{order_id}/repairs", response_model=OrderRepairsAdminOut)
async def get_order_repairs(
    order_id: uuid.UUID, session: SessionDep, _: AdminOnly
) -> OrderRepairsAdminOut:
    return await _run(repairs_service.get_repairs(session, order_id))


@router.post(
    "/{order_id}/repairs", response_model=OrderRepairsAdminOut, status_code=status.HTTP_201_CREATED
)
async def add_repair_line(
    order_id: uuid.UUID, payload: RepairLineCreate, session: SessionDep, admin: AdminOnly
) -> OrderRepairsAdminOut:
    return await _run(repairs_service.add_line(session, order_id, payload, admin))


# Sacar es borrado lógico: la línea queda con deleted_at y un evento en la línea de tiempo.
@router.post("/{order_id}/repairs/{line_id}/removal", response_model=OrderRepairsAdminOut)
async def remove_repair_line(
    order_id: uuid.UUID, line_id: uuid.UUID, session: SessionDep, admin: AdminOnly
) -> OrderRepairsAdminOut:
    return await _run(repairs_service.remove_line(session, order_id, line_id, admin))


async def _run(call: Awaitable[OrderRepairsAdminOut]) -> OrderRepairsAdminOut:
    try:
        return await call
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None
    except repairs_service.RepairLineNotFoundError:
        raise _error(
            404, "repair_line_not_found", "No se encontró esa reparación en la orden."
        ) from None
    except repairs_service.RepairLineInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": exc.message, "field": exc.field},
        ) from None
    except _CONFLICTS as exc:
        raise _error(409, exc.code, exc.message) from None


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})
