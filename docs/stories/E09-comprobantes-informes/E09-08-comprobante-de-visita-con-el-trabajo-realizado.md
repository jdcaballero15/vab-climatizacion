---
id: E09-08
title: "Comprobante de visita con el trabajo realizado"
epic: E09
phase: 1
priority: must
status: done
roles: [admin]
size: M
areas: [backend, web-admin]
depends_on: [E09-01, E09-07, E07-11]
blocked_by: []
assumes: []
---

# E09-08 Comprobante de visita con el trabajo realizado

## Historia

**Como** administración, **quiero** un PDF de la visita con lo que hizo la escuadrilla, **para** mandárselo al cliente todos los meses como comprobante del mantenimiento.

## Lo acordado

Pedido de Gonza (2026-12-21):

- **Solo cuando se hizo el trabajo:** el comprobante sale si el último cierre en el lugar fue "Terminada". Sin cierre, o con "No se pudo hacer", no hay comprobante ni botón.
- Debajo del encabezado de siempre (logo, CUIT, cliente, domicilio, equipo), un bloque **"Trabajo realizado"** con el último cierre: tipo de mantenimiento, tabla Ítem | Estado | Observación (OK con tilde verde, Con falla con cruz roja, No aplica en gris; sin observación, "-"), observación general, fotos en miniatura (todas, hasta 5, en una fila), firma y nombre de quien firmó (o el motivo si no hubo firma), fecha y hora, escuadrilla y técnicos.
- **Lee lo guardado en la orden** (nombre del tipo, nombres de los ítems y respuestas), nunca la plantilla actual.
- Con 13 ítems, fotos y firma entra en una A4. Sin precios, como los demás comprobantes.

## Criterios de aceptación

1. **Dado:** una orden cerrada como Terminada. **Cuando:** la oficina toca "Comprobante de visita (PDF)" en el detalle. **Entonces:** se arma el PDF con el bloque "Trabajo realizado", se guarda en el bucket y se abre; pedirlo otra vez devuelve el mismo archivo.
2. **Dado:** una orden sin cierre o cerrada como "No se pudo hacer". **Cuando:** se pide el comprobante. **Entonces:** se rechaza (409 `visit_not_done`) y la pantalla no muestra el botón.
3. **Dado:** una orden de mantenimiento anual con 13 ítems, dos fotos y firma. **Cuando:** se arma el comprobante. **Entonces:** ocupa una sola página A4.
4. **Dado:** una orden cuya plantilla se cambió después del cierre. **Cuando:** se arma el comprobante. **Entonces:** muestra los ítems y el tipo copiados en la orden.
5. **Dado:** un cierre sin firma. **Cuando:** se arma el comprobante. **Entonces:** dice el motivo ("Cliente ausente", "No quiso firmar" u otro).

## Notas técnicas

- `document_kind` suma `visit_receipt`; mismo endpoint que retiro y devolución: `POST /admin/orders/{order_id}/documents/visit_receipt`.
- `pdf.build_visit_receipt` con `VisitReceiptData` y `CheckLine`; las fotos del celular se achican al tamaño en que se ven (`oversized_images = "DOWNSCALE"`) y se ubican sin deformar. Fuentes base de PDF: la raya larga pedida para "sin observación" no está en latin-1 y se usa "-".
- En una orden sin checklist (no es de mantenimiento) el bloque lista falla, reparaciones y materiales sin precios, como la devolución.
- Web-admin: el botón aparece en las órdenes en el lugar con cierre y estado Terminada, Facturada o Cobrada (`ReceiptButtons`).
- Como el PDF se guarda la primera vez, es una foto del momento: si se corrige algo de la orden después, el comprobante ya emitido no cambia.
