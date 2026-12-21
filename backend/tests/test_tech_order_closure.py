import logging
import uuid
from collections.abc import AsyncGenerator, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import func, select, text

from app.core.security import create_access_token
from app.db.models.catalog import EquipmentType, Failure, Repair, Task, WorkType
from app.db.models.client import Client, ClientContact, ClientSite
from app.db.models.crew import Crew, FieldTechnician
from app.db.models.equipment import Equipment
from app.db.models.maintenance import MaintenancePlan, MaintenanceTemplate
from app.db.models.part import Part, PartPrice, PartUsage
from app.db.models.signature import Signature
from app.db.models.stock import StockLocation, StockMovement
from app.db.models.stored_file import StoredFile
from app.db.models.user import User, UserRole
from app.db.models.work_order import (
    WorkOrder,
    WorkOrderAssignment,
    WorkOrderCancellation,
    WorkOrderClosure,
    WorkOrderClosurePhoto,
    WorkOrderClosureRepair,
    WorkOrderClosureTask,
    WorkOrderClosureTechnician,
    WorkOrderEvent,
)
from app.db.session import SessionLocal, engine
from app.domain.work_order import OrderStatus, WorkOrderEventType
from app.main import app
from tests.factories import make_user, make_work_order

# E05-04, E05-08 y E05-12: cierre básico de una orden En curso desde el celular.

TABLES = [
    User.__table__,
    Crew.__table__,
    FieldTechnician.__table__,
    Client.__table__,
    ClientSite.__table__,
    ClientContact.__table__,
    EquipmentType.__table__,
    Equipment.__table__,
    WorkType.__table__,
    Task.__table__,
    Failure.__table__,
    Repair.__table__,
    MaintenanceTemplate.__table__,
    MaintenancePlan.__table__,
    WorkOrder.__table__,
    WorkOrderEvent.__table__,
    WorkOrderAssignment.__table__,
    WorkOrderClosure.__table__,
    WorkOrderClosureRepair.__table__,
    WorkOrderClosureTechnician.__table__,
    WorkOrderClosureTask.__table__,
    WorkOrderCancellation.__table__,
    StoredFile.__table__,
    WorkOrderClosurePhoto.__table__,
    Signature.__table__,
    Part.__table__,
    PartPrice.__table__,
    PartUsage.__table__,
    # Los materiales del cierre salen de la camioneta de la escuadrilla (E08-04).
    StockLocation.__table__,
    StockMovement.__table__,
]
HOY = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()


@pytest.fixture
async def schema() -> AsyncGenerator[None, None]:
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.create_all, tables=TABLES)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.drop_all, tables=list(reversed(TABLES)))
        for enum_type in (
            "user_role",
            "client_segment",
            "tax_condition",
            "order_status",
            "order_kind",
            "order_source",
            "order_channel",
            "cancel_reason",
            "closure_outcome",
            "equipment_condition",
            "not_done_reason",
            "no_signature_reason",
            "signature_purpose",
            "stock_location_kind",
            "stock_movement_kind",
        ):
            await conn.execute(text(f"DROP TYPE IF EXISTS {enum_type}"))
        await conn.execute(text("DROP SEQUENCE IF EXISTS work_order_number_seq"))


@dataclass
class Mundo:
    """Datos ficticios del cierre: escuadrillas, técnicos, catálogo y una sede."""

    celular: User
    escuadrilla: Crew
    otra_escuadrilla: Crew
    ana: FieldTechnician
    beto: FieldTechnician
    inactivo: FieldTechnician
    sede: ClientSite
    reparacion: WorkType
    instalacion: WorkType
    diagnosticar: Task
    probar: Task
    tarea_de_instalacion: Task
    split: EquipmentType
    heladera: EquipmentType
    no_enfria: Failure
    pierde_agua: Failure
    burlete: Failure
    falla_vieja: Failure
    carga_de_gas: Repair
    cambio_de_capacitor: Repair
    destapar_drenaje: Repair
    reparacion_vieja: Repair


@pytest.fixture
async def mundo(schema: None) -> Mundo:
    celular = make_user(email="esc1@ot-demo.com", role=UserRole.technician, full_name="Celular 1")
    await _seed([celular])
    escuadrilla = Crew(name="Escuadrilla 1", app_user_id=celular.id)
    otra = Crew(name="Escuadrilla 2")
    ana = FieldTechnician(full_name="Ana Ficticia")
    beto = FieldTechnician(full_name="Beto Ficticio")
    inactivo = FieldTechnician(full_name="Carlos Ficticio", is_active=False)
    cliente = Client(id=uuid.uuid4(), number="10642", name="Sanatorio Ficticio")
    reparacion = WorkType(name="Reparación", requires_failure_repair=True)
    instalacion = WorkType(name="Instalación")
    split = EquipmentType(name="Aire acondicionado")
    heladera = EquipmentType(name="Heladera comercial")
    await _seed([escuadrilla, otra, ana, beto, inactivo, cliente, reparacion, instalacion])
    await _seed([split, heladera])
    sede = ClientSite(client_id=cliente.id, label="Central", address="Calle 1")
    diagnosticar = Task(work_type_id=reparacion.id, name="Diagnosticar la falla")
    probar = Task(work_type_id=reparacion.id, name="Probar el funcionamiento")
    tarea_de_instalacion = Task(work_type_id=instalacion.id, name="Amurar soportes")
    no_enfria = Failure(name="No enfría")
    pierde_agua = Failure(name="Pierde agua", equipment_type_id=split.id)
    burlete = Failure(name="Burlete roto", equipment_type_id=heladera.id)
    falla_vieja = Failure(name="Falla vieja", is_active=False)
    await _seed([sede, diagnosticar, probar, tarea_de_instalacion, no_enfria, pierde_agua, burlete])
    await _seed([falla_vieja])
    carga_de_gas = Repair(name="Carga de gas", failure_id=no_enfria.id)
    cambio_de_capacitor = Repair(
        name="Cambio de capacitor", failure_id=no_enfria.id, equipment_type_id=split.id
    )
    destapar_drenaje = Repair(
        name="Destapar drenaje", failure_id=pierde_agua.id, equipment_type_id=split.id
    )
    reparacion_vieja = Repair(name="Reparación vieja", failure_id=no_enfria.id, is_active=False)
    await _seed([carga_de_gas, cambio_de_capacitor, destapar_drenaje, reparacion_vieja])
    return Mundo(
        celular=celular,
        escuadrilla=escuadrilla,
        otra_escuadrilla=otra,
        ana=ana,
        beto=beto,
        inactivo=inactivo,
        sede=sede,
        reparacion=reparacion,
        instalacion=instalacion,
        diagnosticar=diagnosticar,
        probar=probar,
        tarea_de_instalacion=tarea_de_instalacion,
        split=split,
        heladera=heladera,
        no_enfria=no_enfria,
        pierde_agua=pierde_agua,
        burlete=burlete,
        falla_vieja=falla_vieja,
        carga_de_gas=carga_de_gas,
        cambio_de_capacitor=cambio_de_capacitor,
        destapar_drenaje=destapar_drenaje,
        reparacion_vieja=reparacion_vieja,
    )


