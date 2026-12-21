import asyncio
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import TEST_DATABASE_URL

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Criterio 2: alembic upgrade head crea el esquema inicial sin errores y
# alembic downgrade base lo deshace.


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return cfg


def _reset_database() -> None:
    """Deja ot_test sin esquema ni control de versiones, para aislar el test."""

    async def reset() -> None:
        engine = create_async_engine(TEST_DATABASE_URL)
        async with engine.begin() as conn:
            # La crea el conftest para la auditoría (E12-01); acá la crean las migraciones.
            await conn.execute(text("DROP TABLE IF EXISTS audit_event CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS work_order_cancellation CASCADE"))
            await conn.execute(text("DROP TYPE IF EXISTS cancel_reason"))
            await conn.execute(text("DROP TABLE IF EXISTS work_order_closure_task CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS work_order_closure_technician CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS work_order_closure CASCADE"))
            await conn.execute(text("DROP TYPE IF EXISTS closure_outcome"))
            await conn.execute(text("DROP TYPE IF EXISTS equipment_condition"))
            await conn.execute(text("DROP TYPE IF EXISTS not_done_reason"))
            await conn.execute(text("DROP TABLE IF EXISTS field_technician CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS crew CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS work_order_assignment CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS work_order_event CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS work_order CASCADE"))
            await conn.execute(text("DROP SEQUENCE IF EXISTS work_order_number_seq"))
            await conn.execute(text("DROP TYPE IF EXISTS order_status"))
            await conn.execute(text("DROP TYPE IF EXISTS order_kind"))
            await conn.execute(text("DROP TYPE IF EXISTS order_source"))
            await conn.execute(text("DROP TYPE IF EXISTS order_channel"))
            await conn.execute(text("DROP TABLE IF EXISTS equipment CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS client_contact CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS client_site CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS client CASCADE"))
            await conn.execute(text("DROP TYPE IF EXISTS client_segment"))
            await conn.execute(text("DROP TYPE IF EXISTS tax_condition"))
            await conn.execute(text("DROP TABLE IF EXISTS repair CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS failure CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS equipment_type CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS task CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS work_type CASCADE"))
            await conn.execute(text("DROP TABLE IF EXISTS app_user CASCADE"))
            await conn.execute(text("DROP TYPE IF EXISTS user_role"))
            await conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        await engine.dispose()

    asyncio.run(reset())


def _current_revision() -> str | None:
    async def query() -> str | None:
        engine = create_async_engine(TEST_DATABASE_URL)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text("SELECT version_num FROM alembic_version"))
                row = result.first()
                return row[0] if row else None
        except Exception:
            return None
        finally:
            await engine.dispose()

    return asyncio.run(query())


def _execute(*statements: str) -> None:
    async def run() -> None:
        engine = create_async_engine(TEST_DATABASE_URL)
        try:
            async with engine.begin() as conn:
                for statement in statements:
                    await conn.execute(text(statement))
        finally:
            await engine.dispose()

    asyncio.run(run())


def _names(query_sql: str) -> list[str]:
    async def query() -> list[str]:
        engine = create_async_engine(TEST_DATABASE_URL)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(query_sql))
                return sorted(row[0] for row in result)
        finally:
            await engine.dispose()

    return asyncio.run(query())


def test_migrations_upgrade_and_downgrade_are_reversible() -> None:
    cfg = _alembic_config()
    _reset_database()

    head = ScriptDirectory.from_config(cfg).get_current_head()

    command.upgrade(cfg, "head")
    assert _current_revision() == head

    command.downgrade(cfg, "base")
    assert _current_revision() is None


# E02-01, criterio 9: una base recién migrada trae los seis tipos de trabajo iniciales.
def test_migracion_carga_los_tipos_de_trabajo_iniciales() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    try:
        assert _names("SELECT name FROM work_type WHERE is_active") == [
            "Devolución",
            "Instalación",
            "Relevamiento",
            "Reparación",
            "Retiro",
            "Service",
        ]
    finally:
        command.downgrade(cfg, "base")


# E02-02, criterio 6: una base recién migrada trae los seis tipos de equipo iniciales.
def test_migracion_carga_los_tipos_de_equipo_iniciales() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    try:
        assert _names("SELECT name FROM equipment_type WHERE is_active") == [
            "Aire acondicionado",
            "Cámara de frío",
            "Freezer",
            "Heladera comercial",
            "Heladera familiar",
            "Otros",
        ]
    finally:
        command.downgrade(cfg, "base")


