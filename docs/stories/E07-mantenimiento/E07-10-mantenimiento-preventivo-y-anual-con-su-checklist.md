---
id: E07-10
title: "Mantenimiento preventivo y anual, cada uno con su checklist"
epic: E07
phase: 1
priority: must
status: done
roles: [admin, technician]
size: M
areas: [backend, web-admin, pwa]
depends_on: [E07-01, E07-03, E07-04, E07-06]
blocked_by: []
assumes: []
---

# E07-10 Mantenimiento preventivo y anual, cada uno con su checklist

## Historia

**Como** administración, **quiero** distinguir el mantenimiento preventivo (mensual) del anual, **para** que cada visita llegue a la escuadrilla con el checklist que le corresponde: lo que se revisa en la visita anual no es lo mismo que en la mensual.

## Lo acordado

Decisión de Gonza (2026-12-16), cambia lo acordado en E07-01 (checklist único):

- **Dos tipos fijos de mantenimiento: Preventivo y Anual.** Cada plan tiene su tipo. Un tercer tipo queda afuera. (Cambiado en E07-11: los tipos pasan a ser plantillas en la base y se suman sin tocar código.)
- **La oficina define todo**: qué equipos tienen preventivo, anual o los dos, y las fechas de cada uno. Un equipo puede tener a la vez un plan activo de cada tipo, cada uno con su frecuencia, próxima fecha y escuadrilla. Si las dos visitas caen el mismo mes, lo resuelve la oficina (mueve una fecha o cancela una orden); el sistema no las coordina.
- **Dos checklists**, uno por tipo, editables por separado como hoy. Un mismo paso puede estar en las dos listas.
- Se descartó atar el checklist al tipo de trabajo (más flexible, pero fácil de dejar una orden sin pasos) y un plan único que "cada 12 visitas hace la anual" (las fechas son de la oficina, no una cuenta del sistema).

## Criterios de aceptación

1. **Dado:** administración. **Cuando:** da de alta o edita un plan. **Entonces:** elige el tipo, Preventivo o Anual, y el listado de planes lo muestra.
2. **Dado:** un equipo con un plan activo de un tipo. **Cuando:** se le da de alta un plan del otro tipo. **Entonces:** se acepta. Un segundo plan activo del mismo tipo se rechaza (409), como hoy.
3. **Dado:** la pantalla Checklist. **Cuando:** administración la abre. **Entonces:** ve una pestaña por tipo, y agregar, renombrar, desactivar y reordenar afectan solo la lista de esa pestaña.
4. **Dado:** un nombre de paso. **Cuando:** se guarda en una lista que ya lo tiene (activo o no). **Entonces:** se rechaza (409). En la otra lista se acepta.
5. **Dado:** un plan que vence. **Cuando:** se genera su orden. **Entonces:** copia los pasos activos del checklist de su tipo, y el historial dice "Generada por el plan de mantenimiento preventivo/anual (cada N meses)".
6. **Dado:** una orden de mantenimiento. **Cuando:** la escuadrilla la abre en la app. **Entonces:** el checklist se titula "Checklist preventivo" o "Checklist anual".
7. **Dado:** lo cargado antes de esta historia. **Cuando:** corre la migración. **Entonces:** los planes de cada 12 meses quedan Anual y el resto Preventivo; el checklist actual queda como Preventivo y el Anual arranca con una copia de sus pasos activos; las órdenes ya generadas conservan sus pasos.

## Notas técnicas

- Enum `maintenance_kind` (`preventive`, `annual`) con columna `kind` en `maintenance_plan` y en `maintenance_check_step` (default `preventive`).
- Índice único de plan abierto pasa a `(equipment_id, kind)`; `equipment_has_active_plan` filtra por tipo. Índice único de paso pasa a `(kind, lower(name))`.
- API: `kind` en alta, edición y salida de planes; los endpoints de `check-steps` reciben `kind` (query en el listado, campo en alta y reorden). Sin `kind` se asume `preventive`, para no romper clientes viejos.
- `copy_to_order` copia la lista del tipo estampado en la orden.
- Si el cliente pasa los checklists reales, se cargan aparte; la copia del Anual es provisoria.
- Migración `61bf3bd380c4`: enum `maintenance_kind`, columnas, índices nuevos y copia de los pasos activos al anual. El downgrade borra los pasos anuales (las órdenes conservan el nombre en su copia) y falla si un equipo tiene un plan abierto de cada tipo: hay que terminar uno antes.
- `work_order.maintenance_kind` se estampa al generar; `ClosureOptionsTechnicianOut.maintenance_kind` lo lleva a la PWA (no es un dato sensible).
- Web-admin: selector "Tipo de mantenimiento" en el plan (al elegir Anual sin haber tocado la frecuencia propone cada 12 meses), columna "Tipo" en el listado y pestañas Preventivo / Anual en Checklist.
- La oficina ve el tipo en la orden: renglón "Mantenimiento: Preventivo / Anual" en el detalle (`WorkOrderDetailAdminOut.maintenance_kind`) y "Mantenimiento anual · para el ..." en la tarjeta de la lista (`OrderMaintenanceOut.kind`).
