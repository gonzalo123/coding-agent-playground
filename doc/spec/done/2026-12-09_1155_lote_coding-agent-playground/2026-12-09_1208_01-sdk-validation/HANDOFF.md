---
spec: 2026-12-09_1208_01-sdk-validation
status: done
updated: 2026-12-09 13:40
---
# Handoff — Validación del Claude Agent SDK desde terminal

## Estado
Pasos 1-7 del plan completos. Escenarios ejecutados contra Bedrock real; resultados en `sandbox/sdk_validation/FINDINGS.md`.

## Desviaciones respecto a SPEC.md
- `claude-agent-sdk` sin restricción de versión en `sandbox/pyproject.toml`; se fija con `uv.lock` (0.2.190) → T2 acepta el lockfile → confirmado: no.
- Añadido `disallowed_tools` y `.gitignore` raíz → defensa extra / previsto como "probablemente" → confirmado: no.
- Escenario `timeout` usa respuesta automática (primera opción) tras `--delay`, sin humano → necesario para medir → confirmado: no.

## Verificación ejecutada
- `uv sync --frozen --all-packages && cd sandbox && uv run pytest` → pasa, 8 tests.
- `ruff check sandbox/` (ruff 0.16.1) → All checks passed (corregidos BLE001 con `# noqa: BLE001` con motivo en run.py:254 e I001 con `ruff check --fix`).
- `cd sandbox && uv run pytest` (tras el fix de lint) → 8 passed.
- Build: sin paso definido (sin [build-system]); no aplica.
- `uv run python -m sdk_validation.run --help` → lista los 5 escenarios, `--delay`, `--time-limit`.
- `grep -n "bypassPermissions\|from claude_agent_sdk\._" sandbox/sdk_validation/run.py` → sin coincidencias.
- Los 5 escenarios contra Bedrock (timeout con 30/60/120/300 s) → OK, detalle en FINDINGS.md.

## Pendiente y siguiente paso
Nada pendiente. Sin commit (por instrucción).

## Gotchas
- Con `allowed_tools=[]`, `Read/Glob/Grep` dentro del cwd no llegan a `can_use_tool`; solo `AskUserQuestion`.
- No hizo falta hook auxiliar con `ClaudeSDKClient`.
- Sin `unset VIRTUAL_ENV`, uv avisa de que ignora el venv de pyenv (solo warning).
- No verificado: texto libre y pregunta única contra el proveedor; que skills/hooks/MCP del usuario no se cargan (solo por configuración).
