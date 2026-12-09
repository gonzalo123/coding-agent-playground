# Tasks — Workspace Manager, API del Playground, gateway de preview y compose

## T1: Eliminar `back/` y `front/` y crear el esqueleto del proyecto

id: T1
status: planned
depends_on: []
files: [back/, front/, pyproject.toml, uv.lock, playground/backend/pyproject.toml, playground/backend/app/__init__.py, .gitignore]

Comprobar con los comandos de "Migración y rollback" que `back/` y `front/` no tienen contenido útil y borrarlos; si hay otro contenido, parar y consultar. Crear el miembro `playground/backend` (paquete `playground-backend`; Python ≥ 3.13; `fastapi`, `uvicorn`, `docker`, `httpx`; desarrollo: `pytest`, `pytest-asyncio`; marcador `docker` registrado; `pythonpath = ["."]` de pytest), añadirlo a `members` del `pyproject.toml` raíz, regenerar el `uv.lock` raíz y añadir `.env` a `.gitignore` si falta. `uv sync --frozen --all-packages` desde la raíz debe pasar.

---

## T2: Configuración y modelos

id: T2
status: planned
depends_on: [T1]
files: [playground/backend/app/config.py, playground/backend/app/models.py]

Implementar `load_settings()` (variables y errores de `SANDBOX_BACKEND` de "Configuración"), la constante `PREVIEW_PORTS`, la allowlist de credenciales y los modelos Pydantic de creación (`extra="forbid"`, patrones de `user_id`/`project_id`) y de respuesta de workspace. `uv run python -c "from app.config import load_settings"` debe importar sin error.

---

## T3: Aprovisionamiento Docker

id: T3
status: planned
depends_on: [T2]
files: [playground/backend/app/sandbox.py, playground/backend/tests/fakes.py, playground/backend/tests/test_sandbox.py]

Implementar `start_sandbox`, `stop_sandbox` y `cleanup_all` según "Aprovisionamiento", escribir `FakeDocker` en `tests/fakes.py` y los tests de `start_sandbox`, `stop_sandbox` y `cleanup_all` de "Plan de pruebas". `uv run pytest tests/test_sandbox.py -v` debe pasar.

---

## T4: Registro de workspaces, puertos, transiciones y monitor

id: T4
status: planned
depends_on: [T3]
files: [playground/backend/app/workspaces.py, playground/backend/tests/test_workspaces.py, playground/backend/tests/test_monitor.py]

Implementar el registro en memoria, la asignación de puertos con `asyncio.Lock`, las reglas de transición, `create`, `destroy` (con la política de errores de "API") y la tarea de monitoreo; tests de creación, puertos, transiciones y monitor. `uv run pytest tests/test_workspaces.py tests/test_monitor.py -v` debe pasar.

---

## T5: Relay HTTP y SSE

id: T5
status: planned
depends_on: [T4]
files: [playground/backend/app/relay.py, playground/backend/tests/test_relay.py]

Implementar el reenvío de las llamadas al worker (timeouts de 10 s y 60 s para `/diff`, errores a 502, validación del UUID de la pregunta, límite de 64 KB) y el generador SSE con evento `workspace_created` (`id: 0`), reintentos, `: waiting`, reconexión con el último `id` y `workspace_failed` sintético; añadir el transporte `httpx` por host con workers ASGI falsos a `tests/fakes.py`. `uv run pytest tests/test_relay.py -v` debe pasar.

---

## T6: Rutas de la API y ciclo de vida de la aplicación

id: T6
status: planned
depends_on: [T5]
files: [playground/backend/app/main.py, playground/backend/tests/test_api.py]

Implementar `create_app(settings=None, docker_client=None, http_client=None)` con todas las rutas de la tabla, `lifespan` que ejecuta `cleanup_all` al arrancar y al apagar y cancela los monitores, y los tests de API (incluido el aislamiento de `question_id` entre workspaces). `cd playground/backend && uv run pytest` completo debe pasar.

---

## T7: Gateway nginx

id: T7
status: planned
depends_on: [T1]
files: [playground/gateway/default.conf.template]

Escribir la plantilla de nginx de la spec. Verificar la sintaxis con `docker run --rm -e PLAYGROUND_ORIGIN=http://localhost:8080 -v "$PWD/playground/gateway/default.conf.template:/etc/nginx/templates/default.conf.template:ro" nginx:<versión fijada>-alpine nginx -t` (la comprobación de resolución de `sandbox-*` no se hace con `nginx -t` porque el destino es variable), y que `envsubst` conserva `$http_host`. Si no hay Docker, dejarlo registrado en HANDOFF.md.

---

## T8: Imagen del backend, compose y entorno

id: T8
status: planned
depends_on: [T6, T7]
files: [playground/backend/Dockerfile, compose.yaml, .env.example, .dockerignore]

Escribir el `Dockerfile` del backend, `compose.yaml` con los tres servicios, `.env.example` y las ampliaciones de `.dockerignore`. `docker compose config -q` debe pasar y `docker compose up --build -d` debe dejar el stack sano (criterio 3).

---

## T9: Tests de integración con Docker real

id: T9
status: planned
depends_on: [T8]
files: [playground/backend/tests/integration/test_compose_stack.py]

Escribir y ejecutar los tests `docker` de "Plan de pruebas": `cd playground/backend && RUN_DOCKER_TESTS=1 uv run pytest -m docker -v` debe pasar (criterios 3-6, 8, 10, 11 y la cabecera CSP). Sin Docker, dejarlos escritos y registrar en HANDOFF.md que no se ejecutaron.

---

## T10: Documentación y verificación final

id: T10
status: planned
depends_on: [T9]
files: [playground/README.md]

Escribir `playground/README.md` (inglés): arranque, límite de 5 workspaces, modelo de credenciales, advertencia sobre el socket Docker, red por workspace y limitaciones de aislamiento, y limpieza (`docker compose down --remove-orphans` y borrado por etiqueta `com.coding-agent-playground.managed=true` de contenedores y redes). Comprobar los criterios 11-14 manualmente con `docker inspect`, `docker port` y `docker compose ps` y anotar resultados reales en HANDOFF.md.
