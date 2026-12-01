from collections.abc import AsyncGenerator, Sequence

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.security import create_access_token
from app.db.models.crew import Crew
from app.db.models.login_failure import LoginFailure
from app.db.models.refresh_token import RefreshToken
from app.db.models.user import User, UserRole
from app.db.session import SessionLocal, engine
from app.main import app
from tests.factories import make_user

# E01-09: cambiar el rol de un usuario desde la lista de Usuarios.

TABLES = [User.__table__, RefreshToken.__table__, LoginFailure.__table__, Crew.__table__]


@pytest.fixture
async def schema() -> AsyncGenerator[None, None]:
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.create_all, tables=TABLES)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(User.metadata.drop_all, tables=list(reversed(TABLES)))
        await conn.execute(text("DROP TYPE IF EXISTS user_role"))


async def _seed(rows: Sequence[object]) -> None:
    async with SessionLocal() as session:
        session.add_all(list(rows))
        await session.commit()


def _auth(user: User) -> dict[str, str]:
    token = create_access_token(subject=str(user.id), role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# Criterio 1: el rol nuevo vale enseguida, con el mismo token.
async def test_cambiar_rol_da_los_permisos_nuevos_enseguida(schema: None) -> None:
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin)
    tecnico = make_user(email="tecnico@ot-demo.com", role=UserRole.technician)
    await _seed([admin, tecnico])

    async with _client() as client:
        antes = await client.get("/admin/users", headers=_auth(tecnico))
        cambio = await client.patch(
            f"/admin/users/{tecnico.id}", json={"role": "owner"}, headers=_auth(admin)
        )
        despues = await client.get("/admin/users", headers=_auth(tecnico))

    assert antes.status_code == 403
    assert cambio.status_code == 200
    assert cambio.json()["role"] == "owner"
    assert cambio.json()["released_crew"] is None
    assert despues.status_code == 200


# Criterio 2: el celular de una escuadrilla deja de ser técnico y la escuadrilla se suelta.
async def test_dejar_de_ser_tecnico_suelta_la_escuadrilla(schema: None) -> None:
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin)
    tecnico = make_user(email="tecnico@ot-demo.com", role=UserRole.technician)
    await _seed([admin, tecnico])
    crew = Crew(name="Escuadrilla Norte", app_user_id=tecnico.id)
    await _seed([crew])

    async with _client() as client:
        cambio = await client.patch(
            f"/admin/users/{tecnico.id}", json={"role": "admin"}, headers=_auth(admin)
        )

    assert cambio.status_code == 200
    assert cambio.json()["released_crew"] == "Escuadrilla Norte"
    async with SessionLocal() as session:
        guardada = await session.get(Crew, crew.id)
        assert guardada is not None
        assert guardada.app_user_id is None


async def test_cambiar_solo_el_nombre_no_suelta_la_escuadrilla(schema: None) -> None:
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin)
    tecnico = make_user(email="tecnico@ot-demo.com", role=UserRole.technician)
    await _seed([admin, tecnico])
    crew = Crew(name="Escuadrilla Norte", app_user_id=tecnico.id)
    await _seed([crew])

    async with _client() as client:
        cambio = await client.patch(
            f"/admin/users/{tecnico.id}",
            json={"full_name": "Celular Norte", "role": "technician"},
            headers=_auth(admin),
        )

    assert cambio.status_code == 200
    assert cambio.json()["released_crew"] is None
    async with SessionLocal() as session:
        guardada = await session.get(Crew, crew.id)
        assert guardada is not None
        assert guardada.app_user_id == tecnico.id


# Criterio 3: nadie cambia su propio rol.
async def test_no_se_puede_cambiar_el_propio_rol(schema: None) -> None:
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin)
    otro = make_user(email="otro@ot-demo.com", role=UserRole.admin)
    await _seed([admin, otro])

    async with _client() as client:
        cambio = await client.patch(
            f"/admin/users/{admin.id}", json={"role": "technician"}, headers=_auth(admin)
        )

    assert cambio.status_code == 409
    assert cambio.json()["detail"]["code"] == "cannot_change_own_role"


# Criterio 4: siempre queda al menos un usuario de Administración activo.
async def test_no_se_puede_dejar_sin_administracion(schema: None) -> None:
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin)
    duenio = make_user(email="duenio@ot-demo.com", role=UserRole.owner)
    await _seed([admin, duenio])

    async with _client() as client:
        cambio = await client.patch(
            f"/admin/users/{admin.id}", json={"role": "owner"}, headers=_auth(duenio)
        )

    assert cambio.status_code == 409
    assert cambio.json()["detail"]["code"] == "last_admin"


async def test_con_otra_administracion_si_se_puede(schema: None) -> None:
    admin = make_user(email="admin@ot-demo.com", role=UserRole.admin)
    otro = make_user(email="otro@ot-demo.com", role=UserRole.admin)
    duenio = make_user(email="duenio@ot-demo.com", role=UserRole.owner)
    await _seed([admin, otro, duenio])

    async with _client() as client:
        cambio = await client.patch(
            f"/admin/users/{admin.id}", json={"role": "owner"}, headers=_auth(duenio)
        )

    assert cambio.status_code == 200


# Criterio 5: un técnico no cambia roles.
async def test_tecnico_no_puede_cambiar_roles(schema: None) -> None:
    tecnico = make_user(email="tecnico@ot-demo.com", role=UserRole.technician)
    otro = make_user(email="otro@ot-demo.com", role=UserRole.technician)
    await _seed([tecnico, otro])

    async with _client() as client:
        cambio = await client.patch(
            f"/admin/users/{otro.id}", json={"role": "admin"}, headers=_auth(tecnico)
        )

    assert cambio.status_code == 403
