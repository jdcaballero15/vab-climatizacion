import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import SessionDep, StorageDep, require_role
from app.api.schemas.closure import ClosureAdminOut
from app.api.schemas.work_order import (
    AssignmentAdminOut,
    AssignmentCreate,
    BillingAdminOut,
    BillingUpdate,
    CancellationAdminOut,
    CancellationCreate,
    ChargeAdminOut,
    ChargeWrite,
    EquipmentChange,
    OrderListPage,
    PaymentCreate,
    PaymentVoid,
    ReturnToCrewCreate,
    UnassignmentCreate,
    WorkOrderAdminOut,
    WorkOrderCreate,
    WorkOrderDetailAdminOut,
)
from app.db.models.user import User, UserRole
from app.db.models.work_order import WorkOrderAssignment
from app.domain.work_order import (
    ImportedOrderReadOnlyError,
    InvalidTransitionError,
    OrderFilters,
    OrderStatus,
    ReasonRequiredError,
    TransitionRoleError,
    WorkOrderRuleError,
)
from app.services import billing as billing_service
from app.services import catalog as catalog_service
from app.services import clients as clients_service
from app.services import closures as closures_service
from app.services import maintenance as maintenance_service
from app.services import work_orders as work_orders_service

router = APIRouter(prefix="/admin/orders", tags=["órdenes"])

# Errores de lo elegido en el pedido: cliente, domicilio o tipo de trabajo.
_CHOICE_ERROR_DETAIL: dict[type[Exception], tuple[int, str, str]] = {
    clients_service.ClientNotFoundError: (404, "client_not_found", "No se encontró el cliente."),
    clients_service.SiteNotFoundError: (404, "site_not_found", "No se encontró el domicilio."),
    clients_service.SiteOfAnotherClientError: (
        422,
        "site_of_another_client",
        "El domicilio es de otro cliente.",
    ),
    clients_service.SiteInactiveError: (422, "site_inactive", "El domicilio está desactivado."),
    catalog_service.WorkTypeNotFoundError: (
        404,
        "work_type_not_found",
        "No se encontró el tipo de trabajo.",
    ),
    work_orders_service.WorkTypeInactiveError: (
        422,
        "work_type_inactive",
        "El tipo de trabajo está desactivado.",
    ),
    work_orders_service.SourceOrderNotFoundError: (
        404,
        "source_order_not_found",
        "No se encontró la orden de origen.",
    ),
    work_orders_service.SourceOrderNotClosedError: (
        422,
        "source_order_not_closed",
        "La orden de origen tiene que estar terminada.",
    ),
    work_orders_service.SourceOrderOfAnotherClientError: (
        422,
        "source_order_of_another_client",
        "La orden de reparación tiene que ser del mismo cliente que la de origen.",
    ),
    maintenance_service.PlanTemplateNotAvailableError: (
        422,
        "template_not_available",
        "Elegí un tipo de mantenimiento activo.",
    ),
    work_orders_service.MaintenanceNeedsOnSiteError: (
        422,
        "maintenance_needs_on_site",
        "El checklist de mantenimiento va en una orden en el lugar, no de taller.",
    ),
}
_CHOICE_ERRORS = tuple(_CHOICE_ERROR_DETAIL)


def _equipment_not_available() -> HTTPException:
    """Equipo que no es del domicilio de la orden o está dado de baja (E04-12, criterio 4)."""
    return HTTPException(
        status_code=422,
        detail={
            "code": "equipment_not_available",
            "message": "Elegí un equipo de este domicilio.",
            "field": "equipment_id",
        },
    )


# Reglas de la máquina de estados: no se puede en el estado actual es un conflicto (409).
_RULE_STATUS: dict[type[WorkOrderRuleError], int] = {
    InvalidTransitionError: 409,
    ImportedOrderReadOnlyError: 409,
    TransitionRoleError: 403,
    ReasonRequiredError: 422,
}

