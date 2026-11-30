from collections.abc import AsyncGenerator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select, text

from app.db.models.catalog import EquipmentType, Failure, Repair, RepairPrice
from app.db.models.user import User
from app.db.session import SessionLocal, engine
from app.repairs_import import main, read_csv
from app.services.repair_prices import import_repairs

# E02-12, criterio 6: carga de la lista de reparaciones con precio desde un CSV. Los
# nombres y precios son de prueba: la lista real no entra al repositorio.

TABLES = [
    User.__table__,
    EquipmentType.__table__,
    Failure.__table__,
    Repair.__table__,
    RepairPrice.__table__,
]


@pytest.fixture
async def schema() -> AsyncGenerator[None, None]:
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.create_all, tables=TABLES)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.drop_all, tables=list(reversed(TABLES)))
        await conn.execute(text("DROP TYPE IF EXISTS user_role"))


ROWS = [
    ("Falla A", "Reparación A1", Decimal("1000.50")),
    ("Falla A", "Reparación A2", Decimal("2000")),
    ("Falla B", "Reparación B1", Decimal("300")),
]


async def _precios() -> dict[str, Decimal]:
    async with SessionLocal() as session:
        repairs = (await session.scalars(select(Repair))).all()
        result: dict[str, Decimal] = {}
        for repair in repairs:
            price = await session.scalar(
                select(RepairPrice.list_price)
                .where(RepairPrice.repair_id == repair.id)
                .order_by(RepairPrice.valid_from.desc(), RepairPrice.created_at.desc())
                .limit(1)
            )
            result[repair.name] = price if price is not None else Decimal("0")
        return result


async def _count(model: type[Failure | Repair | RepairPrice]) -> int:
    async with SessionLocal() as session:
        return await session.scalar(select(func.count()).select_from(model)) or 0


async def test_carga_fallas_y_reparaciones_genericas_con_precio(schema: None) -> None:
    async with SessionLocal() as session:
        result = await import_repairs(session, ROWS)

    assert (result.failures_created, result.repairs_created, result.repairs_reused) == (2, 3, 0)
    assert result.prices_set == 3
    async with SessionLocal() as session:
        repairs = (await session.scalars(select(Repair).order_by(Repair.name))).all()
        failures = {f.id: f.name for f in (await session.scalars(select(Failure))).all()}
    assert [
        (r.name, failures[r.failure_id], r.equipment_type_id, r.is_active) for r in repairs
    ] == [
        ("Reparación A1", "Falla A", None, True),
        ("Reparación A2", "Falla A", None, True),
        ("Reparación B1", "Falla B", None, True),
    ]
    assert await _precios() == {
        "Reparación A1": Decimal("1000.50"),
        "Reparación A2": Decimal("2000.00"),
        "Reparación B1": Decimal("300.00"),
    }


async def test_reutiliza_reparacion_existente_por_nombre(schema: None) -> None:
    split = EquipmentType(name="Split", is_active=True)
    vieja = Failure(name="Falla vieja", is_active=True)
    async with SessionLocal() as session:
        session.add_all([split, vieja])
        await session.flush()
        existente = Repair(
            name="REPARACIÓN A1", failure_id=vieja.id, equipment_type_id=split.id, is_active=True
        )
        session.add(existente)
        await session.commit()
        existente_id = existente.id

    async with SessionLocal() as session:
        result = await import_repairs(session, [("Falla A", "  reparación   a1 ", Decimal("10"))])

    assert (result.repairs_created, result.repairs_reused) == (0, 1)
    async with SessionLocal() as session:
        repair = await session.get(Repair, existente_id)
        falla_a = await session.scalar(select(Failure).where(Failure.name == "Falla A"))
    assert repair is not None and falla_a is not None
    # Queda con el nombre como viene en la lista.
    assert (repair.name, repair.failure_id, repair.equipment_type_id, repair.is_active) == (
        "reparación a1",
        falla_a.id,
        None,
        True,
    )
    assert await _count(Repair) == 1


