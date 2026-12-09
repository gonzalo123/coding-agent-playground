---
id: 2026-12-09_1225_07-validation-docs
status: planned
risk: low
depends_on: [2026-12-09_1218_05-playground-ui, 2026-12-09_1221_06-swarm-stack]
parallelizable: false
---

# Validación end-to-end, smoke test con el SDK real, README y entrega final

## Objetivo

Cerrar el PoC: añadir las pruebas de sistema (Playwright con un agente de prueba determinista y un smoke test opcional con Claude real), generar capturas reales, escribir el README y la licencia, ejecutar la validación global (todas las suites, prueba desde cero, ausencia de secretos y de recursos huérfanos), limpiar código muerto y dependencias sin usar, y producir el informe de entrega con resultados reales. No añade funcionalidad al producto.

Fuente de requisitos: `doc/spec/init.md` §21, §22, §23, §24 (fase 6), §25 y §26.

## Contexto

- Las specs 01-06 dejan, según su orden de implementación: `sandbox/` (SDK, worker, imagen; `sandbox/sdk_validation/FINDINGS.md`), `examples/task-tracker/`, `playground/backend/` (gestor, API, gateway en `playground/gateway/`), `playground/frontend/`, `compose.yaml`, `.env.example`, `stack.yml`, `stack.env.example`, `playground/README.md`, `playground/SWARM.md`, y los HANDOFF.md de cada spec con lo realmente ocurrido. Antes de escribir nada, leer esos HANDOFF.md y FINDINGS.md: el README refleja lo implementado, no lo planeado.
- Nombres compartidos: etiquetas `com.coding-agent-playground.managed=true` y `com.coding-agent-playground.workspace-id`; puertos 8000 (backend), 8080 (frontend), 8101-8105 (preview); contenedores `playground-backend`, `preview-gateway`, `sandbox-<puerto>`; imagen del sandbox real `coding-agent-playground-sandbox:dev` (`SANDBOX_IMAGE` por defecto); stack de Swarm `cap`.
- El worker admite un agente falso solo mediante `create_app(client_factory=...)` (spec 03); no existe ninguna variable de entorno que lo active en modo normal. Los tests e2e se apoyan en eso con una imagen aparte.
- Decisiones de grilling: compose local más stack Swarm (spec 06); sin auth (PoC); preview por gateway con puertos 8101-8105; estructura de `init.md` §19; uv; `SANDBOX_IMAGE` parametrizable; `SANDBOX_BACKEND=container|swarm`; credenciales por allowlist de entorno con aviso de que el sandbox puede leerlas.
- No hay ningún resultado de ejecución real conocido en el momento de escribir esta spec: todo se verificará al implementar.

## Alcance

1. Miembro `tests/` (paquete `system-tests`) del workspace uv de la raíz, para las pruebas de sistema, con pytest y pytest-playwright (`tests/e2e/`, `tests/smoke/`).
2. Imagen de sandbox de prueba con agente falso determinista y override de compose para e2e.
3. Pruebas Playwright de los escenarios A-F de `init.md` §22 y comprobaciones adicionales.
4. Capturas reales en `docs/images/`.
5. Smoke test opcional contra Claude real.
6. `README.md`, `LICENSE` (MIT) y sección de licencias de terceros.
7. Validación global, prueba desde cero, limpieza y HANDOFF.md final con el informe de `init.md` §26.

## Fuera de alcance

- Nuevas funcionalidades, rediseño de la UI, optimizaciones, CI/CD, GitHub Actions, publicación de imágenes, vídeo o GIF, autenticación.
- Cambios en el código de producto salvo: (a) corrección mínima de un fallo que una validación revele (registrada en HANDOFF.md); (b) ajustes mínimos de accesibilidad (`aria-label`, `role`) en `playground/frontend/` si los selectores por rol de Playwright no bastan, sin cambios funcionales.
- Añadir herramientas de licencias ni de cobertura como dependencias.
- Incluir el agente falso en `compose.yaml`, en la imagen normal del sandbox o en cualquier ruta de código de producto.

