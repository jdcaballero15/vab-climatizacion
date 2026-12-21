"""E09-01 y E09-02: comprobantes de retiro y devolución; E09-04: informe mensual; E09-08:
comprobante de visita con el trabajo realizado.

El bucket es un falso en memoria: el PDF se arma en el servidor y no hace falta MinIO.
"""

import re
import uuid
import zlib
from collections.abc import AsyncGenerator, Iterator
from dataclasses import fields
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response
from PIL import Image
from sqlalchemy import func, select, text, update

from app.core.config import Settings
from app.core.sensitive_fields import FORBIDDEN_TECHNICIAN_FIELDS
from app.core.storage import get_storage
from app.db.models.catalog import Failure, Repair
from app.db.models.crew import FieldTechnician
from app.db.models.document import OrderDocument
from app.db.models.maintenance import MaintenanceCheckStep
from app.db.models.part import Part, PartUsage
from app.db.models.signature import Signature
from app.db.models.stored_file import StoredFile
from app.db.models.user import User, UserRole
from app.db.models.work_order import (
    WorkOrder,
    WorkOrderCheckItem,
    WorkOrderClosure,
    WorkOrderClosureCheck,
    WorkOrderClosurePhoto,
    WorkOrderClosureRepair,
    WorkOrderClosureTechnician,
    WorkOrderEvent,
)
from app.db.session import SessionLocal, engine
from app.domain.work_order import (
    CheckResult,
    ClosureOutcome,
    EquipmentCondition,
    NoSignatureReason,
    OrderKind,
    OrderStatus,
    SignaturePurpose,
    WorkOrderEventType,
    WorkshopStage,
)
from app.main import app
from app.services import documents, pdf
from tests import test_work_order_closure_admin as cierre
from tests.factories import make_user
from tests.test_work_order_closure_admin import ORDERS_URL, TABLES, Mundo, _auth, _orden, _seed

mundo = cierre.mundo
DOCUMENT_TABLES = [
    *TABLES,
    OrderDocument.__table__,
    MaintenanceCheckStep.__table__,
    WorkOrderCheckItem.__table__,
    WorkOrderClosureCheck.__table__,
]


@pytest.fixture
async def schema() -> AsyncGenerator[None, None]:
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.create_all, tables=DOCUMENT_TABLES)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.drop_all, tables=list(reversed(DOCUMENT_TABLES)))
        for enum_type in (*cierre.ENUM_TYPES, "document_kind", "check_result"):
            await conn.execute(text(f"DROP TYPE IF EXISTS {enum_type}"))
        await conn.execute(text("DROP SEQUENCE IF EXISTS work_order_number_seq"))


class FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    async def get_bytes(self, key: str) -> bytes:
        return self.objects[key]

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    def download_url(self, key: str) -> str:
        return f"https://bucket.test/{key}?firmada"


@pytest.fixture
def storage() -> Iterator[FakeStorage]:
    fake = FakeStorage()
    app.dependency_overrides[get_storage] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_storage, None)


def _png() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, format="PNG")
    return buffer.getvalue()


async def _call(user: Any, method: str, url: str) -> Response:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.request(method, url, headers=_auth(user))


async def _etapa_cerrada(
    m: Mundo, storage: FakeStorage, stage: WorkshopStage, *, firma: bool = True
) -> WorkOrder:
    """Orden de taller con la etapa cerrada como hecha y, si firma, la firma del cliente."""
    orden = await _orden(m, OrderStatus.done)
    async with SessionLocal() as session:
        await session.execute(
            update(WorkOrder)
            .where(WorkOrder.id == orden.id)
            .values(kind=OrderKind.workshop, workshop_stage=stage)
        )
        await session.commit()
    closure = WorkOrderClosure(
        work_order_id=orden.id,
        closed_by=m.celular.id,
        closed_at=datetime(2026, 11, 5, 15, 30, tzinfo=UTC),
        idempotency_key=uuid.uuid4(),
        outcome=ClosureOutcome.done,
        workshop_stage=stage,
        equipment_condition=EquipmentCondition.working,
    )
    await _seed([closure])
    if firma:
        archivo = StoredFile(
            purpose="signature",
            object_key=f"closures/{uuid.uuid4()}",
            content_type="image/png",
            size_bytes=10,
            uploaded_by=m.celular.id,
            confirmed_at=datetime.now(UTC),
        )
        await _seed([archivo])
        storage.objects[archivo.object_key] = _png()
        purpose = (
            SignaturePurpose.pickup if stage == WorkshopStage.pickup else SignaturePurpose.delivery
        )
        await _seed(
            [
                Signature(
                    closure_id=closure.id,
                    purpose=purpose,
                    signer_name="Rosa Ficticia",
                    image_file_id=archivo.id,
                )
            ]
        )
    return orden


