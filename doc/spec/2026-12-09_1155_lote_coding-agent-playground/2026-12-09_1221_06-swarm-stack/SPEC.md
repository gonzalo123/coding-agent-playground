---
id: 2026-12-09_1221_06-swarm-stack
status: planned
risk: high
depends_on: [2026-12-09_1213_04-workspace-manager]
parallelizable: true
---

# Despliegue en Docker Swarm: modo `swarm` del gestor y `stack.yml`

## Objetivo

Permitir desplegar el Playground en un cluster Docker Swarm, además del `docker compose up` local. Se añade el modo `SANDBOX_BACKEND=swarm` del gestor (cada sandbox es un service de Swarm de una réplica, en una red overlay propia) y un `stack.yml` para `docker stack deploy` con backend, gateway de preview y, si existe, frontend. Se documenta con precisión qué controles de aislamiento admite Swarm y cuáles no, sin afirmar nada que no se haya comprobado.

Fuente de requisitos: la petición de despliegue en Swarm del usuario, más `doc/spec/init.md` §6 (solo el gestor accede al daemon), §13 (preview), §17 (aislamiento; no afirmar lo no comprobado), §18 y §20 (limpieza).

## Contexto

- Spec 04 (`2026-12-09_1213_04-workspace-manager`): `playground/backend/app/sandbox.py` expone `start_sandbox`/`stop_sandbox`/`cleanup_all` con dispatch por `settings.sandbox_backend`; hoy `SANDBOX_BACKEND=swarm` hace fallar el arranque con `SANDBOX_BACKEND=swarm is not implemented yet (see the swarm spec)`. En modo `container` crea una red bridge por workspace y conecta dinámicamente a ella el backend y el gateway. El gateway es nginx con un único bloque `server` en los puertos 8101-8105 que resuelve `sandbox-$server_port:5173` por DNS (`resolver 127.0.0.11`). El sandbox se llama `sandbox-<puerto>` y su worker escucha en 9000. Etiquetas `com.coding-agent-playground.managed=true` y `com.coding-agent-playground.workspace-id=<id>`. El monitor comprueba si el contenedor sigue vivo.
- Spec 05 (`2026-12-09_1218_05-playground-ui`), implementada antes que esta según el orden del lote: añade el servicio `playground-frontend` (nginx en el puerto 80, proxy de `/api/` a `http://playground-backend:8000`, plantilla de configuración dentro de la imagen) y las variables `FRONTEND_PORT` y `PLAYGROUND_ORIGIN`.
- Decisiones de grilling: compose local sigue siendo la vía principal y el stack de Swarm es adicional; sin autenticación (PoC); imagen del sandbox parametrizable desde un registry; el gestor corre en un nodo manager con el socket Docker montado; los sandboxes pueden repartirse por los workers.
- **Diseño de redes (decisión de esta spec).** En modo `container` el backend se conecta a cada red de workspace con `network.connect`. En Swarm el equivalente (`service update --network-add` sobre el service del backend) reiniciaría la tarea del backend, y el estado del gestor es en memoria, así que se perdería. Por eso en Swarm hay cinco redes overlay fijas `cap-slot-8101` … `cap-slot-8105`, creadas por `stack.yml`, a las que el backend y el gateway están conectados de forma permanente. El sandbox del puerto N se conecta solo a `cap-slot-N`: los sandboxes no se ven entre sí.
- **Hipótesis no verificadas** (se escribieron sin consultar la documentación vigente de Docker; el implementador debe comprobarlas antes de codificar, ver "Requisitos → Verificación previa"): que `services.create` del Docker SDK para Python admite `cap_drop` y `no-new-privileges`; que los límites de PIDs existen en services; que Swarm resuelve nombres de service por DNS desde el gateway con `proxy_pass` por variable; que un service puede usar una imagen solo local en un swarm de un nodo; que el SDK pasa credenciales de registry para imágenes privadas.

## Alcance

