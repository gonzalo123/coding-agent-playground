---
spec: 2026-12-09_1213_04-workspace-manager
status: planned
updated: 2026-12-09 15:10
---
# Handoff — Workspace Manager, API del Playground, gateway de preview y compose

## Estado
Sin implementar. Este fichero solo recoge requisitos heredados de la revisión de seguridad de la spec 03.

## Desviaciones respecto a SPEC.md
Sin desviaciones.

## Verificación ejecutada
Nada ejecutado.

## Pendiente y siguiente paso
Requisitos heredados de la spec 03 (no resueltos allí, revisar: alta):
- (a) El agente puede leer/escribir/editar fuera del workspace y modificar `.workspace.yaml` y `.git`. El gestor debe lanzar cada contenedor con `--cap-drop=ALL`, `no-new-privileges`, límites de memoria/CPU/pids y una red por workspace, sin publicar el puerto 9000.
- (b) La API del worker no tiene autenticación y escucha en 0.0.0.0. Mejora: token compartido generado e inyectado por el manager y exigido por el worker.
- Credenciales: el agente puede verlas vía Bash; usar credenciales STS de vida corta y mínimo privilegio.
Primer paso: incorporar (a) y (b) a TASKS.md antes de implementar.
