---
id: 2026-12-09_1208_01-sdk-validation
status: planned
risk: high
depends_on: []
parallelizable: true
---

# Validación del Claude Agent SDK desde terminal

## Objetivo

Validar con un script ejecutable desde terminal, y antes de construir nada encima, los mecanismos del Claude Agent SDK para Python de los que depende todo el PoC: sesión multi-turn con `ClaudeSDKClient`, interceptación de `AskUserQuestion` mediante `can_use_tool`, entrega de la respuesta con un `asyncio.Future` y cancelación. El resultado es un script y un `FINDINGS.md` con los hechos comprobados (versiones, formatos reales, límites), que la spec 03 (`sandbox-worker`) usa como fuente en lugar de memoria o ejemplos antiguos.

Fuente de requisitos: `doc/spec/init.md` §4, §9, §10 y §24 (Phase 1).

## Contexto

- El repo está en fase inicial. Existe `back/pyproject.toml` (poetry, sin dependencias) y `front/` vacío; ninguno se toca en esta spec. No existe `sandbox/`.
- `init.md` §4 prohíbe presuponer que los ejemplos antiguos del SDK siguen siendo válidos y exige APIs públicas y documentadas, sin atributos privados.
- Lo que sigue son hipótesis a verificar contra la documentación oficial vigente y la versión instalada, no hechos. No se han comprobado:
  - `ClaudeSDKClient` es un async context manager con `query()` y `receive_response()`, y `interrupt()` cancela la ejecución en curso.
  - `can_use_tool` recibe `(tool_name, input_data, context)` y devuelve `PermissionResultAllow(updated_input=...)` o `PermissionResultDeny(message=...)`.
  - El input de `AskUserQuestion` lleva `questions: [{question, header, options: [{label, description}], multiSelect}]`, y la respuesta se devuelve en `updated_input` con un campo `answers`.
  - `can_use_tool` puede exigir modo streaming y/o un hook auxiliar para mantener abierto el canal de control.
  - Las peticiones de control tienen un timeout interno que podría limitar cuánto tiempo puede esperar una pregunta.
- Entorno de ejecución del PoC: el SDK corre dentro del sandbox (contenedor Docker), con proveedor configurado por variables de entorno (Bedrock o `ANTHROPIC_API_KEY`), según `init.md` §16.

## Alcance

1. Workspace uv en la raíz (`pyproject.toml` virtual con `members = ["sandbox"]`, `uv.lock` y un único `.venv`; ver T8) y miembro `sandbox/` (`sandbox/pyproject.toml`, paquete `sandbox`) con Python ≥ 3.13, `claude-agent-sdk` fijado a una versión estable y `pytest` como dependencia de desarrollo.
2. Script `sandbox/sdk_validation/run.py`, interactivo en terminal, que ejecute contra el proveedor real:
   - una sesión con un único `ClaudeSDKClient` y al menos dos `query()` consecutivos en los que el segundo dependa del contexto del primero (multi-turn);
   - un prompt que provoque una llamada real a `AskUserQuestion`; el callback `can_use_tool` la intercepta, imprime las preguntas en la terminal, espera la respuesta del usuario mediante un `asyncio.Future` y la devuelve por el mecanismo oficial, sin llamar a `client.query()` para responder;
   - un callback que decida el resto de herramientas (permitir `Read`/`Glob`/`Grep` en el directorio de trabajo; denegar el resto salvo las que el prompt de prueba necesite) sin usar `bypassPermissions`;
   - una cancelación con la API oficial (`interrupt()`) en dos casos: durante una ejecución normal y mientras hay una pregunta pendiente;
   - una medición del tiempo máximo que una pregunta puede esperar sin que el SDK aborte la petición de control.
3. Configuración explícita de `ClaudeAgentOptions` que aísle la sesión de la configuración personal: sin cargar settings, skills, hooks ni MCP servers del usuario; lista de herramientas restringida de verdad (no solo `allowed_tools`); `max_turns` y límite de tiempo.
4. `sandbox/sdk_validation/FINDINGS.md` con los resultados reales (ver Requisitos).
5. Tests offline en `sandbox/tests/test_sdk_validation.py` de la lógica propia que no necesita el proveedor (construcción de opciones, normalización de respuestas).

## Fuera de alcance