1. Verificación previa de capacidades de Swarm y documento de hallazgos `playground/SWARM.md`.
2. Rama `swarm` en `playground/backend/app/sandbox.py` y ajustes mínimos de `config.py`.
3. `stack.yml` y `stack.env.example` en la raíz.
4. Tests unitarios con Docker falso y tests de integración con un Swarm real de un nodo.
5. Guía de despliegue y limpieza en `playground/SWARM.md`, con un enlace desde `playground/README.md`.

## Fuera de alcance

- Autenticación, `oauth2-proxy`, nginx externo, TLS.
- Docker secrets/configs para las credenciales (se documenta como evolución); registry propio; imágenes en registries privados con autenticación (limitación documentada, ver abajo); autoscaling; más de una réplica del backend (el estado es en memoria).
- Cambiar el comportamiento del modo `container` ni `compose.yaml`.
- Un `Makefile` o scripts: los comandos van en `playground/SWARM.md`.
- Modificar `sandbox/`, `examples/` ni `doc/spec/init.md`.

## Requisitos

### Verificación previa (antes de codificar)

Consultar la documentación oficial vigente de Docker (Swarm services, `docker service create`, API de Engine, `docker stack deploy`, Compose file reference) y la versión de Docker y del paquete `docker` (Python) fijada en el `uv.lock` raíz, y comprobarlo con experimentos sobre un Swarm de un nodo. Registrar en `playground/SWARM.md`, sección "Verified capabilities", una tabla con una fila por punto: versión de Docker Engine y API usadas; si `services.create` (o la API de bajo nivel pública) acepta `cap_drop`, `no-new-privileges` (si existe equivalente), límite de PIDs, límites de memoria y CPU; usuario no root heredado de la imagen; resolución DNS del nombre `sandbox-<puerto>` desde el gateway por la red overlay con `proxy_pass` por variable y WebSocket; publicación de puertos en modo `host`; resolución de imágenes solo locales en un swarm de un nodo; comportamiento con registry privado. Cada fila indica "supported", "unsupported" o "not verified", con el comando o la prueba que lo demuestra (por ejemplo `docker inspect` del contenedor de la tarea). Con ello:

- Un control marcado "unsupported" o "not verified" **no se aplica ni se afirma**: queda documentado como limitación del modo `swarm` y no aparece en el README como medida de aislamiento.
- No se usan atributos privados del SDK de Docker; si el SDK de alto nivel no acepta un parámetro necesario y existe en la API pública de bajo nivel (`client.api.create_service` con `TaskTemplate`/`ContainerSpec`), se usa esa; si tampoco, el control se declara "unsupported" en el SDK.
- Los hallazgos se escriben antes de implementar y se actualizan si cambian.

### Configuración (`playground/backend/app/config.py`)

- `SANDBOX_BACKEND=swarm` deja de fallar al arrancar. Cualquier otro valor distinto de `container` y `swarm` sigue siendo error de configuración.
- Nuevas variables, relevantes solo con `swarm`: `SANDBOX_PLACEMENT` (lista de restricciones de placement separadas por coma, por ejemplo `node.labels.sandbox==true`; vacía por defecto, sin restricción; cada elemento debe contener `==` o `!=`, si no es error de configuración) y `SWARM_START_TIMEOUT_SECONDS` (por defecto 180: incluye la descarga de la imagen en el nodo).
- `SELF_CONTAINER` y `GATEWAY_CONTAINER` no se usan en `swarm` (no hay conexiones dinámicas).

### Aprovisionamiento en Swarm (`app/sandbox.py`)