# E09-01, criterios 1 y 3: el comprobante se arma con la firma, se guarda en el bucket y
# pedirlo otra vez devuelve el mismo archivo.
async def test_comprobante_de_retiro(mundo: Mundo, storage: FakeStorage) -> None:
    m = mundo
    orden = await _etapa_cerrada(m, storage, WorkshopStage.pickup)
    url = f"{ORDERS_URL}/{orden.id}/documents/pickup_receipt"

    primero = await _call(m.admin, "POST", url)
    segundo = await _call(m.admin, "POST", url)

    assert primero.status_code == 200, primero.text
    assert primero.json()["url"] == segundo.json()["url"]
    pdfs = [data for key, data in storage.objects.items() if key.startswith("documents/")]
    assert len(pdfs) == 1
    assert pdfs[0].startswith(b"%PDF")
    async with SessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(OrderDocument)) == 1


# Criterio 4 (E09-01) y 3 (E09-02): sin la etapa cerrada con firma, no hay comprobante.
@pytest.mark.parametrize("kind", ["pickup_receipt", "delivery_receipt"])
async def test_sin_etapa_cerrada_no_hay_comprobante(
    mundo: Mundo, storage: FakeStorage, kind: str
) -> None:
    m = mundo
    orden = await _etapa_cerrada(m, storage, WorkshopStage.pickup, firma=False)

    response = await _call(m.admin, "POST", f"{ORDERS_URL}/{orden.id}/documents/{kind}")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "stage_not_done"


# E05-16: el comprobante de devolución lista todas las reparaciones del galpón.
async def test_devolucion_con_varias_reparaciones(mundo: Mundo, storage: FakeStorage) -> None:
    m = mundo
    orden = await _etapa_cerrada(m, storage, WorkshopStage.delivery)
    falla = Failure(name="No enfría")
    await _seed([falla])
    carga = Repair(name="Carga de gas", failure_id=falla.id)
    soldar = Repair(name="Soldar virola", failure_id=falla.id)
    await _seed([carga, soldar])
    galpon = WorkOrderClosure(
        work_order_id=orden.id,
        closed_by=m.celular.id,
        closed_at=datetime(2026, 11, 4, 15, 30, tzinfo=UTC),
        idempotency_key=uuid.uuid4(),
        outcome=ClosureOutcome.done,
        workshop_stage=WorkshopStage.workshop,
        failure_id=falla.id,
    )
    await _seed([galpon])
    await _seed(
        [
            WorkOrderClosureRepair(
                closure_id=galpon.id, repair_id=soldar.id, position=0, created_by=m.celular.id
            ),
            WorkOrderClosureRepair(
                closure_id=galpon.id, repair_id=carga.id, position=1, created_by=m.celular.id
            ),
        ]
    )

    async with SessionLocal() as session:
        guardada = await session.get(WorkOrder, orden.id)
        assert guardada is not None
        lineas = await documents._work_lines(session, guardada)

    assert "Reparaciones: Soldar virola, Carga de gas" in lineas