- FastAPI, SSE, workspaces, Docker, el gestor, la UI y la demo Task Tracker (specs 02-07).
- Un agent loop propio, un adaptador falso del SDK en el script, o herramientas propias para leer o escribir ficheros.
- Código reutilizable como librería: el script es de validación. La spec 03 reimplementa lo necesario con lo aprendido, no importa este script.
- Tocar `back/`, `front/` o `doc/spec/init.md`.
- Acceder a atributos privados del SDK (prefijo `_`) o a su CLI interna.

## Requisitos

**Funcionales**

- F1. El script usa `ClaudeSDKClient` (no `query()` suelto) y mantiene una sola instancia durante toda la sesión interactiva.
- F2. El segundo turno demuestra contexto conservado: el prompt de prueba pide algo que solo se puede contestar con información del primer turno (p. ej. "which file did you read in the previous turn?"), y el script imprime la respuesta.
- F3. Cuando Claude invoca `AskUserQuestion`, `can_use_tool` se ejecuta, el script imprime cada pregunta con sus opciones, lee la respuesta de la terminal sin bloquear el event loop (`asyncio.to_thread` o equivalente) y la entrega mediante `asyncio.Future` resuelto desde otra tarea. Claude continúa la misma ejecución y el script lo evidencia (el turno termina con un `ResultMessage` sin haber hecho un nuevo `query()` para la respuesta).
- F4. Soporta una pregunta y varias preguntas en la misma llamada, selección simple y múltiple, y texto libre si el SDK lo admite. FINDINGS.md dice cuáles se comprobaron.
- F5. Las respuestas se validan antes de entregarlas: la opción elegida debe existir en la pregunta (salvo texto libre admitido) y las preguntas de selección simple admiten una sola. Una respuesta inválida se rechaza y se vuelve a pedir.
- F6. Cancelación: `interrupt()` durante una ejecución en curso termina el turno; `interrupt()` con una pregunta pendiente resuelve o cancela el `Future`, libera el callback y deja el cliente usable para otro `query()`. El script ejecuta ambos casos con un flag `--scenario` (ver Diseño técnico).
- F7. Timeouts: el script mide cuánto espera el SDK a un `can_use_tool` lento (p. ej. 30 s, 60 s, 120 s, 300 s, con un flag de espera artificial) y registra a partir de qué espera falla y con qué error.

**Técnicos**

- T1. Python ≥ 3.13, uv, asyncio. Dependencias: `claude-agent-sdk` y `pytest` (dev). Ninguna más sin justificarlo en FINDINGS.md.
- T2. Versiones fijadas con el lockfile raíz (`uv.lock`) y la versión exacta del SDK anotada en FINDINGS.md.
- T3. Solo API pública y documentada. Antes de escribir código, consultar la documentación oficial vigente (URLs de `init.md` §4) y los ejemplos del repo `anthropics/claude-agent-sdk-python`; registrar en FINDINGS.md qué diferencias hay con lo supuesto en "Contexto".
- T4. Sin `bypassPermissions`. `AskUserQuestion` no puede estar preaprobada de modo que se salte `can_use_tool` (verificarlo con la versión instalada y anotar qué combinación de opciones lo permite o impide).
- T5. Proveedor por variables de entorno (`CLAUDE_CODE_USE_BEDROCK`, `AWS_REGION`, `ANTHROPIC_MODEL`, o `ANTHROPIC_API_KEY`). Sin identificadores de modelo fijados en el código. Sin credenciales en el repo ni en los logs.
- T6. El directorio de trabajo del agente en la prueba es un directorio temporal creado por el script con unos pocos ficheros de ejemplo, nunca el repo del usuario ni su HOME.
- T7. Comprobar en la versión instalada qué se necesita para ejecutar el SDK en el contenedor (¿requiere Node.js y el CLI de Claude Code?, ¿viene empaquetado?) y anotarlo, porque condiciona la imagen del sandbox (spec 03).

