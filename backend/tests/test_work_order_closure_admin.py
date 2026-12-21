import uuid
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text

from app.core.security import create_access_token
from app.core.storage import get_storage
from app.db.models.catalog import EquipmentType, Failure, Repair, RepairPrice, Task, WorkType
from app.db.models.client import Client, ClientContact, ClientSite
from app.db.models.crew import Crew, FieldTechnician
from app.db.models.equipment import Equipment
from app.db.models.maintenance import MaintenancePlan, MaintenanceTemplate
from app.db.models.part import Part, PartPrice, PartUsage
from app.db.models.signature import Signature
from app.db.models.stored_file import StoredFile
from app.db.models.user import User, UserRole
from app.db.models.work_order import (
    Invoice,
    WorkOrder,
    WorkOrderAssignment,
    WorkOrderBilling,
    WorkOrderCancellation,
    WorkOrderCharge,
    WorkOrderClosure,
    WorkOrderClosurePhoto,
    WorkOrderClosureRepair,
    WorkOrderClosureTask,
    WorkOrderClosureTechnician,
    WorkOrderEvent,
    WorkOrderInvoice,
    WorkOrderPayment,
)
from app.db.session import SessionLocal, engine
from app.domain.work_order import (
    ClosureOutcome,
    EquipmentCondition,
    NoSignatureReason,
    NotDoneReason,
    OrderStatus,
    SignaturePurpose,
    WorkOrderEventType,
)
from app.main import app
from tests.factories import make_user, make_work_order

# E04-08, criterio 1: administración ve las terminadas y lo que cargó la escuadrilla.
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
    RepairPrice.__table__,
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
    # El listado de cerradas trae importes, factura y cobro (E04-09 a E04-14).
    WorkOrderBilling.__table__,
    WorkOrderCharge.__table__,
    Invoice.__table__,
    WorkOrderInvoice.__table__,
    WorkOrderPayment.__table__,
    # Los materiales de la orden suman al cobro (E05-05).
    Part.__table__,
    PartPrice.__table__,
    PartUsage.__table__,
]
ORDERS_URL = "/admin/orders"
ENUM_TYPES = (
    "user_role",
    "client_segment",
    "tax_condition",
    "order_status",
    "order_kind",
    "order_source",
    "order_channel",
    "closure_outcome",
    "equipment_condition",
    "not_done_reason",
    "cancel_reason",
    "no_signature_reason",
    "signature_purpose",
    "payment_method",
)
AYER = datetime.now(UTC) - timedelta(days=1)


@pytest.fixture
async def schema() -> AsyncGenerator[None, None]:
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.create_all, tables=TABLES)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.drop_all, tables=list(reversed(TABLES)))
        for enum_type in ENUM_TYPES:
            await conn.execute(text(f"DROP TYPE IF EXISTS {enum_type}"))
        await conn.execute(text("DROP SEQUENCE IF EXISTS work_order_number_seq"))


@dataclass
class Mundo:
    admin: User
    celular: User
    escuadrilla: Crew
    sede: ClientSite
    reparacion: WorkType


@pytest.fixture
async def mundo(schema: None) -> Mundo:
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin, full_name="Admin Ficticia")
    celular = make_user(email="esc1@ot-demo.com", role=UserRole.technician, full_name="Celular 1")
    await _seed([admin, celular])
    escuadrilla = Crew(name="Escuadrilla 1", app_user_id=celular.id)
    cliente = Client(id=uuid.uuid4(), number="10642", name="Sanatorio Ficticio")
    reparacion = WorkType(name="Reparación")
    await _seed([escuadrilla, cliente, reparacion])
    sede = ClientSite(client_id=cliente.id, label="Central", address="Calle 1")
    await _seed([sede])
    return Mundo(
        admin=admin, celular=celular, escuadrilla=escuadrilla, sede=sede, reparacion=reparacion
    )


