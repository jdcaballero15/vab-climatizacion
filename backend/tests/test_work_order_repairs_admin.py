"""E04-16: precio de las reparaciones en la orden, congelado al aprobar, y corrección por
administración (sacar y agregar) antes de aprobar, como los materiales."""

import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import select, text, update

from app.db.models.catalog import Failure, Repair, RepairPrice
from app.db.models.user import User, UserRole
from app.db.models.work_order import (
    WorkOrder,
    WorkOrderClosure,
    WorkOrderClosureRepair,
    WorkOrderEvent,
)
from app.db.session import SessionLocal, engine
from app.domain.work_order import ClosureOutcome, OrderStatus, WorkOrderEventType
from app.main import app
from tests import test_work_order_materials_admin as materiales
from tests.factories import make_user
from tests.test_work_order_closure_admin import (
    AYER,
    ORDERS_URL,
    TABLES,
    Mundo,
    _auth,
    _orden,
    _seed,
)

mundo = materiales.mundo
REPAIR_TABLES = TABLES


@pytest.fixture
async def schema() -> AsyncGenerator[None, None]:
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.create_all, tables=REPAIR_TABLES)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.drop_all, tables=list(reversed(REPAIR_TABLES)))
        for enum_type in (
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
        ):
            await conn.execute(text(f"DROP TYPE IF EXISTS {enum_type}"))
        await conn.execute(text("DROP SEQUENCE IF EXISTS work_order_number_seq"))


class Catalogo:
    def __init__(
        self,
        gas: Failure,
        electrica: Failure,
        carga: Repair,
        soldar: Repair,
        capacitor: Repair,
        vieja: Repair,
    ) -> None:
        self.gas, self.electrica = gas, electrica
        self.carga, self.soldar, self.capacitor, self.vieja = carga, soldar, capacitor, vieja


@pytest.fixture
async def catalogo(mundo: Mundo) -> Catalogo:
    gas = Failure(name="Falla del sistema de gas")
    electrica = Failure(name="Falla eléctrica")
    await _seed([gas, electrica])
    carga = Repair(name="Carga de gas", failure_id=gas.id)
    soldar = Repair(name="Soldar virola", failure_id=gas.id)
    capacitor = Repair(name="Cambio de capacitor", failure_id=electrica.id)
    vieja = Repair(name="Reparación vieja", failure_id=gas.id, is_active=False)
    await _seed([carga, soldar, capacitor, vieja])
    await _seed(
        [
            RepairPrice(repair_id=carga.id, list_price=Decimal("1000")),
            RepairPrice(repair_id=soldar.id, list_price=Decimal("500.50")),
            RepairPrice(repair_id=capacitor.id, list_price=Decimal("300")),
        ]
    )
    return Catalogo(gas, electrica, carga, soldar, capacitor, vieja)


async def _visita(
    m: Mundo,
    orden: WorkOrder,
    falla: Failure,
    reparaciones: list[Repair],
    *,
    otro: str | None = None,
    dias_atras: int = 1,
) -> WorkOrderClosure:
    cierre = WorkOrderClosure(
        work_order_id=orden.id,
        closed_by=m.celular.id,
        closed_at=AYER - timedelta(days=dias_atras - 1),
        idempotency_key=uuid.uuid4(),
        outcome=ClosureOutcome.done,
        failure_id=falla.id,
        repair_other_text=otro,
    )
    await _seed([cierre])
    await _seed(
        [
            WorkOrderClosureRepair(
                closure_id=cierre.id, repair_id=r.id, position=i, created_by=m.celular.id
            )
            for i, r in enumerate(reparaciones)
        ]
    )
    return cierre


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _url(orden: WorkOrder, extra: str = "") -> str:
    return f"{ORDERS_URL}/{orden.id}/repairs{extra}"


async def _get(user: User, orden: WorkOrder) -> Response:
    async with _client() as client:
        return await client.get(_url(orden), headers=_auth(user))


async def _post(user: User, url: str, body: dict[str, Any] | None = None) -> Response:
    async with _client() as client:
        return await client.post(url, json=body or {}, headers=_auth(user))


async def _precio(admin: User, reparacion: Repair, precio: str) -> None:
    async with _client() as client:
        response = await client.put(
            f"/admin/repairs/{reparacion.id}/price",
            json={"list_price": precio},
            headers=_auth(admin),
        )
    assert response.status_code == 200, response.text


async def _aprobar(admin: User, orden: WorkOrder) -> Response:
    return await _post(admin, f"{ORDERS_URL}/{orden.id}/approval")


def _nombres(body: dict[str, Any]) -> list[tuple[str, str]]:
    return [(line["name"], line["unit_price"]) for line in body["lines"]]


