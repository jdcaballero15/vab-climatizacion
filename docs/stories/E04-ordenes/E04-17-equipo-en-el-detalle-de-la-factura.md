---
id: E04-17
title: "Equipo de cada orden en el detalle de la factura"
epic: E04
phase: 1
priority: should
status: done
roles: [admin]
size: XS
areas: [backend]
depends_on: [E04-09]
blocked_by: []
assumes: []
---

# E04-17 Equipo de cada orden en el detalle de la factura

## Historia

**Como** administración, **quiero** que el PDF con el detalle de la factura diga el equipo de cada orden, **para** que el cliente sepa en qué equipo se hizo cada trabajo.

## Criterios de aceptación

1. **Dado:** una orden facturada con equipo. **Cuando:** se descarga el detalle de la factura. **Entonces:** la orden muestra "Equipo" debajo del domicilio con el código interno, el tipo, la ubicación y la marca y modelo, salteando lo que no esté cargado.
2. **Dado:** una orden facturada sin equipo. **Cuando:** se descarga el detalle. **Entonces:** "Equipo" muestra "-".

## Decisiones tomadas en el refinamiento

Validadas con Gonza el 2026-12-01, a pedido de Agus:

- Mismo orden que el selector de equipos de la orden (código, tipo, ubicación, marca y modelo). Sin número de serie.

## Hecho

- `pdf.InvoiceOrder.equipment` y la línea "Equipo" entre Domicilio y Trabajo; `billing._equipment_label` arma el texto. Test `test_la_factura_muestra_el_equipo_de_cada_orden`.