## Requisitos

### Proyecto de pruebas de sistema

- `tests/pyproject.toml` (miembro `system-tests` del workspace uv raíz: se añade a `members` y se regenera el `uv.lock` raíz; Python ≥ 3.13; `pytest`, `pytest-playwright`). Chromium se instala con `cd tests && uv run playwright install chromium`. Marcadores registrados: `e2e`, `screenshots`, `smoke_real_sdk`.
- `tests/e2e/.env.e2e` con `SANDBOX_IMAGE=cap-sandbox-e2e:dev`, `PREVIEW_PUBLIC_HOST=localhost` y sin credenciales.

### Imagen y compose de e2e (agente falso fuera del producto)

- `tests/e2e/Dockerfile.sandbox-e2e`: `ARG BASE_IMAGE`, `FROM ${BASE_IMAGE}`; copia `tests/e2e/fake_agent/` y `e2e_main.py` en `/opt/e2e` (propiedad de root, solo lectura para el usuario `sandbox`) y cambia el `CMD` a `uvicorn e2e_main:create_app --factory --host 0.0.0.0 --port 9000` con `PYTHONPATH` que incluya `/opt/e2e` y el entorno del worker. `e2e_main.create_app()` llama a `worker.main.create_app(client_factory=...)` con el agente falso. La interfaz exacta del `client_factory` se lee de `sandbox/worker/main.py` y `sandbox/tests/fakes.py`.
- `tests/e2e/compose.e2e.yaml`: override que redefine el servicio `sandbox-image` para construir `tests/e2e/Dockerfile.sandbox-e2e` (contexto raíz) con `BASE_IMAGE=cap-sandbox-base:e2e`. Se usa con `docker compose -p cap-e2e -f compose.yaml -f tests/e2e/compose.e2e.yaml --env-file tests/e2e/.env.e2e`.
- Fixture de sesión (`tests/e2e/conftest.py`): (1) falla con un mensaje claro si los puertos 8000, 8080 o 8101-8105 están ocupados; (2) si no existe `.env`, lo crea desde `.env.example` y lo borra al terminar solo si lo creó; (3) construye la imagen base real (`docker build -f sandbox/Dockerfile -t cap-sandbox-base:e2e .`) y levanta el stack con `up --build -d`; (4) espera `GET /api/health` y la UI en `http://localhost:8080`; (5) en el teardown ejecuta `down -v --remove-orphans` y comprueba que no queda ningún contenedor, red ni service con la etiqueta `managed=true`.

### Agente falso determinista (`tests/e2e/fake_agent/`)

Guion por subcadenas del prompt. Usa el formato real de `AskUserQuestion` documentado en `FINDINGS.md` y llama al callback `can_use_tool` como lo haría el SDK; respeta `interrupt()` devolviendo el control como el cliente real. Edita ficheros dentro de `APP_DIR`.

| Subcadena del prompt | Comportamiento |
|---|---|
| `My Task Manager` | Emite eventos de lectura y edición de herramienta; sustituye en `frontend/src/App.tsx` la **única** aparición de `Task Tracker` por `My Task Manager` (si no hay exactamente una, falla con error claro) y responde con un resumen. |
| `priority` | Llama a `AskUserQuestion` con dos preguntas (una de selección simple con opciones "Three levels"/"Two levels" y una `multiSelect` con "List", "Badge", "Color"); al recibir las respuestas, modifica `App.tsx` de forma visible según la respuesta (por ejemplo cambia el título a `Task Tracker (priority: <nivel>)`). |
| `wait` | Llama a `AskUserQuestion` con una pregunta y espera indefinidamente (para cancelar con pregunta pendiente). |
| `slow` | Emite un `assistant_text` por segundo hasta ser interrumpido (para cancelar en ejecución). |
| `remember` | Responde con la lista numerada de los prompts anteriores de la misma sesión (prueba el cliente único multi-turn). |