async def _orden(
    m: Mundo,
    tipo: WorkType | None = None,
    status: OrderStatus = OrderStatus.in_progress,
    *,
    crew: Crew | None = None,
    equipment: Equipment | None = None,
) -> WorkOrder:
    item = make_work_order(client_site=m.sede, work_type=tipo or m.reparacion, status=status)
    item.description = "Cámara no enfría"
    if equipment is not None:
        item.equipment_id = equipment.id
    await _seed([item])
    await _seed(
        [
            WorkOrderAssignment(
                work_order_id=item.id, crew_id=(crew or m.escuadrilla).id, scheduled_for=HOY
            )
        ]
    )
    return item


async def _equipo_split(m: Mundo) -> Equipment:
    equipo = Equipment(
        client_site_id=m.sede.id,
        equipment_type_id=m.split.id,
        internal_code="EA1064201",
        location_note="Habitación 12",
    )
    await _seed([equipo])
    return equipo


async def _seed(items: Sequence[object]) -> None:
    async with SessionLocal() as session:
        session.add_all(list(items))
        await session.commit()


def _auth(user: User) -> dict[str, str]:
    token = create_access_token(subject=str(user.id), role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _opciones(user: User, order_id: object) -> Response:
    async with _client() as client:
        return await client.get(f"/tech/orders/{order_id}/closure-options", headers=_auth(user))


async def _cerrar(user: User, order_id: object, payload: dict[str, Any]) -> Response:
    async with _client() as client:
        return await client.post(
            f"/tech/orders/{order_id}/closure", json=payload, headers=_auth(user)
        )


def _resuelta(m: Mundo, **cambios: Any) -> dict[str, Any]:
    """Cierre "Resuelta" completo y válido para una orden de reparación sin equipo."""
    payload: dict[str, Any] = {
        "idempotency_key": str(uuid.uuid4()),
        "outcome": "done",
        "technician_ids": [str(m.ana.id), str(m.beto.id)],
        "task_ids": [str(m.diagnosticar.id)],
        "failure_id": str(m.no_enfria.id),
        "failure_other_text": None,
        "repair_id": str(m.carga_de_gas.id),
        "repair_other_text": None,
        "equipment_condition": "working",
        "not_done_reason": None,
        "observation": None,
        # E05-07: firma o motivo; los tests que no son de la firma usan un motivo.
        "signature": None,
        "no_signature_reason": "client_absent",
        "no_signature_text": None,
    }
    payload.update(cambios)
    return payload


async def _leer(order_id: uuid.UUID) -> tuple[OrderStatus, list[WorkOrderEvent], int]:
    async with SessionLocal() as session:
        status = await session.scalar(select(WorkOrder.status).where(WorkOrder.id == order_id))
        eventos = (
            await session.execute(
                select(WorkOrderEvent)
                .where(WorkOrderEvent.work_order_id == order_id)
                .order_by(WorkOrderEvent.occurred_at)
            )
        ).scalars()
        cierres = await session.scalar(
            select(func.count())
            .select_from(WorkOrderClosure)
            .where(WorkOrderClosure.work_order_id == order_id)
        )
        assert status is not None
        return status, list(eventos), cierres or 0


def _detail(response: Response) -> dict[str, Any]:
    detail: dict[str, Any] = response.json()["detail"]
    return detail


# ---- Opciones del cierre (E05-04, criterios 2 a 5) ----


async def test_opciones_de_una_orden_sin_equipo(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m)

    response = await _opciones(m.celular, orden.id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["technicians"] == [
        {"id": str(m.ana.id), "name": "Ana Ficticia"},
        {"id": str(m.beto.id), "name": "Beto Ficticio"},
    ]
    assert body["tasks"] == [
        {"id": str(m.diagnosticar.id), "name": "Diagnosticar la falla"},
        {"id": str(m.probar.id), "name": "Probar el funcionamiento"},
    ]
    assert body["requires_failure_repair"] is True
    # Sin equipo: solo genéricas y activas, también entre las reparaciones.
    assert body["failures"] == [
        {
            "id": str(m.no_enfria.id),
            "name": "No enfría",
            "repairs": [{"id": str(m.carga_de_gas.id), "name": "Carga de gas"}],
        }
    ]


async def test_opciones_con_equipo_suman_las_de_su_tipo(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, equipment=await _equipo_split(m))

    body = (await _opciones(m.celular, orden.id)).json()

    assert body["failures"] == [
        {
            "id": str(m.no_enfria.id),
            "name": "No enfría",
            "repairs": [
                {"id": str(m.cambio_de_capacitor.id), "name": "Cambio de capacitor"},
                {"id": str(m.carga_de_gas.id), "name": "Carga de gas"},
            ],
        },
        {
            "id": str(m.pierde_agua.id),
            "name": "Pierde agua",
            "repairs": [{"id": str(m.destapar_drenaje.id), "name": "Destapar drenaje"}],
        },
    ]


async def test_opciones_de_un_tipo_sin_falla(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, m.instalacion)

    body = (await _opciones(m.celular, orden.id)).json()

    assert body["requires_failure_repair"] is False
    assert body["tasks"] == [{"id": str(m.tarea_de_instalacion.id), "name": "Amurar soportes"}]


@pytest.mark.parametrize(
    ("status", "de_otra"),
    [(OrderStatus.assigned, False), (OrderStatus.done, False), (OrderStatus.in_progress, True)],
    ids=["asignada", "terminada", "otra-escuadrilla"],
)
async def test_opciones_de_una_orden_que_no_esta_en_curso_dan_404(
    mundo: Mundo, status: OrderStatus, de_otra: bool
) -> None:
    m = mundo
    orden = await _orden(m, status=status, crew=m.otra_escuadrilla if de_otra else None)

    response = await _opciones(m.celular, orden.id)

    assert response.status_code == 404
    assert _detail(response)["code"] == "order_not_found"


# ---- Cierre: resultados (E05-08) ----


# E05-08, criterio 2 y E05-04, criterios 2 a 4 y 7: Resuelta pasa a Terminada y guarda todo.
async def test_cerrar_resuelta_pasa_a_terminada_y_guarda_el_cierre(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m)
    payload = _resuelta(m)

    response = await _cerrar(m.celular, orden.id, payload)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["outcome"] == "done"
    assert body["order_status"] == "done"
    status, eventos, cierres = await _leer(orden.id)
    assert status == OrderStatus.done
    assert cierres == 1
    (evento,) = eventos
    assert evento.from_status == OrderStatus.in_progress
    assert evento.to_status == OrderStatus.done
    assert evento.actor_id == m.celular.id
    assert evento.note == "Resuelta."
    async with SessionLocal() as session:
        cierre = await session.scalar(select(WorkOrderClosure))
        assert cierre is not None
        assert str(cierre.id) == body["id"]
        assert cierre.closed_by == m.celular.id
        assert cierre.failure_id == m.no_enfria.id
        reparaciones = (await session.scalars(select(WorkOrderClosureRepair.repair_id))).all()
        assert reparaciones == [m.carga_de_gas.id]
        assert cierre.equipment_condition == "working"
        assert str(cierre.idempotency_key) == payload["idempotency_key"]
        tecnicos = set(
            (await session.execute(select(WorkOrderClosureTechnician.field_technician_id)))
            .scalars()
            .all()
        )
        tareas = (await session.execute(select(WorkOrderClosureTask.task_id))).scalars().all()
    assert tecnicos == {m.ana.id, m.beto.id}
    # E05-04, criterio 3: se cierra aunque falte una tarea; queda la que se tildó.
    assert list(tareas) == [m.diagnosticar.id]


# E05-08, criterio 3: otra visita vuelve a Pendiente sin escuadrilla.
async def test_otra_visita_vuelve_a_pendiente_sin_escuadrilla(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m)

    response = await _cerrar(
        m.celular,
        orden.id,
        _resuelta(m, outcome="needs_revisit", observation="Falta el capacitor."),
    )

    assert response.status_code == 201, response.text
    assert response.json()["order_status"] == "pending"
    status, eventos, _ = await _leer(orden.id)
    assert status == OrderStatus.pending
    assert eventos[-1].note == "Requiere otra visita: Falta el capacitor."
    async with SessionLocal() as session:
        asignacion = await session.scalar(select(WorkOrderAssignment))
        assert asignacion is not None
        assert asignacion.unassigned_at is not None


# E05-08, criterio 4: no se pudo hacer, con motivo; no pide falla ni estado del equipo.
async def test_no_se_pudo_hacer_vuelve_a_pendiente_con_motivo(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m)

    response = await _cerrar(
        m.celular,
        orden.id,
        _resuelta(
            m,
            outcome="not_done",
            not_done_reason="client_absent",
            failure_id=None,
            repair_id=None,
            equipment_condition=None,
            task_ids=[],
        ),
    )

    assert response.status_code == 201, response.text
    status, eventos, _ = await _leer(orden.id)
    assert status == OrderStatus.pending
    assert eventos[-1].note == "No se pudo hacer: Cliente ausente o sin acceso."
    async with SessionLocal() as session:
        asignacion = await session.scalar(select(WorkOrderAssignment))
        assert asignacion is not None
        assert asignacion.unassigned_at is not None


# ---- Motivo en el listado de pendientes (E05-08, criterio 5) ----


async def _pendientes(*ordenes: WorkOrder) -> dict[int, dict[str, Any] | None]:
    """El campo returned de cada orden pendiente, por número.

    El listado ordena por el evento de creación, que las órdenes de prueba no traen.
    """
    await _seed(
        [
            WorkOrderEvent(
                work_order_id=orden.id,
                event_type=WorkOrderEventType.created,
                to_status=OrderStatus.pending,
            )
            for orden in ordenes
        ]
    )
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin, full_name="Admin")
    await _seed([admin])
    async with _client() as client:
        response = await client.get("/admin/orders?status=pending", headers=_auth(admin))
    assert response.status_code == 200, response.text
    return {item["number"]: item["returned"] for item in response.json()["items"]}


async def test_pendientes_muestran_por_que_volvio_de_la_escuadrilla(mundo: Mundo) -> None:
    m = mundo
    otra_visita = await _orden(m)
    no_se_pudo = await _orden(m)
    nueva = make_work_order(client_site=m.sede, work_type=m.reparacion)
    await _seed([nueva])
    await _cerrar(
        m.celular,
        otra_visita.id,
        _resuelta(m, outcome="needs_revisit", observation="Falta el capacitor."),
    )
    await _cerrar(
        m.celular,
        no_se_pudo.id,
        _resuelta(
            m,
            outcome="not_done",
            not_done_reason="client_absent",
            failure_id=None,
            repair_id=None,
            equipment_condition=None,
            task_ids=[],
        ),
    )

    pendientes = await _pendientes(otra_visita, no_se_pudo, nueva)

    assert pendientes[nueva.number] is None
    vuelta = pendientes[otra_visita.number]
    assert vuelta is not None
    assert vuelta["crew_name"] == "Escuadrilla 1"
    assert vuelta["outcome"] == "needs_revisit"
    assert vuelta["not_done_reason"] is None
    assert vuelta["observation"] == "Falta el capacitor."
    assert vuelta["closed_at"]
    vuelta = pendientes[no_se_pudo.number]
    assert vuelta is not None
    assert vuelta["outcome"] == "not_done"
    assert vuelta["not_done_reason"] == "client_absent"


async def test_pendiente_reasignada_y_desasignada_no_muestra_el_cierre_viejo(
    mundo: Mundo,
) -> None:
    m = mundo
    orden = await _orden(m)
    await _cerrar(
        m.celular,
        orden.id,
        _resuelta(m, outcome="needs_revisit", observation="Falta el capacitor."),
    )
    # La oficina la asigna a otra escuadrilla y después la desasigna (vuelve a Pendiente).
    async with SessionLocal() as session:
        session.add(
            WorkOrderAssignment(
                work_order_id=orden.id,
                crew_id=m.otra_escuadrilla.id,
                scheduled_for=HOY,
                unassigned_at=func.now(),
            )
        )
        await session.commit()

    assert (await _pendientes(orden))[orden.number] is None


# E05-04, criterio 4: un tipo que no pide falla se cierra como resuelta sin ella.
async def test_tipo_sin_falla_se_cierra_sin_falla_ni_reparacion(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, m.instalacion)

    response = await _cerrar(
        m.celular,
        orden.id,
        _resuelta(m, failure_id=None, repair_id=None, task_ids=[str(m.tarea_de_instalacion.id)]),
    )

    assert response.status_code == 201, response.text


# E05-04, criterio 6: "Otro" con texto y observación.
async def test_falla_y_reparacion_otro_con_observacion(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m)

    response = await _cerrar(
        m.celular,
        orden.id,
        _resuelta(
            m,
            failure_id=None,
            failure_other_text="Ruido en el ventilador",
            repair_id=None,
            repair_other_text="Ajuste de paletas",
            observation="El ventilador rozaba la carcasa.",
        ),
    )

    assert response.status_code == 201, response.text
    async with SessionLocal() as session:
        cierre = await session.scalar(select(WorkOrderClosure))
        assert cierre is not None
        assert cierre.failure_other_text == "Ruido en el ventilador"
        assert cierre.repair_other_text == "Ajuste de paletas"


# E05-04, criterio 5: con equipo se aceptan las fallas de su tipo.
async def test_falla_del_tipo_de_equipo_de_la_orden(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, equipment=await _equipo_split(m))

    response = await _cerrar(
        m.celular,
        orden.id,
        _resuelta(m, failure_id=str(m.pierde_agua.id), repair_id=str(m.destapar_drenaje.id)),
    )

    assert response.status_code == 201, response.text


# ---- Validaciones (E05-04, criterio 8) ----


def _sin(m: Mundo, campo: str, valor: Any = None) -> dict[str, Any]:
    return _resuelta(m, **{campo: valor})


VALIDACIONES: list[tuple[str, Callable[[Mundo], dict[str, Any]], str, str]] = [
    (
        "sin-tecnicos",
        lambda m: _sin(m, "technician_ids", []),
        "technicians_required",
        "technician_ids",
    ),
    (
        "tecnico-inactivo",
        lambda m: _resuelta(m, technician_ids=[str(m.inactivo.id)]),
        "technician_not_available",
        "technician_ids",
    ),
    (
        "tarea-de-otro-tipo",
        lambda m: _resuelta(m, task_ids=[str(m.tarea_de_instalacion.id)]),
        "task_not_available",
        "task_ids",
    ),
    (
        "sin-falla",
        lambda m: _resuelta(m, failure_id=None, repair_id=None),
        "failure_required",
        "failure_id",
    ),
    ("sin-reparacion", lambda m: _sin(m, "repair_id"), "repair_required", "repair_ids"),
    (
        "falla-de-otro-tipo",
        lambda m: _resuelta(m, failure_id=str(m.burlete.id), repair_id=None),
        "failure_not_available",
        "failure_id",
    ),
    (
        "falla-especifica-sin-equipo",
        lambda m: _resuelta(m, failure_id=str(m.pierde_agua.id), repair_id=None),
        "failure_not_available",
        "failure_id",
    ),
    (
        "falla-inactiva",
        lambda m: _resuelta(m, failure_id=str(m.falla_vieja.id), repair_id=None),
        "failure_not_available",
        "failure_id",
    ),
    (
        "reparacion-de-otra-falla",
        lambda m: _resuelta(m, repair_id=str(m.destapar_drenaje.id)),
        "repair_not_available",
        "repair_ids",
    ),
    (
        "reparacion-inactiva",
        lambda m: _resuelta(m, repair_id=str(m.reparacion_vieja.id)),
        "repair_not_available",
        "repair_ids",
    ),
    (
        "reparacion-sin-falla",
        lambda m: _resuelta(m, outcome="needs_revisit", observation="x", failure_id=None),
        "repair_without_failure",
        "repair_ids",
    ),
    (
        "falla-con-id-y-otro",
        lambda m: _resuelta(m, failure_other_text="Otra cosa", observation="x"),
        "failure_ambiguous",
        "failure_id",
    ),
    (
        "reparacion-vieja-y-nueva-juntas",
        lambda m: _resuelta(m, repair_ids=[str(m.carga_de_gas.id)]),
        "repair_ambiguous",
        "repair_ids",
    ),
    (
        "reparacion-repetida",
        lambda m: _resuelta(m, repair_id=None, repair_ids=[str(m.carga_de_gas.id)] * 2),
        "repair_repeated",
        "repair_ids",
    ),
    (
        "una-de-otra-falla-entre-varias",
        lambda m: _resuelta(
            m,
            repair_id=None,
            repair_ids=[str(m.carga_de_gas.id), str(m.destapar_drenaje.id)],
        ),
        "repair_not_available",
        "repair_ids",
    ),
    (
        "reparacion-de-catalogo-con-falla-otro",
        lambda m: _resuelta(m, failure_id=None, failure_other_text="Otra", observation="x"),
        "repair_not_available",
        "repair_ids",
    ),
    (
        "otro-sin-observacion",
        lambda m: _resuelta(
            m, failure_id=None, failure_other_text="Otra", repair_id=None, repair_other_text="Otra"
        ),
        "observation_required",
        "observation",
    ),
    (
        "sin-estado-del-equipo",
        lambda m: _sin(m, "equipment_condition"),
        "equipment_condition_required",
        "equipment_condition",
    ),
    (
        "con-observaciones-sin-observacion",
        lambda m: _resuelta(m, equipment_condition="working_with_notes"),
        "observation_required",
        "observation",
    ),
    (
        "otra-visita-sin-observacion",
        lambda m: _resuelta(m, outcome="needs_revisit"),
        "observation_required",
        "observation",
    ),
    (
        "no-se-pudo-sin-motivo",
        lambda m: _resuelta(m, outcome="not_done", failure_id=None, repair_id=None),
        "not_done_reason_required",
        "not_done_reason",
    ),
    (
        "motivo-sin-no-se-pudo",
        lambda m: _resuelta(m, not_done_reason="missing_part"),
        "not_done_reason_not_allowed",
        "not_done_reason",
    ),
]


@pytest.mark.parametrize(
    ("armar", "code", "field"),
    [(armar, code, field) for _, armar, code, field in VALIDACIONES],
    ids=[nombre for nombre, *_ in VALIDACIONES],
)
async def test_cierre_incompleto_se_rechaza_con_el_campo(
    mundo: Mundo, armar: Callable[[Mundo], dict[str, Any]], code: str, field: str
) -> None:
    m = mundo
    orden = await _orden(m)

    response = await _cerrar(m.celular, orden.id, armar(m))

    assert response.status_code == 422, response.text
    assert _detail(response)["code"] == code
    assert _detail(response)["field"] == field
    status, eventos, cierres = await _leer(orden.id)
    assert (status, eventos, cierres) == (OrderStatus.in_progress, [], 0)


# ---- Idempotencia (E05-12) ----


# Criterios 1 y 2: la misma clave devuelve el cierre original sin repetir efectos.
async def test_mismo_cierre_dos_veces_no_se_duplica(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m)
    payload = _resuelta(m)

    primera = await _cerrar(m.celular, orden.id, payload)
    segunda = await _cerrar(m.celular, orden.id, payload)

    assert primera.status_code == 201
    assert segunda.status_code == 200
    assert segunda.json() == primera.json()
    _, eventos, cierres = await _leer(orden.id)
    assert cierres == 1
    assert len(eventos) == 1


# Criterio 3: un segundo cierre con otra clave se rechaza: la orden ya no está En curso.
async def test_otro_cierre_de_una_orden_cerrada_se_rechaza(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m)
    await _cerrar(m.celular, orden.id, _resuelta(m))

    response = await _cerrar(m.celular, orden.id, _resuelta(m))

    assert response.status_code == 404
    _, _, cierres = await _leer(orden.id)
    assert cierres == 1


async def test_clave_usada_en_otra_orden_se_rechaza(mundo: Mundo) -> None:
    m = mundo
    primera = await _orden(m)
    segunda = await _orden(m)
    payload = _resuelta(m)
    await _cerrar(m.celular, primera.id, payload)

    response = await _cerrar(m.celular, segunda.id, payload)

    assert response.status_code == 422
    assert _detail(response)["code"] == "idempotency_key_reused"


# ---- Acceso (E05-04, criterio 10) ----


@pytest.mark.parametrize(
    ("status", "de_otra"),
    [(OrderStatus.assigned, False), (OrderStatus.pending, False), (OrderStatus.in_progress, True)],
    ids=["asignada", "pendiente", "otra-escuadrilla"],
)
async def test_cerrar_una_orden_que_no_esta_en_curso_da_404(
    mundo: Mundo, status: OrderStatus, de_otra: bool
) -> None:
    m = mundo
    orden = await _orden(m, status=status, crew=m.otra_escuadrilla if de_otra else None)

    response = await _cerrar(m.celular, orden.id, _resuelta(m))

    assert response.status_code == 404
    _, _, cierres = await _leer(orden.id)
    assert cierres == 0


@pytest.mark.parametrize("role", [UserRole.admin, UserRole.owner])
async def test_otros_roles_reciben_403(mundo: Mundo, role: UserRole) -> None:
    m = mundo
    orden = await _orden(m)
    user = make_user(email=f"{role.value}@ot-demo.com", role=role)
    await _seed([user])

    assert (await _opciones(user, orden.id)).status_code == 403
    assert (await _cerrar(user, orden.id, _resuelta(m))).status_code == 403


# E05-06: fotos del cierre (subidas antes con E00-09).


async def _foto(
    user: User, *, confirmada: bool = True, purpose: str = "closure_photo"
) -> StoredFile:
    foto = StoredFile(
        purpose=purpose,
        object_key=f"closures/photos/{uuid.uuid4()}",
        content_type="image/jpeg",
        size_bytes=1000,
        uploaded_by=user.id,
        confirmed_at=datetime.now(UTC) if confirmada else None,
    )
    await _seed([foto])
    return foto


async def _fotos_del_cierre(order_id: uuid.UUID) -> list[uuid.UUID]:
    async with SessionLocal() as session:
        rows = await session.scalars(
            select(WorkOrderClosurePhoto.file_id)
            .join(WorkOrderClosure, WorkOrderClosure.id == WorkOrderClosurePhoto.closure_id)
            .where(WorkOrderClosure.work_order_id == order_id)
            .order_by(WorkOrderClosurePhoto.position)
        )
        return list(rows)


# Criterios 2 y 3: el cierre queda con sus fotos, en el orden enviado.
async def test_cierre_con_fotos_las_guarda_en_orden(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    fotos = [await _foto(mundo.celular) for _ in range(3)]
    ids = [str(f.id) for f in reversed(fotos)]

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, photo_ids=ids))

    assert response.status_code == 201
    # Criterio 7: la respuesta al celular no trae fotos.
    assert "photos" not in response.json()
    assert [str(f) for f in await _fotos_del_cierre(orden.id)] == ids