- Mismas firmas públicas: `start_sandbox`, `stop_sandbox`, `cleanup_all`, más `is_sandbox_running(workspace, settings, docker) -> bool` (si la spec 04 dejó esa comprobación del monitor dentro de `workspaces.py`, se mueve a esta función con dispatch por backend; en `container` conserva su comportamiento actual). Funciones concretas para cada rama, sin clases base.
- `start_sandbox` (rama `swarm`): crear el service `sandbox-<preview_port>` con una réplica y los parámetros fijos de esta lista (no configurables por la API):
  - imagen `SANDBOX_IMAGE`; red `cap-slot-<preview_port>` (la creada por `stack.yml`); sin `endpoint_spec` ni puertos publicados; sin mounts ni volúmenes;
  - `restart_policy` con condición `none`;
  - límites `mem_limit=2 GiB` y `cpu_limit=2 CPUs` (más el límite de PIDs 512 si "Verified capabilities" lo marca "supported");
  - `cap_drop=["ALL"]` y `no-new-privileges` solo si están marcados "supported";
  - restricciones de placement de `SANDBOX_PLACEMENT`;
  - etiquetas del service: `com.coding-agent-playground.managed=true` y `com.coding-agent-playground.workspace-id=<id>`;
  - entorno: el mismo que en modo `container` (`WORKSPACE_ID`, `PREVIEW_PUBLIC_PORT`, `PREVIEW_ALLOWED_HOSTS` y las variables de la allowlist definidas y no vacías; ninguna otra).
- Espera de arranque: sondear `service.tasks()` cada segundo hasta que una tarea esté en estado `running` (éxito) o `failed`/`rejected` (error con el `Status.Err` de la tarea); si pasan `SWARM_START_TIMEOUT_SECONDS`, error "Sandbox service did not start in time". Cualquier error elimina el service creado y se propaga (workspace `FAILED` con `error`).
- El `container_id` del workspace guarda el id del service.
- `stop_sandbox`: eliminar el service del workspace (ignora `NotFound`); no hay redes que borrar. No toca los services de otros workspaces.
- `cleanup_all`: eliminar todos los services con la etiqueta `managed=true`; se ejecuta al arrancar y al apagar el gestor, como en `container`.
- `is_sandbox_running`: `True` si el service existe y alguna de sus tareas está en `running`; `False` si no existe, no tiene tareas o todas están en estado terminal.
- Las llamadas bloqueantes del SDK se ejecutan con `asyncio.to_thread`.
- Requisito de registry: `SANDBOX_IMAGE` debe ser una referencia completa (`registry/nombre:tag`) que todos los nodos puedan descargar **sin autenticación** desde el service (por ejemplo, un registry interno de solo lectura sin credenciales). Los registries privados con credenciales no están soportados en esta spec: las credenciales de `--with-registry-auth` solo cubren a los services del stack, no a los que crea el gestor. Se documenta como limitación.

### `stack.yml` (raíz)

Versión 3.x de Compose para `docker stack deploy`, con los siguientes elementos:

- Redes (con `name:` explícito para que no lleven prefijo del stack): `control` (`cap-control`, overlay) y `slot-8101` … `slot-8105` (`cap-slot-8101` … `cap-slot-8105`, overlay).
- `configs`: `gateway_conf` desde `./playground/gateway/default.conf.template`, montado en el gateway en `/etc/nginx/templates/default.conf.template` (no hay bind mount de ficheros del repositorio: no funcionan en un cluster).
- Servicio `playground-backend`: imagen `${BACKEND_IMAGE:?}`; `deploy`: `replicas: 1`, `placement.constraints: ["node.role == manager"]`, `update_config: {order: stop-first}` (no puede haber dos backends a la vez: limpiarían los services del otro), `restart_policy: any`; volumen `/var/run/docker.sock:/var/run/docker.sock`; redes `control` y los cinco `slot-*`; entorno `SANDBOX_BACKEND=swarm`, `SANDBOX_IMAGE=${SANDBOX_IMAGE:?}`, `PREVIEW_PUBLIC_HOST=${PREVIEW_PUBLIC_HOST:?}`, `SANDBOX_PLACEMENT`, `SWARM_START_TIMEOUT_SECONDS` y las variables de la allowlist de credenciales (`${VAR:-}`); `healthcheck` igual que en `compose.yaml`; puerto `8000` publicado en modo `host`.
- Servicio `preview-gateway`: imagen `${GATEWAY_IMAGE:?}` (nginx con el mismo tag fijado que `compose.yaml`); `config` `gateway_conf`; entorno `PLAYGROUND_ORIGIN=${PLAYGROUND_ORIGIN:?}`; redes los cinco `slot-*`; puertos 8101-8105 publicados en modo `host`; `placement.constraints: ["node.role == manager"]`; una réplica.
- Servicio `playground-frontend` (spec 05; si `playground/frontend/` no existe al implementar, omitir el bloque y registrarlo en HANDOFF.md): imagen `${FRONTEND_IMAGE:?}`; entorno `PREVIEW_PUBLIC_HOST`; red `control`; puerto `${FRONTEND_PORT:-8080}:80` en modo `host`; mismo placement.
- Sin tags `latest` por defecto y sin valores por defecto para imágenes: las variables sin valor hacen fallar el despliegue con un mensaje claro (`${VAR:?mensaje}`).
- Se fijan los tres servicios al nodo manager para que los puertos publicados en modo `host` estén en un nodo conocido (el de `PREVIEW_PUBLIC_HOST`). Los sandboxes sí pueden ir a cualquier nodo (según `SANDBOX_PLACEMENT`).