Cualquier otro prompt: responde "Test agent: no script for this prompt." sin modificar ficheros.

### Pruebas Playwright (`tests/e2e/`, marcador `e2e`)

Selectores por rol y nombre accesible: el botón de workspace de la cabecera (nombre `<project_id> / <id>` o "No workspace", que abre un menú con los elementos "New workspace" y "Destroy workspace"), los botones "Send", "Stop" y "Continue", los botones de icono "Reload preview" y "Open preview in new tab", y las pestañas "Preview", "Git Diff", "Logs". El campo de alta de la app de ejemplo se localiza por su placeholder "New task…". Cada test crea sus workspaces y los destruye al terminar (excepto los de límite, que los destruyen en `finally`). Durante todos los tests se recogen `page.on("console")` (nivel error) y `page.on("pageerror")`, y una fixture falla el test si hay alguno, incluidas violaciones de CSP.

1. **Carga y preview**: la UI carga; menú de workspace → **New workspace** → el badge llega a `READY`; el iframe muestra "Task Tracker" (`frame_locator`); su atributo `sandbox` es exactamente `allow-scripts allow-same-origin allow-forms allow-popups`.
2. **Escenario A**: prompt "Change the application title to My Task Manager and give completed tasks a green background. Run the relevant checks." (contiene `My Task Manager`); antes de enviarlo se define `window.__marker = 1` dentro del iframe; el iframe muestra "My Task Manager" sin recarga completa (`__marker` sigue definido); la pestaña Git Diff muestra `frontend/src/App.tsx` como `modified` con `+1 −1`.
3. **Escenario B**: prompt "Add a priority system to the task tracker. Before implementing anything, use AskUserQuestion to interview me about the requirements."; aparece el formulario con las dos preguntas; **Continue** está deshabilitado hasta contestarlas; tras enviar, el badge pasa por `WAITING_FOR_USER` y vuelve a `RUNNING`/`READY`; en Logs (eventos del agente) hay un único `agent_started` y los eventos `question_required`, `question_answered` y `agent_completed` comparten el `run_id` (se comprueba con `GET /api/workspaces/{id}/events` leído por `urllib` hasta el cierre del stream de prueba, o con el log de eventos de la UI); el título del iframe cambia y el diff muestra el cambio.
4. **Escenario D**: tras el A en el mismo workspace, prompt "remember": la respuesta del agente lista el primer prompt; el diff conserva los cambios acumulados y el `base_commit` no cambia.
5. **Escenario E**: dos workspaces; uno ejecuta el escenario A; el otro sigue con diff vacío y título original en su iframe; los `preview_port` son distintos; la respuesta a una pregunta pendiente del workspace 1 enviada a `POST /api/workspaces/{id2}/questions/{qid}/answer` devuelve 404 y sigue respondible por la ruta del 1; destruir uno deja el otro en `READY` con su preview funcionando.
6. **Escenario F**: con `slow`, **Stop** devuelve el workspace a `READY` y **Send** vuelve a estar habilitado; con `wait`, **Stop** deja el formulario en estado "Cancelled" y el workspace en `READY`; en ambos se envía luego otro prompt con éxito.
7. **Recarga**: recargar la página durante un prompt `slow` restaura el workspace seleccionado y el chat sin mensajes duplicados (se cuenta el número de elementos del chat antes y después de eventos equivalentes).
8. **Límite**: crear 5 workspaces y comprobar que el sexto muestra "Maximum number of workspaces reached (5)".
9. **Sin huérfanos**: tras destruir todos los workspaces, `docker ps -a` y `docker network ls` filtrados por la etiqueta `managed=true` no devuelven nada.

