---
id: 2026-12-09_1218_05-playground-ui
status: planned
risk: medium
depends_on: [2026-12-09_1213_04-workspace-manager]
parallelizable: true
---

# Interfaz del Playground (React + Tailwind)

## Objetivo

Construir el frontend del Playground: una pantalla con chat interactivo con el agente (incluidos los formularios dinámicos de `AskUserQuestion`), y un panel con las pestañas Preview (iframe), Git Diff y Logs. Se sirve desde un contenedor nginx añadido a `compose.yaml`, que también proxifica `/api` al backend con soporte de SSE.

Fuente de requisitos: `doc/spec/init.md` §10 (formularios), §11 (eventos hacia el navegador), §13 (iframe), §14 (interfaz), §15 (diff) y §24 (fase 5).

## Contexto

- La spec 04 (`2026-12-09_1213_04-workspace-manager`) deja el backend con la API `/api` y el gateway de preview (puertos 8101-8105), y un `compose.yaml` con `sandbox-image`, `playground-backend` y `preview-gateway`. No existe `playground/frontend/`.
- Contrato del backend que consume la UI (sin autenticación):

| Ruta | Respuesta |
|---|---|
| `POST /api/workspaces` | 202 con el workspace; 409 `{"detail": "Maximum number of workspaces reached (5)"}` |
| `GET /api/workspaces` | lista de workspaces |
| `DELETE /api/workspaces/{id}` | 204; 502 con `detail` |
| `POST /api/workspaces/{id}/prompt` `{prompt}` | 202 `{run_id}`; 409 si no `READY`; 422 |
| `GET /api/workspaces/{id}/events` | SSE |
| `POST /api/workspaces/{id}/questions/{question_id}/answer` `{"answers": [{"selected": [str], "text": str\|null}]}` | 200; 404/409/422 con `detail` |
| `POST /api/workspaces/{id}/cancel` | 202; 409 si no hay ejecución |
| `GET /api/workspaces/{id}/diff` | `{base_commit, status, files: [{path, status, added, removed, binary}], added, removed, patch}` |
| `GET /api/workspaces/{id}/logs?service=backend\|frontend&tail=N` | `{service, lines}` |

- Workspace: `{id, user_id, project_id, status, base_commit, preview_port, preview_url, created_at, last_activity_at, error}`; estados `CREATING, STARTING, READY, RUNNING, WAITING_FOR_USER, FAILED, STOPPED`.
- Eventos SSE: cada frame lleva `id:`, `event: <type>` y `data:` con el sobre `{id, type, workspace_id, run_id, timestamp, payload}`. Tipos y payloads: `workspace_created {preview_url, user_id, project_id}` (sintético, `id: 0`, solo en la primera conexión sin `Last-Event-ID`), `workspace_ready`, `workspace_failed {message}` (puede ser sintético, sin `id:`), `preview_ready`, `agent_started {prompt}`, `assistant_text {text}`, `tool_started {tool_use_id, name, input}`, `tool_completed {tool_use_id, is_error, output}`, `question_required {question_id, questions: [{question, header, multiSelect, options: [{label, description}]}]}`, `question_answered {question_id, status: answered|timeout|cancelled}`, `agent_completed {num_turns, duration_ms, is_error}`, `agent_error {reason: timeout|max_turns|sdk_error, message}`, `agent_cancelled`.
- El gateway de preview (spec 04) solo permite embeber la preview desde `PLAYGROUND_ORIGIN` (`http://localhost:8080` por defecto) mediante `frame-ancestors`.
- Sin auth, PoC (decisión de grilling): la UI no tiene login.

## Alcance

1. Proyecto `playground/frontend/` (React + TypeScript + Vite + Tailwind CSS, pnpm con lockfile) y Vitest para tests unitarios.
2. Cabecera, chat con formularios de preguntas, y panel de pestañas Preview / Git Diff / Logs.
3. Imagen `playground/frontend/Dockerfile` (build en Node, servido por nginx con proxy de `/api`) y servicio `playground-frontend` en `compose.yaml`.
4. Ajustes en `compose.yaml` y `.env.example` descritos abajo.
5. Sección de frontend en `playground/README.md`.

## Fuera de alcance