async def test_desactiva_lo_que_no_esta_en_el_csv(schema: None) -> None:
    async with SessionLocal() as session:
        vieja = Failure(name="Falla vieja", is_active=True)
        session.add(vieja)
        await session.flush()
        session.add(Repair(name="Reparación vieja", failure_id=vieja.id, is_active=True))
        await session.commit()

    async with SessionLocal() as session:
        result = await import_repairs(session, ROWS)

    assert result.deactivated == 2
    async with SessionLocal() as session:
        falla = await session.scalar(select(Failure).where(Failure.name == "Falla vieja"))
        repair = await session.scalar(select(Repair).where(Repair.name == "Reparación vieja"))
    # No se borran: las órdenes viejas las siguen leyendo por id.
    assert falla is not None and not falla.is_active
    assert repair is not None and not repair.is_active


async def test_correrlo_dos_veces_no_duplica(schema: None) -> None:
    async with SessionLocal() as session:
        await import_repairs(session, ROWS)
    async with SessionLocal() as session:
        result = await import_repairs(session, ROWS)

    assert (result.failures_created, result.repairs_created, result.prices_set) == (0, 0, 0)
    assert (await _count(Failure), await _count(Repair), await _count(RepairPrice)) == (2, 3, 3)


async def test_un_precio_distinto_agrega_historial(schema: None) -> None:
    async with SessionLocal() as session:
        await import_repairs(session, ROWS)
    async with SessionLocal() as session:
        result = await import_repairs(
            session, [*ROWS[:2], ("Falla B", "Reparación B1", Decimal("350"))]
        )

    assert result.prices_set == 1
    assert (await _precios())["Reparación B1"] == Decimal("350.00")
    assert await _count(RepairPrice) == 4


def test_lee_el_csv_y_redondea_a_centavos(tmp_path: Path) -> None:
    archivo = tmp_path / "reparaciones.csv"
    archivo.write_text(
        "falla,reparacion,precio\nFalla A,Reparación A1,53386.36363636364\n,,\n",
        encoding="utf-8",
    )

    assert read_csv(archivo) == [("Falla A", "Reparación A1", Decimal("53386.36"))]


@pytest.mark.parametrize("precio", ["1.234,50", "$100", "", "-5", "diez"])
async def test_precio_mal_escrito_se_rechaza_sin_cargar_nada(
    schema: None, tmp_path: Path, precio: str, capsys: pytest.CaptureFixture[str]
) -> None:
    archivo = tmp_path / "reparaciones.csv"
    archivo.write_text(
        f'falla,reparacion,precio\nFalla A,Reparación A1,100\nFalla A,Reparación A2,"{precio}"\n',
        encoding="utf-8",
    )

    assert main([str(archivo)]) == 1
    assert "Reparación A2" in capsys.readouterr().err
    assert await _count(Repair) == 0


# Sin comillas, la coma decimal o de miles parte el precio en dos columnas: se rechaza.
@pytest.mark.parametrize("fila", ["F1,R1,1.234,50", "F1,R1,1,234.50", "F1,R1,1234,50"])
def test_precio_partido_por_una_coma_se_rechaza(tmp_path: Path, fila: str) -> None:
    archivo = tmp_path / "reparaciones.csv"
    archivo.write_text(f"falla,reparacion,precio\n{fila}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Fila 2"):
        read_csv(archivo)


# La lista no repite reparaciones: si una aparece dos veces, se rechaza con las dos filas.
def test_reparacion_repetida_se_rechaza(tmp_path: Path) -> None:
    archivo = tmp_path / "reparaciones.csv"
    archivo.write_text(
        "falla,reparacion,precio\nF1,Cambio de X,100\nF2,cambio  de x,200\n", encoding="utf-8"
    )

    with pytest.raises(ValueError, match="filas 2 y 3"):
        read_csv(archivo)