`tests/e2e/test_screenshots.py` (marcador `screenshots`): con viewport 1440×900 genera `docs/images/01-initial.png`, `02-preview.png`, `03-grilling-form.png`, `04-git-diff.png`, `05-logs.png` a partir de los mismos flujos. Los ficheros son capturas reales de Playwright. Si el implementador captura además pantallas con el proveedor real, las nombra `real-*.png`; no se crean capturas ficticias.

### Smoke test con Claude real (`tests/smoke/test_real_sdk.py`)

- Marcador `smoke_real_sdk`; se omite si `RUN_REAL_SDK_TESTS` no es `1` o si no hay credenciales en el entorno (`ANTHROPIC_API_KEY`, o `CLAUDE_CODE_USE_BEDROCK=1` con credenciales AWS) con un mensaje explícito. Se ejecuta contra el stack **normal** (`docker compose up --build -d` con `.env` real), no contra el e2e. Imprime un aviso de coste y se ejecuta una vez.
- Flujo: crear workspace por API; esperar `READY`; enviar el prompt "Add a priority field to tasks. Before implementing anything, use AskUserQuestion to ask me exactly one question about the number of priority levels, with two or three options. Then implement it with a test and run the tests."; leer `GET /api/workspaces/{id}/events` por SSE con `urllib` (sin dependencias nuevas); al llegar `question_required`, responder con la primera opción de la primera pregunta; esperar `agent_completed` (timeout `SMOKE_TIMEOUT_SECONDS`, 900 por defecto).
- Comprobaciones: un único `agent_started`; `question_required`, `question_answered` (`status: answered`) y `agent_completed` con el mismo `run_id` y sin un segundo `agent_started` entre medias; el diff no está vacío; ejecutar con `docker exec` en el contenedor del sandbox los comandos de `tests` de `.workspace.yaml` y exigir código de salida 0 (si fallan, el test falla y el resultado se informa tal cual). Destruye el workspace al terminar.
- Comando exacto documentado: `cd tests && RUN_REAL_SDK_TESTS=1 uv run pytest -m smoke_real_sdk -v -s`.

### README, licencia y capturas

- `README.md` (inglés) con **todas** estas secciones, cada una con un título propio: descripción del PoC; objetivos; arquitectura (diagrama Mermaid del Playground, gateway, workers y sandboxes, con la variante Swarm); requisitos; configuración de AWS Bedrock; configuración alternativa de Anthropic API; instalación y arranque (`cp .env.example .env`, `docker compose up --build`, abrir `http://localhost:8080`); limpieza (compose down, borrado por etiqueta, imágenes); ciclo de vida de un workspace; `ClaudeSDKClient`; `AskUserQuestion` con un diagrama de secuencia Mermaid del grilling (navegador → backend del Playground → worker → SDK/Claude, el `Future`, la misma ejecución que continúa); SSE (buffer, `Last-Event-ID`, relay); iframe y Vite HMR (gateway, puertos 8101-8105, orígenes distintos, CSP, `sandbox` del iframe); diff Git (contra el commit base, ficheros nuevos con `--intent-to-add`); ejemplos de prompts (escenarios A-F); comandos de todos los tests; despliegue en Swarm (enlace a `playground/SWARM.md`); limitaciones conocidas; consideraciones de seguridad; evoluciones hacia producción; **Validation status**; **Third-party licenses**; capturas con `docs/images/*.png`.
- Secciones obligatorias con título exacto: `What Claude Agent SDK provides, and what we had to build` (basada en `FINDINGS.md` y en el código real) y `What this PoC deliberately does not implement` (autenticación real, bases de datos, persistencia distribuida, pull requests remotas, proxy de inferencia, infraestructura de producción, cada una con su motivo).
- **Validation status**: tabla con una fila por suite o prueba (qué, comando, entorno, resultado real o `not run` con el motivo). Distingue explícitamente: pruebas unitarias, integración con Docker, e2e con agente falso, smoke con Claude real. No contiene ninguna afirmación de funcionamiento real con Claude si el smoke test no se ejecutó.
- Las capturas llevan un pie que dice que se obtuvieron con el agente de prueba determinista, no con Claude, salvo las `real-*.png` realmente generadas.
- Seguridad: socket Docker privilegiado y solo para demo local; credenciales accesibles desde el sandbox; red del sandbox sin restringir; kernel compartido; código del repositorio y prompt injection; procesos que comparten contenedor; sin autenticación; el Playground solo escucha en `127.0.0.1` por defecto (Swarm: ver `playground/SWARM.md`).
- ARM64/AMD64: el README afirma únicamente la arquitectura del host donde se construyó y se probó.
- **Third-party licenses**: lista de dependencias directas con condiciones propias o no permisivas, obtenidas de los metadatos reales (`python -c "from importlib.metadata import metadata; ..."` sobre el entorno raíz y sobre `examples/task-tracker/backend`, `pnpm licenses list` en cada proyecto pnpm, la licencia de las imágenes base oficiales consultada en su documentación). Incluye expresamente `claude-agent-sdk`, el CLI de Claude Code si el SDK lo requiere o lo empaqueta, nginx, Docker, Node.js, Python y las librerías principales, con la licencia que declaren los metadatos, y enlaces a los términos de Anthropic y del proveedor de inferencia sin parafrasearlos.
- `LICENSE`: texto estándar de MIT con `Copyright (c) 2026 Gonzalo Ayuso` (nombre del campo `authors` del `back/pyproject.toml` original; sin correo).

