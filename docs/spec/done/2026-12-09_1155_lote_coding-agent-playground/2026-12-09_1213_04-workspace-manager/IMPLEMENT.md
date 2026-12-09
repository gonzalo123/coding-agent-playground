# Instrucciones de implementación — Workspace Manager, API del Playground, gateway de preview y compose

## Recomendación de sesión

Abrir una nueva sesión de Claude Code.

Motivo: spec de riesgo alto con `TASKS.md`, que afecta a despliegue y aislamiento (acceso al socket Docker, redes, límites de contenedores) y elimina directorios. Requiere Docker en la máquina para los criterios 3-14. Antes de empezar, comprobar que la spec 03 está implementada (`sandbox:dev` se construye) y que existe el workspace uv de la raíz (spec 01) al que se añade el miembro `playground/backend`.

## Prompt sugerido

```text
Implementa la spec ubicada en docs/spec/2026-12-09_1155_lote_coding-agent-playground/2026-12-09_1213_04-workspace-manager/SPEC.md.

Lee SPEC.md completo antes de modificar código. Si existe TASKS.md en la
misma carpeta, sigue el orden de dependencias indicado ahí.
Inspecciona los ficheros de "Archivos o componentes afectados" y sigue los
patrones existentes del proyecto.
Aplica la regla de minimalismo de "Diseño técnico" y respeta "Fuera de
alcance": sin cambios fuera de alcance, sin dependencias nuevas salvo que la
spec lo indique, sin refactors oportunistas. Si encuentras una mejora fuera de
alcance, propón una nueva spec en lugar de implementarla.
Ejecuta los tests relevantes antes y después de los cambios.
No afirmes que algo está completo o que los tests pasan sin haber ejecutado el
comando de verificación en este mismo turno.
Si necesitas desviarte de la spec, explícame antes el motivo y regístralo en
el fichero HANDOFF.md de la carpeta de la spec.
Si existe HANDOFF.md en esa carpeta, léelo primero y continúa desde "Pendiente
y siguiente paso".
Al terminar, o si la sesión se va a cortar, escribe o actualiza ese HANDOFF.md
y el `status` de SPEC.md (`done` solo si todos los pasos están completos y la
verificación pasa; si no, `in_progress` o `blocked`).
```
