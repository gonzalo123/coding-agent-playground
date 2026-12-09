---
id: 2026-12-09_1213_04-workspace-manager
status: planned
risk: high
depends_on: [2026-12-09_1211_03-sandbox-worker]
parallelizable: false
---

# Workspace Manager, API del Playground, gateway de preview y compose

## Objetivo

Construir el backend del Playground (FastAPI): gestor de workspaces que crea y destruye un contenedor sandbox por workspace con la Docker Engine API, API REST `/api` que hace de intermediario con el worker de cada sandbox (incluido el relay de SSE), y un gateway nginx que publica la preview de cada workspace en un puerto propio (8101-8105) con soporte de WebSocket para HMR. Incluye `compose.yaml` para arrancar todo con `docker compose up --build`, la eliminación de los directorios vacíos `back/` y `front/`, y la validación del aislamiento entre dos workspaces. Sin UI (spec 05) y sin modo Swarm (spec 06).

Fuente de requisitos: `doc/spec/init.md` §5.1, §6, §11, §12, §13, §17, §18, §20 y §24 (fase 4).

## Contexto

- Spec 03 (`2026-12-09_1211_03-sandbox-worker`): imagen `sandbox/Dockerfile` (build desde la raíz: `docker build -f sandbox/Dockerfile -t sandbox:dev .`) y worker en el puerto 9000 con la API interna `GET /health`, `GET /state`, `POST /prompt`, `GET /events` (SSE, `Last-Event-ID`), `POST /questions/{question_id}/answer` (cuerpo `{"answers": [{"selected": [str], "text": str|null}]}`), `POST /cancel`, `GET /diff`, `GET /logs`. Sobre de eventos `{id, type, workspace_id, run_id, timestamp, payload}`. Estados del worker `STARTING|READY|RUNNING|WAITING_FOR_USER|FAILED|STOPPED`. Variables de entrada del sandbox: `WORKSPACE_ID` (obligatoria), `PREVIEW_ALLOWED_HOSTS`, `PREVIEW_PUBLIC_PORT` y la allowlist de credenciales del proveedor. Servicios de la app: backend 8000 y Vite 5173 (loopback/0.0.0.0 dentro del contenedor).
- Spec 02: la aplicación Vite acepta `PREVIEW_ALLOWED_HOSTS` (lista separada por comas) y usa `PREVIEW_PUBLIC_PORT` como `hmr.clientPort`.
- Estado actual del repo: `back/` contiene solo `pyproject.toml` (poetry sin dependencias) y un `.venv` con solo `pip`; `front/` está vacío. No hay `playground/`, `compose.yaml` ni `.env.example`.
- Decisiones de grilling: compose local con Swarm en la spec 06; sin autenticación (PoC); preview con rango fijo de puertos 8101-8105; estructura de `init.md` §19; uv; `SANDBOX_IMAGE` parametrizable; `SANDBOX_BACKEND=container|swarm`; credenciales por allowlist de entorno desde el gestor.

## Alcance

1. Eliminar `back/` y `front/` (tras comprobar que siguen sin contenido útil).
2. Miembro `playground/backend/` (paquete `playground-backend`: FastAPI, Docker SDK para Python, httpx) del workspace uv de la raíz, con `app/`, `tests/` y su `Dockerfile`; se añade a `members` del `pyproject.toml` raíz y se regenera el `uv.lock` raíz.
3. Gestor de workspaces en memoria: estado, validación de ids, asignación de puertos, máquina de estados mínima, monitor del worker.
4. Aprovisionamiento del sandbox en modo `container` con `start_sandbox`/`stop_sandbox`, limpieza de huérfanos etiquetados al arrancar y al apagar.
5. API REST de la sección "Requisitos", con relay SSE.
6. Gateway nginx (`playground/gateway/default.conf.template`).
7. `compose.yaml`, `.env.example`, `.dockerignore` ampliado, y `playground/README.md` con instrucciones de arranque y limpieza.
8. Tests unitarios (Docker y worker falsos solo en tests) y de integración con Docker real.

## Fuera de alcance