- Tests Playwright y capturas de pantalla (spec 07).
- Autenticación, rutas múltiples (no hay router), internacionalización, tema oscuro, edición de código, terminal interactiva.
- Markdown o resaltado de sintaxis (se usa texto plano y coloreado por línea en el diff).
- Cambios en `playground/backend/` o `sandbox/`.
- Librerías de componentes, de estado global, de iconos o de gráficos (los pocos iconos se dibujan como SVG en línea).
- Pie de página con información decorativa (la referencia de diseño lo tiene, se omite a propósito por `init.md` §14: sin elementos decorativos).

## Requisitos

### Estructura de la pantalla

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ </> Coding Agent Playground    [task-tracker / ws-1a2b3c4d ▾]   [READY]  │
├────────────────────────────────┬─────────────────────────────────────────┤
│  you: Add priority…            │ [Preview] [Git Diff] [Logs]       ⟳  ↗  │
│  agent: I'll start by…         │  ┌───────────────────────────────────┐  │
│  ▸ Read  app/main.py           │  │ iframe (preview_url)              │  │
│  ┌ question form ───────────┐  │  │                                   │  │
│  │ …            [Continue]  │  │  └───────────────────────────────────┘  │
│  └──────────────────────────┘  │                                         │
│  Waiting for your answer…      │                                         │
│  [ prompt input          (↑|■)]│                                         │
└────────────────────────────────┴─────────────────────────────────────────┘
```

El botón de envío del campo de prompt es un icono `↑` (Send) y se sustituye por un icono `■` (Stop) mientras el agente trabaja o espera una respuesta. `⟳` (Reload) y `↗` (Open in new tab) son botones con icono en la barra de las pestañas. No hay pie de página.

Panel izquierdo ≈ 40 % del ancho (mínimo 360 px) y derecho el resto; altura total del viewport, cada panel con su propio scroll.

### Cabecera

- Título "Coding Agent Playground" con un icono `</>` sencillo (SVG en línea, sin librería de iconos).
- Botón de workspace (`aria-haspopup="menu"`, `aria-expanded`) con la etiqueta `<project_id> / <id>` del workspace seleccionado, o "No workspace" si no hay ninguno. Al pulsarlo abre un menú (`role="menu"`) que se cierra con `Escape`, con un clic fuera o al elegir una opción, con:
  - La lista de workspaces (`role="menuitemradio"`, `id` y estado); elegir uno lo selecciona.
  - Un separador y la opción **New workspace** (`role="menuitem"`): `POST /api/workspaces`; deshabilitada mientras la petición está en curso; al responder selecciona el nuevo workspace.
  - La opción **Destroy workspace** (`role="menuitem"`): `window.confirm("Destroy workspace <id>?")`, luego `DELETE`; deshabilitada sin selección o durante la petición. Tras destruir se selecciona el primer workspace restante o ninguno.
- Badge de estado del workspace seleccionado, fuera del menú y a la derecha del botón: `READY` verde, `RUNNING` azul, `WAITING_FOR_USER` ámbar, `FAILED` rojo, `CREATING`/`STARTING`/`STOPPED` gris. Si `error` no es nulo, se muestra como tooltip (`title`).
- Los errores de la API (409 de límite, 502, fallo de red) se muestran en un banner descartable bajo la cabecera con el `detail` del backend (si `detail` es una lista, se unen los `msg`; si no hay JSON, el texto HTTP).

### Estado y sondeo

- `GET /api/workspaces` cada 2 s (y tras New workspace/Destroy workspace) alimenta el menú de workspaces y el badge. El id seleccionado se guarda en `localStorage` (`cap.selectedWorkspace`); si deja de existir en la lista, se descarta y se selecciona el primero o ninguno.
- La habilitación de acciones depende solo de `workspace.status` (no de los eventos): **Send** solo en `READY`; en `RUNNING` y `WAITING_FOR_USER` el botón de envío se sustituye por **Stop** y el `<textarea>` queda deshabilitado.

### Flujo de eventos (hook de suscripción + reducer)

- Al seleccionar un workspace se abre un `EventSource` a `/api/workspaces/{id}/events` con un `addEventListener` por cada tipo de evento listado en "Contexto" (los frames usan `event:`, por lo que `onmessage` no los recibe). Al cambiar de workspace o desmontar se cierra la conexión y el estado de eventos se reinicia (`initialState()`).
- La reconexión y `Last-Event-ID` los gestiona el navegador. Al recibir `workspace_failed` la UI cierra el `EventSource` (el backend cierra el stream y el navegador reconectaría en bucle). Mientras `readyState` sea `CONNECTING` tras haber estado abierto, se muestra "Reconnecting…" junto al indicador de actividad.
- `events.ts` exporta tipos de evento, `initialState()` y un reducer puro `reduce(state, event)`; estado: `{lastId, createdHandled, items, log, runActive}`.
  - Idempotencia: un evento con `id > 0` y `id <= lastId` se ignora; `workspace_created` (`id: 0`) se aplica una sola vez (`createdHandled`); un evento sin `id` (`workspace_failed` sintético) se aplica cada vez pero produce como máximo un aviso `error` con el mismo texto.
  - `agent_started` → añade `user {text: payload.prompt}` y `runActive = true`.
  - `assistant_text` → añade `assistant {text}`.
  - `tool_started` → añade `tool {tool_use_id, name, input, status: "running"}`; `tool_completed` actualiza el `tool` con ese `tool_use_id` a `done` o `error` (según `is_error`) con `output`; si no existe, añade uno ya completado.
  - `question_required` → añade `question {question_id, questions, status: "pending"}`; `question_answered` pone el `status` (`answered|timeout|cancelled`) del `question` con ese `question_id` (si no existe, se ignora).
  - `agent_completed` → `runActive = false` y aviso informativo "Completed in N turns (X.Ys)" (con "with errors" si `is_error`). `agent_error` → `runActive = false` y aviso de error con `reason` y `message`. `agent_cancelled` → `runActive = false` y aviso "Run cancelled".
  - `workspace_failed` → aviso de error con el `message` y `runActive = false`.
  - `log`: cada evento procesado añade `{id, type, timestamp, summary}` (resumen de máx. 120 caracteres: texto, nombre de la herramienta, `question_id`…); se conservan los últimos 500.
  - El reducer no accede a `window`, `fetch` ni `Date.now()`.

### Chat

- Orden cronológico: mensajes del usuario (alineados a la derecha, fondo oscuro), del agente (texto plano con `whitespace-pre-wrap`), líneas compactas de herramienta (`▸ <name> <input truncado a 80 caracteres>` con estado: en curso, hecho, error; el detalle `output` se expande con un `<details>`), avisos informativos y de error, y formularios de preguntas.
- Todo texto del agente, de herramientas y de errores se renderiza como texto de React (nunca `dangerouslySetInnerHTML`, nunca markdown ni HTML).
- Indicador de actividad ("● working…") visible mientras `runActive`; con una pregunta pendiente muestra "waiting for your answer".
- Autoscroll al final cuando llega un elemento nuevo, salvo que el usuario haya subido el scroll más de 80 px.
- Input de texto multilínea (`<textarea>`, placeholder "Send a message…") con un botón de icono **Send** (`aria-label="Send"`, flecha hacia arriba, dentro del campo, abajo a la derecha; Enter envía, Mayús+Enter salta de línea): `POST .../prompt`; se vacía al recibir 202; en 409/422 muestra el `detail` en el banner y conserva el texto. Máximo 20 000 caracteres.
- **Stop** (`aria-label="Stop"`, icono de cuadrado, en el mismo sitio que Send mientras el workspace está en `RUNNING` o `WAITING_FOR_USER`): `POST .../cancel`; 409 se ignora silenciosamente (la ejecución ya terminó).

### Formulario de preguntas (`QuestionForm`)

- Una tarjeta por `question_required` con una sección por pregunta: `header` como etiqueta, `question` como texto, opciones como `radio` (selección simple) o `checkbox` (`multiSelect`) con el `label` y, debajo en gris pequeño, la `description` (si viene vacía no se muestra).
- Si la constante `FREE_TEXT_ANSWERS` de `src/config.ts` es `true`, cada pregunta añade un campo de texto "Other"; por defecto es `false`. El implementador la deja en `true` solo si `sandbox/sdk_validation/FINDINGS.md` confirma que el SDK acepta texto libre y la spec 03 puso `FREE_TEXT_SUPPORTED = True`.
- **Continue** (botón negro de ancho completo al final de la tarjeta) habilitado solo cuando todas las preguntas están contestadas; envía `{"answers": [{"selected": [...], "text": ...}]}` en el orden de las preguntas (`text` es `null` salvo que haya texto libre). Tras el 200 la tarjeta pasa a solo lectura mostrando las selecciones; el estado definitivo lo fija `question_answered`.
- Estados: `pending` (formulario activo), `answered` ("Answered"), `timeout` ("Timed out: the agent continued without your answer"), `cancelled` ("Cancelled"); en estos tres últimos el formulario queda deshabilitado.
- Errores del `POST` de respuesta: 404, 409 y 422 muestran el `detail` en la propia tarjeta, sin cerrar el formulario salvo en 409 (que lo deshabilita).
- La lógica pura vive en `answers.ts`: `isComplete(questions, selection, freeText)` y `buildAnswers(questions, selection, freeText)`.

### Panel derecho (pestañas)

- Los tres paneles permanecen montados y se ocultan con la clase `hidden`; el iframe nunca se desmonta al cambiar de pestaña.
- **Preview**: si el estado es `READY`, `RUNNING` o `WAITING_FOR_USER`, renderiza `<iframe src={preview_url} sandbox="allow-scripts allow-same-origin allow-forms allow-popups" referrerPolicy="no-referrer" title="Application preview">`. Sin `allow-top-navigation` ni `allow-modals`. `allow-same-origin` es necesario porque la app de preview (origen distinto, otro puerto) usa su propio almacenamiento, `fetch('/api')` y el WebSocket de HMR; al ser un origen distinto del Playground no puede acceder a su DOM. En otros estados muestra un texto con el estado ("Workspace is starting…", "Workspace failed: <error>", "No workspace selected"). Los dos controles son botones con icono en la barra de pestañas, a la derecha, siempre visibles: **Reload** (`aria-label="Reload preview"`, incrementa un contador usado en la `key` del iframe) y **Open in new tab** (`aria-label="Open preview in new tab"`, enlace `<a>` con `target="_blank" rel="noopener noreferrer"`); ambos se deshabilitan si no hay preview disponible.
- **Git Diff**: `GET .../diff` al activar la pestaña, tras `agent_completed`, `agent_cancelled` o `agent_error`, y con botón **Refresh**. Muestra resumen (nº de ficheros, `+added −removed`, `base_commit` abreviado a 8 caracteres), lista de ficheros (ruta, estado `added|modified|deleted`, `+n −m`, "binary" si aplica) y el `patch` en un bloque monoespaciado con scroll, coloreando por línea: `+` verde (no `+++`), `-` rojo (no `---`), `@@` gris azulado, `diff --git` en negrita. Sin cambios: "No changes yet". Si el patch tiene más de 200 000 caracteres, se muestra truncado con un aviso.
- **Logs**: dos secciones. "Agent events": lista de `log` del reducer (hora local `HH:MM:SS`, tipo, resumen), más reciente abajo. "Application logs": selector `backend`/`frontend`, `GET .../logs?service=<s>&tail=200` cada 3 s solo mientras la pestaña está activa y hay un workspace en estado `READY`, `RUNNING` o `WAITING_FOR_USER`; bloque monoespaciado con scroll.

### Diseño

Tailwind con neutros (`zinc`/`slate`), fondo `zinc-50`, paneles blancos con borde `zinc-200`, botones primarios `zinc-900`; texto base `text-sm`; fuente monoespaciada del sistema para diff, logs y herramientas. Sin animaciones ni transiciones salvo el cambio de color en hover. Sin imágenes ni gráficos decorativos. Todos los textos de la interfaz en inglés. Sin estilos inline (`style=`), para poder mantener una CSP estricta.

### Servicio, nginx y compose

- `playground/frontend/Dockerfile` multi-etapa: etapa de build en Node LTS (versión fijada) con `corepack` y la versión de pnpm de `packageManager`, `pnpm install --frozen-lockfile` y `pnpm build`; etapa final `nginx` (versión fijada, variante alpine) con el contenido de `dist/` y la plantilla de configuración.
- `playground/frontend/nginx.conf.template` (se monta en `/etc/nginx/templates/default.conf.template` dentro de la imagen; `envsubst` solo sustituye `PREVIEW_PUBLIC_HOST`):
  - `location /api/`: `proxy_pass http://playground-backend:8000;`, `proxy_http_version 1.1;`, `proxy_set_header Connection "";`, `proxy_set_header Host $host;`, `proxy_buffering off;`, `proxy_read_timeout 3600s;`.
  - `location /`: `try_files $uri /index.html;`.
  - Cabeceras: `Content-Security-Policy: default-src 'self'; frame-src http://${PREVIEW_PUBLIC_HOST}:8101 http://${PREVIEW_PUBLIC_HOST}:8102 http://${PREVIEW_PUBLIC_HOST}:8103 http://${PREVIEW_PUBLIC_HOST}:8104 http://${PREVIEW_PUBLIC_HOST}:8105; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`. Si la CSP bloquea algo de la propia aplicación, se corrige la política o el código; no se elimina ni se relaja con `unsafe-inline` o `unsafe-eval` para scripts.
