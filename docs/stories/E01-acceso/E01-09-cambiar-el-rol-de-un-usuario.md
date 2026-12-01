---
id: E01-09
title: "Cambiar el rol de un usuario"
epic: E01
phase: 1
priority: must
status: done
roles: [admin, owner]
size: S
areas: [backend, web-admin]
depends_on: [E01-03, E02-09]
blocked_by: []
assumes: []
---

# E01-09 Cambiar el rol de un usuario

## Historia

**Como** administración, **quiero** cambiar el rol de un usuario desde la lista de Usuarios, **para** pasar a alguien de técnico a la oficina o a dirección sin darlo de baja y crearle otra cuenta.

## Criterios de aceptación

1. **Dado:** un usuario activo. **Cuando:** administración o dirección le elige otro rol en su fila. **Entonces:** queda con el rol nuevo y sus permisos cambian enseguida, sin volver a iniciar sesión.
2. **Dado:** el usuario del celular de una escuadrilla. **Cuando:** deja de ser técnico. **Entonces:** la escuadrilla queda sin usuario y la pantalla avisa cuál es, para asignarle otro en Escuadrillas.
3. **Dado:** quien está usando la pantalla. **Cuando:** intenta cambiar su propio rol. **Entonces:** el sistema lo rechaza (no se puede quitar el acceso a sí mismo).
4. **Dado:** un solo usuario de Administración activo. **Cuando:** se le cambia el rol. **Entonces:** el sistema lo rechaza: siempre queda al menos uno.
5. **Dado:** un técnico. **Cuando:** intenta cambiar un rol. **Entonces:** el sistema lo rechaza (como el resto de la gestión de usuarios).

## Decisiones tomadas en el refinamiento

Validadas con Gonza el 2026-12-01, a pedido de Agus ("pasar a alguien de técnico a gerencia"):

- No hay rol "gerencia": el selector ofrece los tres roles que existen (Administración, Técnico, Dirección).
- El cambio se aplica al elegirlo, sin botón de guardar.

## Notas técnicas

- `PATCH /admin/users/{id}` ya aceptaba `role` (E01-03). Los permisos se leen de la base en cada pedido (`require_role`), así que el cambio vale sin cerrar sesión.
- Una escuadrilla solo puede tener de usuario a un técnico activo (E02-09): al dejar de serlo se suelta, y la respuesta trae `released_crew` con el nombre.
- Rechazos con 409: `cannot_change_own_role` y `last_admin`.

## Hecho

- Backend: `users.update_user` rechaza el propio rol (`OwnRoleChangeError`) y dejar sin Administración (`LastAdminError`), los dos 409; si el usuario deja de ser técnico, suelta su escuadrilla y la devuelve en `released_crew`. Tests en `test_user_role_change.py`.
- web-admin: selector "Rol de <nombre>" en cada fila de Usuarios (la propia fila muestra el rol sin selector), aviso de la escuadrilla que quedó sin usuario y mensaje de cada rechazo.
