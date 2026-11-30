---
id: E05-16
title: "Varias reparaciones por visita"
epic: E05
phase: 1
priority: must
status: done
roles: [technician, admin]
size: L
areas: [backend, pwa, web-admin]
depends_on: [E05-04, E02-12]
blocked_by: []
assumes: []
---

# E05-16 Varias reparaciones por visita

## Historia

**Como** escuadrilla, **quiero** elegir la falla y después todas las reparaciones que hice de esa falla, **para** que la orden refleje todo el trabajo y se cobre completo.

## Criterios de aceptación

1. **Dado:** un cierre. **Cuando:** la escuadrilla elige la falla (por ejemplo "Rep. Sistema de descarga"). **Entonces:** ve solo las reparaciones de esa falla y puede marcar una o varias.
2. **Dado:** una reparación que no está en la lista. **Cuando:** la escuadrilla elige "Otro". **Entonces:** escribe qué hizo, además de las reparaciones de la lista que haya marcado.
3. **Dado:** un trabajo que pide falla y reparación. **Cuando:** se cierra como hecho sin ninguna reparación (de la lista u "Otro"). **Entonces:** se rechaza, como hoy.
4. **Dado:** una reparación repetida, desactivada o de otra falla. **Cuando:** se intenta cerrar. **Entonces:** se rechaza con el motivo.
5. **Dado:** la falla cambia en el formulario. **Cuando:** había reparaciones marcadas de la falla anterior. **Entonces:** se desmarcan.
6. **Dado:** los cierres anteriores a esta historia. **Cuando:** se consultan. **Entonces:** muestran su única reparación como antes.
7. **Dado:** un cierre con varias reparaciones. **Cuando:** administración lo ve, o se arma el PDF, la ficha del equipo o el tablero. **Entonces:** aparecen todas.
8. **Dado:** el borrador local del cierre (E05-13) o un reenvío (E05-12). **Cuando:** se recupera o llega dos veces. **Entonces:** conserva las reparaciones marcadas y no las duplica.
9. **Dado:** la app del técnico. **Cuando:** se inspecciona. **Entonces:** no hay ningún precio (test de contrato).

## Decisiones tomadas en el refinamiento

Validadas con Gonza el 2026-11-30:

- **Una falla por visita, varias reparaciones de esa falla.** No se mezclan fallas en el mismo cierre.
- Aplica a todos los cierres, también a las etapas del taller (E06).

Decisiones de implementación (de MendoData, para revisar):

- Un borrador guardado antes del cambio de lista (E02-12) con una reparación ya desactivada se rechaza como hoy (`repair_not_available`); el celular muestra el motivo y la escuadrilla la vuelve a elegir. No hay ventana de gracia.

## Notas técnicas

- Tabla hija `work_order_closure_repair` (`closure_id`, `repair_id`, `unit_price` nulo hasta aprobar, borrado lógico). Migración que copia cada `repair_id` existente a la tabla nueva; `repair_other_text` queda en el cierre. Downgrade reversible: vuelve a `repair_id` la primera.
- `ClosureCreate.repair_ids: list[uuid]` reemplaza a `repair_id`. La app vieja en caché que todavía manda `repair_id` se acepta mientras dure la transición.
- Promover un "Otro" a la lista (E02-07) agrega la reparación a la tabla hija.

## Notas de implementación

- Tabla `work_order_closure_repair` (`closure_id`, `repair_id`, `position`, `unit_price` nulo, `created_by`, borrado lógico; único por cierre y reparación entre las no borradas). Migración `c5f7a9b1d324`: copia la reparación de cada cierre (con quien cerró y la hora del cierre) y quita `work_order_closure.repair_id`; el downgrade vuelve a poner la primera.
- `ClosureCreate.repair_ids`; `repair_id` se sigue aceptando solo (app en caché) y con `repair_ids` da 422 `repair_ambiguous`. Errores nuevos o movidos al campo `repair_ids`: `repair_repeated`, `repair_not_available`, `repair_without_failure`, `repair_required` ("Elegí al menos una reparación."). La lista y "Otro" ahora van juntos.
- `ClosureAdminOut.repairs: [{name, is_other}]` reemplaza a `repair` y `repair_is_other`: las de la lista en orden y "Otro" al final.
- PDF de devolución ("Reparación"/"Reparaciones"), informe mensual y ficha del equipo unen los nombres con ", " (`repairs_text` en `app/domain/work_order.py`). El ranking del tablero cuenta cada reparación. Pasar un "Otro" a la lista (E02-07) la agrega al final de las del cierre si no estaba.
- pwa-tecnico: las reparaciones son botones que se tildan (como las tareas) más "Otra reparación". Los borradores guardados con `repair` se convierten al recuperarlos.
- web-admin: el detalle del cierre muestra una fila con todas y la marca "Otro" junto a la escrita a mano.

## Fuera de alcance

- Cantidad por reparación (por ejemplo, dos cambios de capacitor): si hace falta, se agrega aparte.
- Precio de las reparaciones en la orden (E04-16).