- `compose.yaml`: servicio `playground-frontend` (`build: playground/frontend`, `environment: PREVIEW_PUBLIC_HOST=${PREVIEW_PUBLIC_HOST:-localhost}`, `ports: ["127.0.0.1:${FRONTEND_PORT:-8080}:80"]`, `depends_on: {playground-backend: {condition: service_healthy}}`, `restart: unless-stopped`). En `preview-gateway`, `PLAYGROUND_ORIGIN` pasa a `${PLAYGROUND_ORIGIN:-http://localhost:${FRONTEND_PORT:-8080}}`. `.env.example` añade `FRONTEND_PORT=8080` y un comentario sobre `PLAYGROUND_ORIGIN`.
- Desarrollo: `pnpm dev` (Vite en 5173, `server.proxy["/api"]` → `http://127.0.0.1:8000`); para que el iframe funcione en ese modo hay que fijar `PLAYGROUND_ORIGIN=http://localhost:5173` en `.env` y recrear `preview-gateway`. Documentarlo.
- Documentar que la UI debe abrirse con `http://localhost:<FRONTEND_PORT>` (no `127.0.0.1`), porque el gateway solo permite ese origen en `frame-ancestors`.

### Dependencias

`react`, `react-dom`, `vite`, `@vitejs/plugin-react`, `typescript`, `@types/react`, `@types/react-dom`, `tailwindcss` y su plugin oficial para Vite, y `vitest` (solo tests). Versiones estables vigentes en el momento de implementar, fijadas por `pnpm-lock.yaml`. Nada más sin justificarlo.

