---
id: E02-11
title: "Aumentar los precios de materiales en bloque"
epic: E02
phase: 1
priority: must
status: done
roles: [admin]
size: S
areas: [backend, web-admin]
depends_on: [E02-06]
blocked_by: []
assumes: []
---

# E02-11 Aumentar los precios de materiales en bloque

## Historia

**Como** administración, **quiero** aplicar un porcentaje de aumento a toda la lista de precios de materiales de una vez, **para** no tener que cambiar los precios uno por uno cuando suben.

## Criterios de aceptación

1. **Dado:** materiales activos con precio mayor a cero. **Cuando:** administración aplica un porcentaje (por ejemplo 10). **Entonces:** cada uno recibe un precio nuevo igual al vigente más ese porcentaje, redondeado a dos decimales, y el anterior se conserva en el historial (E02-06).
2. **Dado:** materiales desactivados o con precio cero. **Cuando:** se aplica el aumento. **Entonces:** no cambian.
3. **Dado:** un porcentaje negativo (por ejemplo -5). **Cuando:** se aplica. **Entonces:** los precios bajan en esa proporción.
4. **Dado:** órdenes ya aprobadas. **Cuando:** se aplica el aumento. **Entonces:** mantienen el precio estampado al aprobarlas (E05-05).
5. **Dado:** un porcentaje de cero, menor o igual a -100, mayor a 1000 o con más de dos decimales. **Cuando:** se aplica. **Entonces:** se rechaza.
6. **Dado:** la pantalla "Materiales y precios". **Cuando:** administración escribe el porcentaje. **Entonces:** antes de aplicarlo tiene que confirmar, viendo cuántos materiales van a cambiar.
7. **Dado:** un técnico o dirección. **Cuando:** intenta aplicar el aumento. **Entonces:** recibe acceso denegado (403).

## Decisiones tomadas en el refinamiento

Validadas con Gonza el 2026-11-30, a pedido de Agus:

- El aumento es para toda la lista activa, no para una parte filtrada.
- Redondeo a dos decimales, como el resto de los precios.
- No hay "deshacer": si hay un error, se aplica el porcentaje inverso o se corrige a mano.

## Notas técnicas

- `POST /admin/parts/price-adjustment` con `{percent}` agrega una fila de `part_price` por material afectado, todas con la misma fecha y quién la cargó, en una sola transacción. Devuelve cuántos cambiaron.
- web-admin: formulario en la hoja "Materiales y precios" con paso de confirmación.

## Notas de implementación

- `PriceAdjustment.percent`: `Decimal` con dos decimales, mayor que -100 y hasta 1000, distinto de cero. El precio nuevo es `vigente * (1 + percent/100)` redondeado a centavos (mitad hacia arriba).
- Sin migración: usa `part_price` de E02-06. Todos los precios del aumento comparten `valid_from`.
- web-admin: "Aumento en bloque (%)" arriba de la lista. La cantidad de materiales del aviso de confirmación sale de la lista cargada con la misma regla que la API (activos con precio mayor a cero). Cada fila toma el precio nuevo cuando cambia desde afuera.
