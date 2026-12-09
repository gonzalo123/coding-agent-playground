---
id: 2026-12-09_1209_02-demo-task-tracker
status: planned
risk: low
depends_on: []
parallelizable: true
---

# Aplicación de demostración Task Tracker

## Objetivo

Crear la aplicación `examples/task-tracker/` (FastAPI + React/TypeScript/Tailwind/Vite) sobre la que trabajará el agente en cada workspace, junto con su `.workspace.yaml`. Debe funcionar de forma independiente del Playground y estar preparada para servirse en un iframe a través del gateway de preview.

Fuente de requisitos: `doc/spec/init.md` §7, §8, §13 (parte de Vite) y §15 (commit base).

## Contexto

- El repo no contiene todavía ninguna aplicación de ejemplo. `examples/` no existe.
- Cada workspace recibirá una copia independiente de este directorio (spec 03/04); el agente la modificará en escenarios como "add priority", "add due date" y "change the title", por lo que la app inicial debe ser deliberadamente simple y sin esos campos.
- La preview se sirve desde un puerto distinto al del Playground (gateway con rango fijo 8101-8105, decisión de grilling). El navegador accede a Vite a través del gateway, no directamente al puerto 5173 del contenedor; por eso Vite necesita hosts permitidos y un puerto de cliente HMR configurables.
- Python se gestiona con uv (no poetry). El frontend con pnpm. `examples/task-tracker/backend/` es un proyecto independiente, fuera del workspace uv de la raíz (se copia al sandbox y el agente lo modifica): tiene su propio `pyproject.toml`, `uv.lock` y `.venv`.

## Alcance

1. Backend FastAPI en `examples/task-tracker/backend/` con datos en memoria y tests pytest.
2. Frontend React + TypeScript + Tailwind + Vite en `examples/task-tracker/frontend/`.
3. `examples/task-tracker/.workspace.yaml` con el esquema de §8, y la definición documentada de ese esquema.
4. Lockfiles: `backend/uv.lock` y `frontend/pnpm-lock.yaml`, con dependencias fijadas.
5. `examples/task-tracker/README.md` breve (en inglés) con cómo ejecutarla sola.

## Fuera de alcance

- Base de datos, persistencia, autenticación, prioridades, fechas de vencimiento, filtros, borrado o edición de títulos de tareas: son peticiones previstas para el agente.
- Tests de frontend (la comprobación del frontend es `pnpm build`).
- El validador de `.workspace.yaml` en tiempo de ejecución: lo implementa el worker (spec 03). Aquí solo se define el esquema y se comprueba el fichero con un test.
- Crear un `.git` dentro de `examples/task-tracker/`.
- Tocar `back/`, `front/` y `doc/spec/init.md`.

## Requisitos

**Funcionales — backend**

- `GET /api/health` → 200 `{"status": "ok"}`.
- `GET /api/tasks` → 200 con la lista de tareas `[{"id": int, "title": str, "completed": bool}]`. Al arrancar hay 3 tareas de ejemplo (ids 1, 2, 3; una de ellas completada).
- `POST /api/tasks` con cuerpo `{"title": str}` → 201 con la tarea creada (`completed: false`, id = máximo id existente + 1). Un `title` vacío, solo con espacios o de más de 200 caracteres → 422. El título se guarda sin espacios al principio y al final.
- `PATCH /api/tasks/{id}` con cuerpo `{"completed": bool}` → 200 con la tarea actualizada; id inexistente → 404 con `{"detail": "Task not found"}`.
- El estado es una lista en memoria a nivel de módulo; no se persiste.

**Funcionales — frontend**

