---
spec: 2026-12-09_1213_04-workspace-manager
status: done
updated: 2026-12-09 18:00
---
# Handoff — Workspace Manager, API del Playground, gateway de preview y compose

## Estado
COMPLETA. B2 aceptado como riesgo del PoC por decision del usuario (ver Desviaciones 16). B1 resuelto. T1-T10 completas. Sin commit ni push.

## Pregunta bloqueante (B2)
Resuelta: opcion 3 (aceptar el riesgo), ver Desviaciones 16.

## Desviaciones respecto a SPEC.md
1. Token compartido hacia el worker: el manager genera `WORKER_TOKEN` por workspace, lo inyecta en el sandbox y lo envía como `Authorization: Bearer` (relay, monitor, health). El worker lo exige salvo en `/health` (HEALTHCHECK de la imagen). Requirió tocar `sandbox/worker/{config,main}.py` y `sandbox/tests/test_api.py`, que SPEC.md lista como fuera de alcance → motivo: requisito heredado (b) pedido explícitamente en la ejecución; cambio mínimo (el token ahora es obligatorio, ver 12) → confirmado: no, revisar: alta. Descartado: no implementarlo (dejaba el puerto 9000 accesible sin autenticación para el gateway y otros pares de la red).
2. Credenciales/token: el token está en el entorno del sandbox y el agente puede leerlo (igual que las credenciales); solo protege frente a otros contenedores. Documentado en README → confirmado: no, revisar: alta.
3. CMD del backend: `uvicorn app.main:create_app --factory` en vez de `app.main:app`, para no crear cliente Docker ni leer configuración al importar el módulo → confirmado: no.
4. Handshake WebSocket: Vite exige el `token` de `/@vite/client` en la query; sin él responde 400. El test lo extrae y devuelve 101 → confirmado: no.
5. Criterio 6 "previews distintas": el HTML de ambas es idéntico (misma app); se comprueba que el diff es distinto y que ambas responden → confirmado: no.
6. `tests/conftest.py` añadido (fixture `env` compartida; no listado en la spec) → confirmado: no.
7. Redes con interceptación TLS (Zscaler): `docker compose up --build` falla en `pnpm install` sin la CA. Se pre-construye la imagen con `--secret id=extra_ca` (compose reutiliza la caché); el test de integración lo hace si existe `SANDBOX_EXTRA_CA`; documentado en README. No se tocó compose.yaml para ello → confirmado: no.

8. BLOQUEANTE 1 (sandbox alcanzaba `playground-backend:8000`): el backend sigue conectado a cada `cap-*` (necesita hablar con el worker) pero ya no escucha en `0.0.0.0`: `python -m app.serve` (`playground/backend/app/serve.py`) limpia huérfanos y hace bind solo a la IP de la red de ingreso (la primera red no etiquetada como `cap-*`, vía Docker API). Healthcheck de compose ahora usa `playground-backend:8000`. Descartado: token en la API (el frontend futuro tendría que inyectarlo y el puerto seguiría accesible) → confirmado: no, revisar: alta. Limitación: si el contenedor tiene más de una red de ingreso solo se escucha en la primera por orden alfabético.
9. BLOQUEANTE 2 (sandbox alcanzaba `preview-gateway:810x`): nginx ya no hace `listen` en todas las interfaces; `playground/gateway/15-listen-ip.sh` (montado en `/docker-entrypoint.d/`) genera `/etc/nginx/listen.conf` con la IP de `eth0` (la red compose, única con la que se crea el contenedor; las `cap-*` se añaden después) y la plantilla lo incluye → confirmado: no, revisar: alta. Limitación original (eth0 deja de ser la red compose tras un restart con cap-* adjuntas) resuelta en 14.
10. Mensajes de error de Docker genéricos: `ws.error` ("Failed to start sandbox", "Failed to remove sandbox resources"), el 502 del DELETE y el del relay solo llevan texto genérico; el detalle va al log → confirmado: no.
11. `WORKER_TOKEN` añadido a `CREDENTIAL_VARS` del worker (se redacta) y `hmac.compare_digest` sobre bytes (cabecera no ASCII → 401, no 500) → confirmado: no.
12. Token del worker obligatorio: `create_app` del worker lanza `ConfigError` si falta `WORKER_TOKEN` (en `load_config` no, para no romper tests que lo llaman suelto). `make_server` de `sandbox/tests/test_api.py` y `sandbox/tests/integration/test_container.py` ajustados con un token de prueba → confirmado: no.
13. `TrustedHostMiddleware` en el API con `ALLOWED_HOSTS` (por defecto `playground-backend,localhost,127.0.0.1`); `.env.example` y README actualizados; los tests unitarios usan `http://localhost` → confirmado: no.

