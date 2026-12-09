---
id: 2026-12-09_1211_03-sandbox-worker
status: done
risk: high
depends_on: [2026-12-09_1208_01-sdk-validation, 2026-12-09_1209_02-demo-task-tracker]
parallelizable: false
---

# Sandbox Worker: imagen Docker y API de control con sesión del SDK

## Objetivo

Construir la imagen Docker del sandbox y el worker FastAPI que corre dentro de ella. El worker mantiene viva una sesión `ClaudeSDKClient` sobre una copia de la aplicación Task Tracker, expone una API interna (prompts, eventos SSE, preguntas de `AskUserQuestion`, cancelación, diff, logs), arranca y termina los servicios de la aplicación y calcula el diff Git contra el commit base. Se valida con `curl` o un cliente Python, sin Playground ni UI.

Fuente de requisitos: `docs/spec/init.md` §5.2, §9, §10, §11 (lado worker), §15, §17 (lado imagen), §18, §21 (unit tests del worker) y §24 (fases 2 y 3).

## Contexto

- La spec 01 deja el workspace uv de la raíz (`pyproject.toml`, `uv.lock`, `.venv`, ver su T8), el miembro `sandbox/pyproject.toml` y `sandbox/sdk_validation/FINDINGS.md`. **Antes de implementar, leer FINDINGS.md completo**: de él salen la versión del SDK, la firma de `can_use_tool`, el formato real de entrada y de respuesta de `AskUserQuestion`, las opciones de `ClaudeAgentOptions` que restringen herramientas y aíslan la configuración personal, si el SDK necesita Node.js y el CLI de Claude Code, y el tiempo máximo que una petición de control puede esperar. Si FINDINGS.md dice "no ejecutado contra el proveedor real", el formato de `AskUserQuestion` y los timeouts siguen siendo hipótesis: implementar según la documentación oficial y dejar constancia en HANDOFF.md.
- La spec 02 deja `examples/task-tracker/` con `backend/`, `frontend/` y `.workspace.yaml` (esquema definido en esa spec: `version`, `setup`, `services.{backend,frontend}.{cwd,command,port}`, `preview.port`, `tests`), y las variables de entorno de Vite `PREVIEW_ALLOWED_HOSTS` y `PREVIEW_PUBLIC_PORT`.
- Arquitectura (decisiones de grilling): el gestor (spec 04) crea un contenedor por workspace a partir de `SANDBOX_IMAGE` y le pasa por entorno la allowlist de credenciales del proveedor. El worker no accede a Docker. Su API solo es alcanzable desde la red interna de control (sin autenticación: es un PoC). La preview se sirve por el puerto 5173 del contenedor a través del gateway de la spec 04.
- No existe todavía código del worker ni Dockerfile.

## Alcance

1. `sandbox/Dockerfile`: imagen multi-arquitectura (ARM64/AMD64, sin forzar emulación) con Python, Node.js, git, uv, pnpm, el SDK, el worker y una copia de `examples/task-tracker/` con sus dependencias ya instaladas.
2. Worker FastAPI en `sandbox/worker/` con la API de la tabla "Requisitos".
3. Gestión de servicios de la aplicación (backend y frontend) sin procesos huérfanos.
4. Sesión del SDK, preguntas interactivas, cancelación, límites y eventos.
5. Diff Git que incluye archivos nuevos, respecto al commit base.
6. Tests unitarios y de API (con un SDK falso solo en tests) y tests de integración con Docker.
7. `sandbox/README.md` corto (inglés) con variables de entorno, API interna y limitaciones.

## Fuera de alcance

- Gestor de workspaces, gateway de preview, `compose.yaml`, creación de contenedores y redes (spec 04); Swarm (spec 06); UI (spec 05).
- Autenticación, TLS o tokens en la API del worker.
- Persistencia de eventos o sesiones, reanudación tras destruir el contenedor.
- Herramientas MCP propias, herramientas de lectura/escritura propias, agent loop propio.
- Restringir la red del sandbox: no se implementa y no se afirma que esté restringida.
- Modificar `examples/task-tracker/` (se copia tal cual) ni `docs/spec/init.md`.
- El smoke test contra el proveedor real automatizado (spec 07); aquí solo hay validación manual con `curl`.