# E09-02: la devolución suma el trabajo del galpón y los materiales, sin precios.
async def test_comprobante_de_devolucion(mundo: Mundo, storage: FakeStorage) -> None:
    m = mundo
    orden = await _etapa_cerrada(m, storage, WorkshopStage.delivery)
    filtro = Part(name="Filtro ficticio", unit="unidad")
    await _seed([filtro])
    await _seed(
        [
            PartUsage(
                work_order_id=orden.id,
                part_id=filtro.id,
                quantity=Decimal("2"),
                created_by=m.celular.id,
            )
        ]
    )

    response = await _call(m.admin, "POST", f"{ORDERS_URL}/{orden.id}/documents/delivery_receipt")

    assert response.status_code == 200, response.text


def test_el_pdf_no_lleva_precios_y_trae_el_trabajo() -> None:
    contenido = pdf.build_receipt(
        pdf.ReceiptData(
            title="Comprobante de devolución",
            order_number=7,
            client_name="Hotel Ficticio",
            client_number="10642",
            site="Calle 1",
            equipment="EA1064201 · Habitación 12",
            done_at=datetime(2026, 11, 5, 12, 0, tzinfo=UTC),
            crew="Escuadrilla 1",
            technicians=["Ana Ficticia"],
            condition="Funcionando bien",
            signer_name="Rosa Ficticia",
            signature_png=_png(),
            work_lines=["Material: Filtro ficticio x 2 unidad"],
        )
    )
    assert contenido.startswith(b"%PDF")
    # Sin precios por construcción: los datos de los PDF no tienen dónde llevarlos.
    for data_class in (
        pdf.ReceiptData,
        pdf.ReportLine,
        pdf.MonthlyReportData,
        pdf.VisitReceiptData,
        pdf.CheckLine,
    ):
        nombres = {campo.name for campo in fields(data_class)}
        assert not nombres & FORBIDDEN_TECHNICIAN_FIELDS


def _texto(contenido: bytes) -> bytes:
    """El texto de las páginas: fpdf2 comprime cada flujo con zlib."""
    flujos = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", contenido, re.DOTALL)
    partes = []
    for flujo in flujos:
        try:
            partes.append(zlib.decompress(flujo))
        except zlib.error:
            partes.append(flujo)
    return b"".join(partes)


def _recibo(company: pdf.CompanyHeader) -> bytes:
    return pdf.build_receipt(
        pdf.ReceiptData(
            title="Comprobante de retiro",
            order_number=7,
            client_name="Hotel Ficticio",
            client_number="10642",
            site="Calle 1",
            equipment=None,
            done_at=datetime(2026, 11, 5, 12, 0, tzinfo=UTC),
            crew="Escuadrilla 1",
            technicians=[],
            condition=None,
            signer_name="Rosa Ficticia",
            signature_png=None,
        ),
        company,
    )


# E09-07: CUIT y domicilio de la empresa, desde la configuración, debajo del nombre.
def test_encabezado_con_cuit_y_domicilio() -> None:
    settings = Settings(company_tax_id=" 20-00000000-1 ", company_address="Calle Ficticia s/n")
    empresa = pdf.company_header(settings)

    assert empresa.details() == "CUIT 20-00000000-1 · Calle Ficticia s/n"
    texto = _texto(_recibo(empresa))
    assert b"CUIT 20-00000000-1" in texto
    assert b"Calle Ficticia s/n" in texto


def test_sin_datos_el_encabezado_lleva_solo_el_nombre() -> None:
    empresa = pdf.company_header(Settings(company_tax_id="", company_address=""))

    assert empresa == pdf.DEFAULT_COMPANY
    assert empresa.details() is None
    texto = _texto(_recibo(empresa))
    assert b"CUIT" not in texto
    assert b"VAB Climatizaci" in texto


def test_el_encabezado_lleva_el_logo() -> None:
    con_logo = _recibo(pdf.DEFAULT_COMPANY)
    sin_logo = _recibo(pdf.CompanyHeader(logo=None))

    assert pdf.LOGO.exists()
    assert b"/Subtype /Image" in con_logo
    assert b"/Subtype /Image" not in sin_logo