# Criterio 2: las fotos son opcionales en cualquier resultado.
async def test_cierre_sin_fotos_sigue_funcionando(mundo: Mundo) -> None:
    orden = await _orden(mundo)

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo))

    assert response.status_code == 201
    assert await _fotos_del_cierre(orden.id) == []


# Criterio 5 (y E05-12): reenviar el mismo cierre con las mismas fotos no duplica nada.
async def test_reenvio_con_las_mismas_fotos_no_duplica(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    foto = await _foto(mundo.celular)
    payload = _resuelta(mundo, photo_ids=[str(foto.id)])

    primero = await _cerrar(mundo.celular, orden.id, payload)
    segundo = await _cerrar(mundo.celular, orden.id, payload)

    assert (primero.status_code, segundo.status_code) == (201, 200)
    assert await _fotos_del_cierre(orden.id) == [foto.id]


# Criterio 4: fotos que no son del usuario, sin confirmar, de otro uso o inexistentes.
@pytest.mark.parametrize("caso", ["ajena", "sin_confirmar", "otro_uso", "inexistente"])
async def test_foto_no_disponible_se_rechaza(mundo: Mundo, caso: str) -> None:
    orden = await _orden(mundo)
    otro = make_user(email="esc2@ot-demo.com", role=UserRole.technician)
    await _seed([otro])
    fotos = {
        "ajena": lambda: _foto(otro),
        "sin_confirmar": lambda: _foto(mundo.celular, confirmada=False),
        "otro_uso": lambda: _foto(mundo.celular, purpose="signature"),
    }
    foto_id = (await fotos[caso]()).id if caso in fotos else uuid.uuid4()

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, photo_ids=[str(foto_id)]))

    assert response.status_code == 422
    assert _detail(response)["code"] == "photo_not_available"
    assert _detail(response)["field"] == "photo_ids"
    assert (await _leer(orden.id))[0] == OrderStatus.in_progress