# Criterio 1: cada reparación de cada visita con su precio de lista, y el total.
async def test_reparaciones_de_todas_las_visitas_con_precio(
    mundo: Mundo, catalogo: Catalogo
) -> None:
    m, c = mundo, catalogo
    orden = await _orden(m, OrderStatus.done)
    primera = await _visita(m, orden, c.gas, [c.carga, c.soldar], dias_atras=2)
    await _visita(m, orden, c.electrica, [c.capacitor])

    body = (await _get(m.admin, orden)).json()

    assert body["approved"] is False
    assert _nombres(body) == [
        ("Carga de gas", "1000.00"),
        ("Soldar virola", "500.50"),
        ("Cambio de capacitor", "300.00"),
    ]
    assert body["lines"][0]["closure_id"] == str(primera.id)
    assert body["lines"][0]["added_by_name"] == "Celular 1"
    assert body["total"] == "1800.50"
    assert body["others"] == []
    # Las visitas con falla, para agregar reparaciones de esa falla desde la oficina.
    assert [(v["closure_id"], v["failure_name"]) for v in body["visits"]] == [
        (str(primera.id), "Falla del sistema de gas"),
        (body["lines"][2]["closure_id"], "Falla eléctrica"),
    ]


# Criterio 4: "Otro" figura aparte, sin precio, y no suma.
async def test_otro_figura_sin_precio(mundo: Mundo, catalogo: Catalogo) -> None:
    orden = await _orden(mundo, OrderStatus.done)
    cierre = await _visita(mundo, orden, catalogo.gas, [catalogo.carga], otro="Ajuste de paletas")

    body = (await _get(mundo.admin, orden)).json()

    assert body["total"] == "1000.00"
    assert [(o["closure_id"], o["text"]) for o in body["others"]] == [
        (str(cierre.id), "Ajuste de paletas")
    ]


# Una reparación sin precio cargado suma 0.
async def test_sin_precio_suma_cero(mundo: Mundo, catalogo: Catalogo) -> None:
    sin_precio = Repair(name="Destapar desagüe", failure_id=catalogo.gas.id)
    await _seed([sin_precio])
    orden = await _orden(mundo, OrderStatus.done)
    await _visita(mundo, orden, catalogo.gas, [sin_precio])

    body = (await _get(mundo.admin, orden)).json()

    assert _nombres(body) == [("Destapar desagüe", "0.00")]
    assert body["total"] == "0.00"


# Criterios 2 y 3: sin aprobar sigue la lista; al aprobar se congela.
async def test_aprobar_congela_el_precio(mundo: Mundo, catalogo: Catalogo) -> None:
    orden = await _orden(mundo, OrderStatus.done)
    await _visita(mundo, orden, catalogo.gas, [catalogo.carga])

    await _precio(mundo.admin, catalogo.carga, "1200")
    antes = (await _get(mundo.admin, orden)).json()
    aprobada = await _aprobar(mundo.admin, orden)
    await _precio(mundo.admin, catalogo.carga, "9999")
    despues = (await _get(mundo.admin, orden)).json()

    assert aprobada.status_code == 200, aprobada.text
    assert antes["total"] == "1200.00"
    assert despues["approved"] is True
    assert despues["total"] == "1200.00"


# Decisión del 2026-11-30: una orden aprobada antes de E04-16 tiene sus reparaciones en $0.
async def test_aprobada_antes_sin_precio_estampado_vale_cero(
    mundo: Mundo, catalogo: Catalogo
) -> None:
    orden = await _orden(mundo, OrderStatus.done)
    await _visita(mundo, orden, catalogo.gas, [catalogo.carga])
    await _seed(
        [
            WorkOrderEvent(
                work_order_id=orden.id,
                event_type=WorkOrderEventType.review_approved,
                actor_id=mundo.admin.id,
                note="Aprobada.",
            )
        ]
    )

    body = (await _get(mundo.admin, orden)).json()

    assert body["approved"] is True
    assert _nombres(body) == [("Carga de gas", "0.00")]
    assert body["total"] == "0.00"


# Criterio 8: administración saca y agrega antes de aprobar, y queda en la línea de tiempo.
async def test_sacar_y_agregar(mundo: Mundo, catalogo: Catalogo) -> None:
    m, c = mundo, catalogo
    orden = await _orden(m, OrderStatus.done)
    cierre = await _visita(m, orden, c.gas, [c.carga])
    linea = (await _get(m.admin, orden)).json()["lines"][0]

    agregada = await _post(
        m.admin, _url(orden), {"closure_id": str(cierre.id), "repair_id": str(c.soldar.id)}
    )
    sacada = await _post(m.admin, _url(orden, f"/{linea['id']}/removal"))

    assert agregada.status_code == 201, agregada.text
    assert _nombres(agregada.json()) == [("Carga de gas", "1000.00"), ("Soldar virola", "500.50")]
    assert agregada.json()["lines"][1]["added_by_name"] == "Admin Ficticia"
    assert sacada.status_code == 200, sacada.text
    assert _nombres(sacada.json()) == [("Soldar virola", "500.50")]
    async with SessionLocal() as session:
        eventos = (
            await session.scalars(
                select(WorkOrderEvent.note)
                .where(WorkOrderEvent.event_type == WorkOrderEventType.repairs_changed)
                .order_by(WorkOrderEvent.occurred_at)
            )
        ).all()
        borrada = await session.get(WorkOrderClosureRepair, uuid.UUID(linea["id"]))
    assert eventos == ["Se agregó Soldar virola.", "Se sacó Carga de gas."]
    assert borrada is not None and borrada.deleted_at is not None


