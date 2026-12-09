# Plan — Coding Agent Playground

Objetivo: construir un PoC de entorno de desarrollo agéntico con Claude Agent SDK (Playground FastAPI + React/Tailwind, sandbox Docker por workspace, preview con HMR, grilling con `AskUserQuestion`), ejecutable con `docker compose` y desplegable en Docker Swarm.

## Specs

| id | título | depends_on | risk | status |
|----|--------|------------|------|--------|
| 2026-12-09_1208_01-sdk-validation | Validación del Claude Agent SDK desde terminal | [] | high | planned |
| 2026-12-09_1209_02-demo-task-tracker | Aplicación de demostración Task Tracker | [] | low | planned |
| 2026-12-09_1211_03-sandbox-worker | Sandbox Worker: imagen Docker y API de control | [2026-12-09_1208_01-sdk-validation, 2026-12-09_1209_02-demo-task-tracker] | high | planned |
| 2026-12-09_1213_04-workspace-manager | Workspace Manager, API del Playground, gateway y compose | [2026-12-09_1211_03-sandbox-worker] | high | planned |
| 2026-12-09_1218_05-playground-ui | Interfaz del Playground (React + Tailwind) | [2026-12-09_1213_04-workspace-manager] | medium | planned |
| 2026-12-09_1221_06-swarm-stack | Despliegue en Docker Swarm | [2026-12-09_1213_04-workspace-manager] | high | planned |
| 2026-12-09_1225_07-validation-docs | Validación e2e, smoke test real, README y entrega | [2026-12-09_1218_05-playground-ui, 2026-12-09_1221_06-swarm-stack] | low | planned |

## Orden de implementación

1. `2026-12-09_1208_01-sdk-validation` — sin dependencias; fija los hechos del SDK que usa la spec 03.
2. `2026-12-09_1209_02-demo-task-tracker` — sin dependencias; la aplicación que modificará el agente.
3. `2026-12-09_1211_03-sandbox-worker` — depende de las specs 1 y 2.
4. `2026-12-09_1213_04-workspace-manager` — depende de la spec 3; elimina `back/` y `front/`.
5. `2026-12-09_1218_05-playground-ui` — depende de la spec 4.
6. `2026-12-09_1221_06-swarm-stack` — depende de la spec 4; se implementa después de la 5 para incluir el frontend en el stack.
7. `2026-12-09_1225_07-validation-docs` — depende de las specs 5 y 6.

## Cómo implementar

Ejecutar `/implement-lote docs/spec/2026-12-09_1155_lote_coding-agent-playground`: un subagente por spec, en el orden
de arriba, una de cada vez en el mismo checkout, verificando el resultado antes
de pasar a la siguiente (no en paralelo ni en worktrees separados). Al
terminar, `spec-done`.

## Nota

Este `PLAN.md` es una vista derivada del frontmatter de cada `SPEC.md`. Si
`PLAN.md` y el frontmatter llegan a divergir (p. ej. tras editar `depends_on`
a mano), manda el frontmatter.