- Frontend del Playground y su servicio en compose (spec 05); modo `swarm` y `stack.yml` (spec 06); README principal, capturas y Playwright (spec 07).
- Autenticación, usuarios reales, persistencia de workspaces tras reiniciar el backend (los huérfanos se eliminan al arrancar).
- Una API genérica para elegir imagen, volúmenes, redes o comandos Docker: la imagen, los límites y la configuración son fijos y vienen del entorno del gestor.
- Restringir la red de salida del sandbox (necesita Internet para inferencia e instalación de dependencias); no se afirma que esté restringida.
- Modificar `sandbox/`, `examples/` ni `doc/spec/init.md`.
- Crear `playground/frontend/` (lo crea la spec 05).

## Requisitos

### Modelo de workspace (en memoria)

Campos internos: `id` (`ws-` + 8 caracteres hexadecimales aleatorios), `user_id`, `project_id`, `status`, `base_commit` (null hasta que el worker lo informa), `container_id`, `network_name`, `preview_port`, `created_at`, `last_activity_at` (UTC, ISO-8601), `error` (texto o null). La API devuelve `id, user_id, project_id, status, base_commit, preview_port, preview_url, created_at, last_activity_at, error` (sin `container_id` ni nombres de red). `preview_url` = `http://<PREVIEW_PUBLIC_HOST>:<preview_port>`.

Estados: `CREATING`, `STARTING`, `READY`, `RUNNING`, `WAITING_FOR_USER`, `FAILED`, `STOPPED`. Transiciones iniciadas por el gestor: `CREATING→STARTING` (contenedor arrancado), `CREATING|STARTING→FAILED`, cualquiera→`STOPPED` al destruir. Una vez en `STARTING`, el monitor copia el estado informado por el worker (`READY`, `RUNNING`, `WAITING_FOR_USER`, `FAILED`). Reglas: `STOPPED` es terminal; desde `FAILED` solo se puede pasar a `STOPPED`; `CREATING` solo puede ir a `STARTING`, `FAILED` o `STOPPED`. Los saltos entre `READY`, `RUNNING` y `WAITING_FOR_USER` son libres porque el monitor muestrea cada 2 s y puede perder estados intermedios.

### API (prefijo `/api`, sin autenticación)

| Método y ruta | Comportamiento |
|---|---|
| `GET /api/health` | 200 `{"status": "ok"}`. |
| `POST /api/workspaces` cuerpo opcional `{"user_id"?: str, "project_id"?: str}` | 202 con el workspace en `CREATING`. Defaults `user_id="demo-user"`, `project_id="task-tracker"`. `user_id` debe cumplir `^[A-Za-z0-9_-]{1,64}$`; `project_id` solo admite `task-tracker`; campos extra (p. ej. `image`) → 422. Si ya hay 5 workspaces (cualquier estado menos `STOPPED`) → 409 `{"detail": "Maximum number of workspaces reached (5)"}`. No espera al contenedor: el aprovisionamiento sigue en una tarea en segundo plano. |
| `GET /api/workspaces` | 200 lista de workspaces ordenada por `created_at`. |
| `GET /api/workspaces/{id}` | 200 o 404 (`{"detail": "Workspace not found"}`; también para ids con formato inválido). |
| `DELETE /api/workspaces/{id}` | 204 tras parar y borrar sus recursos y liberar el puerto; 404 si no existe; 502 `{"detail": "Failed to remove sandbox resources: <resumen>"}` si Docker falla (el workspace queda `FAILED` y se puede reintentar). Idempotente frente a recursos ya desaparecidos. |
| `POST /api/workspaces/{id}/prompt` | Reenvía a `POST /prompt` del worker y devuelve su código y cuerpo (202/409/422). Si el workspace está `CREATING` o `STARTING`, o `FAILED`, devuelve 409 `{"detail": "Workspace is not ready"}` sin llamar al worker. |
| `GET /api/workspaces/{id}/events` | SSE (ver "Relay SSE"). |
| `POST /api/workspaces/{id}/questions/{question_id}/answer` | Si `question_id` no es un UUID válido → 404 sin llamar al worker. Si no, reenvía el cuerpo (máx. 64 KB, si no 413) al worker de **ese** workspace y devuelve su código y cuerpo. |
| `POST /api/workspaces/{id}/cancel` | Reenvía a `POST /cancel`. |
| `GET /api/workspaces/{id}/diff` | Reenvía a `GET /diff`. |
| `GET /api/workspaces/{id}/logs` | Reenvía a `GET /logs` con `service` y `tail`. |
| `GET /api/workspaces/{id}/health` | 200 `{"status": "ok"\|"unavailable", "workspace_status": str}`; consulta `GET /health` del worker con timeout de 2 s. |