@pytest.mark.parametrize(
    ("cuit", "domicilio", "linea"),
    [("20-00000000-1", "", "CUIT 20-00000000-1"), ("", "Calle Ficticia s/n", "Calle Ficticia s/n")],
)
def test_encabezado_con_un_solo_dato(cuit: str, domicilio: str, linea: str) -> None:
    empresa = pdf.company_header(Settings(company_tax_id=cuit, company_address=domicilio))

    assert empresa.details() == linea


# E09-04: el informe del mes lista los trabajos terminados del cliente; mismo período, mismo
# archivo; sin trabajos, no hay informe.
async def test_informe_mensual(mundo: Mundo, monkeypatch: pytest.MonkeyPatch) -> None:
    m = mundo
    informes: list[pdf.MonthlyReportData] = []
    original = pdf.build_monthly_report

    def capturar(data: pdf.MonthlyReportData, *args: Any, **kwargs: Any) -> bytes:
        informes.append(data)
        return original(data, *args, **kwargs)

    monkeypatch.setattr(pdf, "build_monthly_report", capturar)
    orden = await _orden(m, OrderStatus.done)
    falla = Failure(name="No enfría")
    await _seed([falla])
    reparacion = Repair(name="Carga de gas", failure_id=falla.id)
    await _seed([reparacion])
    await _seed(
        [
            WorkOrderEvent(
                work_order_id=orden.id,
                event_type=WorkOrderEventType.status_change,
                from_status=OrderStatus.in_progress,
                to_status=OrderStatus.done,
                occurred_at=datetime(2026, 10, 15, 14, 0, tzinfo=UTC),
            ),
            WorkOrderClosure(
                work_order_id=orden.id,
                closed_by=m.celular.id,
                closed_at=datetime(2026, 10, 15, 14, 0, tzinfo=UTC),
                idempotency_key=uuid.uuid4(),
                outcome=ClosureOutcome.done,
                failure_id=falla.id,
                repair_other_text="Ajuste de paletas",
            ),
        ]
    )
    async with SessionLocal() as session:
        closure_id = await session.scalar(select(WorkOrderClosure.id))
    otra = Repair(name="Soldar virola", failure_id=falla.id)
    await _seed([otra])
    await _seed(
        [
            WorkOrderClosureRepair(
                closure_id=closure_id, repair_id=otra.id, position=1, created_by=m.celular.id
            ),
            WorkOrderClosureRepair(
                closure_id=closure_id, repair_id=reparacion.id, created_by=m.celular.id
            ),
        ]
    )
    client_id = m.sede.client_id
    url = f"/admin/clients/{client_id}/monthly-report"

    octubre = await _call(m.admin, "GET", f"{url}?year=2026&month=10")
    otra_vez = await _call(m.admin, "GET", f"{url}?year=2026&month=10")
    noviembre = await _call(m.admin, "GET", f"{url}?year=2026&month=11")

    assert octubre.status_code == 200
    assert octubre.headers["content-type"] == "application/pdf"
    # E05-16: todas las reparaciones del cierre, y "Otro" al final.
    assert informes[0].lines[0].repair == "Carga de gas, Soldar virola, Ajuste de paletas"
    assert octubre.content == otra_vez.content
    assert noviembre.status_code == 409
    assert noviembre.json()["detail"]["code"] == "empty_report"


# Permisos: el técnico no ve comprobantes ni informes; dirección ve el informe.
async def test_permisos(mundo: Mundo, storage: FakeStorage) -> None:
    m = mundo
    orden = await _etapa_cerrada(m, storage, WorkshopStage.pickup)
    direccion = make_user(email="direccion@ot-demo.com", role=UserRole.owner)
    await _seed([direccion])
    url = f"/admin/clients/{m.sede.client_id}/monthly-report?year=2026&month=10"

    tecnico_comprobante = await _call(
        m.celular, "POST", f"{ORDERS_URL}/{orden.id}/documents/pickup_receipt"
    )
    tecnico_informe = await _call(m.celular, "GET", url)
    direccion_informe = await _call(direccion, "GET", url)

    assert tecnico_comprobante.status_code == 403
    assert tecnico_informe.status_code == 403
    assert direccion_informe.status_code in (200, 409)