## Requisitos

### API interna del worker (puerto 9000, `0.0.0.0` dentro del contenedor)

| Método y ruta | Comportamiento |
|---|---|
| `GET /health` | 200 `{"status": "ok", "state": "<estado>"}` en cuanto el proceso responde, también durante la inicialización. |
| `GET /state` | 200 `{"workspace_id", "state", "run_id", "base_commit", "preview_ready"}`. |
| `POST /prompt` cuerpo `{"prompt": str}` | 202 `{"run_id": str}`. 409 si el estado no es `READY` (ejecución en curso, esperando respuesta, iniciándose o fallido). 422 si `prompt` está vacío o supera 20 000 caracteres. Responde sin esperar al agente. |
| `GET /events` | SSE. Cabecera `Last-Event-ID` (o query `?after=<id>`) para reanudar. Ver "Eventos". |
| `POST /questions/{question_id}/answer` cuerpo `{"answers": [{"selected": [str], "text": str\|null}]}` | 200 `{"status": "answered"}`. 404 `question_id` desconocido (incluye ids de otro workspace). 409 pregunta ya respondida, expirada o cancelada. 422 respuesta inválida (ver "Preguntas"). |
| `POST /cancel` | 202 si hay una ejecución activa y se pide cancelarla; 409 si no hay ninguna. |
| `GET /diff` | 200 `{"base_commit", "status": str, "files": [{"path", "status", "added", "removed", "binary"}], "added", "removed", "patch": str}`. |
| `GET /logs?service=backend\|frontend&tail=200` | 200 `{"service", "lines": [str]}` con las últimas líneas (máx. 2000, `tail` entre 1 y 2000, por defecto 200). 422 con `service` desconocido. |

Los errores usan el formato por defecto de FastAPI (`{"detail": ...}`).

### Estados del worker

`STARTING` → `READY` ⇄ `RUNNING` ⇄ `WAITING_FOR_USER`; cualquier estado → `FAILED` ante un error irrecuperable; `STOPPED` al apagarse. (`CREATING` pertenece al gestor.) `WAITING_FOR_USER` mientras haya al menos una pregunta pendiente; al contestarse la última vuelve a `RUNNING`. Un timeout de ejecución o una cancelación devuelven a `READY`. Una excepción inesperada del SDK deja `FAILED` (el workspace solo puede destruirse, como permite `init.md` §18).

### Inicialización (en segundo plano, al arrancar el proceso)

1. Leer y validar `.workspace.yaml` de `APP_DIR` (por defecto `/workspace/app`) con el esquema de la spec 02 (clave desconocida, `version` distinta de 1, `cwd` absoluto o con `..`, `port` fuera de 1024-65535, `preview.port` que no coincide con un servicio → error y estado `FAILED`).
2. `git init`, configuración local de identidad (`user.name`, `user.email` ficticios), exclusiones en `.git/info/exclude` (`node_modules/`, `.venv/`, `__pycache__/`, `dist/`, `.pytest_cache/`), `git add -A` y commit "Initial state". Guardar el SHA en memoria y en `/workspace/.base_commit` (fuera del repositorio).
3. Ejecutar los comandos de `setup` en orden (idempotentes: las dependencias ya están instaladas en la imagen); fallo de cualquiera → `FAILED` con evento `workspace_failed`.
4. Arrancar `backend` y `frontend` según `services`. Esperar a que `GET http://127.0.0.1:8000/api/health` devuelva 200 y a que `GET http://127.0.0.1:5173/` devuelva 200 (timeout `SERVICES_START_TIMEOUT_SECONDS`, por defecto 120).
5. Emitir `preview_ready` y `workspace_ready`; estado `READY`.

### Servicios