14. B1 resuelto: la red compose tiene subnet fija (`INGRESS_SUBNET`, por defecto 172.31.77.0/24, `networks.default.ipam`); `15-listen-ip.sh` elige la IP por esa subnet (ruta `src` de la subnet, no por nombre de interfaz) y FALLA si no hay ninguna (`no address in ingress subnet`). Reproducido el fallo real: tras `docker restart preview-gateway` con una cap-* adjunta, eth0 pasó a ser la cap-* (el script antiguo habría escuchado ahí). Hallazgo adicional: tras ese restart el motor (Docker 29.10.1, Desktop) reasigna el puerto publicado a la IP de la cap-*, ni `gw_priority: 100` ni renombrar la red lo evitan, así que nginx (solo en ingress) dejaba de servir las previews. Solución: nuevo servicio `preview-edge` (nginx `stream`, `playground/gateway/edge.conf`) que publica 8101-8105 en 127.0.0.1 y reenvía a `preview-gateway:810x`; está en una sola red, sin ambigüedad. `preview-gateway` ya no publica puertos. Añadido `gw_priority: 100` en el gateway (mantiene la ruta por defecto en ingress) → confirmado: no, revisar: media (contenedor y fichero extra respecto a la spec). Limitación previa: `docker compose up -d` que RECREA el gateway pierde las cap-* adjuntas (el backend solo las adjunta al crear workspace); no tratado.
15. B2 verificado: ver Verificación. Tests: `test_sandbox_cannot_reach_cap_bridge_gateway_ports` (pasa) y `test_known_limitation_sandbox_reaches_host_published_ports` (fija la limitacion, sin xfail) → revisar: alta.

16. B2 ACEPTADO COMO RIESGO DEL PoC: desde un sandbox se alcanzan `host.docker.internal:8000` y `:8101-8105` (Docker Desktop macOS) y, con `Host: localhost` forjado, `TrustedHostMiddleware` se evade y `GET /api/workspaces` devuelve 200 sin autenticacion; un workspace puede listar/leer otros. Decidido por el usuario, confirmado: sí, revisar: alta. Opciones descartadas: (a) token de API inyectado por el nginx del frontend: no cierra nada porque el sandbox llega igual por host.docker.internal y puede hablar con el puerto del host sin pasar por ese nginx; (b) rediseño de red/bind en el host (pf/firewall, o todo tras un unico puerto autenticado): depende de la plataforma y toca las specs 05/06. El test de integracion fija la limitacion.

