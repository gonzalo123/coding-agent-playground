---
spec: 2026-12-09_1225_07-validation-docs
status: done
updated: 2026-12-09 17:10
---
# Handoff — Validación end-to-end, smoke test con el SDK real, README y entrega final

## Estado
T1-T7 completas. Sin commit ni push. Sin cambios de producto salvo `.dockerignore` (ver Desviaciones 5); no hizo falta tocar `playground/frontend/` (selectores por rol y texto bastaron).

## Desviaciones respecto a SPEC.md
1. `playwright` fijado a 1.61.0 en `uv.lock` (`uv lock --upgrade-package playwright==1.61.0`, sin restricción en `tests/pyproject.toml`) → `cdn.playwright.dev` no responde desde esta red (timeouts) y 1.61 usa el chromium-1228 ya en la caché local; con red libre `playwright install chromium` descargaría el mismo → confirmado: no.
2. La fixture del stack acepta `FRONTEND_PORT` (por defecto 8080; pasa `PLAYGROUND_ORIGIN` a compose) y `SANDBOX_EXTRA_CA` (build con secret `extra_ca` de la base y del frontend, como los README anteriores). Sigue fallando con mensaje claro si hay puertos ocupados → en esta red la build sin el secret falla por Zscaler → confirmado: no.
3. `tests/e2e/helpers.py` (no listado): funciones de Docker, API, SSE y acciones de UI compartidas por los tests → confirmado: no.
4. Los tests esperan la conexión HMR de Vite (`[vite] connected` en `page.console_messages()`) antes de que el agente edite: sin eso, la edición instantánea del agente falso podía llegar antes del WebSocket y el iframe no se actualizaba (fallo real observado en escenario E) → confirmado: no.
5. `.dockerignore`: eliminadas las líneas obsoletas `back` y `front` (anotadas como inofensivas en la spec 04; limpieza de código muerto) → confirmado: no.
6. En el test de límite, el único error de consola esperado (el 409 de la sexta creación) se comprueba y se vacía explícitamente; cualquier otro error sigue haciendo fallar el test → confirmado: no.
7. Prueba desde cero: hubo que pre-construir las imágenes del sandbox y del frontend con el secret `extra_ca` en el directorio copiado; un `docker compose up --build` plano falló en `pnpm install` por la interceptación TLS (documentado desde la spec 03). En una red sin interceptación no se probó → confirmado: no.
8. Smoke real: stack levantado con `.env` temporal sin credenciales y un override en `/tmp` con solo nombres de variables (`AWS_*`, `CLAUDE_CODE_USE_BEDROCK`, `ANTHROPIC_MODEL=${ANTHROPIC_DEFAULT_SONNET_MODEL}`); credenciales STS con `eval "$(aws configure export-credentials --profile sandbox --format env)"` en el mismo comando. Nada a disco; `.env`, override y scripts borrados → confirmado: no.
9. No se ejecutó `/ponytail:ponytail-review` (opcional en la spec). La revisión de código muerto fue manual (módulos, dependencias, directorios vacíos) y no halló nada que eliminar salvo (5) → confirmado: no.
10. Copyright de `LICENSE` a nombre de "Gonzalo Ayuso" (inferido del `pyproject.toml` original): confirmar el titular antes de publicar → confirmado: no, revisar: media.
11. README, "Third-party licenses": la licencia del CLI de Claude Code empaquetado no figura en los metadatos del wheel (se remite al `LICENSE` del SDK y a los términos de Anthropic) y la de `uv` no se pudo verificar (los metadatos de PyPI de 0.9.29 no declaran licencia). Las de nginx, Docker, Node.js y Python provienen de su documentación pública conocida, no de las imágenes, y se declara así en el README → confirmado: no, revisar: media.
12. README: las limitaciones aceptadas por el usuario (sin aislamiento frente al host, sin autenticación, no multiusuario, agente lee credenciales y token, egress/IMDS abiertos, `enable_icc=false` no probado, credenciales visibles en `docker service inspect`, Swarm solo en un nodo) se declaran sin matices al principio y en "Known limitations" → confirmado: sí (decisión previa), revisar: alta (que el texto final sea el deseado).

