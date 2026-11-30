---
id: E02-13
title: "Editar el nombre y la unidad de un material"
epic: E02
phase: 1
priority: must
status: done
roles: [admin]
size: S
areas: [web-admin]
depends_on: [E02-05]
blocked_by: []
assumes: []
---

# E02-13 Editar el nombre y la unidad de un material

## Historia

**Como** administración, **quiero** corregir el nombre y la unidad de un material desde "Materiales y precios", **para** arreglar errores de carga sin desactivarlo y crear otro.

## Criterios de aceptación

1. **Dado:** un material de la lista. **Cuando:** administración toca "Editar", cambia el nombre o la unidad y guarda. **Entonces:** el material queda con los datos nuevos.
2. **Dado:** la edición abierta. **Cuando:** el nombre queda vacío. **Entonces:** no se guarda y la pantalla pide escribirlo.
3. **Dado:** un nombre que ya tiene otro material (activo o desactivado). **Cuando:** se guarda. **Entonces:** se rechaza con el mismo aviso que al crear.
4. **Dado:** la edición abierta. **Cuando:** administración toca "Cancelar". **Entonces:** no cambia nada.
5. **Dado:** un material renombrado. **Cuando:** se ven órdenes, stock o comprobantes que lo usan. **Entonces:** muestran el nombre nuevo (apuntan al material); los precios estampados no cambian.

## Decisiones tomadas en el refinamiento

Validadas con Gonza el 2026-11-30, a pedido de Agus:

- Se editan nombre y unidad en la misma fila; el precio sigue con su propio campo (E02-06).
- No hay borrado: se sigue desactivando.

## Notas técnicas

- Sin cambios en el backend: `PATCH /admin/parts/{id}` ya acepta `name` y `unit` y responde 409 `part_name_already_exists` (E02-05, `test_renombrar_y_cambiar_unidad`).

## Notas de implementación

- web-admin: botón "Editar" en cada fila de `PartsPage`; la fila pasa a campos de nombre y unidad con "Guardar" y "Cancelar". Unidad vacía queda "unidad", como al crear.