Cualquier llamada que llegue al worker actualiza `last_activity_at`. Si el worker no responde (conexión rechazada, timeout de 10 s; 60 s para `/diff`), la respuesta es 502 `{"detail": "Sandbox worker unavailable"}`. Los errores usan el formato por defecto de FastAPI.

### Relay SSE (`GET /api/workspaces/{id}/events`)

- Abre `GET /events` del worker con `httpx` en streaming y reenvía cada línea tal cual (incluidos `id:`, `event:`, `data:` y comentarios de keepalive). Cabeceras de respuesta: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`.
- No hay buffer propio en el gestor: la reanudación se delega al worker pasando la cabecera `Last-Event-ID` del cliente (o, tras una reconexión interna, el último `id:` visto en esa conexión).
- Si no se puede conectar al worker (estado `CREATING`/`STARTING`), reintenta cada 1 s y envía un comentario `: waiting` cada 15 s. Si el estado pasa a `FAILED` o el workspace deja de existir, envía un evento sintético `workspace_failed` (`event:` y `data:` con el sobre estándar, `payload: {"message": ...}`, **sin** línea `id:`) y cierra el stream.
- Si la conexión con el worker se corta con el workspace vivo, reconecta transparentemente con el último `id:` visto.
- Evento sintético `workspace_created` (sobre estándar, `payload: {"preview_url": ..., "user_id": ..., "project_id": ...}`, `run_id: null`) con `id: 0`, enviado solo al abrir el stream cuando la petición **no** trae cabecera `Last-Event-ID`. Un cliente que reconecta con `Last-Event-ID: 0` o mayor no lo recibe de nuevo.
- Varios clientes simultáneos pueden seguir el mismo workspace: cada uno abre su propia conexión al worker, que sirve un buffer compartido sin cola destructiva.
- Cerrar la conexión del navegador cierra la del worker y no cancela la ejecución del agente.

### Aprovisionamiento (`app/sandbox.py`)

- Funciones concretas `start_sandbox(workspace, settings, docker)` y `stop_sandbox(workspace, settings, docker)`; si `settings.sandbox_backend` es `"container"` operan con la Docker Engine API, sin clases base. La spec 06 añadirá la rama `"swarm"`. `docker` es el cliente del SDK (`docker.DockerClient`) inyectado; las llamadas bloqueantes se ejecutan con `asyncio.to_thread`.
- `SANDBOX_BACKEND` se lee al arrancar: `container` (por defecto) o `swarm`; con `swarm` el arranque falla con el error `SANDBOX_BACKEND=swarm is not implemented yet (see the swarm spec)`; cualquier otro valor falla con error de configuración.
- `start_sandbox` en este orden:
  1. Crear la red bridge `cap-<id>` etiquetada (una red por workspace).
  2. Conectar a esa red el contenedor del propio backend (`SELF_CONTAINER`, por defecto `playground-backend`) y el del gateway (`GATEWAY_CONTAINER`, por defecto `preview-gateway`).
  3. Crear y arrancar el contenedor `sandbox-<preview_port>` conectado a esa red.
  4. Devolver el id del contenedor.
  Si falla cualquier paso, deshacer lo ya creado y propagar el error (el workspace pasa a `FAILED` con `error`).
- Parámetros fijos del contenedor (no configurables por la API): imagen `SANDBOX_IMAGE` (por defecto `coding-agent-playground-sandbox:dev`, la que construye compose); usuario el de la imagen (no root); `privileged=False`; `cap_drop=["ALL"]`; `security_opt=["no-new-privileges:true"]`; `mem_limit="2g"` y `memswap_limit="2g"`; `nano_cpus=2_000_000_000`; `pids_limit=512`; sin volúmenes ni binds; sin puertos publicados; `restart_policy` ninguna; etiquetas del PoC; red = la del workspace.
- Entorno del sandbox: `WORKSPACE_ID=<id>`, `PREVIEW_PUBLIC_PORT=<preview_port>`, `PREVIEW_ALLOWED_HOSTS=<PREVIEW_PUBLIC_HOST>`, más las variables de la allowlist (`CLAUDE_CODE_USE_BEDROCK`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `ANTHROPIC_MODEL`, `ANTHROPIC_API_KEY`) que estén definidas y no vacías en el entorno del gestor. Ninguna otra variable del gestor pasa al sandbox. Documentar que el código del sandbox puede leer esas credenciales.
- Etiquetas (en contenedores y redes): `com.coding-agent-playground.managed=true`, `com.coding-agent-playground.workspace-id=<id>`.
- `stop_sandbox`: parar el contenedor (timeout 10 s), borrarlo (`force`), desconectar backend y gateway de la red, borrar la red. Ignora `NotFound`; cualquier otro error se acumula y se lanza al final tras intentar todos los pasos.
- `cleanup_all(docker, settings)`: para, borra y desconecta/borra todo contenedor y red con la etiqueta `managed=true`; no toca recursos sin esa etiqueta. Se ejecuta al arrancar el gestor (el estado es en memoria, así que cualquier recurso etiquetado es huérfano) y en el apagado ordenado.
- Documentar en `playground/README.md` que montar el socket Docker en el backend es privilegiado (equivale a root en el host), que el backend corre como root dentro de su contenedor por ese motivo y que este mecanismo es solo para demostración local. Solo el contenedor `playground-backend` monta el socket; el sandbox y el gateway no.

### Puertos y gateway

- Puertos de preview: constante `PREVIEW_PORTS = (8101, 8102, 8103, 8104, 8105)` en `app/config.py`, que debe coincidir con `compose.yaml` y con el gateway. Se asigna el menor puerto libre bajo un `asyncio.Lock`; se libera al destruir (no al pasar a `FAILED`).
- `playground/gateway/default.conf.template` (nginx, imagen oficial con plantillas `envsubst`), con un único bloque `server` que escucha los 5 puertos y deriva el destino de `$server_port`:

```nginx
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 8101;
    listen 8102;
    listen 8103;
    listen 8104;
    listen 8105;

    resolver 127.0.0.11 valid=5s ipv6=off;
    add_header Content-Security-Policy "frame-ancestors ${PLAYGROUND_ORIGIN}" always;

    location / {
        set $upstream "sandbox-$server_port:5173";
        proxy_pass http://$upstream;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_read_timeout 3600s;
    }
}
```

  El contenedor sandbox se llama `sandbox-<puerto>` y se resuelve por el DNS de Docker en la red del workspace. El gateway solo reenvía al puerto 5173 de los sandboxes. Verificar al implementar que `envsubst` de la imagen solo sustituye `PLAYGROUND_ORIGIN` y deja intactas las variables de nginx (`$http_host`, etc.).
- Cada puerto es un origen distinto del Playground (`PLAYGROUND_ORIGIN`, por defecto `http://localhost:8080`, puerto que usará el frontend de la spec 05), y la cabecera CSP `frame-ancestors` permite embeber solo desde ese origen.
- Redes: una red bridge por workspace compartida por su sandbox, el backend y el gateway. Se evita así que dos sandboxes se vean entre sí. No se separan redes de control y preview (desviación respecto a la recomendación de `init.md` §17, justificada en "Decisiones"); el gateway podría alcanzar el puerto 9000 del worker, pero solo está configurado para 5173.