`stack.env.example` (raíz, sin secretos): `BACKEND_IMAGE`, `FRONTEND_IMAGE`, `GATEWAY_IMAGE`, `SANDBOX_IMAGE` (con ejemplos `registry.example.com/...:<tag>`), `PREVIEW_PUBLIC_HOST` (nombre o IP del nodo manager visible desde el navegador), `FRONTEND_PORT=8080`, `PLAYGROUND_ORIGIN=http://<PREVIEW_PUBLIC_HOST>:<FRONTEND_PORT>`, `SANDBOX_PLACEMENT=`, `SWARM_START_TIMEOUT_SECONDS=180` y las credenciales del proveedor (Bedrock y alternativa `ANTHROPIC_API_KEY`) vacías.

### Guía y documentación (`playground/SWARM.md`)

Escrita en inglés, con: la tabla "Verified capabilities"; requisitos (Docker Engine con Swarm activo, un nodo manager, registry accesible sin autenticación para los nodos); pasos exactos: `docker swarm init` (o usar un manager existente), construir y subir las imágenes (`docker build` o `docker buildx build --platform linux/amd64,linux/arm64 --push` para clusters mixtos; las tres imágenes `sandbox`, `playground/backend` y `playground/frontend`), preparar `stack.env`, `set -a; . ./stack.env; set +a; docker stack deploy -c stack.yml --with-registry-auth cap`, comprobar con `docker stack services cap`, abrir `http://<PREVIEW_PUBLIC_HOST>:<FRONTEND_PORT>`, y limpieza (`docker stack rm cap`, `docker service ls --filter label=com.coding-agent-playground.managed=true -q | xargs -r docker service rm`, `docker network ls` por nombre `cap-`, `docker swarm leave --force` solo si el usuario inicializó el Swarm para esta prueba); consideraciones de seguridad y limitaciones (ver "Decisiones"). `playground/README.md` solo recibe un enlace a esta guía.

## Criterios de aceptación