async def _seed(items: Sequence[object]) -> None:
    async with SessionLocal() as session:
        session.add_all(list(items))
        await session.commit()


async def _orden(m: Mundo, status: OrderStatus) -> WorkOrder:
    """Orden con su evento de creación y una asignación de la escuadrilla de antes de ayer."""
    item = make_work_order(client_site=m.sede, work_type=m.reparacion, status=status)
    await _seed([item])
    await _seed(
        [
            WorkOrderEvent(
                work_order_id=item.id,
                event_type=WorkOrderEventType.created,
                to_status=OrderStatus.pending,
            ),
            WorkOrderAssignment(
                work_order_id=item.id,
                crew_id=m.escuadrilla.id,
                scheduled_for=AYER.date(),
                assigned_at=AYER - timedelta(days=1),
            ),
        ]
    )
    return item


async def _cierre(m: Mundo, orden: WorkOrder, closed_at: datetime = AYER, **values: Any) -> None:
    await _seed(
        [
            WorkOrderClosure(
                work_order_id=orden.id,
                closed_by=m.celular.id,
                closed_at=closed_at,
                idempotency_key=uuid.uuid4(),
                **({"outcome": ClosureOutcome.done} | values),
            )
        ]
    )


def _auth(user: User) -> dict[str, str]:
    token = create_access_token(subject=str(user.id), role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


async def _get(user: User, url: str) -> Response:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(url, headers=_auth(user))


# ---- Listado de terminadas ----


async def test_lista_las_terminadas_con_escuadrilla_y_fecha_de_cierre(mundo: Mundo) -> None:
    m = mundo
    vieja = await _orden(m, OrderStatus.done)
    nueva = await _orden(m, OrderStatus.done)
    await _orden(m, OrderStatus.pending)
    await _cierre(m, vieja, closed_at=AYER - timedelta(hours=5))
    await _cierre(m, nueva)

    response = await _get(m.admin, f"{ORDERS_URL}?status=done")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    # La última terminada primero.
    assert [item["number"] for item in body["items"]] == [nueva.number, vieja.number]
    item = body["items"][0]
    assert item["status"] == "done"
    assert item["completed"]["crew_name"] == "Escuadrilla 1"
    assert datetime.fromisoformat(item["completed"]["closed_at"]) == AYER
    assert (item["returned"], item["assignment"], item["cancellation"]) == (None, None, None)


async def test_las_demas_no_traen_terminada(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, OrderStatus.pending)
    await _cierre(m, orden, outcome=ClosureOutcome.needs_revisit, observation="Falta repuesto")

    [item] = (await _get(m.admin, f"{ORDERS_URL}?status=pending")).json()["items"]

    assert item["completed"] is None
    assert item["returned"]["outcome"] == "needs_revisit"


# ---- Lo que cargó la escuadrilla ----


async def test_cierre_con_todo_lo_que_cargo_la_escuadrilla(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, OrderStatus.done)
    ana = FieldTechnician(full_name="Ana Ficticia")
    beto = FieldTechnician(full_name="Beto Inventado")
    limpieza = Task(work_type_id=m.reparacion.id, name="Limpieza de filtros")
    carga = Task(work_type_id=m.reparacion.id, name="Carga de gas")
    falla = Failure(name="Pérdida de gas")
    await _seed([ana, beto, limpieza, carga, falla])
    await _cierre(
        m,
        orden,
        failure_id=falla.id,
        repair_other_text="Soldadura en la cañería",
        equipment_condition=EquipmentCondition.working_with_notes,
        observation="Revisar en un mes.",
    )
    async with SessionLocal() as session:
        closure_id = (await session.execute(text("select id from work_order_closure"))).scalar()
    await _seed(
        [
            WorkOrderClosureTechnician(closure_id=closure_id, field_technician_id=beto.id),
            WorkOrderClosureTechnician(closure_id=closure_id, field_technician_id=ana.id),
            WorkOrderClosureTask(closure_id=closure_id, task_id=limpieza.id),
            WorkOrderClosureTask(closure_id=closure_id, task_id=carga.id),
        ]
    )
    # E05-16: varias de la lista, en el orden elegido, además del "Otro".
    soldar = Repair(name="Soldar virola", failure_id=falla.id)
    cargar = Repair(name="Carga de gas", failure_id=falla.id)
    await _seed([soldar, cargar])
    await _seed(
        [
            WorkOrderClosureRepair(
                closure_id=closure_id, repair_id=cargar.id, position=1, created_by=m.celular.id
            ),
            WorkOrderClosureRepair(
                closure_id=closure_id, repair_id=soldar.id, position=0, created_by=m.celular.id
            ),
        ]
    )

    response = await _get(m.admin, f"{ORDERS_URL}/{orden.id}/closure")

    assert response.status_code == 200
    body = response.json()
    assert datetime.fromisoformat(body.pop("closed_at")) == AYER
    assert body == {
        "outcome": "done",
        "closed_by_name": "Celular 1",
        "crew_name": "Escuadrilla 1",
        "technicians": ["Ana Ficticia", "Beto Inventado"],
        "tasks": ["Carga de gas", "Limpieza de filtros"],
        "failure": "Pérdida de gas",
        # E04-08, criterio 5: lo escrito en "Otro" se destaca al revisar.
        "failure_is_other": False,
        "repairs": [
            {"name": "Soldar virola", "is_other": False},
            {"name": "Carga de gas", "is_other": False},
            {"name": "Soldadura en la cañería", "is_other": True},
        ],
        "equipment_condition": "working_with_notes",
        "not_done_reason": None,
        "observation": "Revisar en un mes.",
        "photos": [],
        # Un cierre anterior a E05-07: sin firma ni motivo.
        "signature": None,
        "no_signature_reason": None,
        "no_signature_text": None,
        # No es de mantenimiento: sin checklist (E07-06).
        "checklist": [],
    }


# E05-06, criterio 6: la administración ve las fotos del cierre con URLs firmadas.
@pytest.mark.usefixtures("bucket")
async def test_cierre_con_fotos_trae_urls_firmadas_que_funcionan(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, OrderStatus.done)
    await _cierre(m, orden)
    contenidos = [b"\xff\xd8primera", b"\xff\xd8segunda"]
    fotos = []
    storage = get_storage()
    for contenido in contenidos:
        foto = StoredFile(
            purpose="closure_photo",
            object_key=f"closures/photos/{uuid.uuid4()}",
            content_type="image/jpeg",
            size_bytes=len(contenido),
            uploaded_by=m.celular.id,
            confirmed_at=AYER,
        )
        url = storage.upload_url(foto.object_key, foto.content_type, foto.size_bytes)
        async with httpx.AsyncClient() as bucket_client:
            subida = await bucket_client.put(
                url, content=contenido, headers={"Content-Type": "image/jpeg"}
            )
        assert subida.status_code == 200
        fotos.append(foto)
    await _seed(fotos)
    async with SessionLocal() as session:
        closure_id = (await session.execute(text("select id from work_order_closure"))).scalar()
    await _seed(
        [
            WorkOrderClosurePhoto(closure_id=closure_id, file_id=foto.id, position=i)
            for i, foto in enumerate(fotos)
        ]
    )

    body = (await _get(m.admin, f"{ORDERS_URL}/{orden.id}/closure")).json()

    assert [p["id"] for p in body["photos"]] == [str(f.id) for f in fotos]
    async with httpx.AsyncClient() as bucket_client:
        descargas = [await bucket_client.get(p["url"]) for p in body["photos"]]
    assert [d.content for d in descargas] == contenidos


# E05-07, criterio 6: la firma con el nombre, la hora y una URL firmada que funciona.
@pytest.mark.usefixtures("bucket")
async def test_cierre_con_firma_trae_nombre_hora_y_url(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, OrderStatus.done)
    await _cierre(m, orden)
    contenido = b"\x89PNGfirma"
    imagen = StoredFile(
        purpose="closure_signature",
        object_key=f"closures/signatures/{uuid.uuid4()}",
        content_type="image/png",
        size_bytes=len(contenido),
        uploaded_by=m.celular.id,
        confirmed_at=AYER,
    )
    url = get_storage().upload_url(imagen.object_key, imagen.content_type, imagen.size_bytes)
    async with httpx.AsyncClient() as bucket_client:
        subida = await bucket_client.put(
            url, content=contenido, headers={"Content-Type": "image/png"}
        )
    assert subida.status_code == 200
    await _seed([imagen])
    async with SessionLocal() as session:
        closure_id = (await session.execute(text("select id from work_order_closure"))).scalar()
    await _seed(
        [
            Signature(
                closure_id=closure_id,
                purpose=SignaturePurpose.closure,
                signer_name="Marta Ficticia",
                image_file_id=imagen.id,
                signed_at=AYER,
            )
        ]
    )

    body = (await _get(m.admin, f"{ORDERS_URL}/{orden.id}/closure")).json()

    firma = body["signature"]
    assert firma["signer_name"] == "Marta Ficticia"
    assert datetime.fromisoformat(firma["signed_at"]) == AYER
    assert body["no_signature_reason"] is None
    async with httpx.AsyncClient() as bucket_client:
        assert (await bucket_client.get(firma["url"])).content == contenido


async def test_cierre_sin_firma_trae_el_motivo(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, OrderStatus.done)
    await _cierre(
        m,
        orden,
        no_signature_reason=NoSignatureReason.other,
        no_signature_text="Firmó en el remito de papel",
    )

    body = (await _get(m.admin, f"{ORDERS_URL}/{orden.id}/closure")).json()

    assert body["signature"] is None
    assert (body["no_signature_reason"], body["no_signature_text"]) == (
        "other",
        "Firmó en el remito de papel",
    )


async def test_devuelve_el_ultimo_cierre(mundo: Mundo) -> None:
    m = mundo
    orden = await _orden(m, OrderStatus.done)
    await _cierre(
        m,
        orden,
        closed_at=AYER - timedelta(hours=3),
        outcome=ClosureOutcome.not_done,
        not_done_reason=NotDoneReason.client_absent,
    )
    await _cierre(m, orden, observation="Segunda visita, resuelta.")

    body = (await _get(m.admin, f"{ORDERS_URL}/{orden.id}/closure")).json()

    assert (body["outcome"], body["observation"]) == ("done", "Segunda visita, resuelta.")


async def test_orden_sin_cierre_da_404(mundo: Mundo) -> None:
    orden = await _orden(mundo, OrderStatus.assigned)

    response = await _get(mundo.admin, f"{ORDERS_URL}/{orden.id}/closure")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "closure_not_found"


async def test_orden_inexistente_da_404(mundo: Mundo) -> None:
    response = await _get(mundo.admin, f"{ORDERS_URL}/{uuid.uuid4()}/closure")

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "order_not_found"


async def test_el_tecnico_no_puede_ver_el_cierre_desde_administracion(mundo: Mundo) -> None:
    orden = await _orden(mundo, OrderStatus.done)
    await _cierre(mundo, orden)

    response = await _get(mundo.celular, f"{ORDERS_URL}/{orden.id}/closure")

    assert response.status_code == 403


# E03-04: dirección abre el cierre desde el historial del cliente.
async def test_direccion_ve_el_cierre(mundo: Mundo) -> None:
    direccion = make_user(email="direccion@ot-demo.com", role=UserRole.owner)
    await _seed([direccion])
    orden = await _orden(mundo, OrderStatus.done)
    await _cierre(mundo, orden)

    response = await _get(direccion, f"{ORDERS_URL}/{orden.id}/closure")

    assert response.status_code == 200
    assert response.json()["crew_name"] == "Escuadrilla 1"