- Cada servicio se lanza con su `command` (shell) en `cwd` relativo a `APP_DIR`, con `start_new_session=True`. Su entorno contiene solo `PATH`, `HOME`, `LANG`, `PREVIEW_ALLOWED_HOSTS`, `PREVIEW_PUBLIC_PORT` y las variables que la propia aplicación necesite; **nunca** las credenciales del proveedor.
- Salida estándar y de error (combinadas) a un buffer circular de 2000 líneas por servicio, servido por `GET /logs`. Ninguna línea contiene valores de credenciales (ver "Redacción").
- Parada (apagado del worker): `SIGTERM` al grupo de procesos, espera de 5 s y `SIGKILL` al grupo si sigue vivo.
- El proceso 1 del contenedor es `tini` (reaper de zombis); tras el apagado del worker no queda ningún proceso de Vite, uvicorn o del SDK.

### Eventos y SSE

- Sobre común, serializado como JSON en el campo `data:` de SSE: `{"id": int, "type": str, "workspace_id": str, "run_id": str|null, "timestamp": "<ISO-8601 UTC>", "payload": object}`. `id` es entero incremental desde 1, único por worker; es también el `id:` del frame SSE y el `event:` es el `type`.
- Tipos: `workspace_ready`, `workspace_failed` (payload `{"message"}`; añadido respecto a `init.md`), `preview_ready`, `agent_started`, `assistant_text`, `tool_started`, `tool_completed`, `question_required`, `question_answered`, `agent_completed`, `agent_error`, `agent_cancelled`.
- Payloads: `agent_started {prompt}`; `assistant_text {text}`; `tool_started {tool_use_id, name, input}` (`input` serializado y truncado a 500 caracteres); `tool_completed {tool_use_id, is_error, output}` (truncado a 2000); `question_required {question_id, questions}` con `questions` normalizado a `[{question, header, multiSelect, options: [{label, description}]}]`; `question_answered {question_id, status}` con `status` ∈ `answered|timeout|cancelled`; `agent_completed {num_turns, duration_ms, is_error}`; `agent_error {reason, message}` con `reason` ∈ `timeout|max_turns|sdk_error`; `agent_cancelled {}`.
- No se emiten bloques de razonamiento del modelo (`thinking`), variables de entorno ni credenciales.
- Buffer en memoria con los últimos `EVENT_BUFFER_SIZE` eventos (por defecto 2000), compartido: cada conexión SSE lleva su propio cursor, nadie consume una cola destructiva. Una conexión nueva sin `Last-Event-ID` recibe todo el buffer; con `Last-Event-ID: N` recibe los eventos con `id > N`; si `N` es anterior al primer evento del buffer recibe desde el más antiguo disponible. Comentario `: keepalive` cada 15 s.
- El consumo de mensajes del SDK es una tarea asyncio independiente de las conexiones SSE: cerrar o abrir conexiones no la afecta ni la cancela.

### Sesión del SDK y ejecución

- Una sola instancia `ClaudeSDKClient` creada al pasar a `READY` y cerrada en el apagado; todos los prompts usan `client.query()` sobre ella. Directorio de trabajo `APP_DIR`.
- Opciones (valores exactos según FINDINGS.md): herramientas disponibles `Read`, `Glob`, `Grep`, `Edit`, `Write`, `Bash`, `AskUserQuestion` (restricción real, no solo `allowed_tools`); sin `bypassPermissions`; `can_use_tool` decide todas las llamadas; sin cargar settings, skills, hooks ni MCP del usuario; `max_turns` = `AGENT_MAX_TURNS` (por defecto 40); proveedor por el entorno del proceso, sin hardcodear modelos.
- Política de `can_use_tool`: `AskUserQuestion` → flujo de preguntas; `Read`, `Glob`, `Grep`, `Edit`, `Write`, `Bash` → permitir; cualquier otra → denegar con mensaje. No se filtran comandos Bash: el contenedor es la frontera de aislamiento, no el filtro.
- System prompt (en `worker/prompts.py`, inglés) con las reglas de `init.md` §9: investigar antes de modificar; preguntar con `AskUserQuestion` cuando haya decisiones relevantes sin resolver; cambios mínimos y coherentes; mantener compatibilidad; crear o actualizar tests; ejecutar los tests (`.workspace.yaml` → `tests`) y construir el frontend; explicar qué ha cambiado; no modificar nada fuera de `APP_DIR`; no hacer commits ni push; no desplegar. Es una regla de comportamiento, no aislamiento.
- Ejecución: `POST /prompt` genera `run_id`, estado `RUNNING`, evento `agent_started` y lanza la tarea que hace `query()` y consume `receive_response()` hasta el resultado. Límite de tiempo `RUN_TIMEOUT_SECONDS` (por defecto 900): al agotarse, `interrupt()`, evento `agent_error` con `reason: "timeout"` y estado `READY`. Si el SDK termina por límite de turnos, `agent_error` con `reason: "max_turns"` y estado `READY`. Cualquier otra excepción: `agent_error` con `reason: "sdk_error"` y estado `FAILED`.
- Solo una ejecución activa: un segundo `POST /prompt` devuelve 409 sin tocar la ejecución en curso.