## Criterios de aceptación

1. `cd playground/frontend && pnpm install --frozen-lockfile && pnpm test && pnpm build` pasa sin errores de TypeScript.
2. `docker compose up --build -d` deja `playground-frontend` en ejecución; `http://localhost:8080` carga la interfaz sin errores en la consola del navegador (incluidas violaciones de CSP).
3. La cabecera permite crear un workspace; el badge pasa por `CREATING`/`STARTING` hasta `READY` y la pestaña Preview muestra el Task Tracker en el iframe.
4. El iframe se carga con `sandbox="allow-scripts allow-same-origin allow-forms allow-popups"` y sin `allow-top-navigation`; cambiar de pestaña y volver no recarga el iframe (se comprueba escribiendo en el campo "New task…" de la preview, cambiando a Git Diff y volviendo: el texto sigue ahí).
5. El botón de icono **Reload preview** recarga el iframe; **Open preview in new tab** abre `preview_url` en otra pestaña.
6. Tras `docker exec sandbox-<puerto> sh -c 'echo x > /workspace/app/nuevo.txt'`, **Refresh** en Git Diff muestra `nuevo.txt` como `added` con `+1 −0` y su contenido en el patch.
7. Con una respuesta de `AskUserQuestion` real (si hay proveedor) o con un workspace cuyo worker emite `question_required` en un test, el formulario aparece integrado en el chat, **Continue** está deshabilitado hasta contestar todo, y tras enviar la tarjeta pasa a solo lectura.
8. Enviar un prompt con el workspace en `READY` añade el mensaje del usuario y los eventos del agente al chat; **Send** está deshabilitado en cualquier otro estado; **Stop** sustituye a Send en `RUNNING`/`WAITING_FOR_USER`.
9. Recargar la página con un workspace en curso restaura el workspace seleccionado y reconstruye el chat a partir del buffer de eventos, sin duplicar mensajes.
10. Con 5 workspaces, **New workspace** (en el menú de la cabecera) muestra el mensaje "Maximum number of workspaces reached (5)" en el banner; **Destroy workspace** con confirmación elimina el workspace y su contenedor desaparece.
11. La respuesta de `http://localhost:8080/` incluye la cabecera `Content-Security-Policy` con `frame-ancestors 'none'` y `frame-src` con los cinco puertos de preview; `curl -N http://localhost:8080/api/workspaces/<id>/events` recibe los eventos sin buffering (llegan frames al producirse).
12. Ninguna parte del código contiene `dangerouslySetInnerHTML` ni atributos `style=`; no hay dependencias de producción distintas de `react` y `react-dom`.

