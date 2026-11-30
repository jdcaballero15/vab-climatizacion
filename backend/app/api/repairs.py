import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep, require_role
from app.api.schemas.catalog import RepairAdminOut, RepairCreate, RepairUpdate
from app.api.schemas.part import PartPriceUpdate, PriceAdjustment, PriceAdjustmentOut
from app.db.models.user import User, UserRole
from app.services import catalog as catalog_service
from app.services import repair_prices

router = APIRouter(prefix="/admin/repairs", tags=["catálogos"])

# Solo administración edita catálogos (ver roles-permisos.md). El técnico leerá las
# reparaciones para cerrar órdenes por otro endpoint (E05-04).
AdminOnly = Annotated[User, Depends(require_role(UserRole.admin))]


@router.get("", response_model=list[RepairAdminOut])
async def list_repairs(
    session: SessionDep,
    _: AdminOnly,
    equipment_type_id: uuid.UUID | None = None,
    failure_id: uuid.UUID | None = None,
    include_inactive: bool = False,
) -> list[RepairAdminOut]:
    """Sin `equipment_type_id`, todas las reparaciones. Con él, las de ese tipo y las genéricas.
    Con `failure_id`, solo las de esa falla."""
    try:
        repairs = await catalog_service.list_repairs(
            session,
            equipment_type_id=equipment_type_id,
            failure_id=failure_id,
            include_inactive=include_inactive,
        )
    except catalog_service.EquipmentTypeNotFoundError:
        raise _equipment_type_not_found() from None
    except catalog_service.FailureNotFoundError:
        raise _failure_not_found() from None
    return await repair_prices.with_prices(session, repairs)


@router.post("", response_model=RepairAdminOut, status_code=status.HTTP_201_CREATED)
async def create_repair(payload: RepairCreate, session: SessionDep, _: AdminOnly) -> RepairAdminOut:
    try:
        repair = await catalog_service.create_repair(session, payload)
    except catalog_service.EquipmentTypeNotFoundError:
        raise _equipment_type_not_found() from None
    except catalog_service.FailureNotFoundError:
        raise _failure_not_found() from None
    except catalog_service.RepairFailureMismatchError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "repair_failure_mismatch",
                "message": "La falla elegida es de otro tipo de equipo: tiene que aplicar al "
                "tipo de la reparación.",
            },
        ) from None
    except catalog_service.RepairNameAlreadyExistsError:
        raise _name_taken() from None
    return await repair_prices.with_price(session, repair)


# Antes de "/{repair_id}" para que no se lea como un id.
@router.post("/price-adjustment", response_model=PriceAdjustmentOut)
async def adjust_repair_prices(
    payload: PriceAdjustment, session: SessionDep, admin: AdminOnly
) -> PriceAdjustmentOut:
    updated = await repair_prices.adjust_prices(session, payload, admin)
    return PriceAdjustmentOut(updated=updated)


@router.get("/{repair_id}", response_model=RepairAdminOut)
async def get_repair(repair_id: uuid.UUID, session: SessionDep, _: AdminOnly) -> RepairAdminOut:
    try:
        repair = await catalog_service.get_repair(session, repair_id)
    except catalog_service.RepairNotFoundError:
        raise _not_found() from None
    return await repair_prices.with_price(session, repair)


@router.patch("/{repair_id}", response_model=RepairAdminOut)
async def update_repair(
    repair_id: uuid.UUID, payload: RepairUpdate, session: SessionDep, _: AdminOnly
) -> RepairAdminOut:
    try:
        repair = await catalog_service.update_repair(session, repair_id, payload)
    except catalog_service.RepairNotFoundError:
        raise _not_found() from None
    except catalog_service.RepairNameAlreadyExistsError:
        raise _name_taken() from None
    return await repair_prices.with_price(session, repair)


@router.put("/{repair_id}/price", response_model=RepairAdminOut)
async def set_repair_price(
    repair_id: uuid.UUID, payload: PartPriceUpdate, session: SessionDep, admin: AdminOnly
) -> RepairAdminOut:
    try:
        return await repair_prices.set_price(session, repair_id, payload, admin)
    except catalog_service.RepairNotFoundError:
        raise _not_found() from None


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "repair_not_found", "message": "No se encontró la reparación."},
    )


def _failure_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "failure_not_found", "message": "No se encontró la falla."},
    )


def _equipment_type_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "equipment_type_not_found",
            "message": "No se encontró el tipo de equipo.",
        },
    )


def _name_taken() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": "repair_name_already_exists",
            "message": "Ya existe una reparación con ese nombre para ese tipo de equipo o como "
            "genérica (puede estar desactivada).",
        },
    )
