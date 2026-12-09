# Tasks — Despliegue en Docker Swarm: modo `swarm` del gestor y `stack.yml`

## T1: Verificar capacidades de Swarm y escribir los hallazgos

id: T1
status: planned
depends_on: []
files: [playground/SWARM.md]

Consultar la documentación oficial vigente y probar sobre un Swarm de un nodo cada punto de "Verificación previa" (controles de seguridad en services, límites de recursos y PIDs, DNS entre services en redes overlay con `proxy_pass` por variable, WebSocket, publicación en modo `host`, imagen solo local, registry privado) y anotar la tabla "Verified capabilities" con "supported", "unsupported" o "not verified" y la prueba de cada fila. No se escribe código del backend hasta tener la tabla. Si una hipótesis impide el diseño, parar y registrarlo en HANDOFF.md.

---

## T2: Configuración del modo swarm

id: T2
status: planned
depends_on: [T1]
files: [playground/backend/app/config.py]

Permitir `SANDBOX_BACKEND=swarm`, añadir `SANDBOX_PLACEMENT` (lista de restricciones validadas con `==` o `!=`) y `SWARM_START_TIMEOUT_SECONDS`; mantener el error para valores inválidos. `uv run python -c "from app.config import load_settings"` debe importar sin error.

---

## T3: Rama Swarm de `sandbox.py`

id: T3
status: planned
depends_on: [T2]
files: [playground/backend/app/sandbox.py, playground/backend/app/workspaces.py]

Implementar `_start_service`, `_stop_service`, `_cleanup_services` y `is_sandbox_running` con dispatch por backend, la constante `SWARM_CONTROLS` según T1 y la espera por tareas; mover la comprobación de contenedor vivo del monitor a `is_sandbox_running` si estaba inline, sin cambiar el comportamiento en modo `container`. `uv run pytest` (tests de la spec 04) debe seguir pasando.

---

## T4: Tests unitarios con Docker falso

id: T4
status: planned
depends_on: [T3]
files: [playground/backend/tests/fakes.py, playground/backend/tests/test_sandbox_swarm.py]

Extender `FakeDocker` con services, tareas y redes overlay y escribir los tests de "Plan de pruebas → Unit". `cd playground/backend && uv run pytest -v` completo debe pasar.

---

## T5: `stack.yml` y variables

id: T5
status: planned
depends_on: [T1]
files: [stack.yml, stack.env.example, .gitignore]

Escribir el stack según "`stack.yml`" (redes `cap-control` y `cap-slot-*` con `name:` explícito, config del gateway, tres services con placement en manager, `stop-first` en el backend, puertos en modo `host`) y `stack.env.example`; añadir `stack.env` a `.gitignore`. `set -a; . ./stack.env.example; set +a; docker stack config -c stack.yml` debe imprimir el YAML sin errores (con valores de ejemplo rellenados).

---

## T6: Tests de integración con Swarm real

id: T6
status: planned
depends_on: [T4, T5]
files: [playground/backend/tests/integration/test_swarm_stack.py, playground/backend/pyproject.toml]

Escribir los tests `docker_swarm` de "Plan de pruebas → Integración" (registrar el marcador en `pyproject.toml`) y ejecutarlos con `RUN_SWARM_TESTS=1 uv run pytest -m docker_swarm -v` en un Swarm de un nodo activo. Sin Docker o sin Swarm activo, dejarlos escritos y registrar en HANDOFF.md que no se ejecutaron.

---

## T7: Guía de despliegue y verificación final

id: T7
status: planned
depends_on: [T6]
files: [playground/SWARM.md, playground/README.md]

Completar `playground/SWARM.md` con requisitos, pasos exactos de build/push/deploy/limpieza, riesgos y limitaciones de "Decisiones y desviaciones"; añadir a `playground/README.md` solo un enlace a la guía (conservar el resto). Ejecutar los criterios de aceptación 4-10 y anotar en HANDOFF.md los resultados reales, distinguiendo lo verificado de lo no verificado (cluster real, credenciales).