- Muestra el título de la aplicación "Task Tracker" y la lista de tareas obtenida de `GET /api/tasks`.
- Un campo de texto redondeado con placeholder "New task…" y un botón con icono "+" (`aria-label="Add task"`) crean una tarea con `POST /api/tasks`; Enter también la crea; el campo se vacía al crearla y el botón está deshabilitado (aspecto gris) con texto vacío.
- Un círculo (casilla con `role="checkbox"` o `<input type="checkbox">` estilizado) por tarea alterna `completed` con `PATCH /api/tasks/{id}`; el título de una tarea completada se muestra tachado y en gris, y su círculo aparece relleno con una marca.
- Muestra dos tarjetas con el número de tareas pendientes ("Pending") y completadas ("Completed"), con la cifra en grande debajo de la etiqueta, encima del campo de alta.
- Muestra un mensaje de error visible si una petición falla.
- La cadena `Task Tracker` aparece exactamente una vez en `frontend/src/App.tsx` (el título visible): el agente de prueba de la spec 07 la sustituye por `My Task Manager`.
- Diseño limpio y sencillo con Tailwind, según la referencia del usuario: título "Task Tracker" arriba a la izquierda, tarjetas de contadores en gris muy claro, lista de tareas con separadores finos, colores neutros, legible en una captura de pantalla. Todos los textos de la interfaz en inglés.

**Técnicos**

- Backend: Python ≥ 3.13, FastAPI y uvicorn; `pytest` y `httpx` (cliente de `TestClient`) y `pyyaml` solo como dependencias de desarrollo. Aplicación en `backend/app/main.py` (`app`), tests en `backend/tests/`.
- Frontend: React y TypeScript con Vite; Tailwind CSS en su versión estable vigente con el plugin oficial para Vite; versiones exactas fijadas por el lockfile. Sin librerías de componentes ni de estado. `fetch` nativo en `src/api.ts`; la interfaz en `src/App.tsx`.
- El frontend llama siempre a rutas relativas `/api/...` (nunca a un host absoluto): en dev las resuelve el proxy de Vite.
- `frontend/vite.config.ts`:
  - `server.host: "0.0.0.0"`, `server.port: 5173`, `server.strictPort: true`.
  - `server.allowedHosts` explícito: por defecto `["localhost", "127.0.0.1"]`, ampliable con la variable de entorno `PREVIEW_ALLOWED_HOSTS` (lista separada por comas). No usar `true`.
  - HMR habilitado; `server.hmr.clientPort` toma el valor de la variable `PREVIEW_PUBLIC_PORT` si está definida (puerto por el que el navegador accede a la preview), y no se fija si no lo está.
  - `server.proxy["/api"]` → `http://127.0.0.1:8000`.
- Backend arranca con `uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload` (escucha solo en loopback; accede a él únicamente el proxy de Vite del mismo contenedor).
- No se añaden CORS ni se desactiva ninguna protección de Vite.
- No hay secretos ni referencias corporativas.

**Esquema de `.workspace.yaml`** (versión 1; lo valida el worker en la spec 03). Claves y reglas:

- `version`: entero, debe ser `1`.
- `setup`: lista de strings (comandos shell), no vacía.
- `services`: mapa con exactamente las claves `backend` y `frontend`; cada una con `cwd` (string, ruta relativa sin `..` ni ruta absoluta), `command` (string) y `port` (entero 1024-65535).
- `preview.port`: entero; debe coincidir con el `port` de uno de los `services`.
- `tests`: mapa con claves `backend` y `frontend`, cada una un string.
- Cualquier clave desconocida es un error.

Contenido inicial del fichero:

```yaml
version: 1

setup:
  - cd backend && uv sync --frozen
  - cd frontend && pnpm install --frozen-lockfile

services:
  backend:
    cwd: backend
    command: uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
    port: 8000
  frontend:
    cwd: frontend
    command: pnpm dev --host 0.0.0.0 --port 5173
    port: 5173

preview:
  port: 5173

tests:
  backend: cd backend && uv run pytest
  frontend: cd frontend && pnpm build
```

## Criterios de aceptación