### Monitor del worker

Una tarea asyncio por workspace (creada tras `start_sandbox`, cancelada al destruir) consulta `GET /state` del worker cada 2 s con timeout de 2 s: actualiza `status` (según las reglas de transición) y `base_commit`. Si no hay respuesta, comprueba si el contenedor sigue `running`; si no lo está, o si pasan `STARTUP_TIMEOUT_SECONDS` (por defecto 180) desde `STARTING` sin ninguna respuesta, el workspace pasa a `FAILED` con `error` descriptivo. Una vez que el worker respondió al menos una vez, tres fallos consecutivos con el contenedor vivo no cambian el estado (se reintenta), y con el contenedor parado pasa a `FAILED`.

### Configuración (`app/config.py`, `load_settings()`)

`SANDBOX_BACKEND` (`container`), `SANDBOX_IMAGE`, `PREVIEW_PUBLIC_HOST` (`localhost`), `PLAYGROUND_ORIGIN` (`http://localhost:8080`; solo lo usa el gateway, el backend no), `SELF_CONTAINER`, `GATEWAY_CONTAINER`, `STARTUP_TIMEOUT_SECONDS`, y las variables de la allowlist leídas del entorno. `create_app(settings=None, docker_client=None, http_client=None)`; por defecto usa los reales. No existe variable de entorno que active un Docker o un worker falsos.

### Compose, imagen y entorno