# Criterio 4: una foto ya usada en otro cierre se rechaza.
async def test_foto_de_otro_cierre_se_rechaza(mundo: Mundo) -> None:
    primera = await _orden(mundo)
    segunda = await _orden(mundo)
    foto = await _foto(mundo.celular)
    await _cerrar(mundo.celular, primera.id, _resuelta(mundo, photo_ids=[str(foto.id)]))

    response = await _cerrar(mundo.celular, segunda.id, _resuelta(mundo, photo_ids=[str(foto.id)]))

    assert response.status_code == 422
    assert _detail(response)["code"] == "photo_already_used"


# Criterio 2: hasta 5 fotos, y sin repetir.
async def test_mas_de_cinco_fotos_o_repetidas_se_rechazan(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    fotos = [str((await _foto(mundo.celular)).id) for _ in range(6)]

    seis = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, photo_ids=fotos))
    repetida = await _cerrar(
        mundo.celular, orden.id, _resuelta(mundo, photo_ids=[fotos[0], fotos[0]])
    )
    cinco = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, photo_ids=fotos[:5]))

    assert _detail(seis)["code"] == "too_many_photos"
    assert _detail(repetida)["code"] == "photo_repeated"
    assert cinco.status_code == 201


# E05-07: firma del cliente o motivo por el que no hay (D-011).