- T8. Entorno Python único (decisión del usuario): `pyproject.toml` en la raíz como workspace virtual (`[tool.uv.workspace] members = ["sandbox"]`, sin proyecto propio), con `uv.lock` y `.venv` únicos en la raíz. Cada spec posterior que cree un proyecto Python lo añade a `members` (spec 04: `playground/backend`, paquete `playground-backend`; spec 07: `tests`, paquete `system-tests`) y regenera el `uv.lock` raíz. Instalación desde la raíz: `uv sync --frozen --all-packages` (sin `--all-packages`, `uv sync` es exacto y desinstalaría las dependencias de los demás miembros). Los comandos `cd <miembro> && uv run pytest` usan el `.venv` raíz: el implementador lo verifica y, si no fuera así, usa `uv run --package <paquete> pytest <ruta>` desde la raíz y lo registra. Cada miembro con tests define `[tool.pytest.ini_options] pythonpath = ["."]`. `examples/task-tracker/backend/` queda fuera del workspace (con su propio `pyproject.toml`, `uv.lock` y `.venv`) porque se copia al sandbox y el agente lo modifica. Las imágenes Docker se construyen con la raíz como contexto: una etapa de build copia el repositorio (filtrado por `.dockerignore`) y ejecuta `uv sync --frozen --package <paquete> --no-dev` con `UV_PROJECT_ENVIRONMENT` apuntando al entorno de la imagen; la etapa final copia solo ese entorno y el código del componente.

## Criterios de aceptación

1. `uv sync --frozen --all-packages && cd sandbox && uv run pytest` pasa sin red ni credenciales (desde la raíz del repo).
2. `uv.lock` (raíz) existe y `claude-agent-sdk` figura con versión fijada.
3. `uv run python -m sdk_validation.run --help` lista los escenarios y flags documentados en FINDINGS.md (ejecutado desde `sandbox/`).
4. `FINDINGS.md` contiene, con valores observados y no supuestos: versión exacta del SDK y de Python; si requiere Node.js/CLI y cómo se instala; firma real de `can_use_tool` y de los tipos de resultado; un ejemplo real del input de `AskUserQuestion` y del formato de respuesta aceptado; la lista de opciones de `ClaudeAgentOptions` usadas para restringir herramientas y aislar configuración personal; el resultado de F7 con tiempos medidos; el comportamiento de la cancelación en ambos casos; las diferencias respecto a las hipótesis de "Contexto".
5. Si se ejecutó contra el proveedor real, FINDINGS.md incluye el comando exacto, la fecha y el resultado de cada escenario (OK/FALLA con el error). Si no hubo credenciales, FINDINGS.md lo dice literalmente ("no ejecutado contra el proveedor real"), marca cada campo dependiente como "pendiente de verificar" y da el comando exacto para ejecutarlo. No se declara que la integración funciona sin haberla ejecutado.
6. En el código del script no aparece `bypassPermissions`, ninguna importación de módulos privados del SDK ni identificadores de modelo fijados.

## Diseño técnico

Un único fichero `run.py` (más un `__init__.py` vacío si hace falta para `-m`) con funciones pequeñas y planas, sin clases base. Estructura:

- `build_options(cwd, ...) -> ClaudeAgentOptions`: toda la configuración del SDK en un sitio, para que la spec 03 la copie con conocimiento.
- `can_use_tool(tool_name, input_data, context)`: si `tool_name == "AskUserQuestion"` crea un `Future`, lo registra en un dict `pending[question_id]`, lanza una tarea que lee la terminal y resuelve el `Future`, hace `await` y devuelve el resultado de permitir con las respuestas; para otras herramientas aplica la política simple de Alcance 2.
- `scenarios`: funciones asíncronas seleccionadas con `--scenario {multiturn,grilling,cancel-running,cancel-question,timeout}` y, para `timeout`, `--delay SECONDS`.

Alternativa descartada: usar `query()` por turno con `resume`. `init.md` §9 exige `ClaudeSDKClient` con la sesión viva.

**Global Constraints**: uv (no poetry; `back/` queda sin tocar); sin `bypassPermissions`; sin atributos privados; sin credenciales en repo/logs; todo el código, comentarios y textos en inglés (`init.md` §2); KISS/YAGNI.

**Regla de minimalismo**: la implementación debe ser la mínima necesaria para cumplir los criterios de aceptación. Sin dependencias nuevas no indicadas, abstracciones innecesarias, refactors oportunistas, cambios globales, reorganizaciones de carpetas ni cambios cosméticos en ficheros no relacionados. Una mejora conveniente pero fuera de alcance se documenta como trabajo futuro, no se implementa.

## Archivos o componentes afectados

- `pyproject.toml` y `uv.lock` (raíz): workspace uv nuevo con el miembro `sandbox`.
- `sandbox/pyproject.toml`: miembro nuevo (la spec 03 lo amplía con FastAPI y el worker).
- `sandbox/sdk_validation/run.py`: script de validación.
- `sandbox/sdk_validation/FINDINGS.md`: resultados.
- `sandbox/tests/test_sdk_validation.py`: tests offline.
- `.gitignore` en la raíz: probablemente, para `.venv/`, `__pycache__/` y `.env` si aún no existe.