# ---- E09-08: comprobante de visita ----

ANUAL = [
    "Limpieza de filtros",
    "Limpieza de carcasa unidad interior",
    "Control de vibraciones",
    "Control de descarga",
    "Control de funcionamiento general",
    "Control de capacitor de compresor",
    "Control de capacitor de placa",
    "Lavado de unidad evaporadora",
    "Lavado de unidad condensadora",
    "Control de gas refrigerante",
    "Control de compresor",
    "Control de forzador",
    "Control de aspas y turbina",
]


def _jpg() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (1600, 1200), "skyblue").save(buffer, format="JPEG")
    return buffer.getvalue()


async def _archivo(m: Mundo, storage: FakeStorage, contenido: bytes, tipo: str) -> StoredFile:
    archivo = StoredFile(
        purpose="closure_photo",
        object_key=f"closures/{uuid.uuid4()}",
        content_type=tipo,
        size_bytes=len(contenido),
        uploaded_by=m.celular.id,
        confirmed_at=datetime.now(UTC),
    )
    await _seed([archivo])
    storage.objects[archivo.object_key] = contenido
    return archivo


async def _visita(
    m: Mundo,
    storage: FakeStorage,
    *,
    outcome: ClosureOutcome = ClosureOutcome.done,
    firma: bool = True,
) -> WorkOrder:
    """Orden de mantenimiento anual cerrada en el lugar con los 13 ítems, dos fotos y firma."""
    orden = await _orden(m, OrderStatus.done)
    async with SessionLocal() as session:
        await session.execute(
            update(WorkOrder)
            .where(WorkOrder.id == orden.id)
            .values(maintenance_template_name="Mantenimiento preventivo anual")
        )
        await session.commit()
    items = [
        WorkOrderCheckItem(work_order_id=orden.id, position=posicion, name=nombre)
        for posicion, nombre in enumerate(ANUAL)
    ]
    closure = WorkOrderClosure(
        work_order_id=orden.id,
        closed_by=m.celular.id,
        closed_at=datetime(2026, 12, 18, 14, 45, tzinfo=UTC),
        idempotency_key=uuid.uuid4(),
        outcome=outcome,
        equipment_condition=EquipmentCondition.working if outcome == ClosureOutcome.done else None,
        observation="Se dejó el equipo funcionando y limpio.",
        no_signature_reason=None if firma else NoSignatureReason.client_absent,
    )
    await _seed([*items, closure])
    if outcome != ClosureOutcome.done:
        return orden
    respuestas = []
    for item in items:
        if item.name == "Control de capacitor de compresor":
            respuestas.append((item, CheckResult.not_ok, "Capacitor hinchado, cambiar"))
        elif item.name == "Control de gas refrigerante":
            respuestas.append((item, CheckResult.not_applicable, None))
        else:
            respuestas.append((item, CheckResult.ok, None))
    fotos = [await _archivo(m, storage, _jpg(), "image/jpeg") for _ in range(2)]
    ana = FieldTechnician(full_name="Ana Ficticia")
    await _seed([ana])
    await _seed(
        [
            *(
                WorkOrderClosureCheck(
                    closure_id=closure.id, check_item_id=i.id, result=r, observation=o
                )
                for i, r, o in respuestas
            ),
            *(
                WorkOrderClosurePhoto(closure_id=closure.id, file_id=foto.id, position=n)
                for n, foto in enumerate(fotos)
            ),
            WorkOrderClosureTechnician(closure_id=closure.id, field_technician_id=ana.id),
        ]
    )
    if firma:
        archivo = await _archivo(m, storage, _png(), "image/png")
        await _seed(
            [
                Signature(
                    closure_id=closure.id,
                    purpose=SignaturePurpose.closure,
                    signer_name="Rosa Ficticia",
                    image_file_id=archivo.id,
                )
            ]
        )
    return orden