async def _firma(
    user: User, *, confirmada: bool = True, purpose: str = "closure_signature"
) -> StoredFile:
    firma = StoredFile(
        purpose=purpose,
        object_key=f"closures/signatures/{uuid.uuid4()}",
        content_type="image/png",
        size_bytes=800,
        uploaded_by=user.id,
        confirmed_at=datetime.now(UTC) if confirmada else None,
    )
    await _seed([firma])
    return firma


def _firmada(
    m: Mundo, file_id: uuid.UUID, nombre: str = "Marta Ficticia", **cambios: Any
) -> dict[str, Any]:
    firma = {"signature": {"file_id": str(file_id), "signer_name": nombre}}
    return _resuelta(m, **({"no_signature_reason": None} | firma | cambios))


async def _firmas(order_id: uuid.UUID) -> list[Signature]:
    async with SessionLocal() as session:
        rows = await session.scalars(
            select(Signature)
            .join(WorkOrderClosure, WorkOrderClosure.id == Signature.closure_id)
            .where(WorkOrderClosure.work_order_id == order_id)
        )
        return list(rows)


async def _cierre_guardado(order_id: uuid.UUID) -> WorkOrderClosure:
    async with SessionLocal() as session:
        cierre = await session.scalar(
            select(WorkOrderClosure).where(WorkOrderClosure.work_order_id == order_id)
        )
        assert cierre is not None
        return cierre


