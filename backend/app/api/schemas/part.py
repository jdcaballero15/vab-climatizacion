import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from app.api.schemas.catalog import CatalogName, _normalize_name
from app.api.schemas.work_order import Amount

# kg, metro, unidad: texto libre corto, con las mismas reglas de espacios que los nombres.
PartUnit = Annotated[
    str, BeforeValidator(_normalize_name), StringConstraints(min_length=1, max_length=20)
]


class PartCreate(BaseModel):
    name: CatalogName
    unit: PartUnit = "unidad"


class PartUpdate(BaseModel):
    name: CatalogName | None = None
    unit: PartUnit | None = None
    is_active: bool | None = None


class PartPriceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    list_price: Amount


class PriceAdjustment(BaseModel):
    """Porcentaje que se aplica a toda la lista (E02-11). Negativo, baja."""

    model_config = ConfigDict(extra="forbid")

    percent: Annotated[Decimal, Field(gt=-100, le=1000, max_digits=6, decimal_places=2)]

    @field_validator("percent")
    @classmethod
    def _not_zero(cls, value: Decimal) -> Decimal:
        if value == 0:
            raise ValueError("el porcentaje no puede ser cero")
        return value


class PriceAdjustmentOut(BaseModel):
    updated: int


class PartAdminOut(BaseModel):
    """Material con su precio de lista vigente (E02-05, E02-06). Solo administración."""

    id: uuid.UUID
    name: str
    unit: str
    is_active: bool
    list_price: Decimal
    price_updated_at: datetime


# E05-05: lo que la escuadrilla elige al cerrar. Nunca el precio.
class PartChoiceTechnicianOut(BaseModel):
    id: uuid.UUID
    name: str
    unit: str