1. `playground/SWARM.md` contiene la tabla "Verified capabilities" completa, con una prueba o comando por fila y sin filas vacías; cada control que el código aplica figura como "supported".
2. `uv sync --frozen --all-packages && cd playground/backend && uv run pytest` pasa (incluidos los tests de Swarm con Docker falso, sin Docker real).
3. `SANDBOX_BACKEND=swarm` arranca el backend (ya no falla) y `SANDBOX_BACKEND=otro` sigue fallando con error de configuración; un `SANDBOX_PLACEMENT` sin `==` ni `!=` falla.
4. En un Swarm de un nodo con las imágenes construidas, `docker stack deploy -c stack.yml cap` con un `stack.env` válido deja `playground-backend`, `preview-gateway` y (si existe) `playground-frontend` con réplicas `1/1`, y `curl -s http://127.0.0.1:8000/api/health` devuelve `{"status":"ok"}`.
5. `POST /api/workspaces` crea el service `sandbox-8101` y el workspace llega a `READY`; `http://localhost:8101` devuelve 200 con la cabecera `Content-Security-Policy: frame-ancestors <PLAYGROUND_ORIGIN>`; un handshake WebSocket `vite-hmr` contra el puerto 8101 responde `101`.
6. Con dos workspaces (8101 y 8102): un fichero creado en el sandbox de uno aparece solo en su `GET .../diff`; desde el contenedor del sandbox 8101 no se resuelve ni se alcanza `sandbox-8102` (`docker exec <tarea-8101> sh -c 'getent hosts sandbox-8102'` no devuelve nada).
7. `DELETE` de uno elimina su service y deja el otro en `READY`; el puerto se libera y se reutiliza.
8. Tras destruir todos los workspaces, `docker service ls --filter label=com.coding-agent-playground.managed=true -q` no devuelve nada; con workspaces vivos, `docker service update --force cap_playground-backend` los elimina al arrancar el nuevo backend y `GET /api/workspaces` devuelve `[]`.
9. `docker inspect` del contenedor de la tarea de un sandbox muestra los controles que "Verified capabilities" marca como "supported" (por ejemplo `Memory=2147483648`, `NanoCpus=2000000000`, `CapDrop=[ALL]`, `User` no root) y ninguna montura ni puerto publicado.
10. `docker stack rm cap` elimina los tres services y las redes `cap-control` y `cap-slot-*`.
11. Ninguna prueba ejecuta `docker swarm leave` ni `docker swarm init` sobre un swarm existente; los tests de integración se omiten con un mensaje explícito si el Swarm no está activo.
12. `compose.yaml` y el comportamiento del modo `container` no cambian: `uv run pytest` de los tests de la spec 04 sigue pasando sin modificaciones salvo el cambio de comportamiento de `SANDBOX_BACKEND=swarm`.

## Diseño técnico

Cambios acotados:

- `config.py`: dos variables nuevas y la validación de `SANDBOX_PLACEMENT`; se elimina el fallo de `swarm`.
- `sandbox.py`: tres funciones privadas de la rama Swarm (`_start_service`, `_stop_service`, `_cleanup_services`) y `is_sandbox_running`; las funciones públicas despachan con un `if` por `settings.sandbox_backend`.
- `stack.yml` y `stack.env.example` nuevos; `playground/SWARM.md` nuevo.

Alternativas descartadas:

- **`service update --network-add` sobre backend y gateway** (una red por workspace, como en `container`): reinicia sus tareas; para el backend significa perder todo el estado en memoria en cada creación de workspace.
- **Una sola red overlay compartida por todos los sandboxes**: permitiría que unos sandboxes alcanzaran a otros.
- **Bind mount de la plantilla de nginx**: no funciona en un cluster; se usa un Swarm config.
- **Frontend y gateway en cualquier nodo con routing mesh (ingress)**: expone los puertos en todos los nodos y complica `PREVIEW_PUBLIC_HOST`; se prefiere el modo `host` fijado al manager.
- **Docker secrets para las credenciales**: la API de services del gestor no las leería sin trabajo adicional; se documenta como evolución.

**Global Constraints**: solo el service del backend monta el socket Docker (en un nodo manager); el sandbox sin socket, sin mounts y sin puertos publicados; imagen, límites, redes y etiquetas fijados por el gestor, nunca por la API; no afirmar controles de aislamiento no verificados; credenciales fuera de imágenes y del repositorio; todo en inglés; una sola réplica del backend con `order: stop-first`.

**Regla de minimalismo**: la implementación debe ser la mínima necesaria para cumplir los criterios de aceptación. Sin dependencias nuevas no indicadas, abstracciones innecesarias, refactors oportunistas, cambios globales, reorganizaciones de carpetas ni cambios cosméticos en ficheros no relacionados. Una mejora conveniente pero fuera de alcance se documenta como trabajo futuro, no se implementa.

## Archivos o componentes afectados

- `playground/backend/app/config.py`, `playground/backend/app/sandbox.py`: rama Swarm y `is_sandbox_running`; `playground/backend/app/workspaces.py`: solo para llamar a `is_sandbox_running` si el monitor tenía la comprobación inline.
- `playground/backend/tests/fakes.py` (extender `FakeDocker` con `services`, `tasks` y redes overlay), `tests/test_sandbox_swarm.py`, `tests/integration/test_swarm_stack.py`.
- `stack.yml`, `stack.env.example`.
- `playground/SWARM.md` (nuevo), `playground/README.md` (solo un enlace).
- `.gitignore`: añadir `stack.env` si falta.