# Criterio 1: la firma queda con el nombre, la hora y la imagen del bucket.
async def test_cierre_con_firma_la_guarda_con_nombre_y_hora(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    firma = await _firma(mundo.celular)

    response = await _cerrar(
        mundo.celular, orden.id, _firmada(mundo, firma.id, "  Marta Ficticia ")
    )

    assert response.status_code == 201, response.text
    # Criterio 7: la respuesta al celular no trae la firma.
    assert "signature" not in response.json()
    [guardada] = await _firmas(orden.id)
    assert guardada.signer_name == "Marta Ficticia"
    assert guardada.image_file_id == firma.id
    assert guardada.purpose == "closure"
    assert guardada.signed_at is not None
    cierre = await _cierre_guardado(orden.id)
    assert (cierre.no_signature_reason, cierre.no_signature_text) == (None, None)


# Criterio 2: sin firma ni motivo no se cierra, con cualquier resultado.
@pytest.mark.parametrize(
    "cambios",
    [
        {},
        {"outcome": "needs_revisit", "observation": "Falta repuesto"},
        {
            "outcome": "not_done",
            "not_done_reason": "missing_part",
            "equipment_condition": None,
            "failure_id": None,
            "repair_id": None,
        },
    ],
)
async def test_sin_firma_ni_motivo_se_rechaza(mundo: Mundo, cambios: dict[str, Any]) -> None:
    orden = await _orden(mundo)

    response = await _cerrar(
        mundo.celular, orden.id, _resuelta(mundo, no_signature_reason=None, **cambios)
    )

    assert response.status_code == 422
    assert _detail(response)["code"] == "signature_required"
    assert _detail(response)["field"] == "signature"
    assert (await _leer(orden.id))[0] == OrderStatus.in_progress


async def test_firma_y_motivo_a_la_vez_se_rechaza(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    firma = await _firma(mundo.celular)

    response = await _cerrar(
        mundo.celular, orden.id, _firmada(mundo, firma.id, no_signature_reason="refused")
    )

    assert response.status_code == 422
    assert _detail(response)["code"] == "signature_ambiguous"


# Criterio 3.
@pytest.mark.parametrize("nombre", ["", "   "])
async def test_firma_sin_nombre_se_rechaza(mundo: Mundo, nombre: str) -> None:
    orden = await _orden(mundo)
    firma = await _firma(mundo.celular)

    response = await _cerrar(mundo.celular, orden.id, _firmada(mundo, firma.id, nombre))

    assert response.status_code == 422
    assert _detail(response)["code"] == "signer_name_required"
    assert _detail(response)["field"] == "signer_name"


# Criterio 2: los motivos, y "Otro" con texto obligatorio.
@pytest.mark.parametrize("motivo", ["client_absent", "refused"])
async def test_cierre_con_motivo_sin_firma(mundo: Mundo, motivo: str) -> None:
    orden = await _orden(mundo)

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, no_signature_reason=motivo))

    assert response.status_code == 201, response.text
    assert (await _cierre_guardado(orden.id)).no_signature_reason == motivo
    assert await _firmas(orden.id) == []