## Diseño técnico

Estructura de `playground/frontend/src/`:

- `main.tsx`, `index.css`: arranque y Tailwind.
- `config.ts`: `FREE_TEXT_ANSWERS` y el listado de tipos de evento.
- `api.ts`: funciones `fetch` tipadas (`listWorkspaces`, `createWorkspace`, `destroyWorkspace`, `sendPrompt`, `answerQuestion`, `cancelRun`, `getDiff`, `getLogs`) y la clase `ApiError {status, detail}` con `parseDetail(response)`.
- `events.ts`: tipos del sobre y del reducer (puro).
- `answers.ts`: `isComplete` y `buildAnswers` (puras).
- `useEventStream.ts`: hook con `EventSource` + `useReducer`; `usePolling.ts`: hook de sondeo con intervalo y activación.
- `components/`: `Header.tsx`, `StatusBadge.tsx`, `Chat.tsx`, `QuestionForm.tsx`, `PreviewPane.tsx`, `DiffPane.tsx`, `LogsPane.tsx`.
- `App.tsx`: estado de selección, banner de errores y composición.

Sin router, sin contexto global: `App` pasa props. Alternativas descartadas: WebSocket para el chat (SSE ya existe y `EventSource` reconecta solo); `fetch` + `ReadableStream` para SSE (obligaría a reimplementar reconexión y `Last-Event-ID`); librería de markdown (riesgo de XSS y dependencia innecesaria).

