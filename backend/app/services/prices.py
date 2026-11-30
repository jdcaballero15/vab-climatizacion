"""Cuentas de las listas de precios de materiales y reparaciones (E02-11, E02-12)."""

from decimal import ROUND_HALF_UP, Decimal

CENTS = Decimal("0.01")


def adjusted(price: Decimal, percent: Decimal) -> Decimal:
    """El precio con el porcentaje aplicado (negativo baja), redondeado a centavos."""
    return (price * (1 + percent / 100)).quantize(CENTS, rounding=ROUND_HALF_UP)
