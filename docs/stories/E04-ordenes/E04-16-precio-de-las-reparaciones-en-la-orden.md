---
id: E04-16
title: "Precio de las reparaciones en la orden"
epic: E04
phase: 1
priority: must
status: done
roles: [admin]
size: M
areas: [backend, web-admin]
depends_on: [E02-12, E05-16, E05-05, E04-11]
blocked_by: []
assumes: []
---

# E04-16 Precio de las reparaciones en la orden

## Historia

**Como** administración, **quiero** que el precio de las reparaciones que cargó la escuadrilla se sume solo a la orden, con los precios que cargué en la lista, **para** no escribir la mano de obra a mano en cada orden.

## Criterios de aceptación

1. **Dado:** una orden con reparaciones de una o varias visitas. **Cuando:** administración mira "Importes y cobro". **Entonces:** ve la línea "Reparaciones" con cada reparación, su visita y su precio, y el total suma materiales, reparaciones, mano de obra y otros cargos.
2. **Dado:** una orden sin aprobar. **Cuando:** cambia el precio de lista de una reparación. **Entonces:** la orden toma el precio nuevo.
3. **Dado:** una orden terminada. **Cuando:** administración la aprueba. **Entonces:** cada reparación queda con el precio vigente, y cambiar la lista después no la modifica.
4. **Dado:** una reparación "Otro". **Cuando:** se ve la orden. **Entonces:** figura sin precio y no suma. Administración la puede pasar a la lista (E02-07) o cobrarla como mano de obra u otro cargo.
5. **Dado:** una orden aprobada con reparaciones en $0. **Cuando:** se va a aprobar. **Entonces:** la pantalla avisa, sin bloquear (como materiales).
6. **Dado:** la factura y su PDF de detalle. **Cuando:** se arman. **Entonces:** cada reparación sale como una línea con su precio.
7. **Dado:** el listado y los totales de órdenes cerradas (E04-15). **Cuando:** se calculan. **Entonces:** incluyen las reparaciones.
8. **Dado:** una orden sin aprobar. **Cuando:** administración saca una reparación o agrega una de la lista (eligiendo la visita). **Entonces:** se guarda, el total se actualiza y queda en la línea de tiempo con quién y cuándo, como los materiales (E05-05). Una orden aprobada ya no se edita.
9. **Dado:** dirección. **Cuando:** mira "Importes y cobro". **Entonces:** ve el total de reparaciones; el detalle con el precio de cada una es solo de administración, como los materiales.
10. **Dado:** el rol técnico. **Cuando:** consulta cualquier orden. **Entonces:** no hay precios de reparaciones (test de contrato).

## Decisiones tomadas en el refinamiento

Validadas con Gonza el 2026-11-30:

- **Opción A:** "Reparaciones" es una línea propia y automática, como materiales. "Mano de obra" queda cargada a mano solo para lo que está fuera de la lista; en una orden normal queda en 0.
- El precio se congela **al aprobar**, como materiales (regla 4 de CLAUDE.md).
- **Órdenes ya aprobadas antes de esta historia:** sus reparaciones valen $0, así sus totales no cambian (Gonza, 2026-11-30).
- **Órdenes terminadas sin aprobar al salir esta historia:** suman las reparaciones; si además tienen mano de obra cargada a mano, la pantalla avisa para revisar que no se cobre dos veces (Gonza, 2026-11-30, opción A).
- **Administración saca y agrega reparaciones** antes de aprobar, como con materiales. Resuelve, entre otras cosas, la orden devuelta a la escuadrilla (E04-08) que se cierra dos veces con la misma reparación: cuentan todos los cierres y Agus saca la repetida.

Decisiones de implementación (de MendoData, para revisar):

- El detalle por reparación va en un recurso solo de administración (`GET /admin/orders/{id}/repairs`, como `.../materials`); `BillingAdminOut` lleva solo el total, que ve también dirección.

## Notas técnicas

- Al aprobar (`POST /admin/orders/{id}/approval`) se estampa `work_order_closure_repair.unit_price` junto con los materiales.
- `BillingAdminOut` suma `repairs_amount`; `billing_by_order` y `amount_total` lo incluyen. Los campos nuevos van a `FORBIDDEN_TECHNICIAN_FIELDS`.
- Hay que actualizar la regla 4 de CLAUDE.md y el ADR 0005 para nombrar también las reparaciones.

- Alta y baja desde la oficina: `POST /admin/orders/{id}/repairs` (con `closure_id` y `repair_id`) y `POST .../repairs/{line}/removal` (borrado lógico). Evento nuevo `repairs_changed`. Al agregar se ofrecen solo reparaciones de la falla de esa visita.

## Notas de implementación

- `app/services/order_repairs.py` y `app/api/order_repairs.py`: `GET /admin/orders/{id}/repairs` (visitas con su falla, líneas con visita y precio, "Otro" aparte, total), `POST .../repairs` (`closure_id`, `repair_id`) y `POST .../repairs/{line}/removal`. Errores 422 `closure_not_in_order`, `repair_not_available`, `repair_repeated`; 409 con los mismos códigos que materiales (`order_already_approved`, `order_not_editable`); 404 `repair_line_not_found`. Evento `repairs_changed` (migración `d6a8c0e2f435`, que amplía el CHECK de eventos).
- Precio: aprobada, el estampado o 0 si es nulo; sin aprobar, el vigente de la lista o 0. `order_materials.approve` estampa también las reparaciones.
- `BillingAdminOut.repairs_amount` entra en el total, en el listado y en la suma de cerradas (E04-15); la factura PDF lleva una línea por reparación. `repairs_amount` está en `FORBIDDEN_TECHNICIAN_FIELDS`.
- web-admin: sección "Reparaciones" en Importes (`OrderRepairs.tsx`), con alta por visita y baja, aviso de doble cobro con mano de obra a mano y aviso de reparaciones en $0 al aprobar. Dirección ve la línea con el total.
- Regla 4 de CLAUDE.md y ADR 0005 actualizados.

## Fuera de alcance

- Cambiar la falla de una visita desde la oficina.
