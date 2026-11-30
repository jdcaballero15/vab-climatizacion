---
id: E02-12
title: "Reparaciones con precio y lista nueva de Agus"
epic: E02
phase: 1
priority: must
status: done
roles: [admin]
size: M
areas: [backend, web-admin]
depends_on: [E02-04, E02-11]
blocked_by: []
assumes: []
---

# E02-12 Reparaciones con precio y lista nueva de Agus

## Historia

**Como** administración, **quiero** que cada reparación tenga su precio de venta, cargado una vez en la lista, **para** que las órdenes tomen el precio solas según las reparaciones que elige la escuadrilla, como pasa con los materiales.

## Criterios de aceptación

1. **Dado:** administración. **Cuando:** cambia el precio de una reparación. **Entonces:** se agrega un precio nuevo con fecha y quién lo cargó, y el anterior se conserva (igual que E02-06).
2. **Dado:** una reparación nueva. **Cuando:** se crea. **Entonces:** arranca con precio 0.
3. **Dado:** reparaciones activas con precio mayor a cero. **Cuando:** administración aplica un porcentaje en bloque. **Entonces:** funciona igual que E02-11 (activas, mayores a cero, dos decimales, con confirmación).
4. **Dado:** la pantalla de reparaciones. **Cuando:** administración la mira. **Entonces:** ve el precio vigente de cada reparación y la fecha de la última actualización, y lo puede editar en la fila.
5. **Dado:** el rol técnico. **Cuando:** consulta cualquier recurso. **Entonces:** ningún precio de reparación está en la respuesta (test de contrato).
6. **Dado:** la planilla de Agus en producción. **Cuando:** se corre el script de carga. **Entonces:** quedan las 6 fallas y las 72 reparaciones nuevas, genéricas, con el precio de venta; las fallas y reparaciones anteriores quedan desactivadas, y las órdenes viejas siguen mostrando lo que eligieron. Correrlo dos veces no duplica nada.
7. **Dado:** un técnico o dirección. **Cuando:** intenta ver o cambiar precios en la lista de reparaciones. **Entonces:** recibe 403.

## Decisiones tomadas en el refinamiento

Validadas con Gonza el 2026-11-30, a pedido de Agus:

- **La planilla reemplaza la lista actual** de fallas y reparaciones que ve el técnico.
- **El precio que se cobra es la columna "Precio Venta"** (la H de la planilla). Se guarda redondeado a centavos.
- Las reparaciones nuevas son **genéricas** (para todo tipo de equipo): la planilla no separa por tipo.
- **Administración también puede aumentar o bajar los precios en bloque** (pedido explícito de Gonza).
- **La planilla no entra al repositorio** (es público y tiene costos y márgenes). Se carga con un CSV `falla,reparacion,precio` en el Shell de Render, como los materiales (E02-05).

## Notas técnicas

- Tabla `repair_price` igual a `part_price` (`list_price NUMERIC(14,2) >= 0`, `valid_from`, `created_by`), migración reversible `b4e6d8f0a213`.
- `PUT /admin/repairs/{id}/price` y `POST /admin/repairs/price-adjustment`. `RepairAdminOut` suma `list_price` y `price_updated_at`.
- Script `python -m app.repairs_import archivo.csv`: crea las fallas que falten, crea o reactiva las reparaciones con su precio, y desactiva las fallas y reparaciones que no están en el CSV.

Decisiones de implementación (de MendoData, para revisar):

- El script busca cada reparación por nombre (sin distinguir mayúsculas ni espacios, como el índice). Si ya existe, genérica o de un tipo de equipo, la reutiliza: la pasa a la falla nueva, la deja genérica, activa y con el precio. Las órdenes viejas no cambian: el cierre guarda su propia falla y el nombre es el mismo. Las copias de otros tipos con ese nombre quedan desactivadas.
- La planilla no repite nombres entre fallas, así que la regla de nombre único no cambia.
- El script se corre a la noche, sin órdenes en curso (ver E05-16 para los borradores).

## Notas de implementación

- **Una reparación sin precio cargado vale 0** (con la fecha de alta como "actualizado"): no se crea una fila en 0 al dar de alta ni en la migración. Así el alta del catálogo, que también usan "Otro" (E02-07) y el CSV (E02-08), no cambia.
- `app/services/repair_prices.py`: precios en las respuestas de administración, `set_price`, `adjust_prices` e `import_repairs`. La cuenta del ajuste (`app/services/prices.py`) es la misma que la de materiales.
- `python -m app.repairs_import archivo.csv` (columnas `falla,reparacion,precio`, precio con punto decimal): todo en una transacción. Rechaza `1.234,50`, `$100`, un precio vacío, una coma de más (con o sin comillas) o una reparación repetida, indicando la fila, sin cargar nada. En el Shell de Render el archivo se crea pegándolo con `cat > /tmp/reparaciones.csv <<'FIN'` ... `FIN` y después se corre el script; `/tmp` no queda en el repositorio. Al reutilizar, la reparación y la falla toman el nombre del CSV.
- El aumento en bloque toma todas las reparaciones activas, aunque su falla esté desactivada (la pantalla cuenta igual). Después de la carga no quedan casos así.
- web-admin: el precio se edita debajo de cada reparación; el aumento en bloque va arriba de la lista y cuenta toda la lista, aunque haya un tipo o una falla elegidos. `PriceAdjustmentForm` y `PriceField` pasaron a `features/catalogs` y los usan materiales y reparaciones.

## Fuera de alcance

- Varias reparaciones por visita (E05-16) y el precio en la orden (E04-16).
