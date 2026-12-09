---
spec: 2026-12-09_1209_02-demo-task-tracker
status: done
updated: 2026-12-09 12:40
---
# Handoff — Aplicación de demostración Task Tracker

## Estado
Pasos 1-7 del plan completos. Criterios 1, 2, 3, 5, 6 (parte automática) y 7 verificados por comando; el criterio 4 (navegador) no se probó visualmente.

## Desviaciones respecto a SPEC.md
- Criterios 3 y 5 verificados en el puerto 5199 (`pnpm dev --port 5199`), no 5173 → el 5173 lo ocupa otro proceso ajeno (Vite de otro proyecto) y `strictPort` impide arrancar; no se mató → confirmado: no.
- `backend/pyproject.toml` añade `[tool.pytest.ini_options] pythonpath = ["."]` y `[tool.uv] package = false` para que los tests importen `app` → confirmado: no.
- `frontend` incluye `@types/node` (dev) para `process.env` en `vite.config.ts`, y un único `tsconfig.json` en vez de varios `tsconfig*.json` → confirmado: no.
- `.gitignore` raíz: añadidos `node_modules/`, `dist/`, `*.tsbuildinfo` → confirmado: no.

## Verificación ejecutada
- `cd backend && uv sync --frozen && uv run pytest` → 13 passed.
- `cd frontend && pnpm install --frozen-lockfile && pnpm build` → pasa (tsc + vite build).
- Backend en :8000 + `pnpm dev --port 5199`: `curl http://127.0.0.1:5199/api/tasks` → 3 tareas de ejemplo.
- `PREVIEW_ALLOWED_HOSTS=preview.example.test`: `curl -H "Host: preview.example.test"` → 200; `Host: other.example.test` → 403.
- `ls -a examples/task-tracker` → sin `.git`; grep sin prioridad/fecha/filtros.
- `uvx ruff check examples` → All checks passed.

## Pendiente y siguiente paso
Nada pendiente. Recomendable una comprobación visual rápida (criterio 4, HMR) en navegador.

## Gotchas
- Versiones resueltas muy recientes (TypeScript 7, Vite 8, Tailwind 4.3); fijadas por lockfile.