# E02-03, criterio 9: una base recién migrada trae las 3 fallas genéricas del cliente.
def test_migracion_carga_las_fallas_iniciales() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    try:
        assert _names("SELECT name FROM failure WHERE is_active AND equipment_type_id IS NULL") == [
            "Falla del sistema de gas",
            "Falla eléctrica o mecánica",
            "Revisión y limpieza",
        ]
        assert _names("SELECT name FROM failure WHERE equipment_type_id IS NOT NULL") == []
    finally:
        command.downgrade(cfg, "base")


# E02-04, criterio 9: una base recién migrada trae las reparaciones del cliente, cada una con
# su falla y su tipo (o genérica); las de varios tipos, una vez por tipo; sin "Otros".
REPAIR_SCOPES_SQL = """
    SELECT r.name || ' | ' || f.name || ' | ' || coalesce(t.name, 'genérica')
    FROM repair r
    JOIN failure f ON f.id = r.failure_id
    LEFT JOIN equipment_type t ON t.id = r.equipment_type_id
    WHERE r.is_active
"""


def test_migracion_carga_las_reparaciones_iniciales() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    try:
        filas = _names(REPAIR_SCOPES_SQL)
        assert len(filas) == 48
        assert len({fila.split(" | ")[0] for fila in filas}) == 36
        assert not any(fila.startswith("Otros") for fila in filas)
        gas = "Falla del sistema de gas"
        assert f"Cambio de válvula inversora | {gas} | Aire acondicionado" in filas
        assert [f for f in filas if f.startswith("Cambio de capilar")] == [
            f"Cambio de capilar | {gas} | Cámara de frío",
            f"Cambio de capilar | {gas} | Freezer",
            f"Cambio de capilar | {gas} | Heladera comercial",
            f"Cambio de capilar | {gas} | Heladera familiar",
        ]
        assert "Cambio de capacitor | Falla eléctrica o mecánica | genérica" in filas
        assert "Limpieza de difusores | Revisión y limpieza | Aire acondicionado" in filas
    finally:
        command.downgrade(cfg, "base")


def test_downgrade_de_los_datos_iniciales_deja_los_catalogos_vacios() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    # Hasta antes de la carga inicial, aunque después se sumen migraciones.
    command.downgrade(cfg, "154f870b70dc")
    try:
        assert _names("SELECT name FROM repair") == []
        assert _names("SELECT name FROM failure") == []
    finally:
        command.downgrade(cfg, "base")


# E03-01: el downgrade de clientes también borra sus tipos enum, para poder volver a subir.
def test_downgrade_de_clientes_borra_sus_tipos() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "7a8a9559f9b4")
    try:
        assert (
            _names(
                "SELECT typname FROM pg_type WHERE typname IN ('client_segment', 'tax_condition')"
            )
            == []
        )
    finally:
        command.downgrade(cfg, "base")