### Preguntas (`AskUserQuestion`)

- Al interceptar la llamada, `can_use_tool` normaliza las preguntas, genera `question_id` (UUID), registra una pendiente con un `asyncio.Future`, emite `question_required`, pasa a `WAITING_FOR_USER` y hace `await` del `Future` con `asyncio.wait_for(..., QUESTION_TIMEOUT_SECONDS)` (por defecto 600). No se llama a `client.query()` para responder: la respuesta se entrega devolviendo el resultado de `can_use_tool` con el mecanismo oficial (FINDINGS.md), de modo que continúa la misma ejecución.
- Si FINDINGS.md demuestra que el SDK cancela una petición de control antes de `QUESTION_TIMEOUT_SECONDS`, `QUESTION_TIMEOUT_SECONDS` se limita a ese máximo menos 10 s y el arranque falla con error de configuración si se pide más. Si FINDINGS.md no encuentra límite, no se limita.
- Validación de `POST .../answer`: `answers` tiene la misma longitud que `questions`; cada elemento tiene `selected` con etiquetas que existen en las opciones de su pregunta, sin repetidos; si la pregunta no es `multiSelect`, `selected` tiene como máximo 1 elemento; cada elemento tiene `selected` no vacío o `text` no vacío; `text` solo se admite si FINDINGS.md confirma que el SDK acepta texto libre (constante `FREE_TEXT_SUPPORTED` en `worker/questions.py`), y si no se rechaza con 422. Una respuesta válida resuelve el `Future` una sola vez; la siguiente para el mismo id → 409.
- Timeout: el `Future` expira, `can_use_tool` devuelve una denegación con mensaje claro ("The user did not answer in time"), evento `question_answered {status: "timeout"}`, y la pregunta pasa a ser "expirada" (un `POST` posterior da 409).
- Cancelación (`POST /cancel`): cancela todas las preguntas pendientes (evento `question_answered {status: "cancelled"}` por cada una), llama a `client.interrupt()`, espera a que la tarea de ejecución termine (máx. 10 s; si no, la cancela y el estado pasa a `FAILED`), emite `agent_cancelled` y vuelve a `READY`. El workspace debe poder recibir un nuevo `POST /prompt` y mantiene el mismo cliente y el mismo contexto.

### Diff

- `GET /diff` se calcula siempre contra el SHA base guardado, no contra `HEAD`: si el agente hiciera commits, el diff sigue mostrando todo lo cambiado desde el estado inicial.
- Incluye archivos nuevos (untracked): ejecutar `git add --intent-to-add -A` (solo toca el índice del repo del sandbox) antes de `git diff <base>`. `files[].status` ∈ `added|modified|deleted`. `added`/`removed` salen de `git diff --numstat <base>`; los binarios (`-` en numstat) cuentan 0 y llevan `binary: true`. `status` es la salida de `git status --porcelain`. `patch` es `git diff <base>` completo, truncado a 1 000 000 caracteres.
- Los comandos Git se ejecutan solo con `cwd=APP_DIR`; nunca sobre otros directorios.

### Redacción

