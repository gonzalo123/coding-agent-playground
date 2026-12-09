---
spec: 2026-12-09_1211_03-sandbox-worker
status: done
updated: 2026-12-09 15:10
---
# Handoff — Sandbox Worker: imagen Docker y API de control con sesión del SDK

## Estado
T1-T10 completos (worker, tests unitarios y de API con SDK falso, Dockerfile, `.dockerignore`, tests Docker). T11: `sandbox/README.md` escrito; validación manual con Bedrock real ejecutada y superada (criterio 10 cumplido).

## Desviaciones respecto a SPEC.md
- URLs de salud derivadas de los puertos de `.workspace.yaml` (`/api/health` del puerto de `backend`, `/` del de `frontend`) en vez de 8000/5173 fijos → mismo comportamiento con task-tracker y permite tests con puertos efímeros → confirmado: no.
- Node.js 22.22.0 (no 22.12) → pnpm 11.1.1 (el del repo) exige Node >= 22.13 → confirmado: no.
- `Dockerfile` admite un secret de build opcional `extra_ca` (PEM) → en esta red Docker intercepta TLS (Zscaler) y `npm`/`pnpm` fallan sin él; no se guarda en la imagen. Sin el secret el `docker build` plano falla aquí por ese motivo → confirmado: no, revisar: alta.
- `system_prompt` como preset `claude_code` con `append` de `SYSTEM_PROMPT` (no solo el texto) para conservar las instrucciones de herramientas del CLI → confirmado: no.
- `FREE_TEXT_SUPPORTED = False`: FINDINGS dice que el texto libre no se ejercitó contra el proveedor → confirmado: no.
- `BASE_COMMIT_FILE` (variable extra, por defecto `/workspace/.base_commit`) para poder testear `init_repo` y la API sin escribir en `/workspace` → confirmado: no.
- `tests/test_sdk_validation.py` (spec 01): solo reordenado de imports con `ruff --fix` para que `ruff check` pase → confirmado: no.
- `tools` incluye Edit/Write/Bash (la spec 03 los exige), a diferencia de las opciones de FINDINGS (solo lectura) → es el requisito de esta spec → confirmado: no.
- `QUESTION_TIMEOUT_SECONDS` sin límite máximo: FINDINGS no encontró límite hasta 300 s → confirmado: no.
- Revisión de seguridad (alcance acotado, opción A): `build_options` pasa `env=` explícito (credenciales/región/modelos Bedrock, PATH, HOME, LANG); `/diff` aplica `redact` a `patch` y `status`; `.dockerignore` excluye `**/.env*` → decisión del usuario → confirmado: sí.
- Limitación del `env=` explícito: el SDK mezcla `options.env` SOBRE `os.environ` (`subprocess_cli.py`), así que no elimina variables ya presentes en el proceso del worker; solo garantiza las necesarias. Aislar de verdad exigiría limpiar `os.environ` del worker o lanzar el contenedor solo con la allowlist (lo hace el manager, spec 04) → confirmado: no, revisar: alta.
- Limitación residual: el CLI necesita las credenciales para inferir, por lo que el agente (vía Bash) y su código pueden leerlas. Mitigación real: credenciales STS de vida corta y mínimo privilegio, y red/capacidades del contenedor (spec 04). No se implementó confinamiento de rutas ni proxy de inferencia → confirmado: sí.
- Hallazgos de seguridad NO resueltos, heredados por la spec 04:
  - (a) Read/Write/Edit sin confinamiento al workspace; `.workspace.yaml` y `.git` editables por el agente. El contenedor debe lanzarse con `--cap-drop=ALL`, `no-new-privileges`, límites de memoria/CPU/pids y red por workspace sin publicar el 9000 (requisito de la spec 04) → confirmado: no, revisar: alta.
  - (b) API del worker sin autenticación y en 0.0.0.0 (mejora: token compartido inyectado por el manager, spec 04) → confirmado: no, revisar: alta.
  - (c) `tool_started`/`tool_completed` emiten input/output con redacción solo por subcadena exacta (variantes codificadas o parciales no se detectan) → confirmado: no, revisar: alta.