- `compose.yaml` (raíz), con el proyecto Compose por defecto:
  - `sandbox-image`: `build: {context: ., dockerfile: sandbox/Dockerfile}`, `image: ${SANDBOX_IMAGE:-coding-agent-playground-sandbox:dev}`, `entrypoint: ["true"]`, `restart: "no"`. Existe solo para que `docker compose up --build` construya la imagen del sandbox y termine al instante; no se usa como servicio.
  - `playground-backend`: `build: {context: ., dockerfile: playground/backend/Dockerfile}`, `container_name: playground-backend`, `env_file: .env`, `environment` con `SANDBOX_IMAGE`, `PREVIEW_PUBLIC_HOST`, `SELF_CONTAINER`, `GATEWAY_CONTAINER`, volumen `/var/run/docker.sock:/var/run/docker.sock`, `ports: ["127.0.0.1:${BACKEND_PORT:-8000}:8000"]`, `depends_on: {sandbox-image: {condition: service_completed_successfully}, preview-gateway: {condition: service_started}}`, `healthcheck` sobre `/api/health`, `restart: unless-stopped`.
  - `preview-gateway`: imagen `nginx` oficial con versión fijada (variante alpine), `container_name: preview-gateway`, plantilla montada en `/etc/nginx/templates/default.conf.template` (solo lectura), `environment: PLAYGROUND_ORIGIN`, `ports: ["127.0.0.1:8101-8105:8101-8105"]`.
  - Sin dependencia de imágenes locales preexistentes. El servicio del frontend lo añade la spec 05.
- `.env.example` sin secretos: bloque Bedrock (`CLAUDE_CODE_USE_BEDROCK=1`, `AWS_REGION=eu-west-1`, `ANTHROPIC_MODEL=` vacío, credenciales vacías), alternativa comentada `ANTHROPIC_API_KEY=`, y las variables de configuración con sus valores por defecto. Se documenta que con `ANTHROPIC_API_KEY` hay que quitar `CLAUDE_CODE_USE_BEDROCK`.
- `playground/backend/Dockerfile`: contexto de build = raíz; Python 3.13 slim, uv; etapa de build con `COPY . /src`, `UV_PROJECT_ENVIRONMENT` y `uv sync --frozen --package playground-backend --no-dev`; imagen final con ese entorno y `playground/backend/app/`; `CMD uvicorn app.main:app --host 0.0.0.0 --port 8000`; multi-arquitectura sin forzar plataforma.
- `.dockerignore` raíz: ampliar lo definido en la spec 03 solo con lo que falte (p. ej. `playground/frontend/node_modules`).

## Criterios de aceptación

1. `back/` y `front/` ya no existen y `git status` no muestra otros ficheros eliminados.
2. `uv sync --frozen --all-packages && cd playground/backend && uv run pytest` pasa sin Docker ni red.
3. `cp .env.example .env && docker compose up --build -d` deja `playground-backend` y `preview-gateway` en ejecución y `sandbox-image` terminado con código 0; `curl -s http://127.0.0.1:8000/api/health` devuelve `{"status":"ok"}`.
4. `curl -s -X POST http://127.0.0.1:8000/api/workspaces` devuelve 202 sin esperar al contenedor; el workspace llega a `READY` y `preview_url` (`http://localhost:8101`) responde 200 con el HTML de Vite y la cabecera `Content-Security-Policy: frame-ancestors http://localhost:8080`.
5. Un handshake WebSocket con `Sec-WebSocket-Protocol: vite-hmr` contra `127.0.0.1:8101` responde `101`.
6. Con dos workspaces: el sandbox A recibe `docker exec ... touch /workspace/app/a.txt`; `GET /api/workspaces/<A>/diff` lo muestra y el de B no; las previews de 8101 y 8102 son distintas.
7. Respuesta a una pregunta con un `question_id` de A enviada por la ruta de B → 404 y A no se ve afectado (cubierto por test unitario con workers falsos).
8. `DELETE` de A elimina su contenedor y su red, deja B en `READY` con su preview funcionando y libera el puerto 8101 (un `POST` posterior puede reutilizarlo).
9. Con 5 workspaces, el sexto `POST` devuelve 409 con el mensaje indicado.
10. Tras destruir todos los workspaces, `docker ps -a --filter label=com.coding-agent-playground.managed=true -q` y `docker network ls --filter label=com.coding-agent-playground.managed=true -q` no devuelven nada. Con workspaces vivos, `docker compose restart playground-backend` también los deja vacíos y `GET /api/workspaces` devuelve `[]`.
11. Inspección (`docker inspect`) de un sandbox: `User` no root, `CapDrop=[ALL]`, `SecurityOpt` con `no-new-privileges`, `Memory=2147483648`, `NanoCpus=2000000000`, `PidsLimit=512`, `Privileged=false`, sin `Mounts`, sin `PortBindings`.
12. `POST /api/workspaces` con `{"image": "alpine"}` → 422; `SANDBOX_BACKEND=swarm` hace fallar el arranque con el mensaje indicado.
13. Solo `playground-backend` tiene el socket Docker montado (`docker inspect` de `preview-gateway` y de un sandbox no lo muestra).
14. Los puertos publicados escuchan solo en `127.0.0.1` (`docker compose ps` / `docker port`).