_ASSIGNMENT_ERROR_DETAIL: dict[type[Exception], tuple[int, str, str]] = {
    work_orders_service.WorkOrderNotFoundError: (
        404,
        "order_not_found",
        "No se encontró la orden.",
    ),
    work_orders_service.CrewNotAvailableError: (
        422,
        "crew_not_available",
        "Elegí una escuadrilla activa.",
    ),
    work_orders_service.ScheduledDateInPastError: (
        422,
        "scheduled_date_in_past",
        "La fecha prevista no puede ser anterior a hoy.",
    ),
    work_orders_service.SameAssignmentError: (
        422,
        "same_assignment",
        "Ya está asignada a esa escuadrilla para ese día.",
    ),
    work_orders_service.OrderRequiresApprovalError: (
        422,
        "order_requires_approval",
        "La orden se puede asignar recién cuando se apruebe su lote de mantenimiento.",
    ),
    work_orders_service.OrderStatusConflictError: (
        409,
        work_orders_service.OrderStatusConflictError.code,
        work_orders_service.OrderStatusConflictError.message,
    ),
}
_ASSIGNMENT_ERRORS = tuple(_ASSIGNMENT_ERROR_DETAIL)
# El campo que falla, para que la app lo marque (E04-04, criterio 6).
_ASSIGNMENT_ERROR_FIELD: dict[type[Exception], str] = {
    work_orders_service.CrewNotAvailableError: "crew_id",
    work_orders_service.SameAssignmentError: "crew_id",
    work_orders_service.ScheduledDateInPastError: "scheduled_for",
}

# Solo administración crea órdenes; dirección las ve en el panel (E04-05).
AdminOnly = Annotated[User, Depends(require_role(UserRole.admin))]
# Dirección ve el cierre desde el historial del cliente (E03-04) y el detalle de una
# orden (E04-06).
AdminOrOwner = Annotated[User, Depends(require_role(UserRole.admin, UserRole.owner))]


@router.post("", response_model=WorkOrderAdminOut, status_code=status.HTTP_201_CREATED)
async def create_work_order(
    payload: WorkOrderCreate, session: SessionDep, admin: AdminOnly
) -> WorkOrderAdminOut:
    try:
        return await work_orders_service.create_work_order(session, payload, admin)
    except _CHOICE_ERRORS as exc:
        status_code, code, message = _CHOICE_ERROR_DETAIL[type(exc)]
        raise _error(status_code, code, message) from None
    except work_orders_service.EquipmentNotAvailableError:
        raise _equipment_not_available() from None


@router.put("/{order_id}/equipment", response_model=WorkOrderAdminOut)
async def change_equipment(
    order_id: uuid.UUID, payload: EquipmentChange, session: SessionDep, admin: AdminOnly
) -> WorkOrderAdminOut:
    try:
        return await work_orders_service.change_equipment(
            session, order_id, payload.equipment_id, admin
        )
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None
    except work_orders_service.OrderNotEditableError:
        raise _error(
            409, "order_not_editable", "El equipo se cambia solo antes de que se inicie la orden."
        ) from None
    except work_orders_service.EquipmentNotAvailableError:
        raise _equipment_not_available() from None


# El panel por estado (E04-05): todos los estados de la orden.
ListableStatus = Literal[
    "pending", "assigned", "in_progress", "done", "invoiced", "paid", "cancelled"
]