1. `cd examples/task-tracker/backend && uv sync --frozen && uv run pytest` pasa.
2. `cd examples/task-tracker/frontend && pnpm install --frozen-lockfile && pnpm build` pasa sin errores de TypeScript.
3. Con el backend y `pnpm dev` arrancados, `curl http://127.0.0.1:5173/api/tasks` devuelve las 3 tareas de ejemplo (prueba del proxy de Vite).
4. En el navegador (`http://localhost:5173`) se pueden ver, crear y completar tareas, y el contador se actualiza.
5. `PREVIEW_ALLOWED_HOSTS=preview.example.test pnpm dev` acepta peticiones con cabecera `Host: preview.example.test` (200) y rechaza `Host: other.example.test` (403) — comprobado con `curl -H`.
6. `.workspace.yaml` cumple el esquema anterior (lo comprueba el test `test_workspace_yaml`) y cada comando de `setup`, `services` y `tests` se ejecuta correctamente a mano desde la raíz de `examples/task-tracker/`.
7. `examples/task-tracker/` no contiene `.git`, y no hay campos de prioridad, fecha ni filtros en backend o frontend.

## Diseño técnico

Backend en un único módulo `app/main.py` con modelos Pydantic `TaskCreate` y `TaskUpdate`, y rutas bajo `/api`. Sin routers separados, repositorios ni capas.

Frontend en dos ficheros de lógica (`api.ts`, `App.tsx`) más `main.tsx` e `index.css` (`@import "tailwindcss"` según la versión elegida). El estado vive en `useState` dentro de `App`.

Separación `backend/` y `frontend/` en vez de un `pyproject.toml` en la raíz de la app: coincide con la estructura de `init.md` §19 y hace que los `cwd` del `.workspace.yaml` sean explícitos. Se adapta el ejemplo conceptual de §8 por esa razón.

Commit base: la app se versiona dentro del repo principal, sin `.git` propio. El worker (spec 03) ejecuta `git init` y un commit inicial sobre la copia de cada sandbox. Alternativa descartada: submódulo o repo anidado, porque complica la copia y el clonado del repo del artículo.

**Global Constraints**: uv (no poetry); versiones fijadas con lockfile; Vite sin desactivar protecciones (`allowedHosts` explícito); textos y código en inglés; KISS/YAGNI. Sin seguridad ni datos reales en juego.

**Regla de minimalismo**: la implementación debe ser la mínima necesaria para cumplir los criterios de aceptación. Sin dependencias nuevas no indicadas, abstracciones innecesarias, refactors oportunistas, cambios globales, reorganizaciones de carpetas ni cambios cosméticos en ficheros no relacionados. Una mejora conveniente pero fuera de alcance se documenta como trabajo futuro, no se implementa.

## Archivos o componentes afectados

- `examples/task-tracker/.workspace.yaml`: configuración declarativa.
- `examples/task-tracker/README.md`: cómo ejecutarla sola.
- `examples/task-tracker/backend/pyproject.toml`, `uv.lock`: dependencias.
- `examples/task-tracker/backend/app/main.py`: API.
- `examples/task-tracker/backend/tests/test_tasks.py`, `test_workspace_yaml.py`: tests.
- `examples/task-tracker/frontend/package.json`, `pnpm-lock.yaml`, `tsconfig*.json`, `index.html`, `vite.config.ts`: tooling.
- `examples/task-tracker/frontend/src/main.tsx`, `App.tsx`, `api.ts`, `index.css`: interfaz.
- `.gitignore` en la raíz: probablemente, para `node_modules/`, `.venv/`, `dist/` y `__pycache__/` (compartido con la spec 01; si ya existe, solo añadir lo que falte).

## Plan de implementación

1. Crear `backend/pyproject.toml` y `app/main.py` con los 4 endpoints y los datos de ejemplo → `cd examples/task-tracker/backend && uv sync && uv run pytest tests/test_tasks.py -v` pasa (tests escritos antes, ver Plan de pruebas).
2. Generar `uv.lock` → `uv sync --frozen` pasa.
3. Crear el frontend con Vite (plantilla React + TS), añadir Tailwind y `vite.config.ts` con host, `allowedHosts`, HMR y proxy → `pnpm install && pnpm build` pasa.
4. Implementar `api.ts` y `App.tsx` (lista, alta, completar, contador, error) → comprobación manual de los criterios 3 y 4.
5. Crear `.workspace.yaml` y `tests/test_workspace_yaml.py` → `uv run pytest tests/test_workspace_yaml.py -v` pasa.
6. Verificar el criterio 5 con `curl -H "Host: ..."` y el criterio 7 con `ls -a examples/task-tracker`.
7. Escribir `README.md` y completar `.gitignore`.