## Verificación ejecutada
Ronda B1/B2 (2026-12-09 17:30, resultados reales):
- `ruff check .` (raíz) → All checks passed.
- `cd playground/backend && uv run pytest -q` → 44 passed, 11 skipped (docker).
- `cd sandbox && uv run pytest -q` → 66 passed, 2 skipped.
- `cd playground/backend && SANDBOX_EXTRA_CA=~/zscaler-root-ca.pem RUN_DOCKER_TESTS=1 uv run pytest -m docker -v -s` → 10 passed, 1 xfailed. Nuevos: `test_isolation_survives_gateway_restart` (con A y B vivos: `docker restart preview-gateway` y `docker compose restart preview-gateway`; listen.conf con una sola IP 172.31.77.x que no es de ninguna cap-*; desde A no se alcanza backend, gateway:8101-8105 ni B; previews 8101/8102 y health/diff siguen OK), `test_gateway_script_fails_on_wrong_subnet` (INGRESS_SUBNET=10.99.99.0/24 → exit != 0).
- B2, desde dentro de `sandbox-8101` (TCP connect, `docker exec python3`): `host.docker.internal:8000` ALCANZABLE; `host.docker.internal:8101, 8102, 8103, 8104, 8105` ALCANZABLES; IP gateway de la bridge cap-* (puertos 8000 y 8101-8105) NO alcanzable (18/18 pruebas del barrido original: solo las 6 de host.docker.internal true). Además `GET http://host.docker.internal:8000/api/workspaces` con cabecera `Host: localhost` forjada → 200 y lista los workspaces (con `Host` por defecto el TrustedHostMiddleware da 400, pero se evade falsificando la cabecera). Conclusión: A puede listar/leer B por la API sin auth; no se probó el POST de prompts (misma ausencia de auth).
- Limpieza: `docker compose down -v --remove-orphans`, sin contenedores/redes cap-*, `.env` temporal borrado, imágenes de prueba borradas.

Verificación de la ronda anterior (resultados reales):
- `ruff check .` (raíz) → All checks passed.
- `cd playground/backend && uv run pytest -q` → 44 passed, 7 skipped (docker).
- `cd sandbox && uv run pytest -q` → 66 passed, 2 skipped (docker).
- `cd playground/backend && SANDBOX_EXTRA_CA=~/zscaler-root-ca.pem RUN_DOCKER_TESTS=1 uv run pytest -m docker -v` → 7 passed, incluido `test_sandbox_cannot_reach_backend_or_other_workspaces`: desde dentro de `sandbox-8101` (`docker exec python3` + connect TCP) NO se alcanza `playground-backend:8000` ni sus IPs en las redes `cap-*`, ni `preview-gateway:8101-8105` (nombre ni IPs), ni `sandbox-8102:9000/5173` (nombre ni IP); SÍ funcionan `GET /api/workspaces/{id}/health` (`ok`) y `/diff` vía manager, 127.0.0.1:5173/9000 dentro de A y la preview publicada 8101 y 8102 (200).
- `cd sandbox && SANDBOX_EXTRA_CA=~/zscaler-root-ca.pem RUN_DOCKER_TESTS=1 uv run pytest -m docker -q` → 2 passed.
- Antes de los arreglos (verificación original): 40 passed/6 skipped en backend, 63/2 en sandbox, 6 tests docker passed, y comprobaciones manuales de compose, `docker inspect`, 409, 422, restart sin huérfanos y puertos solo en 127.0.0.1.
- Limpieza: el fixture hace `docker compose down -v --remove-orphans`; sin contenedores/redes etiquetados; imágenes de prueba `coding-agent-playground-sandbox:dev` y `codingagentplayground-playground-backend` borradas; `.env` temporal restaurado/borrado.

## Pendiente y siguiente paso
B2 cerrado por aceptacion. Documentacion: README del playground actualizado; la spec 07 debe decir sin matices que NO hay aislamiento frente al host ni autenticacion en la API y que el PoC no vale para multiusuario real. No ejecutado: validacion manual con proveedor real (prompt + HMR por el agente) por falta de credenciales; el relay SSE solo se probo con workers falsos y el stream real hasta `workspace_ready`. Pendientes no bloqueantes, fuera de alcance (no implementados a proposito):
- Egress del sandbox sin restringir, incluido el acceso a IMDS/metadata del host y a Internet → revisar: alta.
- Sin `read_only`/`tmpfs` en el sandbox → revisar: media.
- Sin autenticación de usuarios en el API (cualquiera con acceso al puerto 8000 del host gestiona todos los workspaces) → revisar: alta.
- Credenciales STS de vida corta emitidas por el manager por workspace; mantener el token del worker fuera del alcance del agente.

## Gotchas
- `httpx.ASGITransport` bufferiza la respuesta: los workers falsos de SSE emiten un stream finito y el relay reconecta tras `retry_interval`.
- `.dockerignore` raíz tiene entradas obsoletas `back`/`front` (inofensivas; no se tocaron).
