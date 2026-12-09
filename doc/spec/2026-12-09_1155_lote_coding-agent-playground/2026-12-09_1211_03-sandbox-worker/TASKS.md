# Tasks — Sandbox Worker: imagen Docker y API de control con sesión del SDK

## T1: Dependencias y configuración

id: T1
status: planned
depends_on: []
files: [sandbox/pyproject.toml, uv.lock, sandbox/worker/__init__.py, sandbox/worker/config.py]

Añadir `fastapi`, `uvicorn`, `pyyaml` y, como desarrollo, `httpx` y `pytest-asyncio` al miembro `sandbox` del workspace uv de la spec 01 (versiones fijadas en el `uv.lock` raíz); implementar `load_config()` con las variables y valores por defecto de "Configuración por entorno", que falla si falta `WORKSPACE_ID`. Verificar con `uv sync --frozen --all-packages` desde la raíz.

---

## T2: Buffer de eventos y SSE

id: T2
status: planned
depends_on: [T1]
files: [sandbox/worker/events.py, sandbox/tests/test_events.py]

Implementar `EventBuffer` (ids incrementales, buffer acotado, cursor por consumidor con `asyncio.Condition`) y `format_sse`; escribir los tests de eventos del "Plan de pruebas". `uv run pytest tests/test_events.py -v` debe pasar.

---

## T3: Registro de preguntas

id: T3
status: planned
depends_on: [T1]
files: [sandbox/worker/questions.py, sandbox/tests/test_questions.py]

Implementar `QuestionRegistry` con `asyncio.Future`, validación de respuestas, estados `pending|answered|expired|cancelled`, timeout y `cancel_all`, y la constante `FREE_TEXT_SUPPORTED` según FINDINGS.md; si FINDINGS.md fija un máximo de espera, aplicar la limitación de "Preguntas". `uv run pytest tests/test_questions.py -v` debe pasar.

---

## T4: Git y diff

id: T4
status: planned
depends_on: [T1]
files: [sandbox/worker/git_diff.py, sandbox/tests/test_git_diff.py]

Implementar `init_repo(app_dir)` (identidad local, `.git/info/exclude`, commit inicial, guardado del SHA en `/workspace/.base_commit` o en la ruta indicada por parámetro) y `compute_diff(app_dir, base_commit)` con `--intent-to-add`, numstat, binarios y truncado; tests sobre un repo temporal real. `uv run pytest tests/test_git_diff.py -v` debe pasar.

---

## T5: Configuración del workspace y servicios

id: T5
status: planned
depends_on: [T1]
files: [sandbox/worker/services.py, sandbox/tests/test_workspace_config.py, sandbox/tests/test_services.py]

Implementar `load_workspace_config(path)` con validación estricta del esquema de la spec 02 y `ServiceManager` (lanzar con `start_new_session`, buffer de logs de 2000 líneas, parada con `SIGTERM`/`SIGKILL` al grupo, entorno sin credenciales, espera de salud HTTP). `uv run pytest tests/test_workspace_config.py tests/test_services.py -v` debe pasar.

---

## T6: Agente, política de permisos y mapeo de mensajes

id: T6
status: planned
depends_on: [T2, T3]
files: [sandbox/worker/agent.py, sandbox/worker/prompts.py]

Construir las opciones del SDK según FINDINGS.md, `can_use_tool` (AskUserQuestion vía `QuestionRegistry`, resto según la política de "Sesión del SDK"), el system prompt, la tarea de ejecución con timeout y límite de turnos, la cancelación con `interrupt()`, la conversión de mensajes del SDK a eventos (sin `thinking`) y la redacción de credenciales. Sin `bypassPermissions` ni atributos privados: `grep -n "bypassPermissions\|\._" sandbox/worker/agent.py` no debe mostrar usos indebidos.

---

## T7: Aplicación FastAPI y ciclo de vida

id: T7
status: planned
depends_on: [T4, T5, T6]
files: [sandbox/worker/main.py]

Implementar `create_app(client_factory=None)` con las rutas de la tabla de la API, la inicialización en segundo plano (pasos 1-5), las transiciones de estado y el apagado ordenado en el `lifespan`. `uv run python -c "from worker.main import create_app"` desde `sandbox/` debe importar sin error.

---

## T8: Tests de API con SDK falso

id: T8
status: planned
depends_on: [T7]
files: [sandbox/tests/fakes.py, sandbox/tests/test_api.py]

Escribir el cliente falso del SDK (solo en tests) y los tests de API del "Plan de pruebas" (409 por doble prompt, flujo con pregunta, cancelación, timeouts, `FAILED`, redacción, reconexión SSE con dos clientes). `cd sandbox && uv run pytest` completo debe pasar.

---

## T9: Dockerfile

id: T9
status: planned
depends_on: [T7]
files: [sandbox/Dockerfile, .dockerignore]

Escribir la imagen según "Imagen Docker" (usuario no root, `tini`, worker en `/opt/worker` de solo lectura, aplicación en `/workspace/app` con dependencias instaladas, `HEALTHCHECK`) y `.dockerignore`. `docker build -f sandbox/Dockerfile -t sandbox:dev .` debe terminar sin errores.

---

## T10: Tests de integración con Docker

id: T10
status: planned
depends_on: [T9]
files: [sandbox/tests/integration/test_container.py, sandbox/pyproject.toml]

Escribir los tests marcados `docker` del "Plan de pruebas" (registrar el marcador en `pyproject.toml`) y ejecutarlos: `cd sandbox && RUN_DOCKER_TESTS=1 uv run pytest -m docker -v` debe pasar. Sin Docker disponible, dejarlos escritos y registrar en HANDOFF.md que no se ejecutaron.

---

## T11: Validación manual con proveedor real y documentación

id: T11
status: planned
depends_on: [T10]
files: [sandbox/README.md]

Ejecutar una vez la "Validación manual" si hay credenciales y anotar el resultado real en HANDOFF.md (si no hay, registrarlo como no verificado); escribir `sandbox/README.md` con las variables de entorno, la API interna, el modelo de credenciales (el sandbox puede leerlas) y las limitaciones del aislamiento de `init.md` §17.
