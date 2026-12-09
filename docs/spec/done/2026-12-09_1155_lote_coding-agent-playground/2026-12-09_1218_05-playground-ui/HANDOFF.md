---
spec: 2026-12-09_1218_05-playground-ui
status: done
updated: 2026-12-09 15:25
---
# Handoff — Interfaz del Playground

## Estado
T1-T10 implementadas y verificadas, incluido el formulario `question_required` real (Bedrock, perfil `sandbox`) y Stop en RUNNING/WAITING_FOR_USER en navegador real. Sin commit ni push.

## Desviaciones
1. `FREE_TEXT_ANSWERS = false`: el worker tiene `FREE_TEXT_SUPPORTED = False` y FINDINGS.md no probó texto libre con el proveedor → confirmado: no.
2. Verificación hecha en el puerto 8090 (otra vez en esta sesión; el 8080 lo ocupa el nginx de `risai2-nginx-1`, ajeno al repo, no se tocó: limitación de entorno para criterios 2 y 11) (`FRONTEND_PORT=8090`, `PLAYGROUND_ORIGIN=http://localhost:8090` en un `.env` temporal) porque el 8080 del host lo ocupa otro nginx ajeno al repo → confirmado: no. El default del repo sigue siendo 8080.
3. Dockerfile con build secret opcional `extra_ca` (igual que el de sandbox) para redes con TLS interceptado; `docker compose up --build` falló en `pnpm install` sin él (Zscaler), así que se pre-construyó la imagen con `docker build --secret ...` y compose reutilizó la caché. Documentado en README → confirmado: no.
4. `NGINX_ENVSUBST_FILTER=PREVIEW_PUBLIC_HOST` fijado en el Dockerfile para que envsubst solo sustituya esa variable → confirmado: no.
5. Versiones: TypeScript 7.0.2, Vite 8.4.2, Vitest 5.1.2, Tailwind 4.3.5 (vigentes hoy, fijadas por lockfile); pnpm 11.1.1 y Node 24.13.0-alpine → confirmado: no.

## Verificación ejecutada
- `ruff check .` (raíz) → All checks passed.
- `cd playground/frontend && pnpm install --frozen-lockfile && pnpm test && pnpm build` → 3 ficheros, 17 tests passed; build OK sin errores TS.
- `grep -rn "dangerouslySetInnerHTML\|style=" src` → sin coincidencias; dependencias de producción: solo react y react-dom.
- `docker compose config -q` OK; `docker compose up -d` deja `playground-frontend` Up; cabeceras CSP (frame-ancestors 'none', frame-src con 8101-8105), nosniff y no-referrer presentes (curl -I).
- Navegador real (Playwright, http://localhost:8090): crear workspace desde el menú, badge hasta READY, preview Task Tracker en iframe con sandbox `allow-scripts allow-same-origin allow-forms allow-popups`; texto escrito en "New task…" persiste tras cambiar a Git Diff y volver; Reload preview; enlace Open in new tab apunta a `http://localhost:8101` (no se hizo clic); `docker exec sandbox-8101 ... nuevo.txt` + Refresh muestra `nuevo.txt added +1 −0` y el patch; Logs muestra eventos y logs del backend; `curl -N` al SSE por el nginx recibe frames; 5 workspaces + sexto por UI → banner "Maximum number of workspaces reached (5)"; Destroy con confirm elimina workspace y contenedor; prompt "hello" sin credenciales → mensaje del usuario, error del agente y "Completed in 1 turns (2.6s) with errors"; recarga de página restaura workspace y chat sin duplicados. Consola sin errores salvo el 409 esperado.
- Limpieza: `docker compose down -v --remove-orphans`, sin contenedores/redes del Playground, imagen frontend de prueba borrada, `.env` temporal y `.playwright-mcp` borrados. La imagen `coding-agent-playground-sandbox:dev` se reconstruyó (ya existía) y se dejó.
- Sesión 2, navegador real (Playwright, http://localhost:8090) con Bedrock real (sin arnés falso): stack levantado con `eval "$(aws configure export-credentials --profile sandbox --format env)" && docker compose -f compose.yaml -f /tmp/cap-override.yaml up -d --build` (override en /tmp solo con `environment: - AWS_ACCESS_KEY_ID ...` sin valores; `.env` temporal sin credenciales; ambos borrados).
  - Criterio 7: prompt pidiendo `AskUserQuestion` (1 single-select + 1 multiSelect) → estado WAITING_FOR_USER, formulario en el chat con header, pregunta, radios/checkboxes y descripciones; Continue deshabilitado con 0 y con 1 de 2 preguntas contestadas; tras contestar ambas y pulsar Continue la tarjeta queda de solo lectura con las selecciones y "Answered"; el agente continúa ("You chose ... Low/High ... Title and Owner"), "Completed in 2 turns (57.1s)", estado READY.
  - Criterio 8: segunda pregunta con la pregunta abierta (WAITING_FOR_USER, Stop visible, textarea deshabilitado) → Stop → tarjeta "Cancelled", aviso "Run cancelled", badge READY, textarea habilitado. Tercer prompt largo en RUNNING → Stop → "Run cancelled", READY. Después "Reply with the single word ok." → respuesta "ok", "Completed in 1 turns (2.2s)": UI utilizable. Consola sin errores.
  - `curl -sI http://localhost:8090/` → CSP con frame-ancestors 'none' y frame-src 8101-8105, nosniff, no-referrer.
  - `ruff check .` (raíz) → All checks passed; `pnpm install --frozen-lockfile && pnpm test && pnpm build` → 3 ficheros, 17 tests passed; build OK.
  - Limpieza: `docker compose down -v --remove-orphans`, sin contenedores/redes del Playground, imagen frontend de prueba borrada, `.env`, override y `.playwright-mcp` borrados; credenciales STS solo en variables del shell de esa invocación.

## Pendiente y siguiente paso
- Puerto 8080 literal no verificado (ocupado en este host; todo verificado en 8090 con `FRONTEND_PORT`/`PLAYGROUND_ORIGIN`).
- HMR tras el cambio del agente no se probó (los prompts no editaron ficheros).
- `usePolling` de logs no relanza al instante al cambiar de servicio (espera <=3 s) y no hay arnés de test de hooks (entorno vitest `node`, sin testing-library): no se arregla para no añadir dependencias; trabajo futuro.

## Gotchas
- Backend `TrustedHostMiddleware`: nginx usa `Host $host` (localhost), permitido.
- Sin lint de frontend configurado (según spec).