**Global Constraints**: texto del agente tratado como no confiable (sin HTML ni markdown); iframe con permisos mínimos y sin navegación del documento superior; CSP no desactivada; sin credenciales ni variables sensibles en el bundle (el frontend no recibe ninguna); código y textos en inglés; versiones fijadas por lockfile; KISS/YAGNI.

**Regla de minimalismo**: la implementación debe ser la mínima necesaria para cumplir los criterios de aceptación. Sin dependencias nuevas no indicadas, abstracciones innecesarias, refactors oportunistas, cambios globales, reorganizaciones de carpetas ni cambios cosméticos en ficheros no relacionados. Una mejora conveniente pero fuera de alcance se documenta como trabajo futuro, no se implementa.

## Archivos o componentes afectados

- `playground/frontend/`: `package.json`, `pnpm-lock.yaml`, `tsconfig*.json`, `vite.config.ts` (incluye configuración de Vitest), `index.html`, `Dockerfile`, `nginx.conf.template`, `src/**` como arriba, `src/events.test.ts`, `src/answers.test.ts`, `src/api.test.ts`.
- `compose.yaml`: servicio `playground-frontend` y `PLAYGROUND_ORIGIN` del gateway.
- `.env.example`: `FRONTEND_PORT` y nota sobre `PLAYGROUND_ORIGIN`.
- `.gitignore`: `node_modules/` y `dist/` si faltan.
- `playground/README.md`: sección del frontend (arranque, desarrollo, URL `localhost`). Fichero compartido con la spec 06.

## Plan de implementación

El desglose está en `TASKS.md`. Fases: (1) esqueleto, tipos, cliente de API y configuración; (2) lógica pura con tests (reducer, respuestas, errores de API); (3) hooks y componentes; (4) imagen, nginx y compose; (5) verificación en navegador y documentación.

## Dependencias y paralelización

Depende de la spec 04 (`2026-12-09_1213_04-workspace-manager`): consume su API y su gateway y modifica su `compose.yaml`. Es paralelizable con la 06 (`swarm-stack`) porque no tocan los mismos módulos de código, pero comparten `.env.example`, `compose.yaml` y `playground/README.md`: se implementan una detrás de otra en el mismo checkout y la segunda debe conservar los cambios de la primera.

## Plan de pruebas

Vitest (`cd playground/frontend && pnpm test`):

