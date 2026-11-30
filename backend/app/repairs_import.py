"""Carga de la lista de reparaciones con su precio de venta desde un CSV (E02-12).

Columnas: falla,reparacion,precio (con encabezado). El precio va con punto decimal y sin
signo de pesos ni separador de miles; se redondea a centavos. Deja la lista igual al CSV:
crea o reutiliza fallas y reparaciones genéricas, agrega el precio si cambió y desactiva lo
que no figura. Si una fila está mal, no carga nada. Se puede repetir.

Uso:
    python -m app.repairs_import reparaciones.csv

La lista real no se guarda en el repo (es público y tiene precios).
"""

import argparse
import asyncio
import csv
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.db.session import SessionLocal, engine
from app.services.prices import CENTS
from app.services.repair_prices import RepairImportResult, import_repairs

COLUMNS = ("falla", "reparacion", "precio")
# Solo dígitos y punto decimal: "1.234,50" o "$100" se rechazan en vez de leerse mal.
PRICE = re.compile(r"^\d+(\.\d+)?$")


def read_csv(path: Path) -> list[tuple[str, str, Decimal]]:
    """Filas (falla, reparación, precio), sin las vacías. Falla con la fila si algo no vale."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or not set(COLUMNS) <= set(reader.fieldnames):
            raise ValueError('El CSV tiene que tener las columnas "falla,reparacion,precio".')
        rows: list[tuple[str, str, Decimal]] = []
        seen: dict[str, int] = {}
        for line, row in enumerate(reader, start=2):
            failure, repair, price = (str(row.get(column) or "").strip() for column in COLUMNS)
            # Una coma de más (decimal o de miles sin comillas) corre el precio de columna.
            if row.get(None):
                raise ValueError(
                    f"Fila {line} ({repair}): tiene columnas de más. ¿El precio tiene coma "
                    "decimal o separador de miles? Va con punto decimal y sin miles: 1234.50."
                )
            if not (failure or repair or price):
                continue
            if not failure or not repair:
                raise ValueError(f"Fila {line}: falta la falla o la reparación.")
            if not PRICE.match(price):
                raise ValueError(f'Fila {line} ({repair}): el precio "{price}" no es válido.')
            key = " ".join(repair.split()).lower()
            if key in seen:
                raise ValueError(f"{repair} está repetida (filas {seen[key]} y {line}).")
            seen[key] = line
            rows.append((failure, repair, Decimal(price).quantize(CENTS, ROUND_HALF_UP)))
        return rows


async def _run(rows: list[tuple[str, str, Decimal]]) -> RepairImportResult:
    try:
        async with SessionLocal() as session:
            return await import_repairs(session, rows)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Carga la lista de reparaciones con precio.")
    parser.add_argument("archivo", type=Path, help="CSV con columnas falla,reparacion,precio")
    args = parser.parse_args(argv)
    try:
        rows = read_csv(args.archivo)
    except (OSError, ValueError) as exc:
        print(f"No se pudo leer el archivo: {exc}", file=sys.stderr)
        return 1
    result = asyncio.run(_run(rows))
    print(
        f"Fallas nuevas: {result.failures_created}. Reparaciones nuevas: "
        f"{result.repairs_created}. Reutilizadas: {result.repairs_reused}. Precios "
        f"cargados: {result.prices_set}. Desactivadas: {result.deactivated}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