## Verificación ejecutada
- `uv sync --frozen --all-packages` → pasa. `cd tests && uv run playwright install chromium` → pasa (caché local, ver Desviaciones 1). `uv run pytest --collect-only -m e2e` → 9 tests recogidos.
- `ruff check .` (raíz) → All checks passed (re-ejecutado al final, tras todos los cambios).
- `cd sandbox && uv run pytest -q` → 66 passed, 2 skipped. `cd playground/backend && uv run pytest -q` → 55 passed, 17 skipped. `cd examples/task-tracker/backend && uv run pytest -q` → 13 passed.
- `cd playground/frontend && pnpm install --frozen-lockfile && pnpm test && pnpm build` → 17 tests passed (3 ficheros), build OK. `cd examples/task-tracker/frontend && pnpm install --frozen-lockfile && pnpm build` → build OK.
- `cd sandbox && RUN_DOCKER_TESTS=1 SANDBOX_EXTRA_CA=~/zscaler-root-ca.pem uv run pytest -m docker -q` → 2 passed. `cd playground/backend && RUN_DOCKER_TESTS=1 SANDBOX_EXTRA_CA=... uv run pytest -m docker -q` → 11 passed. `RUN_SWARM_TESTS=1 SANDBOX_EXTRA_CA=... uv run pytest -m docker_swarm -q` → 6 passed (Swarm de un nodo, Docker Desktop; stack de prueba propio, sin `swarm init/leave`).
- `cd tests && SANDBOX_EXTRA_CA=~/zscaler-root-ca.pem uv run pytest -m e2e -v` → 9 passed en 123 s (agente falso; fixture verifica sin recursos `managed=true` al terminar). Antes de dejarlo pasar hubo 3 fallos de los propios tests (selector con `/` en regex, carrera HMR, prompts de prueba que contenían la subcadena `slow`, `get_by_text` no exacto) corregidos en los tests, no en el producto.
- `cd tests && uv run pytest -m screenshots -v` → 1 passed; `file docs/images/*.png` → cinco PNG de 1440 x 900. Revisadas visualmente las cinco: sin credenciales ni datos sensibles.
- `cd tests && uv run pytest -m smoke_real_sdk -v -rs` (sin credenciales) → 1 skipped con motivo "RUN_REAL_SDK_TESTS!=1"; con `RUN_REAL_SDK_TESTS=1` y sin credenciales → 1 skipped "no provider credentials".
- Smoke real: `RUN_REAL_SDK_TESTS=1 CLAUDE_CODE_USE_BEDROCK=1 uv run pytest -m smoke_real_sdk -v -s` con credenciales STS del perfil `sandbox` inline y el stack normal (puerto 8080 libre, no hizo falta 8090) → 1 passed en 29 s. Eventos: un `agent_started`, `question_required`, `question_answered`, `agent_completed` con el mismo `run_id`, diff no vacío, `tests.backend` y `tests.frontend` de `.workspace.yaml` con código de salida 0 al ejecutarlos con `docker exec`. Limitado: no se comprobó que el propio agente ejecutara los tests, ni HMR ni segundo prompt con Claude real.
- Prueba desde cero (copia de `git ls-files -co --exclude-standard` en un directorio temporal, `.env` desde `.env.example`, imágenes pre-construidas con el secret): health 200, workspace a READY, `preview_url` http://localhost:8101 → 200, UI 200, DELETE 204, `docker compose down -v --remove-orphans`, 0 contenedores y 0 redes con la etiqueta `managed`. `docker run --rm --entrypoint ls coding-agent-playground-sandbox:dev /opt` → solo `worker`.
- `grep -rn "fake_agent\|fakes" sandbox/worker playground/backend/app playground/frontend/src compose.yaml stack.yml` → sin coincidencias. `git ls-files -co --exclude-standard | xargs grep -nE "AKIA[0-9A-Z]{16}|sk-ant-[A-Za-z0-9_-]{10,}|aws_secret_access_key *= *[^ ]"` (ficheros no ignorados, tracked y nuevos, sin `docs/spec/`) → sin coincidencias; `.env` y `stack.env` en `.gitignore`.
- Mermaid: los 3 diagramas del README se parsearon con `mermaid.parse` (mermaid 12.4.1 + jsdom, en un directorio temporal borrado): detectó y se corrigió un `;` en un mensaje del diagrama de secuencia; los 3 OK tras la corrección. Solo sintaxis, sin renderizado visual.
- Limpieza final: sin contenedores, redes, services ni stacks del PoC; sin `.env`/`stack.env`; eliminadas las imágenes `cap-*`, `cap-sandbox-base:e2e`, `cap-sandbox-e2e:dev`, `codingagentplayground-playground-frontend` y `cap-test-*` que creé; se mantienen `sandbox:dev`, `coding-agent-playground-sandbox:dev` y `codingagentplayground-playground-backend` (existían antes de empezar; las dos últimas reconstruidas); temporales de `/tmp` borrados.

## Pendiente y siguiente paso
Nada bloqueante. Para el revisor: confirmar el titular de `LICENSE`; revisar el texto de limitaciones del README; opcional, renderizar los Mermaid en GitHub y repetir la prueba desde cero en una red sin interceptación TLS.

## Informe de entrega (init.md §26)