def _paginas(contenido: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", contenido))


async def test_comprobante_de_visita_con_el_trabajo_realizado(
    mundo: Mundo, storage: FakeStorage
) -> None:
    m = mundo
    orden = await _visita(m, storage)
    url = f"{ORDERS_URL}/{orden.id}/documents/visit_receipt"

    primero = await _call(m.admin, "POST", url)
    segundo = await _call(m.admin, "POST", url)

    assert primero.status_code == 200, primero.text
    assert primero.json() == segundo.json()
    [contenido] = [data for key, data in storage.objects.items() if key.startswith("documents/")]
    texto = _texto(contenido)
    for esperado in (
        "Comprobante de visita",
        "Trabajo realizado",
        "Mantenimiento preventivo anual",
        "Control de aspas y turbina",
        "Con falla",
        "Capacitor hinchado, cambiar",
        "No aplica",
        "Se dejó el equipo funcionando y limpio.",
        "Rosa Ficticia",
        "Ana Ficticia",
        "18/12/2026",
    ):
        assert esperado.encode("latin-1") in texto, esperado
    # Los 13 ítems, las fotos y la firma entran en una A4.
    assert _paginas(contenido) == 1


async def test_el_comprobante_lee_la_copia_de_la_orden(mundo: Mundo, storage: FakeStorage) -> None:
    """Sale de los nombres copiados en la orden: no hay plantilla en juego (E07-11)."""
    m = mundo
    orden = await _visita(m, storage)
    async with SessionLocal() as session:
        await session.execute(
            update(WorkOrderCheckItem)
            .where(WorkOrderCheckItem.name == "Control de forzador")
            .values(name="Forzador según la orden")
        )
        await session.commit()

    response = await _call(m.admin, "POST", f"{ORDERS_URL}/{orden.id}/documents/visit_receipt")

    assert response.status_code == 200, response.text
    [contenido] = [data for key, data in storage.objects.items() if key.startswith("documents/")]
    assert "Forzador según la orden".encode("latin-1") in _texto(contenido)


async def test_comprobante_de_visita_sin_firma(mundo: Mundo, storage: FakeStorage) -> None:
    m = mundo
    orden = await _visita(m, storage, firma=False)

    response = await _call(m.admin, "POST", f"{ORDERS_URL}/{orden.id}/documents/visit_receipt")

    assert response.status_code == 200, response.text
    [contenido] = [data for key, data in storage.objects.items() if key.startswith("documents/")]
    assert b"Cliente ausente" in _texto(contenido)


# Decisión de Gonza (2026-12-21): el comprobante es solo cuando se hizo el trabajo.
async def test_sin_trabajo_hecho_no_hay_comprobante_de_visita(
    mundo: Mundo, storage: FakeStorage
) -> None:
    m = mundo
    no_hecha = await _visita(m, storage, outcome=ClosureOutcome.not_done)
    sin_cierre = await _orden(m, OrderStatus.in_progress)

    for orden in (no_hecha, sin_cierre):
        response = await _call(m.admin, "POST", f"{ORDERS_URL}/{orden.id}/documents/visit_receipt")
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "visit_not_done"
    assert not [key for key in storage.objects if key.startswith("documents/")]


def test_observaciones_largas_no_rompen_la_tabla() -> None:
    largas = [
        pdf.CheckLine(name=nombre, result="not_ok", observation="Se encontró algo raro. " * 6)
        for nombre in ANUAL
    ]
    contenido = pdf.build_visit_receipt(
        pdf.VisitReceiptData(
            order_number=7,
            client_name="Hotel Ficticio",
            client_number="10642",
            site="Calle 1",
            equipment=None,
            done_at=datetime(2026, 12, 18, 12, 0, tzinfo=UTC),
            crew=None,
            technicians=[],
            maintenance="Mantenimiento preventivo anual",
            checks=largas,
            work_lines=[],
            observation=None,
            photos=[],
            signer_name=None,
            signature_png=None,
            no_signature=None,
        )
    )
    assert contenido.startswith(b"%PDF")
    assert _paginas(contenido) >= 1