### Validación global y limpieza

- Ejecutar con sus comandos reales y registrar el resultado: `sandbox` (unit y `-m docker`), `playground/backend` (unit, `-m docker` y Swarm con Docker falso), `playground/frontend` (`pnpm test`, `pnpm build`), `examples/task-tracker` (backend `uv run pytest`, frontend `pnpm build`), `tests/e2e` y, si el entorno lo permite, `RUN_SWARM_TESTS=1 -m docker_swarm`.
- Prueba desde cero: copiar a un directorio temporal solo los ficheros no ignorados (`git ls-files -co --exclude-standard`), `cp .env.example .env`, `docker compose up --build -d`, `GET /api/health`, crear un workspace hasta `READY`, comprobar `preview_url` con 200, destruirlo, `docker compose down -v --remove-orphans`, y comprobar que no quedan recursos del PoC.
- Secretos: `git grep -nE "AKIA[0-9A-Z]{16}|sk-ant-[A-Za-z0-9_-]{10,}|aws_secret_access_key *= *[^ ]"` sin coincidencias; `.env` y `stack.env` en `.gitignore`; `.env.example` y `stack.env.example` sin valores reales.
- Código muerto y dependencias: en cada proyecto (`sandbox`, `playground/backend`, `examples/task-tracker/backend`, `tests`, `playground/frontend`, `examples/task-tracker/frontend`) revisar que cada dependencia declarada se importa o se usa, y que cada módulo se referencia; eliminar lo no usado y registrarlo en HANDOFF.md. No quedan directorios vacíos. Opcionalmente, revisar sobreingeniería con `/ponytail:ponytail-review`.
- `grep -rn "fake_agent\|fakes" sandbox/worker playground/backend/app playground/frontend/src compose.yaml stack.yml` no devuelve usos del agente falso fuera de `tests/`.
- Recorrer los 14 pasos de `init.md` §25 y anotar, para cada uno, si se verificó con Claude real, con el agente falso o no se verificó.
- Estructura final: `tree -I 'node_modules|.venv|dist|__pycache__|.git'` comparado con `init.md` §19 con las desviaciones registradas (`tests/` con `e2e/` y `smoke/` como un solo miembro del workspace uv, `pyproject.toml` y `uv.lock` en la raíz, `docs/images/`, `stack.yml`, `playground/gateway/`).
- HANDOFF.md final de esta spec con el informe de `init.md` §26: resumen de lo implementado; estructura final; decisiones técnicas relevantes; comandos exactos de arranque; un ejemplo de demostración; tests ejecutados con su resultado real; diferenciación entre pruebas con mocks/agente falso y con Claude real; limitaciones y problemas pendientes; desviaciones respecto a `init.md` (Swarm adicional, red por workspace en lugar de redes de control y preview separadas, evento `workspace_failed`, entre otras, según lo ocurrido). Sin inventar resultados.