# E03-02: la migración crea client_site y client_contact.client_site_id; el downgrade los quita.
def test_migracion_de_domicilios_es_reversible() -> None:
    cfg = _alembic_config()
    _reset_database()

    columnas = (
        "SELECT table_name || '.' || column_name FROM information_schema.columns "
        "WHERE (table_name = 'client_site' AND column_name = 'address') "
        "OR (table_name = 'client_contact' AND column_name = 'client_site_id')"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(columnas) == ["client_contact.client_site_id", "client_site.address"]
        command.downgrade(cfg, "db29fc2db829")
        assert _names(columnas) == []
    finally:
        command.downgrade(cfg, "base")


# E03-03: la migración crea equipment y carga el prefijo de código de los seis tipos iniciales.
def test_migracion_de_equipos_carga_los_prefijos() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    try:
        assert _names("SELECT name || ' ' || code_prefix FROM equipment_type") == [
            "Aire acondicionado EA",
            "Cámara de frío EC",
            "Freezer EF",
            "Heladera comercial EH",
            "Heladera familiar EH",
            "Otros EO",
        ]
        assert _names("SELECT tablename FROM pg_tables WHERE tablename = 'equipment'") == [
            "equipment"
        ]
        command.downgrade(cfg, "fab1063f3189")
        assert _names("SELECT tablename FROM pg_tables WHERE tablename = 'equipment'") == []
        assert (
            _names(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'equipment_type' AND column_name = 'code_prefix'"
            )
            == []
        )
    finally:
        command.downgrade(cfg, "base")


# E04-01: la migración crea las órdenes, sus eventos, la secuencia y los enums; el downgrade
# los quita para poder volver a subir.
def test_migracion_de_ordenes_es_reversible() -> None:
    cfg = _alembic_config()
    _reset_database()

    objetos = (
        "SELECT tablename FROM pg_tables WHERE tablename IN ('work_order', 'work_order_event') "
        "UNION ALL SELECT sequencename FROM pg_sequences "
        "WHERE sequencename = 'work_order_number_seq' "
        "UNION ALL SELECT typname FROM pg_type "
        "WHERE typname IN ('order_status', 'order_kind', 'order_source')"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(objetos) == [
            "order_kind",
            "order_source",
            "order_status",
            "work_order",
            "work_order_event",
            "work_order_number_seq",
        ]
        command.downgrade(cfg, "2ecd8961c92f")
        assert _names(objetos) == []
    finally:
        command.downgrade(cfg, "base")


# E04-02: canal y solicitante en work_order; el downgrade los quita junto con el enum.
def test_migracion_de_canal_y_solicitante_es_reversible() -> None:
    cfg = _alembic_config()
    _reset_database()

    objetos = (
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'work_order' "
        "AND column_name IN ('channel', 'requester_name', 'requester_area') "
        "UNION ALL SELECT typname FROM pg_type WHERE typname = 'order_channel'"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(objetos) == ["channel", "order_channel", "requester_area", "requester_name"]
        command.downgrade(cfg, "9ded0ea86f52")
        assert _names(objetos) == []
    finally:
        command.downgrade(cfg, "base")


# E04-03: asignaciones y requires_approval; el downgrade los quita.
def test_migracion_de_asignaciones_es_reversible() -> None:
    cfg = _alembic_config()
    _reset_database()

    objetos = (
        "SELECT tablename FROM pg_tables WHERE tablename = 'work_order_assignment' "
        "UNION ALL SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'work_order' AND column_name = 'requires_approval'"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(objetos) == ["requires_approval", "work_order_assignment"]
        command.downgrade(cfg, "b4e1c7a20d93")
        assert _names(objetos) == []
    finally:
        command.downgrade(cfg, "base")


# E02-09: escuadrillas y técnicos; el downgrade los quita.
def test_migracion_de_escuadrillas_es_reversible() -> None:
    cfg = _alembic_config()
    _reset_database()

    tablas = "SELECT tablename FROM pg_tables WHERE tablename IN ('crew', 'field_technician')"
    command.upgrade(cfg, "head")
    try:
        assert _names(tablas) == ["crew", "field_technician"]
        command.downgrade(cfg, "c7d2f4e81a56")
        assert _names(tablas) == []
    finally:
        command.downgrade(cfg, "base")


# E04-03 (D-013): la asignación pasa de técnico a escuadrilla y vuelve; con asignaciones
# cargadas la migración se niega a correr en lugar de borrarlas.
def test_migracion_de_asignacion_a_escuadrilla() -> None:
    cfg = _alembic_config()
    _reset_database()

    columnas = (
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'work_order_assignment' "
        "AND column_name IN ('technician_id', 'crew_id')"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(columnas) == ["crew_id"]
        command.downgrade(cfg, "d3a9b6e2f417")
        assert _names(columnas) == ["technician_id"]
    finally:
        command.downgrade(cfg, "base")


def test_migracion_a_escuadrilla_no_corre_con_asignaciones() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "d3a9b6e2f417")
    try:
        _execute(
            "INSERT INTO app_user (id, email, full_name, role, password_hash, is_active) "
            "VALUES ('00000000-0000-0000-0000-000000000001', 't@ot-demo.com', 'T', "
            "'technician', 'x', true)",
            "INSERT INTO client (id, number, name, segment) "
            "VALUES ('00000000-0000-0000-0000-000000000002', '1', 'C', 'unclassified')",
            "INSERT INTO client_site (id, client_id, address, is_active) "
            "VALUES ('00000000-0000-0000-0000-000000000003', "
            "'00000000-0000-0000-0000-000000000002', 'Calle 1', true)",
            "INSERT INTO work_order (id, kind, source, status, client_id, client_site_id, "
            "work_type_id) SELECT '00000000-0000-0000-0000-000000000004', 'on_site', "
            "'manual', 'assigned', '00000000-0000-0000-0000-000000000002', "
            "'00000000-0000-0000-0000-000000000003', id FROM work_type LIMIT 1",
            "INSERT INTO work_order_assignment (id, work_order_id, technician_id, "
            "scheduled_for) VALUES ('00000000-0000-0000-0000-000000000005', "
            "'00000000-0000-0000-0000-000000000004', "
            "'00000000-0000-0000-0000-000000000001', '2099-01-01')",
        )
        with pytest.raises(RuntimeError, match="no se pueden convertir"):
            command.upgrade(cfg, "head")
        assert _current_revision() == "d3a9b6e2f417"
        assert _names("SELECT id::text FROM work_order_assignment") == [
            "00000000-0000-0000-0000-000000000005"
        ]
    finally:
        # El downgrade de c7d2f4e81a56 quita la tabla con sus filas.
        command.downgrade(cfg, "base")


# E02-10, criterio 3: la migración marca Reparación y Service; el downgrade quita la columna.
# Después el cliente pidió que Service no la pida (2026-10-28): otra migración la desmarca.
def test_migracion_marca_los_tipos_que_piden_falla_y_reparacion() -> None:
    cfg = _alembic_config()
    _reset_database()

    columna = (
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'work_type' AND column_name = 'requires_failure_repair'"
    )
    marcados = "SELECT name FROM work_type WHERE requires_failure_repair"
    command.upgrade(cfg, "head")
    try:
        assert _names(marcados) == ["Reparación"]
        command.downgrade(cfg, "f4b8d2a6c731")
        assert _names(marcados) == ["Reparación", "Service"]
        command.downgrade(cfg, "e5b8c1d4a903")
        assert _names(columna) == []
    finally:
        command.downgrade(cfg, "base")


# E05-04, E05-08 y E05-12: tablas y enums del cierre; el downgrade los quita.
def test_migracion_del_cierre_es_reversible() -> None:
    cfg = _alembic_config()
    _reset_database()

    objetos = (
        "SELECT tablename FROM pg_tables WHERE tablename LIKE 'work_order_closure%' "
        "UNION ALL SELECT typname FROM pg_type "
        "WHERE typname IN ('closure_outcome', 'equipment_condition', 'not_done_reason')"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(objetos) == [
            "closure_outcome",
            "equipment_condition",
            "not_done_reason",
            "work_order_closure",
            "work_order_closure_check",
            "work_order_closure_photo",
            "work_order_closure_repair",
            "work_order_closure_task",
            "work_order_closure_technician",
        ]
        command.downgrade(cfg, "a1f3c5e7b902")
        assert _names(objetos) == []
    finally:
        command.downgrade(cfg, "base")


def test_migraciones_de_archivos_y_fotos_son_reversibles() -> None:
    """E00-09 y E05-06: stored_file y las fotos del cierre se crean y se deshacen."""
    cfg = _alembic_config()
    _reset_database()

    tablas = (
        "SELECT tablename FROM pg_tables "
        "WHERE tablename IN ('stored_file', 'work_order_closure_photo')"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(tablas) == ["stored_file", "work_order_closure_photo"]
        command.downgrade(cfg, "e2a7c9d4f816")
        assert _names(tablas) == ["stored_file"]
        command.downgrade(cfg, "d9f1b3a7c520")
        assert _names(tablas) == []
    finally:
        command.downgrade(cfg, "base")


def test_migracion_de_la_firma_es_reversible() -> None:
    """E05-07: la tabla de firmas, el motivo sin firma y sus enums se crean y se deshacen."""
    cfg = _alembic_config()
    _reset_database()

    objetos = (
        "SELECT tablename FROM pg_tables WHERE tablename = 'signature' "
        "UNION ALL SELECT typname FROM pg_type "
        "WHERE typname IN ('no_signature_reason', 'signature_purpose') "
        "UNION ALL SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'work_order_closure' AND column_name LIKE 'no_signature%'"
    )
    command.upgrade(cfg, "head")
    try:
        assert _names(objetos) == [
            "no_signature_reason",
            "no_signature_reason",
            "no_signature_text",
            "signature",
            "signature_purpose",
        ]
        command.downgrade(cfg, "c5e9a3d7b214")
        assert _names(objetos) == []
    finally:
        command.downgrade(cfg, "base")


# E02-05 y E02-06: materiales con nombre único sin mayúsculas y precios nunca negativos.
def test_migracion_crea_materiales_y_precios() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    try:
        assert _names(
            "SELECT tablename FROM pg_tables WHERE tablename IN ('part', 'part_price')"
        ) == ["part", "part_price"]
        _execute(
            "INSERT INTO part (id, name, unit, is_active) "
            "VALUES (gen_random_uuid(), 'Gas', 'kg', true)"
        )
        with pytest.raises(Exception, match="uq_part_name"):
            _execute(
                "INSERT INTO part (id, name, unit, is_active) "
                "VALUES (gen_random_uuid(), 'GAS', 'kg', true)"
            )
        with pytest.raises(Exception, match="ck_part_price_list_price"):
            _execute(
                "INSERT INTO part_price (id, part_id, list_price) "
                "SELECT gen_random_uuid(), id, -1 FROM part"
            )
    finally:
        command.downgrade(cfg, "base")


# E05-05: materiales usados en la orden. Material de la lista u "Otro", nunca los dos;
# cantidad mayor que cero; el evento materials_changed es válido.
def test_migracion_crea_materiales_usados() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "head")
    try:
        assert _names("SELECT tablename FROM pg_tables WHERE tablename = 'part_usage'") == [
            "part_usage"
        ]
        assert _names(
            "SELECT conname FROM pg_constraint WHERE conname IN "
            "('ck_part_usage_part_or_other', 'ck_part_usage_quantity')"
        ) == ["ck_part_usage_part_or_other", "ck_part_usage_quantity"]
        check = _names(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'ck_work_order_event_type'"
        )
        assert "materials_changed" in check[0]
    finally:
        command.downgrade(cfg, "base")


# E07-01, E07-06 y E07-08: el checklist con sus pasos iniciales; las órdenes de
# mantenimiento abiertas reciben la copia; el downgrade quita tablas y enum.
def test_migracion_del_checklist_de_mantenimiento() -> None:
    cfg = _alembic_config()
    _reset_database()

    objetos = (
        "SELECT tablename FROM pg_tables WHERE tablename IN "
        "('maintenance_check_step', 'work_order_check_item', 'work_order_closure_check') "
        "UNION ALL SELECT typname FROM pg_type WHERE typname = 'check_result'"
    )
    command.upgrade(cfg, "451cd042f251")
    try:
        datos = (
            "INSERT INTO client (id, number, name, segment) "
            "VALUES (gen_random_uuid(), '1', 'Ficticio', 'unclassified');"
            "INSERT INTO client_site (id, client_id, address, is_active) "
            "SELECT gen_random_uuid(), id, 'Calle 1', true FROM client;"
            "INSERT INTO equipment (id, client_site_id, equipment_type_id, internal_code, "
            "location_note) SELECT gen_random_uuid(), s.id, t.id, 'EA1', 'Sala' "
            "FROM client_site s, (SELECT id FROM equipment_type LIMIT 1) t;"
            "INSERT INTO maintenance_plan (id, equipment_id, work_type_id, every_months, "
            "next_due_on) SELECT gen_random_uuid(), e.id, w.id, 3, current_date "
            "FROM equipment e, (SELECT id FROM work_type LIMIT 1) w;"
            "INSERT INTO work_order (id, kind, source, status, client_id, client_site_id, "
            "work_type_id, maintenance_plan_id, maintenance_due_on) "
            "SELECT gen_random_uuid(), 'on_site', 'maintenance', 'pending', s.client_id, s.id, "
            "p.work_type_id, p.id, current_date FROM client_site s, maintenance_plan p"
        )
        _execute(*datos.split(";"))
        command.upgrade(cfg, "a968d70ec211")
        assert len(_names(objetos)) == 4
        assert len(_names("SELECT name FROM maintenance_check_step WHERE is_active")) == 6
        assert len(_names("SELECT name FROM work_order_check_item")) == 6
        command.downgrade(cfg, "451cd042f251")
        assert _names(objetos) == []
    finally:
        command.downgrade(cfg, "base")


# E07-10: los planes de 12 meses pasan a anual, el checklist que había queda preventivo y el
# anual arranca con una copia de sus pasos activos; la orden guarda el tipo de su plan.
def test_migracion_de_mantenimiento_preventivo_y_anual() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "d6a8c0e2f435")
    try:
        datos = (
            "INSERT INTO client (id, number, name, segment) "
            "VALUES (gen_random_uuid(), '1', 'Ficticio', 'unclassified');"
            "INSERT INTO client_site (id, client_id, address, is_active) "
            "SELECT gen_random_uuid(), id, 'Calle 1', true FROM client;"
            "INSERT INTO equipment (id, client_site_id, equipment_type_id, internal_code, "
            "location_note) SELECT gen_random_uuid(), s.id, t.id, c.code, 'Sala' "
            "FROM client_site s, (SELECT id FROM equipment_type LIMIT 1) t, "
            "(VALUES ('EA1'), ('EA2')) c(code);"
            "INSERT INTO maintenance_plan (id, equipment_id, work_type_id, every_months, "
            "next_due_on) SELECT gen_random_uuid(), e.id, w.id, "
            "CASE e.internal_code WHEN 'EA1' THEN 12 ELSE 3 END, current_date "
            "FROM equipment e, (SELECT id FROM work_type LIMIT 1) w;"
            "INSERT INTO work_order (id, kind, source, status, client_id, client_site_id, "
            "work_type_id, maintenance_plan_id, maintenance_due_on) "
            "SELECT gen_random_uuid(), 'on_site', 'maintenance', 'pending', s.client_id, s.id, "
            "p.work_type_id, p.id, current_date FROM client_site s, maintenance_plan p;"
            "UPDATE maintenance_check_step SET is_active = false "
            "WHERE name = 'Prueba de funcionamiento'"
        )
        _execute(*datos.split(";"))
        command.upgrade(cfg, "61bf3bd380c4")
        assert _names(
            "SELECT p.every_months || ' ' || p.kind FROM maintenance_plan p ORDER BY 1"
        ) == ["12 annual", "3 preventive"]
        assert _names(
            "SELECT p.kind || ' ' || o.maintenance_kind FROM work_order o "
            "JOIN maintenance_plan p ON p.id = o.maintenance_plan_id ORDER BY 1"
        ) == ["annual annual", "preventive preventive"]
        assert len(_names("SELECT name FROM maintenance_check_step WHERE kind = 'preventive'")) == 6
        anuales = _names(
            "SELECT name FROM maintenance_check_step WHERE kind = 'annual' ORDER BY position"
        )
        assert len(anuales) == 5
        assert "Prueba de funcionamiento" not in anuales
        command.downgrade(cfg, "d6a8c0e2f435")
        assert len(_names("SELECT name FROM maintenance_check_step")) == 6
        assert _names("SELECT typname FROM pg_type WHERE typname = 'maintenance_kind'") == []
    finally:
        command.downgrade(cfg, "base")


# E07-11: el tipo pasa a la tabla de plantillas (preventivo a PREV_MENSUAL, anual a
# PREV_ANUAL), las órdenes guardan el nombre del tipo y conservan su checklist y sus
# respuestas; se cargan los checklists reales y los genéricos quedan inactivos.
def test_migracion_de_plantillas_de_mantenimiento() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "61bf3bd380c4")
    try:
        datos = (
            "INSERT INTO app_user (id, email, full_name, role, password_hash, is_active) "
            "VALUES (gen_random_uuid(), 'cel@ot-demo.com', 'Cel', 'technician', 'x', true);"
            "INSERT INTO client (id, number, name, segment) "
            "VALUES (gen_random_uuid(), '1', 'Ficticio', 'unclassified');"
            "INSERT INTO client_site (id, client_id, address, is_active) "
            "SELECT gen_random_uuid(), id, 'Calle 1', true FROM client;"
            "INSERT INTO equipment (id, client_site_id, equipment_type_id, internal_code, "
            "location_note) SELECT gen_random_uuid(), s.id, t.id, c.code, 'Sala' "
            "FROM client_site s, (SELECT id FROM equipment_type LIMIT 1) t, "
            "(VALUES ('EA1'), ('EA2')) c(code);"
            "INSERT INTO maintenance_plan (id, equipment_id, work_type_id, every_months, "
            "next_due_on, kind) SELECT gen_random_uuid(), e.id, w.id, "
            "CASE e.internal_code WHEN 'EA1' THEN 12 ELSE 1 END, current_date, "
            "CASE e.internal_code WHEN 'EA1' THEN 'annual'::maintenance_kind "
            "ELSE 'preventive'::maintenance_kind END "
            "FROM equipment e, (SELECT id FROM work_type LIMIT 1) w;"
            "INSERT INTO work_order (id, kind, source, status, client_id, client_site_id, "
            "equipment_id, work_type_id, maintenance_plan_id, maintenance_due_on, "
            "maintenance_kind) SELECT gen_random_uuid(), 'on_site', 'maintenance', 'done', "
            "s.client_id, s.id, p.equipment_id, p.work_type_id, p.id, current_date, p.kind "
            "FROM client_site s, maintenance_plan p;"
            # La orden preventiva, cerrada con el checklist genérico de antes.
            "INSERT INTO work_order_check_item (id, work_order_id, step_id, position, name) "
            "SELECT gen_random_uuid(), o.id, st.id, st.position, st.name "
            "FROM work_order o, maintenance_check_step st "
            "WHERE o.maintenance_kind = 'preventive' AND st.kind = 'preventive' "
            "AND st.is_active;"
            "INSERT INTO work_order_closure (id, work_order_id, closed_by, outcome, "
            "idempotency_key) SELECT gen_random_uuid(), o.id, u.id, 'done', gen_random_uuid() "
            "FROM work_order o, app_user u WHERE o.maintenance_kind = 'preventive';"
            "INSERT INTO work_order_closure_check (closure_id, check_item_id, result, "
            "observation, requires_repair) SELECT c.id, i.id, "
            "CASE i.position WHEN 1 THEN 'not_ok'::check_result ELSE 'ok'::check_result END, "
            "CASE i.position WHEN 1 THEN 'Bandeja tapada' END, false "
            "FROM work_order_closure c JOIN work_order_check_item i "
            "ON i.work_order_id = c.work_order_id"
        )
        _execute(*datos.split(";"))
        viejos = _names("SELECT name FROM work_order_check_item")
        respuestas = (
            "SELECT i.name || ' ' || k.result || ' ' || coalesce(k.observation, '-') "
            "FROM work_order_closure_check k JOIN work_order_check_item i "
            "ON i.id = k.check_item_id"
        )
        antes = _names(respuestas)
        assert len(antes) == 6

        command.upgrade(cfg, "da6ba63b60d3")

        assert _names("SELECT code || ' ' || name FROM maintenance_template") == [
            "PREV_ANUAL Mantenimiento preventivo anual",
            "PREV_MENSUAL Mantenimiento preventivo mensual",
        ]
        assert _names(
            "SELECT p.every_months || ' ' || t.code FROM maintenance_plan p "
            "JOIN maintenance_template t ON t.id = p.template_id"
        ) == ["1 PREV_MENSUAL", "12 PREV_ANUAL"]
        assert _names(
            "SELECT t.code || ' ' || o.maintenance_template_name FROM work_order o "
            "JOIN maintenance_template t ON t.id = o.maintenance_template_id"
        ) == [
            "PREV_ANUAL Mantenimiento preventivo anual",
            "PREV_MENSUAL Mantenimiento preventivo mensual",
        ]
        # La orden vieja conserva su checklist y sus respuestas tal cual.
        assert _names("SELECT name FROM work_order_check_item") == viejos
        assert _names(respuestas) == antes
        activos = (
            "SELECT s.position || ' ' || s.name FROM maintenance_check_step s "
            "JOIN maintenance_template t ON t.id = s.template_id "
            "WHERE s.is_active AND t.code = '{}'"
        )
        mensual = _names(activos.format("PREV_MENSUAL"))
        assert len(mensual) == 5
        assert "0 Limpieza de filtros" in mensual
        anual = _names(activos.format("PREV_ANUAL"))
        assert len(anual) == 13
        assert "12 Control de aspas y turbina" in anual
        assert "Revisión del drenaje" not in _names(
            "SELECT name FROM maintenance_check_step WHERE is_active"
        )
        assert _names("SELECT unnest(enum_range(NULL::check_result))::text") == [
            "not_applicable",
            "not_ok",
            "ok",
        ]

        command.downgrade(cfg, "61bf3bd380c4")
        assert _names("SELECT p.every_months || ' ' || p.kind FROM maintenance_plan p") == [
            "1 preventive",
            "12 annual",
        ]
        assert _names("SELECT maintenance_kind::text FROM work_order") == ["annual", "preventive"]
        assert _names(respuestas) == antes
        assert (
            _names("SELECT tablename FROM pg_tables WHERE tablename = 'maintenance_template'") == []
        )

        # Con una respuesta "No aplica", el downgrade no puede volver atrás.
        command.upgrade(cfg, "da6ba63b60d3")
        _execute(
            "UPDATE work_order_closure_check SET result = 'not_applicable' "
            "WHERE observation IS NULL AND check_item_id IN "
            "(SELECT id FROM work_order_check_item WHERE position = 0)"
        )
        with pytest.raises(RuntimeError, match="No aplica"):
            command.downgrade(cfg, "61bf3bd380c4")
        _execute(
            "UPDATE work_order_closure_check SET result = 'ok' WHERE result = 'not_applicable'"
        )
    finally:
        command.downgrade(cfg, "base")


# E05-16: la reparación de cada cierre pasa a la tabla de reparaciones del cierre; el
# downgrade la devuelve a work_order_closure.repair_id.
def test_migracion_de_varias_reparaciones_por_cierre() -> None:
    cfg = _alembic_config()
    _reset_database()

    command.upgrade(cfg, "b4e6d8f0a213")
    try:
        _execute(
            "INSERT INTO app_user (id, email, full_name, role, password_hash, is_active) "
            "VALUES ('00000000-0000-0000-0000-000000000001', 't@ot-demo.com', 'T', "
            "'technician', 'x', true)",
            "INSERT INTO client (id, number, name, segment) "
            "VALUES ('00000000-0000-0000-0000-000000000002', '1', 'C', 'unclassified')",
            "INSERT INTO client_site (id, client_id, address, is_active) "
            "VALUES ('00000000-0000-0000-0000-000000000003', "
            "'00000000-0000-0000-0000-000000000002', 'Calle 1', true)",
            "INSERT INTO work_order (id, kind, source, status, client_id, client_site_id, "
            "work_type_id) SELECT '00000000-0000-0000-0000-000000000004', 'on_site', "
            "'manual', 'done', '00000000-0000-0000-0000-000000000002', "
            "'00000000-0000-0000-0000-000000000003', id FROM work_type LIMIT 1",
            "INSERT INTO work_order_closure (id, work_order_id, closed_by, outcome, repair_id, "
            "idempotency_key) SELECT '00000000-0000-0000-0000-000000000005', "
            "'00000000-0000-0000-0000-000000000004', '00000000-0000-0000-0000-000000000001', "
            "'done', id, '00000000-0000-0000-0000-000000000006' FROM repair "
            "WHERE name = 'Cambio de capacitor'",
            # Un cierre borrado no pasa: después se suman reparaciones al cobrar (E04-16).
            "INSERT INTO work_order_closure (id, work_order_id, closed_by, outcome, repair_id, "
            "idempotency_key, deleted_at) SELECT '00000000-0000-0000-0000-000000000007', "
            "'00000000-0000-0000-0000-000000000004', '00000000-0000-0000-0000-000000000001', "
            "'done', id, '00000000-0000-0000-0000-000000000008', now() FROM repair "
            "WHERE name = 'Cambio de compresor'",
        )
        command.upgrade(cfg, "head")
        assert _names(
            "SELECT r.name FROM work_order_closure_repair cr JOIN repair r ON r.id = cr.repair_id"
        ) == ["Cambio de capacitor"]
        assert (
            _names(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'work_order_closure' AND column_name = 'repair_id'"
            )
            == []
        )

        command.downgrade(cfg, "b4e6d8f0a213")
        assert _names(
            "SELECT r.name FROM work_order_closure c JOIN repair r ON r.id = c.repair_id"
        ) == ["Cambio de capacitor"]
    finally:
        command.downgrade(cfg, "base")
