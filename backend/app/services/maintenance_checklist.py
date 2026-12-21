"""Checklists de mantenimiento (E07-01) y su copia en cada orden generada.

Una lista de pasos por tipo de mantenimiento (E07-10; tipos en tabla desde E07-11),
editable por la oficina; la escuadrilla marca cada paso OK, Con falla o No aplica.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.maintenance import CheckStepCreate, CheckStepOrder, CheckStepUpdate
from app.db.models.maintenance import MaintenanceCheckStep, MaintenanceTemplate
from app.db.models.work_order import WorkOrder, WorkOrderCheckItem
from app.db.repositories.maintenance import CheckStepRepository, MaintenanceTemplateRepository


class CheckStepNotFoundError(Exception):
    """No existe un paso con ese id."""


class CheckStepNameTakenError(Exception):
    """Ya hay un paso con ese nombre, activo o no."""


class CheckStepOrderMismatchError(Exception):
    """El orden nuevo no trae exactamente los pasos activos de la lista."""


class TemplateNotFoundError(Exception):
    """No existe un tipo de mantenimiento activo con ese id."""


async def list_templates(session: AsyncSession) -> Sequence[MaintenanceTemplate]:
    return await MaintenanceTemplateRepository(session).list_active()


async def _template_id(session: AsyncSession, template_id: uuid.UUID | None) -> uuid.UUID:
    template = await MaintenanceTemplateRepository(session).get_active(template_id)
    if template is None:
        raise TemplateNotFoundError
    return template.id


async def list_steps(
    session: AsyncSession, template_id: uuid.UUID | None, *, include_inactive: bool
) -> Sequence[MaintenanceCheckStep]:
    return await CheckStepRepository(session).list_by_status(
        await _template_id(session, template_id), include_inactive=include_inactive
    )


async def create_step(session: AsyncSession, data: CheckStepCreate) -> MaintenanceCheckStep:
    repo = CheckStepRepository(session)
    template_id = await _template_id(session, data.template_id)
    if await repo.get_by_name(template_id, data.name) is not None:
        raise CheckStepNameTakenError
    step = MaintenanceCheckStep(
        template_id=template_id, name=data.name, position=await repo.next_position(template_id)
    )
    session.add(step)
    await _commit(session)
    await session.refresh(step)
    return step


async def update_step(
    session: AsyncSession, step_id: uuid.UUID, data: CheckStepUpdate
) -> MaintenanceCheckStep:
    repo = CheckStepRepository(session)
    step = await repo.get(step_id)
    if step is None:
        raise CheckStepNotFoundError
    if data.name is not None:
        existing = await repo.get_by_name(step.template_id, data.name)
        if existing is not None and existing.id != step.id:
            raise CheckStepNameTakenError
        step.name = data.name
    if data.is_active is not None and data.is_active != step.is_active:
        step.is_active = data.is_active
        if data.is_active:
            # Reactivado vuelve al final, para no caer en medio de la lista nueva.
            step.position = await repo.next_position(step.template_id)
    await _commit(session)
    await session.refresh(step)
    return step


async def reorder_steps(
    session: AsyncSession, data: CheckStepOrder
) -> Sequence[MaintenanceCheckStep]:
    repo = CheckStepRepository(session)
    template_id = await _template_id(session, data.template_id)
    active = await repo.list_by_status(template_id, include_inactive=False)
    by_id = {step.id: step for step in active}
    if len(data.step_ids) != len(set(data.step_ids)) or set(data.step_ids) != set(by_id):
        raise CheckStepOrderMismatchError
    for position, step_id in enumerate(data.step_ids):
        by_id[step_id].position = position
    await session.commit()
    return await repo.list_by_status(template_id, include_inactive=False)


async def copy_to_order(session: AsyncSession, order: WorkOrder) -> None:
    """Copia los pasos activos del tipo de la orden recién creada (E07-01, E07-10, E07-11):
    nombre y orden quedan en la orden, así editar la plantilla no la cambia."""
    if order.maintenance_template_id is None:
        return
    steps = await CheckStepRepository(session).list_by_status(
        order.maintenance_template_id, include_inactive=False
    )
    session.add_all(
        [
            WorkOrderCheckItem(
                work_order_id=order.id, step_id=step.id, position=position, name=step.name
            )
            for position, step in enumerate(steps)
        ]
    )


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as error:
        # Dos guardados con el mismo nombre a la vez: el índice único rechaza el segundo.
        await session.rollback()
        raise CheckStepNameTakenError from error