## Diseño técnico

Módulos planos en `playground/backend/app/`: `config.py`, `models.py` (Pydantic de entrada/salida), `workspaces.py` (registro, puertos, transiciones, `create`, `destroy`, monitor), `sandbox.py` (Docker), `relay.py` (proxy HTTP y SSE hacia el worker con `httpx`), `main.py` (`create_app`, rutas, `lifespan` que ejecuta `cleanup_all` al arrancar y al apagar). Sin repositorios, factories ni inyección de dependencias: se pasan `settings`, `docker` y `http_client` como argumentos.

Alternativas descartadas:

- Gateway dentro del proceso del backend: obligaría a abrir cinco listeners adicionales y a proxificar WebSocket a mano. nginx con configuración estática resuelve HTTP y WebSocket sin código.
- Mapa dinámico puerto→sandbox (regenerar nginx o consultar el gestor): innecesario si el contenedor se llama `sandbox-<puerto>` y nginx resuelve ese nombre por DNS de Docker.
- Una red `control` y una red `preview` compartidas por todos los sandboxes: dejaría que unos sandboxes alcanzaran a otros. Una red por workspace aísla mejor y es igual de simple con la API de Docker.
- Buffer de eventos propio en el gestor: duplicaría el del worker.
- Estado del workspace por suscripción SSE al worker: el muestreo cada 2 s de `/state` es más simple y también detecta contenedores caídos.

**Global Constraints**: uv (no poetry); sin credenciales en imágenes, logs ni respuestas de la API; el sandbox sin socket Docker, sin volúmenes del host, sin privilegios; imagen, límites y red fijados por el gestor, nunca por el usuario; todo el código, comentarios y textos en inglés; ids y puertos validados antes de usarse; sin `latest` en imágenes base (versiones fijadas).

**Regla de minimalismo**: la implementación debe ser la mínima necesaria para cumplir los criterios de aceptación. Sin dependencias nuevas no indicadas, abstracciones innecesarias, refactors oportunistas, cambios globales, reorganizaciones de carpetas ni cambios cosméticos en ficheros no relacionados. Una mejora conveniente pero fuera de alcance se documenta como trabajo futuro, no se implementa.

## Archivos o componentes afectados

- `back/`, `front/`: eliminar (tras comprobar contenido).
- `playground/backend/pyproject.toml`, `playground/backend/Dockerfile`, y `pyproject.toml` y `uv.lock` de la raíz (añadir el miembro y regenerar): proyecto y su imagen.
- `playground/backend/app/{__init__,config,models,workspaces,sandbox,relay,main}.py`: backend.
- `playground/backend/tests/{fakes,test_workspaces,test_sandbox,test_api,test_relay,test_monitor}.py` y `tests/integration/test_compose_stack.py`: tests.
- `playground/gateway/default.conf.template`: gateway.
- `compose.yaml`, `.env.example`, `.dockerignore`, `.gitignore` (añadir `.env` si falta): raíz.
- `playground/README.md`: arranque, limpieza y consideraciones de seguridad del socket Docker.

## Plan de implementación

El desglose está en `TASKS.md`. Fases: (1) limpieza de `back/` y `front/` y esqueleto del proyecto; (2) configuración, modelos, registro de workspaces y puertos; (3) aprovisionamiento Docker y limpieza de huérfanos; (4) relay HTTP/SSE y rutas de la API; (5) gateway, imagen del backend y compose; (6) tests de integración con Docker real y documentación.

## Dependencias y paralelización