## Criterios de aceptación

1. `uv sync --frozen --all-packages && cd tests && uv run playwright install chromium && uv run pytest -m e2e -v` pasa (con Docker disponible) y deja el sistema sin recursos con la etiqueta `managed=true`.
2. `cd tests && uv run pytest -m screenshots` genera los cinco PNG en `docs/images/`, cada uno no vacío y de 1440×900.
3. El agente falso no puede activarse en modo normal: el criterio del `grep` de "Validación global" no devuelve usos fuera de `tests/` y `docker compose up --build` normal construye la imagen sin el agente falso (la imagen `coding-agent-playground-sandbox:dev` no contiene `/opt/e2e`: `docker run --rm --entrypoint ls coding-agent-playground-sandbox:dev /opt` no lo lista).
4. Sin credenciales, `cd tests && uv run pytest -m smoke_real_sdk -v -rs` muestra el test como omitido con el motivo; con `RUN_REAL_SDK_TESTS=1` y credenciales válidas se ejecuta y su resultado (pasa o falla) figura tal cual en "Validation status".
5. `README.md` contiene todas las secciones listadas y los dos títulos obligatorios exactos; los diagramas Mermaid son sintácticamente válidos (se comprueban al renderizar en el editor o en GitHub); cada afirmación sobre el comportamiento se corresponde con código y pruebas existentes.
6. "Validation status" lista cada suite con su resultado real; ninguna fila afirma funcionamiento con Claude real sin que el smoke test se haya ejecutado.
7. `LICENSE` es MIT; "Third-party licenses" menciona `claude-agent-sdk` con la licencia que declara su metadata instalada.
8. Prueba desde cero superada (sin recursos huérfanos al terminar).
9. Los comandos de secretos devuelven cero coincidencias y no hay dependencias ni directorios sin uso.
10. HANDOFF.md contiene el informe completo de `init.md` §26 con resultados reales.
11. Los suites anteriores (specs 01-06) siguen pasando tras cualquier corrección hecha en esta spec.

## Diseño técnico

- Un solo miembro uv `tests/` para e2e y smoke; Playwright en Python por coherencia con el resto del repo (decisión inferida). Alternativa descartada: Playwright en Node/pnpm, que añadiría otro ecosistema solo para las pruebas.
- Agente falso en imagen separada y con override de compose, para que la imagen y el compose de producto no lo contengan: la frontera es estructural (otro `Dockerfile`, otra etiqueta), no una variable de entorno.
- Los tests e2e validan la infraestructura (gestor, relay SSE, UI, iframe, HMR, diff, aislamiento, cancelación) con respuestas guionizadas; la documentación lo dice explícitamente y no usa su resultado como evidencia del comportamiento de Claude.
- El smoke test corre contra el stack normal y cuesta tokens: opt-in y de una sola ejecución.

**Global Constraints**: ninguna ruta de producto activa el agente falso; sin secretos en el repositorio ni en capturas; no afirmar nada no ejecutado; todo en inglés (README, comentarios, textos); versiones fijadas por lockfile; KISS/YAGNI.

**Regla de minimalismo**: la implementación debe ser la mínima necesaria para cumplir los criterios de aceptación. Sin dependencias nuevas no indicadas, abstracciones innecesarias, refactors oportunistas, cambios globales, reorganizaciones de carpetas ni cambios cosméticos en ficheros no relacionados. Una mejora conveniente pero fuera de alcance se documenta como trabajo futuro, no se implementa.

