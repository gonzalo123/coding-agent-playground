# Tasks — Interfaz del Playground (React + Tailwind)

## T1: Esqueleto del proyecto frontend

id: T1
status: planned
depends_on: []
files: [playground/frontend/package.json, playground/frontend/pnpm-lock.yaml, playground/frontend/tsconfig.json, playground/frontend/tsconfig.node.json, playground/frontend/vite.config.ts, playground/frontend/index.html, playground/frontend/src/main.tsx, playground/frontend/src/index.css, .gitignore]

Crear el proyecto Vite + React + TypeScript con Tailwind (plugin oficial para Vite), Vitest, el proxy de `/api` a `http://127.0.0.1:8000` en desarrollo y `packageManager` con la versión de pnpm fijada; añadir `node_modules/` y `dist/` a `.gitignore` si faltan. `cd playground/frontend && pnpm install && pnpm build` debe pasar.

---

## T2: Configuración, tipos y cliente de API

id: T2
status: planned
depends_on: [T1]
files: [playground/frontend/src/config.ts, playground/frontend/src/api.ts, playground/frontend/src/api.test.ts]

Implementar `FREE_TEXT_ANSWERS` (según FINDINGS.md y la spec 03), la lista de tipos de evento, los tipos de workspace, diff y logs, las funciones de `api.ts` y `ApiError`/`parseDetail`; escribir `api.test.ts`. `pnpm test` debe pasar.

---

## T3: Reducer de eventos

id: T3
status: planned
depends_on: [T2]
files: [playground/frontend/src/events.ts, playground/frontend/src/events.test.ts]

Implementar tipos del sobre, `initialState()` y `reduce(state, event)` con idempotencia, emparejamiento de herramientas, ciclo de vida de preguntas, avisos y registro limitado a 500; escribir los tests de `events.test.ts` de "Plan de pruebas". `pnpm test` debe pasar.

---

## T4: Respuestas de preguntas

id: T4
status: planned
depends_on: [T2]
files: [playground/frontend/src/answers.ts, playground/frontend/src/answers.test.ts]

Implementar `isComplete` y `buildAnswers` y sus tests. `pnpm test` debe pasar.

---

## T5: Hooks de suscripción y sondeo

id: T5
status: planned
depends_on: [T3]
files: [playground/frontend/src/useEventStream.ts, playground/frontend/src/usePolling.ts]

Implementar `useEventStream(workspaceId)` (un `EventSource` con un listener por tipo, reinicio al cambiar de workspace, cierre en `workspace_failed`, indicador de reconexión) y `usePolling(fn, intervalMs, active)`. `pnpm build` debe pasar.

---

## T6: Cabecera y composición de la aplicación

id: T6
status: planned
depends_on: [T5]
files: [playground/frontend/src/App.tsx, playground/frontend/src/components/Header.tsx, playground/frontend/src/components/StatusBadge.tsx]

Implementar `App` (sondeo de workspaces, selección persistida en `localStorage`, banner de errores descartable), `Header` (botón de workspace con menú: lista, "New workspace" y "Destroy workspace" con `window.confirm`) y `StatusBadge` con el diseño de "Diseño". `pnpm build` debe pasar.

---

## T7: Chat y formularios de preguntas

id: T7
status: planned
depends_on: [T4, T6]
files: [playground/frontend/src/components/Chat.tsx, playground/frontend/src/components/QuestionForm.tsx]

Implementar el chat (mensajes, herramientas con `<details>`, avisos, indicador de actividad, autoscroll, input con botón de icono Send que se sustituye por Stop) y `QuestionForm` con sus estados y manejo de 404/409/422; todo texto como texto de React. `grep -rn "dangerouslySetInnerHTML\|style=" playground/frontend/src` no debe devolver coincidencias y `pnpm build` debe pasar.

---

## T8: Paneles de Preview, Git Diff y Logs

id: T8
status: planned
depends_on: [T6]
files: [playground/frontend/src/components/PreviewPane.tsx, playground/frontend/src/components/DiffPane.tsx, playground/frontend/src/components/LogsPane.tsx]

Implementar los tres paneles permanentemente montados con las reglas de "Panel derecho" (iframe con `sandbox` mínimo, botones de icono Reload preview y Open preview in new tab en la barra de pestañas; diff con coloreado por línea; logs con sondeo condicionado a pestaña activa). `pnpm build` debe pasar.

---

## T9: Imagen, nginx y compose

id: T9
status: planned
depends_on: [T7, T8]
files: [playground/frontend/Dockerfile, playground/frontend/nginx.conf.template, compose.yaml, .env.example]

Escribir el `Dockerfile` multi-etapa, la plantilla de nginx con proxy de `/api` sin buffering y cabeceras (CSP incluida), añadir el servicio `playground-frontend`, derivar `PLAYGROUND_ORIGIN` del gateway de `FRONTEND_PORT` y ampliar `.env.example`. `docker compose config -q` debe pasar y `docker compose up --build -d` debe dejar el servicio en ejecución.

---

## T10: Verificación en navegador y documentación

id: T10
status: planned
depends_on: [T9]
files: [playground/README.md]

Ejecutar la "Validación manual" (o delegarla en el agente `ui-verifier`), anotar los resultados reales en HANDOFF.md distinguiendo lo verificado de lo no verificado (p. ej. flujo con proveedor real), y añadir a `playground/README.md` la sección del frontend (URL con `localhost`, modo desarrollo y `PLAYGROUND_ORIGIN`). Conservar el contenido ya presente en ese fichero.