@pytest.mark.parametrize(
    ("caso", "code", "field"),
    [
        ("de-otra-falla", "repair_not_available", "repair_id"),
        ("desactivada", "repair_not_available", "repair_id"),
        ("repetida", "repair_repeated", "repair_id"),
        ("cierre-de-otra-orden", "closure_not_in_order", "closure_id"),
    ],
)
async def test_agregar_invalida(
    mundo: Mundo, catalogo: Catalogo, caso: str, code: str, field: str
) -> None:
    m, c = mundo, catalogo
    orden = await _orden(m, OrderStatus.done)
    cierre = await _visita(m, orden, c.gas, [c.carga])
    otra = await _orden(m, OrderStatus.done)
    cierre_ajeno = await _visita(m, otra, c.gas, [])
    body = {
        "de-otra-falla": {"closure_id": cierre.id, "repair_id": c.capacitor.id},
        "desactivada": {"closure_id": cierre.id, "repair_id": c.vieja.id},
        "repetida": {"closure_id": cierre.id, "repair_id": c.carga.id},
        "cierre-de-otra-orden": {"closure_id": cierre_ajeno.id, "repair_id": c.soldar.id},
    }[caso]

    response = await _post(m.admin, _url(orden), {k: str(v) for k, v in body.items()})

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == code
    assert response.json()["detail"]["field"] == field


async def test_aprobada_no_se_edita(mundo: Mundo, catalogo: Catalogo) -> None:
    m, c = mundo, catalogo
    orden = await _orden(m, OrderStatus.done)
    cierre = await _visita(m, orden, c.gas, [c.carga])
    linea = (await _get(m.admin, orden)).json()["lines"][0]
    await _aprobar(m.admin, orden)

    respuestas = [
        await _post(
            m.admin, _url(orden), {"closure_id": str(cierre.id), "repair_id": str(c.soldar.id)}
        ),
        await _post(m.admin, _url(orden, f"/{linea['id']}/removal")),
    ]

    assert [r.status_code for r in respuestas] == [409, 409]
    assert {r.json()["detail"]["code"] for r in respuestas} == {"order_already_approved"}


async def test_cancelada_no_se_edita(mundo: Mundo, catalogo: Catalogo) -> None:
    orden = await _orden(mundo, OrderStatus.done)
    cierre = await _visita(mundo, orden, catalogo.gas, [])
    async with SessionLocal() as session:
        await session.execute(
            update(WorkOrder).where(WorkOrder.id == orden.id).values(status=OrderStatus.cancelled)
        )
        await session.commit()

    response = await _post(
        mundo.admin,
        _url(orden),
        {"closure_id": str(cierre.id), "repair_id": str(catalogo.carga.id)},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "order_not_editable"


async def test_linea_de_otra_orden_da_404(mundo: Mundo, catalogo: Catalogo) -> None:
    orden = await _orden(mundo, OrderStatus.done)
    otra = await _orden(mundo, OrderStatus.done)
    await _visita(mundo, otra, catalogo.gas, [catalogo.carga])
    ajena = (await _get(mundo.admin, otra)).json()["lines"][0]

    response = await _post(mundo.admin, _url(orden, f"/{ajena['id']}/removal"))

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "repair_line_not_found"


@pytest.mark.parametrize("role", [UserRole.technician, UserRole.owner])
async def test_tecnico_y_direccion_reciben_403(
    mundo: Mundo, catalogo: Catalogo, role: UserRole
) -> None:
    orden = await _orden(mundo, OrderStatus.done)
    cierre = await _visita(mundo, orden, catalogo.gas, [catalogo.carga])
    otro = make_user(email=f"{role.value}@ot-demo.com", role=role)
    await _seed([otro])

    respuestas = [
        await _get(otro, orden),
        await _post(
            otro, _url(orden), {"closure_id": str(cierre.id), "repair_id": str(catalogo.soldar.id)}
        ),
        await _post(otro, _url(orden, f"/{uuid.uuid4()}/removal")),
    ]

    assert [r.status_code for r in respuestas] == [403, 403, 403]