Depende de la spec 03 (`2026-12-09_1211_03-sandbox-worker`): usa su imagen, su API interna, el nombre de las variables de entorno y los estados. No es paralelizable: las specs 05 (UI) y 06 (Swarm) dependen de esta, y comparten `compose.yaml` y `playground/backend/app/sandbox.py`. Las specs 05 y 06 pueden implementarse en paralelo entre sí una vez terminada esta.

## Plan de pruebas

Unit y API (sin Docker ni red; `cd playground/backend && uv run pytest -v`). `tests/fakes.py` contiene un `FakeDocker` en memoria con la superficie que usa `sandbox.py` (redes y contenedores con etiquetas, `connect`/`disconnect`, `run`, `stop`, `remove`, errores `NotFound` y un modo que falla en una operación elegida) y un transporte `httpx` que despacha por `request.url.host` a aplicaciones ASGI falsas que imitan al worker. Solo se importan desde `tests/`.

- Creación: 202 y estado `CREATING`; defaults de `user_id`/`project_id`; id con formato `ws-` + 8 hex; `project_id="other"` → 422; `user_id` con espacios → 422; campo extra `image` → 422; 6º workspace → 409.
- Puertos: se asigna 8101, 8102…; al destruir el segundo y crear otro se reutiliza 8102; no se liberan al pasar a `FAILED`.
- Transiciones: `CREATING→STARTING` válida; `STOPPED→READY` rechazada; `FAILED→READY` rechazada; `FAILED→STOPPED` válida; `READY→RUNNING→WAITING_FOR_USER→RUNNING` aceptadas.
- `start_sandbox`: los kwargs de `containers.run`/`create` contienen exactamente `cap_drop=["ALL"]`, `security_opt=["no-new-privileges:true"]`, `mem_limit="2g"`, `pids_limit=512`, `privileged=False`, sin `volumes` ni `ports`, imagen de `settings`, etiquetas; el entorno contiene `WORKSPACE_ID`, `PREVIEW_PUBLIC_PORT`, `PREVIEW_ALLOWED_HOSTS` y las variables de la allowlist definidas, y **no** contiene una variable de prueba `SOME_OTHER_SECRET` presente en el entorno del gestor; las variables de la allowlist vacías no se pasan; se conectan backend y gateway a la red; si falla el arranque del contenedor se borran la red y las conexiones.
- `stop_sandbox`: borra contenedor y red de ese workspace y no toca los de otro; idempotente con `NotFound`; con un error de Docker en `remove` sigue con la red y propaga el error, y `DELETE` responde 502 dejando el workspace en `FAILED`.
- `cleanup_all`: borra contenedores y redes etiquetados y deja los no etiquetados.
- Configuración: `SANDBOX_BACKEND=swarm` y un valor inválido fallan con los mensajes indicados.
- Proxy: `prompt` reenvía 202/409/422 del worker; en `STARTING` responde 409 "Workspace is not ready" sin llamar al worker; worker caído → 502; workspace inexistente → 404; id con formato inválido → 404; `answer` con `question_id` no UUID → 404 sin llamada; pregunta creada en el worker de A y respondida por la ruta de B → 404 y todavía respondible por la de A; `last_activity_at` se actualiza.
- Relay SSE: sin `Last-Event-ID` el primer frame es `workspace_created` con `id: 0`; con cabecera no se emite; los frames del worker se reenvían sin cambios; la cabecera `Last-Event-ID` llega al worker; tras un corte del worker se reconecta con el último `id`; con el worker aún inalcanzable se emiten comentarios `: waiting`; al pasar el workspace a `FAILED` se emite `workspace_failed` sin `id:` y se cierra; dos clientes simultáneos reciben la misma secuencia; cancelar un cliente no afecta al otro.
- Monitor: copia el estado del worker; `base_commit` se rellena; contenedor parado sin respuesta → `FAILED`; superar `STARTUP_TIMEOUT_SECONDS` (configurado a 0.2 en el test) → `FAILED`; tres fallos con contenedor vivo no cambian el estado.

Integración con Docker real (`tests/integration/test_compose_stack.py`, `@pytest.mark.docker`, se omite sin `RUN_DOCKER_TESTS=1`; usa `subprocess` con `docker`/`docker compose` y `urllib`, sin dependencias nuevas): `docker compose up --build -d` con un `.env` temporal sin credenciales; crear dos workspaces y esperar `READY`; comprobar criterios 3-6, 8, 10 y 11 y la cabecera CSP; handshake WebSocket con un socket crudo (petición `GET / HTTP/1.1` con `Upgrade: websocket`, `Sec-WebSocket-Protocol: vite-hmr` y `Origin: http://localhost:8101`, comprobando `101` en la línea de estado); al terminar, `docker compose down -v --remove-orphans`.