**Resumen.** PoC completo: Playground (React + FastAPI + gateway nginx) que crea un sandbox Docker (o servicio Swarm) por workspace con un worker FastAPI que mantiene un `ClaudeSDKClient`, relaya SSE, gestiona `AskUserQuestion` con `Future`s, ejecuta la app de ejemplo `examples/task-tracker` y calcula el diff Git. Esta spec añade las pruebas de sistema, las capturas, el smoke con Claude real, README y LICENSE.

**Estructura final.** `README.md`, `LICENSE`, `.env.example`, `compose.yaml`, `stack.yml`, `stack.env.example`, `pyproject.toml` + `uv.lock` (workspace uv con miembros `sandbox`, `playground/backend`, `tests`), `playground/{backend,frontend,gateway,README.md,SWARM.md}`, `sandbox/{Dockerfile,worker,tests,sdk_validation}`, `examples/task-tracker/{.workspace.yaml,backend,frontend}`, `tests/{pyproject.toml,e2e,smoke}`, `docs/images/`. Desviaciones respecto a `init.md` §19: un solo miembro `tests/` con `e2e/` y `smoke/`, `pyproject.toml`/`uv.lock` en la raíz (no por proyecto, salvo `examples/task-tracker/backend`), `docs/images/`, `stack.yml`, `playground/gateway/`.

**Decisiones técnicas relevantes.** Un `ClaudeSDKClient` por workspace y `can_use_tool` bloqueante para el grilling; ring buffer SSE con `Last-Event-ID`; red bridge por workspace con backend y gateway escuchando solo en su IP de ingreso; preview por gateway en 8101-8105 con CSP `frame-ancestors` e iframe con `sandbox`; token de worker por workspace; allowlist de credenciales; agente falso solo en una imagen y un override de compose de `tests/`.

**Arranque.** `cp .env.example .env && docker compose up --build` y abrir `http://localhost:8080` (con interceptación TLS: pre-construir con `--secret id=extra_ca,src=ca.pem`, ver README).

**Ejemplo de demostración.** Crear workspace, enviar "Add a priority system to the task tracker. Before implementing anything, use AskUserQuestion to interview me about the requirements.", responder el formulario, ver el diff y el iframe actualizado (capturas en `docs/images/`, hechas con el agente falso).

**Tests ejecutados.** Ver "Verificación ejecutada" (resultados reales). Con mocks/agente falso: unitarias de sandbox y backend, e2e y capturas. Con Docker real sin modelo: integración de sandbox, compose y Swarm. Con Claude real (Bedrock): solo el smoke test de esta spec (una ejecución) y las verificaciones manuales de las specs 03 y 05 (no repetidas aquí).

**Los 14 pasos de §25.** Ver la tabla del README ("Validation status"): con Claude real quedan verificados 1, 2, 4, 5, 7, 8, 11 y 14 (smoke y manuales anteriores) y 6 solo en la verificación manual de la spec 05; el 9 solo parcialmente (los tests los ejecutó el test, no se comprobó que los ejecutara el agente); el 10, el 12 y el 13 solo con el agente falso; el 3 con el agente falso y la verificación manual anterior.

**Limitaciones y pendientes.** Las del README: sin aislamiento frente al host ni autenticación (no multiusuario), el agente lee credenciales y token, egress/IMDS abiertos, Read/Write/Edit sin confinamiento, `enable_icc=false` no probado en Swarm, credenciales visibles en `docker service inspect`, Swarm verificado en un solo nodo (Docker Desktop), solo linux/arm64, texto libre desactivado, 5 workspaces máximo. Verificaciones no hechas: multinodo, host Linux, registry privado, red sin interceptación TLS, HMR y segundo prompt con Claude real, ejecución del escenario C.

**Desviaciones respecto a `init.md`.** Además de las de estructura: Swarm adicional (spec 06), red por workspace en lugar de redes de control y preview separadas, evento `workspace_failed`, servicio extra `preview-edge`, token de worker obligatorio, texto libre de respuestas desactivado, imágenes con secret `extra_ca` opcional para redes con TLS interceptado.

## Gotchas
- `page.get_by_text` sin `exact=True` coincide también con las líneas de la pestaña Logs (están en el DOM aunque ocultas) y da errores de modo estricto o contadores dobles.
- Un regex con `/` en `get_by_role(name=re.compile(...))` rompe el selector en playwright 1.61 (Python).
- El agente falso decide por subcadena del prompt: un prompt de prueba como "after slow" activa el guion `slow`.
- `npm` está bloqueado en esta máquina (usar pnpm); `uv run` dentro de `tests/` usa el `.venv` raíz (con `uv run` antes de re-bloquear se creó un `tests/.venv` espurio, borrado).