## Dependencias y paralelización

No depende de ninguna spec. Es paralelizable con la 01 (`2026-12-09_1208_01-sdk-validation`): trabajan en directorios distintos (`examples/` frente a `sandbox/`); solo coinciden en `.gitignore`, que cada una amplía sin sobrescribir. La spec 03 (`sandbox-worker`) depende de esta porque copia la aplicación a la imagen y consume `.workspace.yaml`.

## Plan de pruebas

Backend, `backend/tests/test_tasks.py` (usa `fastapi.testclient.TestClient`; el estado en memoria se reinicia entre tests con una fixture):

- `GET /api/health` → 200 y `{"status": "ok"}`.
- `GET /api/tasks` → 200, 3 tareas, una completada.
- `POST /api/tasks` con `{"title": "  Buy milk  "}` → 201, título `"Buy milk"`, `completed` falso, id 4; un `GET` posterior devuelve 4 tareas.
- `POST /api/tasks` con `""`, con `"   "`, con 201 caracteres y sin `title` → 422 en los cuatro casos.
- `PATCH /api/tasks/1` con `{"completed": true}` → 200 y la tarea queda completada; repetido con `false` la deja pendiente.
- `PATCH /api/tasks/999` → 404 con `{"detail": "Task not found"}`; con cuerpo `{}` → 422.

`backend/tests/test_workspace_yaml.py`: carga `../../.workspace.yaml` con `yaml.safe_load` y comprueba el esquema (versión 1, claves exactas, `preview.port` igual al puerto de un servicio, `cwd` relativo sin `..`); un diccionario con una clave desconocida, un `cwd` absoluto o `version: 2` falla la misma función de comprobación (la función auxiliar vive en el propio test).

Comandos del proyecto: instalar `uv sync --frozen` / `pnpm install --frozen-lockfile`; ejecutar `uv run uvicorn app.main:app --reload` / `pnpm dev`; tests `uv run pytest`; build `pnpm build`. No hay lint ni typecheck configurados más allá de `tsc` dentro de `pnpm build`.

**Validación manual**: abrir `http://localhost:5173`, crear una tarea, completarla, comprobar el contador, editar el texto del título en `App.tsx` y verificar que Vite recarga la página sin recargar el navegador manualmente (HMR), y recargar con la consola del navegador abierta sin errores.

## Decisiones y desviaciones

Confirmadas por el usuario (grilling), las relevantes para esta spec:

- Estructura de `init.md` §19 (`examples/task-tracker/`), con `back/` y `front/` eliminados en la spec 04.
- uv, no poetry.
- Preview mediante gateway con rango fijo de puertos (8101-8105): de ahí `PREVIEW_ALLOWED_HOSTS` y `PREVIEW_PUBLIC_PORT`.
- Resto de decisiones del lote (compose local más stack Swarm en la spec 06, sin auth, `SANDBOX_IMAGE`, `SANDBOX_BACKEND`, allowlist de credenciales) no afectan a esta spec.

Inferidas (no confirmadas explícitamente):

- `backend/` y `frontend/` como subdirectorios con `cwd` explícito, adaptando el ejemplo conceptual de `init.md` §8.
- Límite de 200 caracteres para el título y códigos 201/404/422.
- Los nombres de las variables `PREVIEW_ALLOWED_HOSTS` y `PREVIEW_PUBLIC_PORT`; las specs 03 y 04 deben usar esos mismos nombres.

Preguntas abiertas: no hay preguntas abiertas relevantes. Riesgo: el valor de `hmr.clientPort` depende de cómo el gateway (spec 04) exponga la preview; si el gateway necesitara además `hmr.host` o `protocol`, se ampliará `vite.config.ts` en esa spec.