- `events.test.ts`:
  - `agent_started` crea el mensaje del usuario y `runActive = true`; `assistant_text` crea un mensaje del agente; `agent_completed` pone `runActive = false` y añade el aviso con número de turnos.
  - `tool_started` seguido de `tool_completed` actualiza el mismo elemento (estado `done`); con `is_error: true` pasa a `error`; un `tool_completed` sin `tool_started` previo añade un elemento ya completado.
  - `question_required` añade una pregunta `pending`; `question_answered` con `answered`, `timeout` y `cancelled` actualiza el estado; con un `question_id` desconocido el estado no cambia.
  - Idempotencia: aplicar dos veces el mismo evento con `id: 5` no duplica elementos; un evento con `id: 3` después de `id: 5` se ignora; `workspace_created` con `id: 0` aplicado dos veces no duplica el registro; `workspace_failed` sin `id` aplicado dos veces deja un solo aviso.
  - `agent_error` (`timeout`) y `agent_cancelled` ponen `runActive = false` y añaden el aviso correspondiente.
  - El registro `log` se limita a 500 entradas.
- `answers.test.ts`: pregunta simple sin selección → incompleta; con una → completa y `buildAnswers` devuelve `[{selected: ["A"], text: null}]`; `multiSelect` con dos opciones → `selected` con ambas en orden de aparición de las opciones; varias preguntas devuelven un elemento por pregunta en orden; con `FREE_TEXT_ANSWERS = false` el texto libre se ignora; con `true`, una pregunta con solo texto es completa y el texto se envía recortado.
- `api.test.ts` (con `fetch` simulado): `parseDetail` con `{"detail": "x"}` → `x`; con lista de errores de validación → `msg` unidos con `; `; con cuerpo no JSON → texto HTTP; `createWorkspace` en 409 lanza `ApiError` con `status: 409` y el `detail`.

Comandos: instalar `pnpm install --frozen-lockfile`; desarrollo `pnpm dev`; tests `pnpm test`; build (y typecheck) `pnpm build`; no hay lint configurado.

**Validación manual** (navegador real; se puede delegar en el agente `ui-verifier` indicando la ruta `http://localhost:8080` y el flujo):

1. `cp .env.example .env && docker compose up --build -d`; abrir `http://localhost:8080`.
2. Crear un workspace, esperar `READY` y ver la preview; escribir en el campo "New task…" de la preview, cambiar de pestaña y volver.
3. Crear la modificación `docker exec` del criterio 6 y refrescar el diff.
4. Con credenciales reales: enviar "Add a priority system to the task tracker. Before implementing anything, use AskUserQuestion to interview me about the requirements.", contestar el formulario, ver continuar la ejecución, el cambio en la preview por HMR y el diff. Sin credenciales, no hacerlo y registrarlo en HANDOFF.md como no verificado.
5. Cancelar una ejecución, recargar la página con el workspace activo, crear 5 workspaces y comprobar el mensaje del sexto, destruirlos.
6. Revisar la consola del navegador y las peticiones de red (sin errores ni CSP bloqueada).

## Decisiones y desviaciones

Confirmadas por el usuario (grilling), relevantes aquí:

- Frontend en React + Tailwind; compose local con Swarm en la spec 06; sin auth porque es un PoC; preview por gateway con rango fijo de puertos 8101-8105; estructura de `init.md` §19 (`playground/frontend/`); `SANDBOX_IMAGE`, `SANDBOX_BACKEND` y la allowlist de credenciales no afectan a esta spec.

Inferidas (no confirmadas explícitamente):

- `EventSource` nativo, reducer puro y Vitest como única dependencia de test; sondeo cada 2 s para el estado y 3 s para los logs; selección persistida en `localStorage`.
- CSP y `frame-ancestors 'none'` en el nginx del Playground (política de framing de `init.md` §13), derivando `frame-src` de `PREVIEW_PUBLIC_HOST` y los puertos 8101-8105.
- `FREE_TEXT_ANSWERS` como constante de compilación porque el worker no informa a la UI de si admite texto libre.
- La UI no se puede abrir con `127.0.0.1` por el origen único de `frame-ancestors` (se documenta, no se soluciona).

Preguntas abiertas: no hay preguntas abiertas relevantes. Riesgos: los nombres de eventos y payloads dependen de lo que acabe implementando la spec 03; si difieren, se ajusta `events.ts` y se registra en HANDOFF.md. Si el agente real emite herramientas con entradas muy largas, el truncado a 80 caracteres en el chat y a 500 en el evento puede ocultar detalle útil (aceptado para el PoC). Para los tests Playwright de la spec 07 hará falta una imagen de sandbox con un agente falso, que no forma parte de esta spec.