@router.get("", response_model=OrderListPage)
async def list_work_orders(
    session: SessionDep,
    _: AdminOrOwner,
    status: ListableStatus,
    crew_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
    work_type_id: uuid.UUID | None = None,
    # Período por fecha de creación de la orden, los dos inclusive.
    created_from: date | None = None,
    created_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderListPage:
    filters = OrderFilters(
        crew_id=crew_id,
        client_id=client_id,
        work_type_id=work_type_id,
        created_from=created_from,
        created_to=created_to,
    )
    items, total = await work_orders_service.list_by_status(
        session, OrderStatus(status), filters=filters, limit=limit, offset=offset
    )
    amount_total = None
    if OrderStatus(status) in billing_service.CLOSED_STATUSES:
        billings = await billing_service.billing_by_order(session, [item.id for item in items])
        for item in items:
            item.billing = billings.get(item.id)
        amount_total = await billing_service.amount_total(
            session, OrderStatus(status), filters=filters
        )
    return OrderListPage(
        items=items, total=total, limit=limit, offset=offset, amount_total=amount_total
    )


# Va antes de las rutas con /{order_id}: si no, "in-workshop" se toma como un id.
@router.get("/in-workshop", response_model=OrderListPage)
async def list_in_workshop(
    session: SessionDep,
    _: AdminOrOwner,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderListPage:
    """Equipos en el galpón: de taller, retirados y sin devolver (E06-07)."""
    items, total = await work_orders_service.list_by_status(
        session, None, in_workshop=True, limit=limit, offset=offset
    )
    return OrderListPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/{order_id}", response_model=WorkOrderDetailAdminOut)
async def get_work_order_detail(
    order_id: uuid.UUID, session: SessionDep, _: AdminOrOwner
) -> WorkOrderDetailAdminOut:
    """La orden con todos sus datos y su línea de tiempo (E04-06)."""
    try:
        return await work_orders_service.get_detail(session, order_id)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None


_BILLING_ERRORS = (
    billing_service.ImportedOrderError,
    billing_service.OrderNotDoneError,
    billing_service.OrderNotInvoicedError,
    billing_service.OrderNotPaidError,
)


@router.get("/{order_id}/billing", response_model=BillingAdminOut)
async def get_work_order_billing(
    order_id: uuid.UUID, session: SessionDep, _: AdminOrOwner
) -> BillingAdminOut:
    """Importes, factura y cobro de la orden (E04-09 a E04-11)."""
    try:
        return await billing_service.get_billing(session, order_id)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None


@router.put("/{order_id}/billing", response_model=BillingAdminOut)
async def save_work_order_billing(
    order_id: uuid.UUID, payload: BillingUpdate, session: SessionDep, admin: AdminOnly
) -> BillingAdminOut:
    """Mano de obra de una orden terminada (E04-14)."""
    try:
        return await billing_service.save_billing(session, order_id, payload, admin)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None
    except _BILLING_ERRORS as exc:
        raise _error(409, exc.code, exc.message) from None


@router.get("/{order_id}/charges", response_model=list[ChargeAdminOut])
async def list_work_order_charges(
    order_id: uuid.UUID, session: SessionDep, _: AdminOrOwner
) -> list[ChargeAdminOut]:
    """Otros cargos de la orden (E04-11)."""
    try:
        return await billing_service.list_charges(session, order_id)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None


@router.post(
    "/{order_id}/charges",
    response_model=list[ChargeAdminOut],
    status_code=status.HTTP_201_CREATED,
)
async def add_work_order_charge(
    order_id: uuid.UUID, payload: ChargeWrite, session: SessionDep, admin: AdminOnly
) -> list[ChargeAdminOut]:
    try:
        return await billing_service.add_charge(session, order_id, payload, admin)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None
    except _BILLING_ERRORS as exc:
        raise _error(409, exc.code, exc.message) from None


@router.put("/{order_id}/charges/{charge_id}", response_model=list[ChargeAdminOut])
async def update_work_order_charge(
    order_id: uuid.UUID,
    charge_id: uuid.UUID,
    payload: ChargeWrite,
    session: SessionDep,
    admin: AdminOnly,
) -> list[ChargeAdminOut]:
    try:
        return await billing_service.update_charge(session, order_id, charge_id, payload, admin)
    except (work_orders_service.WorkOrderNotFoundError, billing_service.ChargeNotFoundError):
        raise _error(404, "charge_not_found", "No se encontró el cargo.") from None
    except _BILLING_ERRORS as exc:
        raise _error(409, exc.code, exc.message) from None


@router.delete("/{order_id}/charges/{charge_id}", response_model=list[ChargeAdminOut])
async def remove_work_order_charge(
    order_id: uuid.UUID, charge_id: uuid.UUID, session: SessionDep, admin: AdminOnly
) -> list[ChargeAdminOut]:
    """Saca el cargo (borrado lógico) y lo anota en la línea de tiempo."""
    try:
        return await billing_service.remove_charge(session, order_id, charge_id, admin)
    except (work_orders_service.WorkOrderNotFoundError, billing_service.ChargeNotFoundError):
        raise _error(404, "charge_not_found", "No se encontró el cargo.") from None
    except _BILLING_ERRORS as exc:
        raise _error(409, exc.code, exc.message) from None


@router.post("/{order_id}/payment", response_model=BillingAdminOut)
async def register_work_order_payment(
    order_id: uuid.UUID, payload: PaymentCreate, session: SessionDep, admin: AdminOnly
) -> BillingAdminOut:
    """Cobro de una orden facturada: pasa a Cobrada (E04-10)."""
    try:
        return await billing_service.register_payment(session, order_id, payload, admin)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None
    except _BILLING_ERRORS as exc:
        raise _error(409, exc.code, exc.message) from None


@router.post("/{order_id}/payment/void", response_model=BillingAdminOut)
async def void_work_order_payment(
    order_id: uuid.UUID, payload: PaymentVoid, session: SessionDep, admin: AdminOnly
) -> BillingAdminOut:
    """Anula un cobro registrado por error: vuelve a Facturada (E04-10, criterio 4)."""
    try:
        return await billing_service.void_payment(session, order_id, payload, admin)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None
    except _BILLING_ERRORS as exc:
        raise _error(409, exc.code, exc.message) from None


@router.post(
    "/{order_id}/assignment",
    response_model=AssignmentAdminOut,
    status_code=status.HTTP_201_CREATED,
)
async def assign_work_order(
    order_id: uuid.UUID, payload: AssignmentCreate, session: SessionDep, admin: AdminOnly
) -> WorkOrderAssignment:
    try:
        return await work_orders_service.assign_work_order(session, order_id, payload, admin)
    except _ASSIGNMENT_ERRORS as exc:
        raise _assignment_error(exc) from None
    except WorkOrderRuleError as exc:
        raise _error(_RULE_STATUS[type(exc)], exc.code, exc.message) from None


@router.post(
    "/{order_id}/reassignment",
    response_model=AssignmentAdminOut,
    status_code=status.HTTP_201_CREATED,
)
async def reassign_work_order(
    order_id: uuid.UUID, payload: AssignmentCreate, session: SessionDep, admin: AdminOnly
) -> WorkOrderAssignment:
    try:
        return await work_orders_service.reassign_work_order(session, order_id, payload, admin)
    except _ASSIGNMENT_ERRORS as exc:
        raise _assignment_error(exc) from None
    except WorkOrderRuleError as exc:
        raise _error(_RULE_STATUS[type(exc)], exc.code, exc.message) from None


@router.post(
    "/{order_id}/return",
    response_model=AssignmentAdminOut,
    status_code=status.HTTP_201_CREATED,
)
async def return_to_crew(
    order_id: uuid.UUID, payload: ReturnToCrewCreate, session: SessionDep, admin: AdminOnly
) -> WorkOrderAssignment:
    """Devuelve una Terminada a la escuadrilla que la cerró, con motivo (E04-08)."""
    try:
        return await work_orders_service.return_to_crew(session, order_id, payload, admin)
    except work_orders_service.OrderApprovedError:
        raise _error(
            409, "order_approved", "La orden ya está aprobada: no se puede devolver."
        ) from None
    except _ASSIGNMENT_ERRORS as exc:
        raise _assignment_error(exc) from None
    except WorkOrderRuleError as exc:
        raise _error(_RULE_STATUS[type(exc)], exc.code, exc.message) from None


@router.post("/{order_id}/unassignment", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_work_order(
    order_id: uuid.UUID, payload: UnassignmentCreate, session: SessionDep, admin: AdminOnly
) -> None:
    try:
        await work_orders_service.unassign_work_order(session, order_id, payload, admin)
    except _ASSIGNMENT_ERRORS as exc:
        raise _assignment_error(exc) from None
    except WorkOrderRuleError as exc:
        raise _error(_RULE_STATUS[type(exc)], exc.code, exc.message) from None


def _assignment_error(exc: Exception) -> HTTPException:
    status_code, code, message = _ASSIGNMENT_ERROR_DETAIL[type(exc)]
    detail = {"code": code, "message": message}
    if type(exc) in _ASSIGNMENT_ERROR_FIELD:
        detail["field"] = _ASSIGNMENT_ERROR_FIELD[type(exc)]
    return HTTPException(status_code=status_code, detail=detail)


@router.post(
    "/{order_id}/cancellation",
    response_model=CancellationAdminOut,
    status_code=status.HTTP_201_CREATED,
)
async def cancel_work_order(
    order_id: uuid.UUID, payload: CancellationCreate, session: SessionDep, admin: AdminOnly
) -> CancellationAdminOut:
    try:
        return await work_orders_service.cancel_work_order(session, order_id, payload, admin)
    except work_orders_service.CancellationValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": exc.code, "message": exc.message, "field": exc.field},
        ) from None
    except (
        work_orders_service.WorkOrderNotFoundError,
        work_orders_service.OrderStatusConflictError,
    ) as exc:
        status_code, code, message = _ASSIGNMENT_ERROR_DETAIL[type(exc)]
        raise _error(status_code, code, message) from None
    except WorkOrderRuleError as exc:
        raise _error(_RULE_STATUS[type(exc)], exc.code, exc.message) from None


@router.get("/{order_id}/closure", response_model=ClosureAdminOut)
async def get_work_order_closure(
    order_id: uuid.UUID, session: SessionDep, storage: StorageDep, _: AdminOrOwner
) -> ClosureAdminOut:
    try:
        return await closures_service.get_last_closure(session, storage, order_id)
    except work_orders_service.WorkOrderNotFoundError:
        raise _error(404, "order_not_found", "No se encontró la orden.") from None
    except closures_service.ClosureNotFoundError:
        raise _error(
            404, "closure_not_found", "La orden todavía no tiene un cierre de la escuadrilla."
        ) from None


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})