## Plan de implementación

1. Consultar la documentación oficial y los ejemplos (URLs de `init.md` §4); anotar en un borrador de FINDINGS.md las diferencias con las hipótesis de "Contexto".
2. Crear `pyproject.toml` raíz y `sandbox/pyproject.toml`, ejecutar `uv sync --all-packages` y generar `uv.lock` → `uv sync --frozen --all-packages` desde la raíz debe pasar.
3. Implementar `build_options` y los escenarios `multiturn` y `grilling` en `run.py` → `uv run python -m sdk_validation.run --help` debe listarlos.
4. Implementar `cancel-running`, `cancel-question` y `timeout`.
5. Escribir `tests/test_sdk_validation.py` (casos en "Plan de pruebas") → `uv run pytest` debe pasar.
6. Si hay credenciales, ejecutar los cinco escenarios y volcar resultados reales en FINDINGS.md; si no, completar FINDINGS.md con "no ejecutado contra el proveedor real" y los comandos exactos.
7. Revisar que se cumplen los criterios de aceptación 4-6 con `grep -n "bypassPermissions\|from claude_agent_sdk\._" sandbox/sdk_validation/run.py` sin coincidencias.

## Dependencias y paralelización

No depende de ninguna spec. Es paralelizable con la 02 (`demo-task-tracker`): no comparten ficheros (`sandbox/` frente a `examples/task-tracker/`). La spec 03 depende de esta porque consume `FINDINGS.md`.

## Plan de pruebas

Tests offline (`sandbox/tests/test_sdk_validation.py`), sin red:

- `build_options` devuelve una configuración sin `bypassPermissions`, con `max_turns` definido y con la lista de herramientas restringida a las esperadas.
- La validación de respuestas (F5) acepta una opción existente, rechaza una inexistente y rechaza dos opciones en una pregunta de selección simple; acepta varias en `multiSelect`.
- El `Future` de una pregunta pendiente se resuelve una sola vez: la segunda respuesta para el mismo `question_id` se rechaza.
- Cancelar una pregunta pendiente deja el `Future` cancelado y el dict `pending` vacío.

Comando: `cd sandbox && uv run pytest tests/test_sdk_validation.py -v`.

**Validación manual** (requiere proveedor real; es el criterio 5):

```bash
cd sandbox
uv run python -m sdk_validation.run --scenario multiturn
uv run python -m sdk_validation.run --scenario grilling
uv run python -m sdk_validation.run --scenario cancel-running
uv run python -m sdk_validation.run --scenario cancel-question
uv run python -m sdk_validation.run --scenario timeout --delay 120
```

Estos escenarios pueden costar tokens: ejecutar cada uno una vez y no repetirlos en bucle.

## Decisiones y desviaciones

Confirmadas por el usuario (grilling):

- Compose local más un stack de Swarm en una spec aparte (06); sin auth porque es un PoC; preview con gateway y rango fijo de puertos (8101-8105); estructura de `init.md` §19, con `back/` y `front/` eliminados en la spec 04; uv en lugar de poetry; `SANDBOX_IMAGE` parametrizable con registry en Swarm; `SANDBOX_BACKEND=container|swarm` con funciones concretas `start_sandbox`/`stop_sandbox`; credenciales al sandbox mediante allowlist de variables de entorno desde el gestor, documentando que el sandbox puede leerlas. Solo la parte uv y la estructura `sandbox/` afectan a esta spec. Además, decisión posterior del usuario: un único `.venv` en la raíz mediante un workspace uv (excepción: `examples/task-tracker/backend/`, autocontenido); cada imagen Docker crea su propio entorno al construirse.

Inferidas:

- El script vive en `sandbox/sdk_validation/` porque el SDK se ejecuta en el sandbox y la spec 03 amplía el mismo proyecto uv.
- Los tests de esta spec son solo offline: los escenarios con proveedor real cuestan tokens y no son deterministas.

Preguntas abiertas: no hay preguntas abiertas relevantes. Riesgo: si el SDK impusiera un timeout corto a `can_use_tool` que no se pueda configurar, la spec 03 deberá adaptar el diseño de preguntas largas; F7 existe para detectarlo pronto y FINDINGS.md debe proponer la adaptación.