- El cambio de `env=` no se re-verificó con el proveedor real (sin credenciales AWS en este turno; `ANTHROPIC_DEFAULT_*_MODEL` se incluyen por lo anotado en la verificación final) → confirmado: no, revisar: alta.

## Verificación ejecutada
- `uv sync --frozen --all-packages` → pasa.
- `cd sandbox && uv run pytest` → 60 passed, 2 skipped (docker).
- `ruff check .` (desde la raíz, ruff global 0.16.1; activa I001) → All checks passed tras `ruff check --fix` solo en imports de 6 ficheros de `sandbox/tests/` (test_api, test_git_diff, test_questions, test_sdk_validation, test_services, test_workspace_config).
- `docker build --secret id=extra_ca,src=/tmp/zscaler.pem -f sandbox/Dockerfile -t sandbox:dev .` → pasa. Sin `--secret` (comando literal del criterio 2) → falla en este entorno por `UNABLE_TO_GET_ISSUER_CERT_LOCALLY` (proxy TLS); no probado en una red sin interceptación.
- `cd sandbox && RUN_DOCKER_TESTS=1 SANDBOX_EXTRA_CA=/tmp/zscaler.pem uv run pytest -m docker -v` → 2 passed (READY con flags del criterio 4, preview 200, diff vacío, uid != 0, `docker stop` en <9 s con exit 143, aislamiento entre dos contenedores).
- Manual: contenedor con los flags del criterio 4 → `/state` READY, el CLI `claude` viene incluido en el wheel de Linux (no hace falta Node para el SDK; Node es para la app).
- Tras la revisión de seguridad: `ruff check .` (raíz) → All checks passed; `cd sandbox && uv run pytest` → 62 passed, 2 skipped (docker). Nuevos tests: `test_diff_redacts_secrets`, `test_build_options_passes_minimal_env`.

## Verificación final (criterio 10)
- Credenciales temporales con `eval "$(aws configure export-credentials --profile sandbox --format env)"` en el propio comando (nada a disco ni `~/.aws` montado); `docker run` con los flags del criterio 4 y `-e` de la allowlist (más `ANTHROPIC_DEFAULT_*_MODEL`, necesarias para el modelo en Bedrock).
- `GET /state` → READY. `POST /prompt` (prompt de la spec) → 202; eventos: `agent_started`, `assistant_text`, `tool_*`, `question_required` (4 preguntas, una `multiSelect`, formato igual que FINDINGS), respuesta por curl → 200 `answered`, `question_answered`, ejecución continúa hasta `agent_completed` sin segundo `/prompt`; estado vuelve a READY.
- `GET /diff` → 137 añadidas, 14 borradas, 5 ficheros (backend, tests, frontend). No se ajustó `agent.py` ni `questions.py`: sin diferencias con FINDINGS. El texto libre sigue sin ejercitarse (`FREE_TEXT_SUPPORTED = False`).
- Ni los eventos ni `docker logs` contienen los valores de `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`/`AWS_SESSION_TOKEN`.
- `docker build -f sandbox/Dockerfile -t sandbox:plain .` (sin secret) → pasa en el reintento (ver desviación).
- `cd sandbox && uv run pytest` → 60 passed, 2 skipped; `uv run ruff check ..` → All checks passed.
- Limpieza: contenedor `sbx` parado (`--rm`), imagen `sandbox:plain` y ficheros temporales eliminados.

## Gotchas
- Los tests de API levantan uvicorn real en un puerto efímero (httpx con `ASGITransport` no soporta streams SSE infinitos).
- `docker stop` mostró exit 137 mientras `stop_all` esperaba 5 s sin necesidad; se corrigió sondeando el grupo de procesos cada 0,1 s (ahora parada en <1 s, exit 143).
- Sin `ps` en la imagen (slim); usar `/proc` para inspeccionar procesos.