Comandos del proyecto: instalar `uv sync --frozen --all-packages` (desde la raíz); arrancar el stack `docker compose up --build`; tests `cd playground/backend && uv run pytest` y `RUN_DOCKER_TESTS=1 uv run pytest -m docker`; no hay lint ni typecheck configurados.

**Validación manual**: con el stack arriba y `.env` con credenciales reales, crear un workspace por `curl`, abrir `http://localhost:8101` en el navegador, enviar un prompt con `curl -X POST .../prompt` y seguir `curl -N .../events`; comprobar que un cambio de código del agente recarga la preview por HMR (cubre el criterio de la spec 05 en su parte de backend). Sin credenciales, no ejecutar y registrarlo.

## Migración y rollback

La eliminación de `back/` y `front/` es la única operación destructiva. Antes de borrar: `find back front -not -path 'back/.venv/*'` debe listar solo `back/pyproject.toml` y los directorios `back`, `back/.venv`, `front`; `ls back/.venv/lib/python*/site-packages` debe mostrar solo `pip` y su `dist-info`. Si hay cualquier otro contenido, parar y consultar. No hay otros datos que migrar. Rollback: `back/pyproject.toml` es de 17 líneas, sin dependencias, y `back/.venv` es regenerable; el repositorio no tiene commits todavía: si `back/` y `front/` están versionados en Git, `git checkout -- back front` los restaura; si no, no hay rollback y solo se regeneran con `uv` (el contenido es trivial).

## Decisiones y desviaciones

Confirmadas por el usuario (grilling):

- Compose local con Swarm en una spec aparte (06); sin autenticación porque es un PoC; preview por gateway con rango fijo de puertos 8101-8105 (máximo 5 workspaces simultáneos); estructura de `init.md` §19 con `back/` y `front/` eliminados; uv, no poetry, con un único `.venv` en la raíz mediante un workspace uv (excepción: `examples/task-tracker/backend/`); `SANDBOX_IMAGE` parametrizable; `SANDBOX_BACKEND=container|swarm` con funciones concretas `start_sandbox`/`stop_sandbox`; credenciales por allowlist de entorno desde el gestor, con aviso de que el sandbox puede leerlas.

Inferidas (no confirmadas explícitamente; revisar):

- Una red Docker por workspace en lugar de las redes separadas de control y preview recomendadas por `init.md` §17: prioriza el aislamiento entre sandboxes (escenario E) y la sencillez; el gateway podría alcanzar el puerto 9000 del worker aunque solo esté configurado para 5173.
- Gateway nginx estático con contenedores llamados `sandbox-<puerto>` (el nombre del contenedor depende del puerto, no del id del workspace; el id va en las etiquetas). La spec 06 deberá usar el mismo nombre de servicio para que el gateway funcione igual en Swarm.
- `playground-backend` corre como root dentro de su contenedor porque el acceso al socket Docker equivale a root en el host y evita depender del GID del socket en cada sistema.
- Servicio `sandbox-image` con `entrypoint: ["true"]` para construir la imagen en `docker compose up --build`.
- Monitor por muestreo (2 s), `DELETE` con 204, 409 para el límite de workspaces, 202 en la creación, workspace sintético `workspace_created` con `id: 0`, `workspace_failed` sintético sin `id:`, y los valores por defecto de timeouts.
- `PLAYGROUND_ORIGIN` por defecto `http://localhost:8080`: la spec 05 debe publicar el frontend en `127.0.0.1:8080` o actualizar este valor en `.env.example`.

Preguntas abiertas:

- Riesgo: `sandbox` y `playground-backend` comparten una sola resolución de dependencias en el `uv.lock` raíz; si hubiera un conflicto de versiones al regenerarlo, registrarlo en HANDOFF.md y proponer el ajuste (por ejemplo acotar versiones) antes de continuar.
- Riesgo: Docker Desktop (macOS) y Linux difieren en permisos del socket; se asume que el root del contenedor puede usarlo en ambos. Si no fuera así, documentar `group_add` con el GID del socket en `playground/README.md`.