## Archivos o componentes afectados

- `tests/pyproject.toml`, `pyproject.toml` y `uv.lock` de la raíz (añadir el miembro y regenerar), `tests/e2e/{conftest.py,test_*.py,compose.e2e.yaml,Dockerfile.sandbox-e2e,.env.e2e,e2e_main.py}`, `tests/e2e/fake_agent/`, `tests/smoke/test_real_sdk.py`.
- `docs/images/*.png`.
- `README.md`, `LICENSE`.
- `.gitignore`: informes de Playwright (`tests/test-results/`, `tests/playwright-report/`) y `.env`/`stack.env` si faltan.
- `playground/frontend/src/components/*`: solo `aria-label`/`role` mínimos si hacen falta.
- Cualquier fichero de producto con una corrección mínima justificada por una validación fallida (registrada en HANDOFF.md).

## Plan de implementación

El desglose está en `TASKS.md`. Fases: (1) proyecto de pruebas y fixture del stack; (2) agente falso e imagen e2e; (3) pruebas e2e y capturas; (4) smoke test real; (5) README y licencias; (6) validación global, limpieza e informe final.

## Dependencias y paralelización

Depende de la spec 05 (`2026-12-09_1218_05-playground-ui`) por la interfaz que automatiza Playwright y de la 06 (`2026-12-09_1221_06-swarm-stack`) por la documentación y la validación de Swarm; transitivamente de todas las anteriores. No es paralelizable: es la verificación final sobre el sistema completo.

## Plan de pruebas

Esta spec es de pruebas. Comandos:

- Instalación: `uv sync --frozen --all-packages` (raíz) y `cd tests && uv run playwright install chromium`.
- E2E: `cd tests && uv run pytest -m e2e -v`.
- Capturas: `cd tests && uv run pytest -m screenshots -v`.
- Smoke real (opt-in): `cd tests && RUN_REAL_SDK_TESTS=1 uv run pytest -m smoke_real_sdk -v -s`.
- Resto de suites: los comandos de las specs 01-06.
- Validación global: los comandos de "Validación global y limpieza".

**Validación manual**: abrir `http://localhost:8080` con el stack normal y, si hay credenciales, repetir a mano el escenario B con Claude real y observar que el formulario procede de las preguntas generadas por el modelo; comprobar visualmente que las capturas son legibles.

## Decisiones y desviaciones

Confirmadas por el usuario (grilling): compose local con stack de Swarm en una spec aparte; sin autenticación porque es un PoC; preview por gateway con puertos 8101-8105; estructura de `init.md` §19; uv, no poetry, con un único `.venv` en la raíz mediante un workspace uv (excepción: `examples/task-tracker/backend/`); `SANDBOX_IMAGE` parametrizable con registry; `SANDBOX_BACKEND=container|swarm`; credenciales por allowlist de entorno con aviso de que el sandbox puede leerlas.

Inferidas (no confirmadas explícitamente):

- Pruebas de sistema en Python (pytest-playwright) en un proyecto uv `tests/` único, y no en Node.
- Copyright de la licencia a nombre de "Gonzalo Ayuso", tomado del `pyproject.toml` original; confirmar el titular antes de publicar el repositorio.
- Las capturas se hacen con el agente falso determinista y se etiquetan como tales.
- Las suites de integración de las specs 03, 04 y 06 se ejecutan aquí solo si el entorno lo permite; si no, se informan como "not run".

Preguntas abiertas:

- Los comandos `cd <miembro> && uv run pytest` asumen que `uv run` dentro de un miembro usa el `.venv` raíz; si no fuera así, usar `uv run --package <paquete> pytest <ruta>` desde la raíz (ver T8 de la spec 01).
- Riesgo: sin credenciales de proveedor, la integración real con Claude (preguntas generadas por el modelo, reanudación de la misma ejecución, límites de tiempo del SDK) queda sin verificar y así debe constar en el README y en el informe final.
