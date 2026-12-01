import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep, require_role
from app.api.schemas.user import PasswordResetOut, UserAdminOut, UserCreate, UserUpdate
from app.db.models.user import User, UserRole
from app.services import login_guard
from app.services import users as users_service

router = APIRouter(prefix="/admin/users", tags=["usuarios"])

# Solo administración y dirección gestionan usuarios (ver roles-permisos.md).
AdminOrOwner = Annotated[User, Depends(require_role(UserRole.admin, UserRole.owner))]


@router.post("", response_model=UserAdminOut, status_code=status.HTTP_201_CREATED)
async def create_user(payload: UserCreate, session: SessionDep, _: AdminOrOwner) -> User:
    try:
        return await users_service.create_user(session, payload)
    except users_service.EmailAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "email_already_exists",
                "message": "Ya existe un usuario con ese correo.",
            },
        ) from None


@router.get("", response_model=list[UserAdminOut])
async def list_users(session: SessionDep, _: AdminOrOwner) -> list[UserAdminOut]:
    return [await _with_lock(session, user) for user in await users_service.list_users(session)]


# Antes de /{user_id}: si no, "deactivated" se toma como un id.
@router.get("/deactivated", response_model=list[UserAdminOut])
async def list_deactivated_users(session: SessionDep, _: AdminOrOwner) -> list[UserAdminOut]:
    """Los dados de baja, para poder reactivarlos (E01-08)."""
    users = await users_service.list_deactivated_users(session)
    return [UserAdminOut.model_validate(user) for user in users]


@router.post("/{user_id}/reactivate", response_model=UserAdminOut)
async def reactivate_user(user_id: uuid.UUID, session: SessionDep, _: AdminOrOwner) -> UserAdminOut:
    try:
        user = await users_service.reactivate_user(session, user_id)
    except users_service.UserNotFoundError:
        raise _not_found() from None
    return await _with_lock(session, user)


@router.post("/{user_id}/unlock", response_model=UserAdminOut)
async def unlock_user(user_id: uuid.UUID, session: SessionDep, _: AdminOrOwner) -> UserAdminOut:
    """Levanta el bloqueo por intentos fallidos (E01-06, criterio 3)."""
    try:
        user = await users_service.get_user(session, user_id)
    except users_service.UserNotFoundError:
        raise _not_found() from None
    await login_guard.unlock(session, user)
    return await _with_lock(session, user)


async def _with_lock(session: AsyncSession, user: User) -> UserAdminOut:
    out = UserAdminOut.model_validate(user)
    out.locked_until = await login_guard.locked_until(session, user.email)
    return out


@router.get("/{user_id}", response_model=UserAdminOut)
async def get_user(user_id: uuid.UUID, session: SessionDep, _: AdminOrOwner) -> User:
    try:
        return await users_service.get_user(session, user_id)
    except users_service.UserNotFoundError:
        raise _not_found() from None


@router.patch("/{user_id}", response_model=UserAdminOut)
async def update_user(
    user_id: uuid.UUID, payload: UserUpdate, session: SessionDep, actor: AdminOrOwner
) -> UserAdminOut:
    try:
        user, released_crew = await users_service.update_user(session, user_id, payload, actor)
    except users_service.UserNotFoundError:
        raise _not_found() from None
    except users_service.OwnRoleChangeError:
        raise _conflict("cannot_change_own_role", "No podés cambiar tu propio rol.") from None
    except users_service.LastAdminError:
        raise _conflict(
            "last_admin", "Tiene que quedar al menos un usuario de Administración."
        ) from None
    out = await _with_lock(session, user)
    out.released_crew = released_crew
    return out


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_user(user_id: uuid.UUID, session: SessionDep, _: AdminOrOwner) -> None:
    try:
        await users_service.deactivate_user(session, user_id)
    except users_service.UserNotFoundError:
        raise _not_found() from None


@router.post("/{user_id}/password-reset", response_model=PasswordResetOut)
async def reset_password(
    user_id: uuid.UUID, session: SessionDep, actor: AdminOrOwner, response: Response
) -> PasswordResetOut:
    try:
        temporary = await users_service.reset_password(session, user_id, actor)
    except users_service.UserNotFoundError:
        raise _not_found() from None
    # La temporal se muestra una sola vez: que ningún intermediario la guarde.
    response.headers["Cache-Control"] = "no-store"
    return PasswordResetOut(temporary_password=temporary)


def _conflict(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail={"code": code, "message": message}
    )


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "user_not_found", "message": "No se encontró el usuario."},
    )