Todo texto que entra en eventos y logs pasa por una función que sustituye por `***` cualquier aparición de los valores de las variables de la allowlist (`CLAUDE_CODE_USE_BEDROCK`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `ANTHROPIC_MODEL`, `ANTHROPIC_API_KEY`) que tengan 8 o más caracteres. Es una ayuda contra filtraciones accidentales, no una garantía: el código del sandbox puede leer esas variables.

### Configuración por entorno

`WORKSPACE_ID` (obligatoria; el worker sale con error si falta), `WORKER_PORT` (9000), `APP_DIR` (`/workspace/app`), `AGENT_MAX_TURNS` (40), `RUN_TIMEOUT_SECONDS` (900), `QUESTION_TIMEOUT_SECONDS` (600), `EVENT_BUFFER_SIZE` (2000), `SERVICES_START_TIMEOUT_SECONDS` (120), `PREVIEW_ALLOWED_HOSTS`, `PREVIEW_PUBLIC_PORT`, más la allowlist de credenciales del proveedor leída del entorno del contenedor. Una única función `load_config()` en `worker/config.py`.

### Imagen Docker

- `sandbox/Dockerfile`; contexto de build = raíz del repo (`docker build -f sandbox/Dockerfile -t sandbox:dev .`).
- Base multi-arquitectura (Python 3.13 slim); Node.js LTS, pnpm y uv con versiones fijadas; `git`, `curl` y `tini` del sistema; el CLI del SDK solo si FINDINGS.md dice que hace falta y de cómo se instala.
- Usuario no root `sandbox` (uid 10001, sin shell de login necesario), `HOME=/home/sandbox`.
- Código del worker en `/opt/worker`, propiedad de root y no escribible por `sandbox`; entorno virtual del worker en `/opt/worker/.venv`, creado en una etapa de build con `COPY . /src` (el `.dockerignore` excluye lo que sobra, nunca `pyproject.toml` ni `uv.lock`), `UV_PROJECT_ENVIRONMENT=/opt/worker/.venv` y `uv sync --frozen --package sandbox --no-dev`; la imagen final copia ese entorno y `sandbox/worker/`, no el resto del repositorio (salvo `examples/task-tracker/`).
- La aplicación en `/workspace/app` (copia de `examples/task-tracker/`), propiedad de `sandbox`, con `setup` ya ejecutado en el build (`uv sync --frozen`, `pnpm install --frozen-lockfile`). `/workspace` y `/tmp` y `HOME` son las únicas rutas que el proceso necesita escribir (el gestor podrá usar sistema de ficheros raíz de solo lectura).
- `ENTRYPOINT ["tini", "--"]`, `CMD` que lanza `uvicorn worker.main:create_app --factory --host 0.0.0.0 --port 9000`. `HEALTHCHECK` con `curl -f http://127.0.0.1:9000/health`.
- Sin secretos en la imagen ni en el build (no usar `ARG` para credenciales). Sin socket Docker ni herramientas de Docker.

## Criterios de aceptación