## Plan de implementación

El desglose está en `TASKS.md`. Fases: (1) verificación de capacidades y hallazgos; (2) configuración y rama Swarm con tests unitarios; (3) `stack.yml`; (4) tests de integración con Swarm real; (5) guía y verificación final.

## Dependencias y paralelización

Depende de la spec 04 (`2026-12-09_1213_04-workspace-manager`) porque modifica `sandbox.py`, `config.py` y sus tests, y reutiliza el gateway, el nombre `sandbox-<puerto>` y las etiquetas. Es paralelizable con la 05 (`2026-12-09_1218_05-playground-ui`): no comparten módulos de código, pero `stack.yml` incluye el servicio de frontend de la 05 y ambas tocan `.env.example`/`playground/README.md`. En el orden del lote la 05 se implementa antes; si no existiera `playground/frontend/` al implementar esta spec, se omite ese servicio del stack y se deja constancia en HANDOFF.md.

## Plan de pruebas

Unit (`cd playground/backend && uv run pytest tests/test_sandbox_swarm.py -v`; `FakeDocker` extendido con `services.create/get/list`, `service.tasks()`, `service.remove()` y registro de los kwargs recibidos):

- `start_sandbox` crea exactamente un service `sandbox-8101` con: imagen de `settings`, red `cap-slot-8101`, etiquetas del PoC, `restart_policy` condición `none`, límites de memoria y CPU, restricciones de `SANDBOX_PLACEMENT`, sin mounts, sin puertos, y los controles `cap_drop`/PIDs/`no-new-privileges` presentes **si y solo si** "Verified capabilities" los marca "supported" (el test lee una constante `SWARM_CONTROLS` de `sandbox.py` que refleja la tabla); el entorno contiene `WORKSPACE_ID`, `PREVIEW_PUBLIC_PORT`, `PREVIEW_ALLOWED_HOSTS` y las variables de la allowlist definidas y no vacías, y no contiene `SOME_OTHER_SECRET`.
- El segundo workspace usa `sandbox-8102` y `cap-slot-8102`.
- Espera de arranque: una tarea `running` devuelve el id del service; una tarea `failed` con `Status.Err="no suitable node"` lanza error con ese texto y elimina el service; sin tareas `running` tras `SWARM_START_TIMEOUT_SECONDS` (0.2 en el test) lanza "Sandbox service did not start in time" y elimina el service.
- `stop_sandbox` elimina solo el service del workspace; con `NotFound` no falla; con otro error lo propaga tras intentar todo.
- `cleanup_all` elimina los services etiquetados y deja los demás.
- `is_sandbox_running`: tarea `running` → `True`; tareas `failed`/`shutdown` → `False`; service inexistente → `False`.
- Configuración: `swarm` arranca; valor inválido falla; `SANDBOX_PLACEMENT="node.role==worker, node.labels.x!=y"` se normaliza a dos restricciones; `"foo"` falla.
- Regresión: el modo `container` mantiene los tests de la spec 04 sin cambios.

Integración (`tests/integration/test_swarm_stack.py`, `@pytest.mark.docker_swarm`, se omite si `RUN_SWARM_TESTS` no es `1` o si `docker info --format '{{.Swarm.LocalNodeState}} {{.Swarm.ControlAvailable}}'` no devuelve `active true`; usa `subprocess` y `urllib`):

- Construir las imágenes con tags locales (`sandbox`, `playground/backend`, `playground/frontend` si existe), crear un `stack.env` temporal sin credenciales y desplegar con `docker stack deploy`; esperar réplicas `1/1`.
- Criterios 4-8 y 10 (crear dos workspaces, previews 8101 y 8102 con CSP y WebSocket, aislamiento por `docker exec` sobre el contenedor de cada tarea, `getent hosts`, destrucción, sin services etiquetados, reinicio forzado del backend).
- Criterio 9 sobre los controles marcados "supported".
- Al terminar: `docker stack rm cap` y espera a que desaparezcan las redes `cap-*`; no se toca el estado del Swarm.

