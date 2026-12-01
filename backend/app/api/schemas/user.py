import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.db.models.user import UserRole


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    role: UserRole
    password: str = Field(min_length=8, max_length=128)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    role: UserRole | None = None


class UserAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    must_change_password: bool
    # Bloqueada por intentos fallidos (E01-06): hasta cuándo; administración la desbloquea.
    locked_until: datetime | None = None
    # Fecha de baja (E01-08): solo la tienen los que aparecen en la lista de dados de baja.
    deleted_at: datetime | None = None
    # Al dejar de ser técnico (E01-09): la escuadrilla que quedó sin usuario.
    released_crew: str | None = None


class PasswordResetOut(BaseModel):
    """La contraseña temporal: solo viaja en esta respuesta (E01-05)."""

    temporary_password: str