1. `uv sync --frozen --all-packages && cd sandbox && uv run pytest` pasa (tests unitarios y de API, sin Docker ni red).
2. `docker build -f sandbox/Dockerfile -t sandbox:dev .` desde la raíz termina sin errores en la arquitectura del host.
3. Con `RUN_DOCKER_TESTS=1`, `cd sandbox && uv run pytest -m docker` pasa: arranca el contenedor con los límites de ejecución de abajo, llega a `READY`, la preview responde, `/diff` está vacío, y tras detener el contenedor no queda ningún proceso (ver "Plan de pruebas").
4. El contenedor se ejecuta con: usuario no root, `--cap-drop ALL`, `--security-opt no-new-privileges`, `--memory 2g`, `--cpus 2`, `--pids-limit 512`, sin socket Docker ni volúmenes del host; y funciona (`docker run` con esos flags llega a `READY`).
5. Un `POST /prompt` mientras hay otra ejecución activa devuelve 409 y no altera la primera.
6. Un cliente que se conecta a `/events` después de producirse eventos recibe todos los del buffer; dos clientes simultáneos reciben la misma secuencia; `Last-Event-ID: N` entrega solo `id > N`; desconectar el cliente no cancela la ejecución.
7. Respuestas a preguntas: id desconocido → 404; segunda respuesta → 409; opción inexistente, dos opciones en pregunta simple y longitud incorrecta → 422; respuesta tras timeout o cancelación → 409.
8. `POST /cancel` con una pregunta pendiente libera el `Future`, emite `question_answered {status: "cancelled"}` y `agent_cancelled`, y un `POST /prompt` posterior se acepta (202).
9. `/diff` incluye un archivo nuevo creado dentro de `APP_DIR`, el cambio de uno existente, y sigue mostrándolos después de un `git commit` hecho dentro del sandbox.
10. Validación manual con proveedor real (si hay credenciales): prompt que provoca `AskUserQuestion`, respuesta por `curl`, y la ejecución continúa hasta `agent_completed` sin llamar a `/prompt` de nuevo (ver "Validación manual"). Sin credenciales, no se declara cumplido: queda registrado en HANDOFF.md como no verificado.
11. Ningún evento ni log contiene el valor de `ANTHROPIC_API_KEY` o `AWS_SECRET_ACCESS_KEY` de una prueba que los inyecta con un valor conocido.
12. El código no contiene `bypassPermissions`, ni acceso a atributos privados del SDK, ni importa el adaptador falso fuera de `sandbox/tests/`.

## Diseño técnico

Módulos pequeños y planos en `sandbox/worker/`, sin clases base ni inyección de dependencias:

- `config.py`: `load_config()`.
- `events.py`: `EventBuffer` (lista acotada + `asyncio.Condition`; `publish(type, payload, run_id=None)`, `stream(after_id)` como generador asíncrono para SSE) y `format_sse(event)`.
- `questions.py`: `QuestionRegistry` (`ask`, `answer`, `cancel_all`, validación, estados `pending|answered|expired|cancelled`).
- `git_diff.py`: `compute_diff(app_dir, base_commit)` y `init_repo(app_dir)`.
- `services.py`: `load_workspace_config(path)` (validación estricta), `ServiceManager` (arrancar, parar, logs, esperas de salud).
- `agent.py`: construcción de opciones, `can_use_tool`, tarea de ejecución, mapeo de mensajes del SDK a eventos, redacción.
- `prompts.py`: `SYSTEM_PROMPT`.
- `main.py`: `create_app(client_factory=None)`; si no se pasa, usa la factoría real del SDK. Lo único que cambia en tests es ese parámetro: no existe variable de entorno ni flag que active un agente simulado en el modo normal. Estado compartido en un objeto simple guardado en `app.state`.

Alternativas descartadas: (a) cola `asyncio.Queue` por conexión SSE, porque pierde eventos si la conexión cae; el buffer compartido con cursor lo evita. (b) Filtrar comandos Bash, porque `init.md` §17 lo prohíbe como frontera. (c) Copiar la app en cada arranque en vez de usar la del sistema de ficheros de la imagen: cada contenedor ya tiene su capa de escritura independiente, así que dos workspaces no comparten código.

**Global Constraints**: uv (no poetry); sin `bypassPermissions`; sin atributos privados del SDK; sin credenciales en imagen, logs ni eventos; usuario no root, sin privilegios; el worker no accede a Docker; todo el código, comentarios y textos en inglés; sin TODO ni pseudocódigo en funcionalidades esenciales; KISS/YAGNI.

**Regla de minimalismo**: la implementación debe ser la mínima necesaria para cumplir los criterios de aceptación. Sin dependencias nuevas no indicadas, abstracciones innecesarias, refactors oportunistas, cambios globales, reorganizaciones de carpetas ni cambios cosméticos en ficheros no relacionados. Una mejora conveniente pero fuera de alcance se documenta como trabajo futuro, no se implementa.

## Archivos o componentes afectados

