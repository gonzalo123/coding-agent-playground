| Spec | Status | Commit | Decisiones `revisar: alta` | Desviaciones `confirmado: no` |
| --- | --- | --- | --- | --- |
| 01-sdk-validation | done | b9de127 | ninguna | `claude-agent-sdk` sin restricción de versión (fijado por `uv.lock`); `disallowed_tools` y `.gitignore` raíz añadidos; escenario `timeout` con respuesta automática tras `--delay` |
| 02-demo-task-tracker | done | cce8712 | ninguna | Criterios 3 y 5 probados en puerto 5199 (5173 ocupado por otro proceso); `pythonpath`/`package=false` en pyproject del backend; `@types/node` y un único `tsconfig.json`; `.gitignore` ampliado. Criterio 4 (navegador/HMR) sin probar visualmente |