Comandos del proyecto: instalar `uv sync --frozen --all-packages` (desde la raíz); tests `cd playground/backend && uv run pytest` y `RUN_SWARM_TESTS=1 uv run pytest -m docker_swarm -v`; validar el stack `docker stack config -c stack.yml` (con `stack.env` cargado en el entorno) debe imprimir el YAML sin errores; no hay lint ni typecheck configurados.

**Validación manual**: desplegar en un cluster real (o un Swarm local de un nodo) siguiendo `playground/SWARM.md`, repetir el flujo de la spec 04/05 en el navegador (crear workspace, ver la preview, destruir) y, si hay credenciales, un prompt con `AskUserQuestion`. Sin cluster real o sin credenciales, no se afirma verificado y se registra en HANDOFF.md.

## Decisiones y desviaciones

Confirmadas por el usuario (grilling):

- Compose local con un stack de Swarm en una spec aparte (esta); desviación respecto a `init.md` §17 y §20, que piden solo ejecución local, aceptada.
- Sin autenticación porque es un PoC ("podemos pasar de auth por ahora"); por tanto el stack **no** añade control de acceso.
- Preview con rango fijo 8101-8105; estructura de `init.md` §19; uv; `SANDBOX_IMAGE` parametrizable con registry en Swarm; `SANDBOX_BACKEND=container|swarm` con funciones concretas; credenciales por allowlist de entorno desde el gestor, con aviso de que el sandbox puede leerlas.

Inferidas (no confirmadas explícitamente; revisar):

- Cinco redes overlay fijas `cap-slot-<puerto>` en lugar de una red por workspace, porque conectar dinámicamente el backend reiniciaría su tarea y perdería el estado. Consecuencia: el aislamiento entre sandboxes depende de esas redes y de que el gateway y el backend sean los únicos con acceso a todas.
- Los tres services (backend, gateway, frontend) fijados al nodo manager con puertos en modo `host`; `PREVIEW_PUBLIC_HOST` es el nombre/IP de ese nodo. Los puertos publicados en Swarm escuchan en todas las interfaces del nodo (no hay equivalente a `127.0.0.1` de compose).
- Plantilla del gateway entregada como Swarm config; backend con `update_config: order: stop-first`.
- Los registries privados con autenticación no están soportados para la imagen del sandbox.
- Valores por defecto (`SWARM_START_TIMEOUT_SECONDS=180`, una réplica).

Riesgos y limitaciones a documentar en `playground/SWARM.md` (sin suavizarlos):

- Montar el socket Docker en el backend de un nodo manager da control total del cluster a quien comprometa ese contenedor o al código que alcance su API; es peor que en local. Sin autenticación, cualquiera con acceso de red al puerto del backend o del frontend puede crear workspaces y ejecutar un agente con las credenciales del proveedor: desplegar solo en una red interna o tras un firewall/VPN.
- Las variables de entorno del service del sandbox (incluidas las credenciales) son visibles con `docker service inspect` para cualquier usuario con acceso al manager. Evolución: Docker secrets o un proxy de inferencia.
- La red del sandbox no está restringida (necesita Internet para inferencia y dependencias).
- Los sandboxes comparten nodos con otras cargas si no se usa `SANDBOX_PLACEMENT`.
- Los controles de aislamiento disponibles en services dependen de la versión de Docker; solo se aplican los marcados "supported" en la tabla verificada.

Preguntas abiertas: no hay preguntas abiertas relevantes. Pendiente de verificar durante la implementación todo lo marcado como hipótesis en "Contexto"; si alguna hipótesis resulta falsa de forma que impida el diseño (por ejemplo, DNS entre redes overlay o publicación en modo `host` distintos de lo esperado), parar, registrarlo en HANDOFF.md y proponer ajuste antes de continuar.