- `sandbox/pyproject.toml` y `uv.lock` (raíz, regenerado): añadir `fastapi`, `uvicorn`, `pyyaml` y `httpx` (dev, para tests) a las del SDK y `pytest`/`pytest-asyncio`.
- `sandbox/worker/{__init__,config,events,questions,git_diff,services,agent,prompts,main}.py`: worker.
- `sandbox/tests/{fakes,test_events,test_questions,test_git_diff,test_workspace_config,test_services,test_api}.py`: unit y API.
- `sandbox/tests/integration/test_container.py`: marcado `docker`.
- `sandbox/Dockerfile`, `.dockerignore` (raíz): imagen y exclusiones (`.git`, `.venv`, `node_modules`, `docs`, `back`, `front`).
- `sandbox/README.md`: documentación del worker.
- `sandbox/sdk_validation/`: no se toca (solo se lee FINDINGS.md).

## Plan de implementación

El desglose está en `TASKS.md`. Fases: (1) base y módulos puros (config, eventos, preguntas, diff, configuración del workspace); (2) servicios y agente; (3) API y tests con SDK falso; (4) imagen Docker y tests de integración; (5) validación manual con proveedor real y documentación.

## Dependencias y paralelización

Depende de la spec 01 (`2026-12-09_1208_01-sdk-validation`) por FINDINGS.md y el proyecto uv, y de la 02 (`2026-12-09_1209_02-demo-task-tracker`) por la aplicación y el esquema de `.workspace.yaml`. No es paralelizable: la spec 04 consume la imagen y la API y los tres comparten `sandbox/`.

## Plan de pruebas

Unit y API (sin red ni Docker; `cd sandbox && uv run pytest -v`). El SDK falso vive en `sandbox/tests/fakes.py` y se pasa a `create_app(client_factory=...)`:

- Preguntas: registrar y responder válidamente resuelve el `Future` con las respuestas esperadas; segunda respuesta → duplicada; id desconocido; opción inexistente; dos opciones en pregunta simple; varias en `multiSelect`; longitud incorrecta; `text` rechazado si `FREE_TEXT_SUPPORTED` es falso; timeout (con `QUESTION_TIMEOUT_SECONDS=0.1`) deja la pregunta expirada y responder da 409; `cancel_all` cancela todas.
- Eventos: ids incrementales sin huecos; serialización SSE (`id:`, `event:`, `data:` con JSON válido y línea en blanco final); reanudación con `after_id`; buffer acotado descarta los más antiguos; dos consumidores reciben la misma secuencia; un consumidor que se cierra no afecta a otro.
- Diff (repo temporal real): archivo nuevo aparece como `added`; archivo modificado con conteo correcto de líneas; archivo borrado; binario con `binary: true`; tras `git commit` dentro del repo, el diff contra el SHA base sigue mostrando los cambios; los ignorados (`node_modules/`) no aparecen.
- Configuración del workspace: la de `examples/task-tracker/.workspace.yaml` es válida; fallan `version: 2`, clave desconocida, `cwd` absoluto, `cwd` con `..`, puerto 80, `preview.port` sin servicio.
- Servicios (procesos `sleep`/`python -m http.server` de prueba): arrancar, leer logs, parar mata también al proceso nieto lanzado por el shell; el entorno del servicio no contiene `ANTHROPIC_API_KEY` aunque esté en el entorno del worker.
- API con SDK falso: `POST /prompt` → 202 y `agent_started`, `assistant_text`, `agent_completed` en orden; segundo `POST /prompt` durante la ejecución → 409; ejecución con pregunta: `question_required` → estado `WAITING_FOR_USER` → respuesta → continúa y termina; `/cancel` con pregunta pendiente (criterio 8); `/cancel` sin ejecución → 409; timeout de ejecución (`RUN_TIMEOUT_SECONDS=0.2`) → `agent_error` con `reason: "timeout"` y estado `READY`; excepción del SDK → `FAILED`; falta `WORKSPACE_ID` → error de configuración; redacción (criterio 11).

