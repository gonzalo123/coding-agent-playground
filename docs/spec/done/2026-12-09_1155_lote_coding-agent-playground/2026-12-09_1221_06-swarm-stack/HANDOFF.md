---
spec: 2026-12-09_1221_06-swarm-stack
status: done
updated: 2026-12-09 20:00
---
# Handoff — Despliegue en Docker Swarm

## Estado
T1-T7 completas. Swarm de un nodo real (Docker Desktop 29.10.1, manager activo, ya existente; no se ejecutó `swarm init`/`leave`). Sin commit ni push.

## Desviaciones
1. `app/serve.py` (no listado en la spec): en `swarm` escucha en la IP de `cap-control`, la de `docker_gwbridge` (a donde Swarm reenvía los puertos en modo host) y 127.0.0.1, con sockets propios; nunca en las `cap-slot-*` (si no, un sandbox alcanzaría la API). Sin esto el backend no arrancaba en Swarm. confirmado: no, revisar: alta. Descartado: bind 0.0.0.0 (expone la API a los sandboxes).
2. Healthcheck del stack usa `127.0.0.1:8000`, no `playground-backend:8000`: ese nombre resuelve a una VIP de una red donde no se escucha y Swarm mataba la tarea. confirmado: no.
3. El gateway necesita `15-listen-ip.sh` (segundo Swarm config, mode 0555) con `INGRESS_SUBNET=GWBRIDGE_SUBNET`; si no, escucharía en las `cap-slot-*` y un sandbox vería previews ajenas. Nueva variable obligatoria `GWBRIDGE_SUBNET`. confirmado: no, revisar: alta.
4. `ALLOWED_HOSTS` del backend incluye `PREVIEW_PUBLIC_HOST` (el proxy del frontend reenvía el Host del navegador). confirmado: no.
5. Se usa `client.api.create_service` con dict (el SDK de alto nivel no soporta no-new-privileges ni PIDs). confirmado: no.
6. `is_sandbox_running` movido desde `workspaces._container_running` (conserva "error de Docker = vivo"); `test_settings_errors` de la spec 04 actualizado (swarm ya no falla). confirmado: no.
7. Test de integración sin `stack.env` temporal: exporta las variables al entorno de `docker stack deploy`; frontend en 8090 (8080 ocupado en este host). confirmado: no.

## Verificación ejecutada
- `ruff check .` (raíz) -> All checks passed.
- `cd playground/backend && uv run pytest -q` -> 55 passed, 17 skipped; `cd sandbox && uv run pytest -q` -> 66 passed, 2 skipped.
- `RUN_SWARM_TESTS=1 SANDBOX_EXTRA_CA=~/zscaler-root-ca.pem uv run pytest -m docker_swarm -v` -> 6 passed (criterios 4-10: 1/1 réplicas, health en 8000 y vía frontend, CSP, WS 101, diff por workspace, `getent` vacío, controles en `docker inspect`, DELETE/reuso de puerto, `service update --force` limpia, sin services etiquetados, `stack rm` elimina redes).
- `docker stack config -c stack.yml` con variables de prueba -> OK.
- Manual: sandbox 8101 no alcanza la IP de 8102 ni `playground-backend`/`preview-gateway` por sus direcciones slot; SI alcanza `host.docker.internal:8000/8101-8105` (límite aceptado de Docker Desktop). Imagen inexistente -> tarea `rejected` con error y service eliminado; placement imposible -> timeout y service eliminado.
- Limpieza: sin stacks, services, configs ni redes `cap-*`; imágenes `cap-test-*` borradas.

## Pendiente y siguiente paso
No verificado: registry privado, clúster multi-nodo, host Linux (acceso del sandbox a puertos del host), prompt real con credenciales. El frontend puede reiniciarse una vez al desplegar (nginx resuelve el backend al arrancar); Swarm converge solo.

Observaciones del revisor de seguridad (ningún bloqueante; anotadas por el orquestador, no corregidas):
1. `serve.py:34-37`: la IP de `cap-control` no se valida; si llegara vacía, el bind sería a 0.0.0.0. Sin camino real conocido; bastaría `if not ip or ip == "0.0.0.0": raise`.
2. `SWARM.md:34`: la inaccesibilidad del backend desde un sandbox solo se prueba por las direcciones `cap-slot-*`. Todo contenedor en overlay tiene también una pata en `docker_gwbridge`, donde escuchan el backend (:8000) y el gateway (:8101-8105). Solo `enable_icc=false` en `docker_gwbridge` lo impide; ni se prueba ni se documenta esa dependencia. Revisar: alta.
3. `stack.yml:11-17`: las credenciales AWS/Anthropic del backend quedan en claro en `docker service inspect`; SWARM.md solo lo menciona para los sandboxes. Docker secrets sigue pendiente.
4. Los overlays no llevan `driver_opts: encrypted: "true"`: en multinodo, `WORKER_TOKEN` y el tráfico backend-worker viajan sin cifrar entre nodos.
5. `sandbox_placement` vacío permite programar sandboxes en el manager junto a `docker.sock`; `stack.env.example` debería recomendar `node.role==worker`.
6. SWARM.md cita evidencia manual (aislamiento entre sandboxes, límites 2 GiB / 2 CPUs) en Docker Desktop de un solo nodo, no reproducida en tests; acotada con "on this node".
7. `stack.yml` publica 8000 (API sin auth), 8101-8105 y el frontend en todas las interfaces del manager (limitación aceptada).

## Gotchas
- El swarm no tenía otros stacks; el stack se llama `cap` y las redes tienen nombres fijos `cap-*`.
