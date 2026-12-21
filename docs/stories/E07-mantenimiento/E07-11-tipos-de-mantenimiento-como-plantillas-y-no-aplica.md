---
id: E07-11
title: "Tipos de mantenimiento como plantillas, checklists reales y No aplica"
epic: E07
phase: 1
priority: must
status: done
roles: [admin, technician]
size: M
areas: [backend, web-admin, pwa]
depends_on: [E07-10]
blocked_by: []
assumes: []
---

# E07-11 Tipos de mantenimiento como plantillas, checklists reales y No aplica

## Historia

**Como** administración, **quiero** que cada tipo de mantenimiento sea una plantilla con su checklist guardada en la base, **para** sumar tipos nuevos sin tocar código y que la escuadrilla marque en cada visita los ítems reales del cliente.

## Lo acordado

Pedido de Gonza (2026-12-21), sigue a E07-10:

- **Los tipos son filas, no un enum.** Arranca con `PREV_MENSUAL` "Mantenimiento preventivo mensual" (5 ítems) y `PREV_ANUAL` "Mantenimiento preventivo anual" (13 ítems), con los checklists reales del cliente. Un tipo nuevo se agrega en la base y aparece solo en las pestañas y los selectores. **Sin pantalla** para crear o renombrar tipos.
- **Cada ítem es OK, Con falla o No aplica**, obligatorio. La observación es opcional, salvo con falla. "Requiere reparación" sigue yendo solo con falla (E07-08).
- **La oficina elige el tipo también al cargar una orden a mano** ("Checklist de mantenimiento" en el alta, solo en las de en el lugar). Sin tipo, la orden no lleva checklist.
- **Inmutable:** la orden guarda el nombre del tipo y una copia del nombre de cada ítem; cambiar o renombrar la plantilla no toca las órdenes ni sus PDF.
- **Órdenes existentes:** las preventivas pasan a `PREV_MENSUAL` y las anuales a `PREV_ANUAL`, con su checklist y sus respuestas tal cual. Los pasos genéricos que había quedan inactivos.
- El formulario de la app se usa en el celular: los tres estados van en fila con botones grandes y la observación de un ítem OK o No aplica se abre con "+ Agregar observación".

## Criterios de aceptación

1. **Dado:** la base migrada. **Cuando:** la oficina abre Checklist. **Entonces:** ve una pestaña por tipo activo, "Preventivo mensual" con sus 5 ítems y "Preventivo anual" con sus 13, en el orden del cliente.
2. **Dado:** un tipo nuevo cargado como fila en `maintenance_template`. **Cuando:** se le agregan pasos y un plan de ese tipo genera su orden. **Entonces:** la orden lleva esos pasos y el nombre del tipo, sin cambios de código.
3. **Dado:** el alta de una orden en el lugar. **Cuando:** la oficina elige un tipo de mantenimiento. **Entonces:** la orden copia los pasos activos de ese tipo y la escuadrilla los ve al cerrar. Una orden de taller con tipo se rechaza (422).
4. **Dado:** el cierre de una orden con checklist. **Cuando:** la escuadrilla marca cada ítem. **Entonces:** puede elegir OK, Con falla o No aplica; con falla tiene que escribir qué encontró; en OK y No aplica la observación es opcional. Falta marcar uno: no se envía.
5. **Dado:** una orden ya creada. **Cuando:** la oficina renombra un paso o el tipo, o cambia el tipo del plan. **Entonces:** la orden conserva sus ítems, el nombre del tipo y sus respuestas.
6. **Dado:** órdenes cerradas antes de esta historia. **Cuando:** corre la migración. **Entonces:** quedan con su tipo (mensual o anual), sus ítems y sus respuestas como estaban.

## Notas técnicas

- Tabla `maintenance_template` (`code` único, `name`, `position`, `is_active`). `template_id` en `maintenance_plan` y `maintenance_check_step`; `maintenance_template_id` y `maintenance_template_name` en `work_order`. Se borra el enum `maintenance_kind` de E07-10.
- `check_result` suma `not_applicable`. El CHECK de la observación pasa a `result <> 'not_ok' OR observation IS NOT NULL`.
- API: `GET /admin/maintenance/templates`; `template_id` en planes (alta y edición; sin él, el primer tipo activo) y en los `check-steps` (query del listado y campo en alta y reorden). Salidas: `MaintenancePlanAdminOut.template`, `OrderMaintenanceOut.template_name`, `WorkOrderDetailAdminOut.maintenance_template_name`, `ClosureOptionsTechnicianOut.maintenance_template_name` (no es dato sensible). `WorkOrderCreate.maintenance_template_id` opcional; errores `template_not_available` y `maintenance_needs_on_site`.
- El checklist del cierre depende de `work_order.maintenance_template_id`, no del plan: así lo llevan también las órdenes cargadas a mano.
- Migración `da6ba63b60d3`: crea las dos plantillas, mapea preventivo y anual, estampa el nombre en las órdenes, desactiva los pasos genéricos y carga los reales (si uno se llama igual, se reactiva). El downgrade vuelve al enum y falla si hay respuestas "No aplica" u observaciones en OK, que el esquema anterior no admite.
- Comprobante de visita del cierre: E09-08.