async def test_motivo_otro_pide_el_texto_y_lo_guarda(mundo: Mundo) -> None:
    orden = await _orden(mundo)

    sin_texto = await _cerrar(
        mundo.celular, orden.id, _resuelta(mundo, no_signature_reason="other")
    )
    con_texto = await _cerrar(
        mundo.celular,
        orden.id,
        _resuelta(mundo, no_signature_reason="other", no_signature_text="Firmó en papel"),
    )

    assert sin_texto.status_code == 422
    assert _detail(sin_texto)["code"] == "no_signature_text_required"
    assert _detail(sin_texto)["field"] == "no_signature_text"
    assert con_texto.status_code == 201, con_texto.text
    assert (await _cierre_guardado(orden.id)).no_signature_text == "Firmó en papel"


async def test_texto_sin_motivo_otro_se_rechaza(mundo: Mundo) -> None:
    orden = await _orden(mundo)

    response = await _cerrar(
        mundo.celular,
        orden.id,
        _resuelta(mundo, no_signature_reason="refused", no_signature_text="Texto"),
    )

    assert response.status_code == 422
    assert _detail(response)["code"] == "no_signature_text_not_allowed"


# La imagen sigue las reglas de las fotos (E05-06, criterio 4).
@pytest.mark.parametrize("caso", ["de otro usuario", "sin confirmar", "es una foto", "no existe"])
async def test_firma_que_no_corresponde_se_rechaza(mundo: Mundo, caso: str) -> None:
    orden = await _orden(mundo)
    otro = make_user(email="esc2@ot-demo.com", role=UserRole.technician)
    await _seed([otro])
    file_id = {
        "de otro usuario": lambda: _firma(otro),
        "sin confirmar": lambda: _firma(mundo.celular, confirmada=False),
        "es una foto": lambda: _firma(mundo.celular, purpose="closure_photo"),
    }
    firma_id = (await file_id[caso]()).id if caso in file_id else uuid.uuid4()

    response = await _cerrar(mundo.celular, orden.id, _firmada(mundo, firma_id))

    assert response.status_code == 422
    assert _detail(response)["code"] == "signature_not_available"
    assert _detail(response)["field"] == "signature"


async def test_firma_usada_en_otro_cierre_se_rechaza(mundo: Mundo) -> None:
    primera = await _orden(mundo)
    segunda = await _orden(mundo)
    firma = await _firma(mundo.celular)
    assert (await _cerrar(mundo.celular, primera.id, _firmada(mundo, firma.id))).status_code == 201

    response = await _cerrar(mundo.celular, segunda.id, _firmada(mundo, firma.id))

    assert response.status_code == 422
    assert _detail(response)["code"] == "signature_already_used"


async def test_una_foto_de_firma_no_va_como_foto(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    firma = await _firma(mundo.celular)

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, photo_ids=[str(firma.id)]))

    assert response.status_code == 422
    assert _detail(response)["code"] == "photo_not_available"


# D-008: en el cierre no se pide DNI; un campo de más se rechaza.
async def test_la_firma_no_acepta_dni(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    firma = await _firma(mundo.celular)
    payload = _firmada(mundo, firma.id)
    payload["signature"]["signer_dni"] = "11111111"

    response = await _cerrar(mundo.celular, orden.id, payload)

    assert response.status_code == 422


# Reenviar el mismo cierre con firma no la duplica (E05-12).
async def test_reenviar_el_cierre_firmado_no_duplica_la_firma(mundo: Mundo) -> None:
    orden = await _orden(mundo)
    firma = await _firma(mundo.celular)
    payload = _firmada(mundo, firma.id)

    primero = await _cerrar(mundo.celular, orden.id, payload)
    segundo = await _cerrar(mundo.celular, orden.id, payload)

    assert (primero.status_code, segundo.status_code) == (201, 200)
    assert len(await _firmas(orden.id)) == 1


# Criterio 8: el nombre de quien firma no va a los logs.
async def test_el_nombre_de_quien_firma_no_aparece_en_logs(
    mundo: Mundo, caplog: pytest.LogCaptureFixture
) -> None:
    orden = await _orden(mundo)
    firma = await _firma(mundo.celular)
    # Los loggers de la app y del servidor; la base no loguea consultas (sin echo).
    for name in ("app", "uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
        caplog.set_level(logging.DEBUG, logger=name)

    response = await _cerrar(
        mundo.celular, orden.id, _firmada(mundo, firma.id, "Nombre Rastreable")
    )

    assert response.status_code == 201
    assert "Nombre Rastreable" not in caplog.text


# E05-05: materiales usados. La escuadrilla elige de la lista (sin precios) o escribe "Otro".


async def _materiales(m: Mundo) -> tuple[Part, Part, Part]:
    gas = Part(name="Gas R410A", unit="kg")
    cano = Part(name="Caño de cobre 1/4", unit="metro")
    viejo = Part(name="Filtro viejo", unit="unidad", is_active=False)
    await _seed([gas, cano, viejo])
    await _seed([PartPrice(part_id=p.id, list_price=Decimal("1000")) for p in (gas, cano, viejo)])
    return gas, cano, viejo


async def _usos(order_id: object) -> list[PartUsage]:
    async with SessionLocal() as session:
        result = await session.scalars(
            select(PartUsage)
            .where(PartUsage.work_order_id == order_id)
            .order_by(PartUsage.quantity)
        )
        return list(result.all())


async def test_opciones_traen_los_materiales_activos_sin_precio(mundo: Mundo) -> None:
    gas, cano, _ = await _materiales(mundo)
    orden = await _orden(mundo)

    response = await _opciones(mundo.celular, orden.id)

    assert response.status_code == 200, response.text
    assert response.json()["parts"] == [
        {"id": str(cano.id), "name": "Caño de cobre 1/4", "unit": "metro"},
        {"id": str(gas.id), "name": "Gas R410A", "unit": "kg"},
    ]
    assert "price" not in response.text


async def test_cierre_guarda_materiales_y_otro(mundo: Mundo) -> None:
    gas, _, _ = await _materiales(mundo)
    orden = await _orden(mundo)
    partes = [
        {"part_id": str(gas.id), "quantity": "1.5"},
        {"other_text": "Cinta aisladora", "quantity": 1},
    ]

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, parts=partes))

    assert response.status_code == 201, response.text
    usos = await _usos(orden.id)
    assert [(u.part_id, u.other_text, u.quantity) for u in usos] == [
        (None, "Cinta aisladora", Decimal("1.000")),
        (gas.id, None, Decimal("1.500")),
    ]
    assert all(u.closure_id is not None and u.unit_price is None for u in usos)
    assert {u.created_by for u in usos} == {mundo.celular.id}