Integración con Docker (`sandbox/tests/integration/test_container.py`, `@pytest.mark.docker`, se omite si `RUN_DOCKER_TESTS` no es `1`; usa el CLI de `docker` por `subprocess`, sin dependencias nuevas): construir la imagen; ejecutar con los flags del criterio 4 y `-p 127.0.0.1::9000`; esperar `READY` en `/state`; comprobar que `GET /` de la preview responde 200 (publicando 5173 a un puerto efímero); `/diff` vacío; ejecutar `docker exec <id> id -u` ≠ 0; `docker stop` y comprobar que el contenedor termina con código 0 o 143 sin esperar al `SIGKILL`; arrancar dos contenedores, crear un fichero con `docker exec` en uno y comprobar que `/diff` del otro sigue vacío.

Comandos del proyecto: instalar `uv sync --frozen --all-packages` (desde la raíz); tests `cd sandbox && uv run pytest`; build de imagen `docker build -f sandbox/Dockerfile -t sandbox:dev .`; no hay lint ni typecheck configurados en el proyecto.

**Validación manual** (proveedor real, puede costar tokens; ejecutar una vez):

```bash
docker run --rm -d --name sbx \
  --cap-drop ALL --security-opt no-new-privileges --memory 2g --cpus 2 --pids-limit 512 \
  -e WORKSPACE_ID=ws-manual -e CLAUDE_CODE_USE_BEDROCK -e AWS_REGION -e AWS_ACCESS_KEY_ID \
  -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN -e ANTHROPIC_MODEL -e ANTHROPIC_API_KEY \
  -p 127.0.0.1:9000:9000 -p 127.0.0.1:5173:5173 sandbox:dev
curl -N localhost:9000/events &                                  # terminal 1: stream
curl -X POST localhost:9000/prompt -H 'content-type: application/json' \
  -d '{"prompt": "Add a priority system to the task tracker. Before implementing anything, use AskUserQuestion to interview me about the requirements."}'
# when question_required appears, answer it with the real question_id:
curl -X POST localhost:9000/questions/<question_id>/answer -H 'content-type: application/json' \
  -d '{"answers": [{"selected": ["<option label>"], "text": null}]}'
curl localhost:9000/diff
docker stop sbx
```

(Las variables sin valor en `-e` se toman del entorno del shell; las no definidas no se pasan.) Si el proveedor no está disponible, no ejecutar y registrarlo.

## Decisiones y desviaciones

Confirmadas por el usuario (grilling), relevantes aquí:

- Compose local y stack de Swarm en una spec aparte (06); sin auth porque es un PoC (API del worker sin token, solo en la red interna de control); preview por gateway con rango fijo de puertos 8101-8105 (lo gestiona la spec 04); estructura de `init.md` §19; uv y no poetry; `SANDBOX_IMAGE` parametrizable; `SANDBOX_BACKEND=container|swarm` (specs 04 y 06); credenciales al sandbox por allowlist de variables de entorno desde el gestor, documentando que el sandbox (y por tanto el código que ejecuta el agente) puede leerlas.

Inferidas (no confirmadas explícitamente):

- API interna del worker: rutas, formato de respuesta de preguntas (`answers` por índice con `selected` y `text`) y códigos HTTP son un diseño propio de esta spec; la spec 04 las consume y la 05 construye el formulario sobre ellas. Si FINDINGS.md exige otro formato en el SDK, la conversión se hace dentro de `agent.py`, sin cambiar la API externa.
- `workspace_failed` como evento adicional a los de `init.md` §11.
- Valores por defecto de los límites (40 turnos, 900 s, 600 s, 2000 eventos, 120 s de arranque).
- La aplicación vive en la imagen (no se copia en cada arranque) y las exclusiones Git van en `.git/info/exclude` para no tocar la spec 02.
- Apagado: 5 s entre `SIGTERM` y `SIGKILL`.

Preguntas abiertas: no hay preguntas abiertas relevantes. Riesgos: (a) si FINDINGS.md no se ejecutó contra el proveedor real, el formato de `AskUserQuestion` y el límite de timeout son hipótesis y esta spec puede requerir ajustes en `agent.py` y `questions.py`; (b) el agente y el worker comparten contenedor y usuario, por lo que el agente podría interferir con el worker (`init.md` §17): se documenta, no se resuelve; (c) la red del sandbox no está restringida (necesita Internet para inferencia y dependencias).