async def test_cierre_sin_materiales_es_valido(mundo: Mundo) -> None:
    orden = await _orden(mundo)

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo))

    assert response.status_code == 201, response.text
    assert await _usos(orden.id) == []


async def test_materiales_tambien_con_otra_visita(mundo: Mundo) -> None:
    gas, _, _ = await _materiales(mundo)
    orden = await _orden(mundo)
    payload = _resuelta(
        mundo,
        outcome="needs_revisit",
        observation="Falta un repuesto",
        parts=[{"part_id": str(gas.id), "quantity": "0.5"}],
    )

    response = await _cerrar(mundo.celular, orden.id, payload)

    assert response.status_code == 201, response.text
    assert [u.quantity for u in await _usos(orden.id)] == [Decimal("0.500")]


async def test_reenvio_del_cierre_no_duplica_materiales(mundo: Mundo) -> None:
    gas, _, _ = await _materiales(mundo)
    orden = await _orden(mundo)
    payload = _resuelta(mundo, parts=[{"part_id": str(gas.id), "quantity": "2"}])

    primero = await _cerrar(mundo.celular, orden.id, payload)
    segundo = await _cerrar(mundo.celular, orden.id, payload)

    assert (primero.status_code, segundo.status_code) == (201, 200)
    assert len(await _usos(orden.id)) == 1


@pytest.mark.parametrize("cantidad", [0, -1, "abc", "1.2345"])
async def test_cantidad_invalida_se_rechaza(mundo: Mundo, cantidad: object) -> None:
    gas, _, _ = await _materiales(mundo)
    orden = await _orden(mundo)
    payload = _resuelta(mundo, parts=[{"part_id": str(gas.id), "quantity": cantidad}])

    response = await _cerrar(mundo.celular, orden.id, payload)

    assert response.status_code == 422
    assert await _usos(orden.id) == []


@pytest.mark.parametrize(
    ("linea", "code"),
    [
        ({"other_text": "Cinta", "quantity": 1, "con_material": True}, "part_ambiguous"),
        ({"quantity": 1}, "part_required"),
        ({"other_text": "   ", "quantity": 1}, "part_required"),
        ({"inactivo": True, "quantity": 1}, "part_not_available"),
        ({"repetido": True, "quantity": 1}, "part_repeated"),
    ],
)
async def test_linea_de_material_invalida(mundo: Mundo, linea: dict[str, Any], code: str) -> None:
    gas, _, viejo = await _materiales(mundo)
    orden = await _orden(mundo)
    item: dict[str, Any] = {"quantity": linea["quantity"]}
    if "other_text" in linea:
        item["other_text"] = linea["other_text"]
    if linea.get("con_material") or linea.get("repetido"):
        item["part_id"] = str(gas.id)
    if linea.get("inactivo"):
        item["part_id"] = str(viejo.id)
    partes = [item, dict(item)] if linea.get("repetido") else [item]

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, parts=partes))

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == code
    assert response.json()["detail"]["field"] == "parts"
    assert await _usos(orden.id) == []


async def test_linea_con_precio_se_rechaza(mundo: Mundo) -> None:
    gas, _, _ = await _materiales(mundo)
    orden = await _orden(mundo)
    partes = [{"part_id": str(gas.id), "quantity": 1, "unit_price": 5}]

    response = await _cerrar(mundo.celular, orden.id, _resuelta(mundo, parts=partes))

    assert response.status_code == 422


# E05-16, criterios 1 y 2: una falla y varias de sus reparaciones, más "Otro" si hace falta.
async def test_cierra_con_varias_reparaciones_y_otro(mundo: Mundo) -> None:
    m = mundo
    # El capacitor es de split: la orden tiene que ser de un split.
    orden = await _orden(m, equipment=await _equipo_split(m))
    response = await _cerrar(
        m.celular,
        orden.id,
        _resuelta(
            m,
            repair_id=None,
            repair_ids=[str(m.cambio_de_capacitor.id), str(m.carga_de_gas.id)],
            repair_other_text="Ajuste de paletas",
            observation="Se ajustaron las paletas",
        ),
    )

    assert response.status_code == 201, response.text
    async with SessionLocal() as session:
        filas = (
            await session.execute(
                select(
                    WorkOrderClosureRepair.repair_id, WorkOrderClosureRepair.created_by
                ).order_by(WorkOrderClosureRepair.position)
            )
        ).all()
        cierre = await session.scalar(select(WorkOrderClosure))
    assert [f.repair_id for f in filas] == [m.cambio_de_capacitor.id, m.carga_de_gas.id]
    assert {f.created_by for f in filas} == {m.celular.id}
    assert cierre is not None and cierre.repair_other_text == "Ajuste de paletas"


# E05-16, criterio 8: el reenvío del mismo cierre no duplica las reparaciones.
async def test_reenvio_no_duplica_reparaciones(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, equipment=await _equipo_split(m))
    payload = _resuelta(
        m, repair_id=None, repair_ids=[str(m.cambio_de_capacitor.id), str(m.carga_de_gas.id)]
    )

    primero = await _cerrar(m.celular, orden.id, payload)
    segundo = await _cerrar(m.celular, orden.id, payload)

    assert (primero.status_code, segundo.status_code) == (201, 200), segundo.text
    async with SessionLocal() as session:
        total = await session.scalar(select(func.count()).select_from(WorkOrderClosureRepair))
    assert total == 2
