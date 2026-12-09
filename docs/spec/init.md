# Interactive Coding Sandbox with Claude Agent SDK

## 1. Objetivo

Implementa un PoC funcional, minimalista, autocontenido y reproducible de un entorno de desarrollo agéntico utilizando Claude Agent SDK.

El objetivo es demostrar cómo construir una pequeña aplicación web desde la que un usuario pueda interactuar con un agente de programación que trabaja sobre una aplicación real dentro de un contenedor Docker aislado.

El agente debe poder:

- Explorar un repositorio Git.
- Comprender su estructura y funcionamiento.
- Formular preguntas interactivas al usuario antes de implementar cambios.
- Modificar código Python y React.
- Ejecutar comandos y tests.
- Mantener una conversación de varios turnos.
- Mostrar los cambios realizados mediante un diff Git.
- Permitir visualizar la aplicación modificada en tiempo real mediante un iframe.

El resultado será un repositorio público que servirá como ejemplo práctico para un artículo técnico.

No estamos construyendo un producto comercial ni una plataforma de desarrollo completa. Estamos validando una arquitectura y las capacidades de Claude Agent SDK.

Prioriza la simplicidad, la claridad del código y el funcionamiento real sobre cualquier otra consideración.

## 2. Principios del proyecto

- KISS, YAGNI y separación clara de responsabilidades.
- El menor número razonable de dependencias.
- Código fácil de leer y explicar en un artículo técnico.
- Sin abstracciones innecesarias.
- Sin frameworks agénticos adicionales.
- Sin implementar un agent loop propio.
- Sin servicios externos innecesarios.
- Sin datos ni referencias corporativas.
- Todo el código, comentarios, documentación e interfaz de usuario en inglés.
- No utilizar pseudocódigo, implementaciones incompletas ni TODOs en funcionalidades esenciales.
- No simular el comportamiento del agente en la demostración real.

Una implementación pequeña que funcione de principio a fin es preferible a una arquitectura sofisticada parcialmente implementada.

## 3. Stack tecnológico

Utiliza:

- Python.
- FastAPI.
- Claude Agent SDK para Python.
- `ClaudeSDKClient`.
- Asyncio.
- Server-Sent Events (SSE).
- React.
- TypeScript.
- Vite.
- Tailwind CSS.
- uv.
- pnpm.
- Git.
- Docker.
- Docker Compose.
- pytest.
- Playwright para las pruebas end-to-end que resulten útiles.

Selecciona versiones estables, compatibles y actuales en el momento de implementar el PoC.

Fija las versiones de las dependencias y genera los correspondientes lockfiles.

No introduzcas Node.js en el backend de control salvo que sea necesario para algún requisito del SDK.

## 4. Validación previa del SDK

Antes de implementar, consulta la documentación oficial vigente de Claude Agent SDK y los ejemplos del repositorio oficial.

Referencias iniciales:

- https://github.com/anthropics/claude-agent-sdk-python
- https://code.claude.com/docs/en/agent-sdk/overview
- https://code.claude.com/docs/en/agent-sdk/python
- https://code.claude.com/docs/en/agent-sdk/user-input
- https://code.claude.com/docs/en/agent-sdk/permissions
- https://code.claude.com/docs/en/agent-sdk/hosting
- https://code.claude.com/docs/en/agent-sdk/sessions

Comprueba especialmente:

- La API actual de `ClaudeSDKClient`.
- El mantenimiento de sesiones interactivas.
- El consumo de eventos y mensajes.
- El mecanismo `can_use_tool`.
- La herramienta nativa `AskUserQuestion`.
- El formato exacto de las preguntas y respuestas.
- Los modos de permisos.
- La cancelación de ejecuciones.
- Los timeouts de las peticiones de control.
- La configuración de AWS Bedrock.
- Las dependencias necesarias dentro de Docker.

No presupongas que los ejemplos antiguos siguen siendo válidos.

Utiliza APIs públicas y documentadas. Evita acceder a atributos privados del SDK.

## 5. Arquitectura

Implementa dos componentes principales.

### 5.1. Playground

Es la aplicación desde la que interactúa el usuario.

Contiene:

- Un backend FastAPI.
- Un frontend React.
- Un pequeño gestor de workspaces.
- La comunicación con los workers.
- La interfaz de chat.
- La visualización de eventos del agente.
- Los formularios de preguntas interactivas.
- El iframe de preview.
- La visualización del diff Git.

El Playground no ejecuta Claude Agent SDK directamente ni modifica los repositorios de los proyectos.

### 5.2. Sandbox Worker

Es un contenedor Docker que representa un entorno de desarrollo aislado.

Contiene:

- Python.
- Node.js.
- Git.
- uv.
- pnpm.
- Claude Agent SDK.
- Un pequeño servidor FastAPI de control.
- Una copia independiente del repositorio de demostración.
- Las dependencias del proyecto.
- Los procesos del frontend y backend de la aplicación de demostración.

Claude Agent SDK debe ejecutarse dentro de este contenedor.

Sus herramientas nativas de lectura, escritura, búsqueda y ejecución de comandos deben operar sobre el filesystem del sandbox.

El worker debe mantener una instancia de `ClaudeSDKClient` durante la vida de la sesión interactiva.

Flujo general:

```mermaid
flowchart LR
    Browser --> Playground
    Playground --> Worker
    Worker --> SDK[Claude Agent SDK]
    SDK --> Repository
    SDK --> Tests
    Repository --> Backend[FastAPI Demo]
    Repository --> Frontend[React Demo]
    Frontend --> Backend
    Browser --> Preview[Preview Gateway]
    Preview --> Frontend
```

No introduzcas Redis, PostgreSQL, SQS, Kubernetes, Celery ni otros componentes de infraestructura.

Para el PoC, el estado del gestor de workspaces puede mantenerse en memoria.

## 6. Gestión de workspaces

Un workspace representa un entorno de desarrollo independiente.

Conceptualmente debe estar asociado a:

- Workspace ID.
- User ID.
- Project ID.
- Git base commit.
- Sandbox container.
- Agent session.
- Preview URL.
- Creation timestamp.
- Last activity timestamp.
- Status.

No implementes un sistema real de autenticación ni una base de datos de usuarios.

Utiliza identificadores ficticios para demostrar el aislamiento.

Debe ser posible:

1. Crear un workspace.
2. Arrancar un contenedor sandbox.
3. Inicializar el proyecto.
4. Arrancar su aplicación.
5. Interactuar con el agente.
6. Consultar el diff.
7. Destruir el workspace.

Dos workspaces del mismo proyecto deben disponer de copias independientes del código.

Un cambio realizado en uno no debe afectar al otro.

No es necesario persistir los workspaces después de destruir sus contenedores.

Implementa la creación dinámica de contenedores de la forma más sencilla y controlada posible.

Si se utiliza Docker Engine API o Docker SDK para Python, únicamente el gestor de workspaces podrá acceder al Docker daemon. Nunca el Sandbox Worker.

Documenta claramente que el acceso al Docker daemon es privilegiado y que este mecanismo de aprovisionamiento está destinado exclusivamente a una demostración local.

No implementes una API genérica que permita al usuario decidir qué imágenes ejecutar, qué volúmenes montar o qué comandos Docker lanzar.

El gestor utilizará una imagen y una configuración predefinidas.

## 7. Aplicación de demostración

Incluye una pequeña aplicación completamente funcional que será el objeto de las modificaciones realizadas por Claude.

Utiliza una aplicación de gestión de tareas denominada Task Tracker.

### Backend

FastAPI, con los siguientes endpoints iniciales:

- `GET /api/tasks`
- `POST /api/tasks`
- `PATCH /api/tasks/{id}`
- `GET /api/health`

Cada tarea tendrá:

- ID.
- Title.
- Completed.

Utiliza una pequeña lista de datos en memoria con varias tareas de ejemplo.

No utilices una base de datos.

Incluye tests de los endpoints mediante pytest.

### Frontend

React, TypeScript y Tailwind CSS.

Debe permitir:

- Visualizar las tareas.
- Crear una nueva tarea.
- Marcar una tarea como completada.
- Mostrar el número de tareas pendientes y completadas.

La aplicación debe tener un diseño limpio, moderno y sencillo.

No incluyas inicialmente campos de prioridad, fechas de vencimiento ni filtros avanzados.

Estas funcionalidades serán posibles peticiones al agente durante la demostración.

La aplicación de ejemplo debe estar preparada para ejecutarse independientemente del Playground.

Cada workspace recibirá una copia independiente de esta aplicación.

Inicializa un repositorio Git con un commit de referencia antes de que el agente realice modificaciones.

## 8. Configuración de los proyectos

Incluye un pequeño fichero declarativo en la aplicación de demostración:

`.workspace.yaml`

Debe definir cómo:

- Instalar las dependencias.
- Arrancar el backend.
- Arrancar el frontend.
- Ejecutar los tests.
- Construir el frontend.
- Identificar el puerto de preview.

Un ejemplo conceptual:

```yaml
version: 1

setup:
  - uv sync --frozen
  - cd frontend && pnpm install --frozen-lockfile

services:
  backend:
    cwd: .
    command: uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
    port: 8000

  frontend:
    cwd: frontend
    command: pnpm dev --host 0.0.0.0 --port 5173
    port: 5173

preview:
  port: 5173

tests:
  backend: uv run pytest
  frontend: cd frontend && pnpm build
```

Adapta los comandos a la estructura real del proyecto.

No construyas un framework genérico de configuración.

Este fichero debe servir únicamente para evitar que el worker tenga conocimiento específico de cómo arrancar la aplicación de demostración.

Valida la configuración antes de utilizarla.

Los comandos definidos en el repositorio se ejecutarán exclusivamente dentro del sandbox y se considerarán código potencialmente no confiable.

## 9. Claude Agent SDK

Esta es la parte central del PoC.

Utiliza `ClaudeSDKClient` y no una sucesión de llamadas independientes a `query()`.

Debe mantenerse una sesión interactiva asociada al workspace.

El usuario podrá enviar varios mensajes consecutivos y el agente deberá conservar el contexto de la conversación.

Por ejemplo:

1. Add a priority field to tasks.
2. Use three priority levels.
3. Display high-priority tasks first.
4. Change the color used for high-priority tasks.

El agente deberá trabajar siempre sobre la misma copia del repositorio.

Utiliza las herramientas nativas del SDK necesarias:

- Read.
- Glob.
- Grep.
- Edit.
- Write.
- Bash.
- AskUserQuestion.

Comprueba los nombres y la configuración exacta de las herramientas en la versión instalada.

No implementes herramientas propias para leer o modificar archivos si el SDK ya proporciona esa funcionalidad.

Configura explícitamente las herramientas disponibles y sus permisos.

Ten en cuenta que `allowed_tools` no constituye por sí solo una restricción de las herramientas disponibles.

No utilices `bypassPermissions`.

No preapruebes `AskUserQuestion` de forma que se impida la intervención del callback encargado de recoger las respuestas.

Evita cargar configuraciones, skills, hooks o MCP servers personales del desarrollador.

Implementa límites de ejecución y de turnos razonables.

El agente debe tener instrucciones de:

- Investigar el código antes de modificarlo.
- Preguntar al usuario cuando existan decisiones relevantes sin resolver.
- Implementar cambios mínimos y coherentes.
- Mantener la compatibilidad con las funcionalidades existentes.
- Crear o actualizar tests cuando corresponda.
- Ejecutar los tests.
- Construir el frontend.
- Explicar qué ha cambiado.
- No modificar la infraestructura de control.
- No hacer commits ni push.
- No realizar despliegues.

Estas instrucciones son reglas de comportamiento, no mecanismos de aislamiento de seguridad.

## 10. Interactividad: grilling

Este es uno de los requisitos más importantes del proyecto.

Debe demostrarse el funcionamiento real de la herramienta nativa `AskUserQuestion` de Claude Agent SDK.

No implementes una simulación basada en detectar preguntas en el texto generado por el modelo.

Cuando Claude invoque `AskUserQuestion`:

1. El callback `can_use_tool` debe interceptar la llamada.
2. El worker debe generar un identificador de pregunta.
3. Debe registrar la pregunta pendiente.
4. Debe emitir un evento hacia el frontend.
5. Debe esperar de forma asíncrona la respuesta del usuario.
6. El frontend debe renderizar las preguntas y sus opciones.
7. El usuario debe poder responder.
8. La respuesta debe enviarse al worker.
9. El callback debe devolver la respuesta al SDK utilizando el mecanismo oficial.
10. Claude debe continuar la ejecución original.

Utiliza un mecanismo sencillo basado en `asyncio.Future`, o el equivalente recomendado por la versión vigente del SDK.

La espera no debe bloquear el event loop de FastAPI.

El endpoint que recibe la respuesta debe poder ejecutarse mientras el agente está esperando.

No inicies una nueva llamada a `client.query()` para responder a `AskUserQuestion`.

Es importante demostrar que se está reanudando la misma ejecución.

Soporta:

- Una o varias preguntas.
- Selección simple.
- Selección múltiple.
- Texto libre cuando sea compatible con el SDK.
- Validación de las respuestas.
- Cancelación.
- Timeout.
- Rechazo de respuestas duplicadas.
- Rechazo de respuestas correspondientes a otro workspace.

Comprueba los límites de tiempo internos del SDK. No presupongas que un timeout de la aplicación es suficiente para mantener indefinidamente una petición de control.

Si el SDK impone alguna limitación relevante, documéntala y adapta el PoC.

No implementes mecanismos complejos de suspensión y reanudación después de destruir el contenedor. No forman parte del alcance.

### Ejemplo de demostración

El usuario introduce:

> Add a priority system to the task tracker. Before implementing anything, interview me using AskUserQuestion to clarify the requirements.

El agente puede preguntar, por ejemplo:

- How many priority levels should a task have?
- Should priorities be mandatory?
- Should high-priority tasks appear first?
- How should priorities be displayed?

Estas preguntas deben ser generadas por Claude durante la ejecución real.

No deben estar programadas en el frontend ni formar parte de un flujo fijo.

## 11. Comunicación y streaming

Utiliza Server-Sent Events para transmitir eventos del backend al navegador.

Utiliza peticiones HTTP POST para enviar prompts, respuestas y órdenes de cancelación.

No introduzcas WebSockets para la comunicación con el agente si SSE resulta suficiente.

Los WebSockets de Vite para hot module replacement son independientes.

Define un pequeño protocolo de eventos JSON.

Tipos orientativos:

- `workspace_created`
- `workspace_ready`
- `agent_started`
- `assistant_text`
- `tool_started`
- `tool_completed`
- `question_required`
- `question_answered`
- `agent_completed`
- `agent_error`
- `agent_cancelled`
- `preview_ready`

Cada evento debe incluir, cuando proceda:

- Event ID.
- Workspace ID.
- Run ID.
- Timestamp.
- Event type.
- Payload.

Un ejemplo de evento:

```json
{
  "type": "question_required",
  "workspace_id": "workspace-123",
  "run_id": "run-456",
  "payload": {
    "question_id": "question-789",
    "questions": [
      {
        "question": "How many priority levels?",
        "header": "Priority levels",
        "multiSelect": false,
        "options": [
          {
            "label": "Three levels",
            "description": "Low, medium and high"
          },
          {
            "label": "Two levels",
            "description": "Normal and urgent"
          }
        ]
      }
    ]
  }
}
```

Adapta el payload real al esquema oficial del SDK.

No transmitas credenciales, variables de entorno sensibles ni información interna de razonamiento del modelo.

Registra únicamente eventos necesarios para la demostración.

Implementa un pequeño buffer de eventos en memoria que permita recuperar el estado tras una reconexión del navegador.

Evita que varios consumidores SSE compitan por una única cola destructiva.

Mantén el consumo de mensajes del SDK independiente de la conexión SSE.

Cerrar o recargar el navegador no debe cancelar automáticamente la ejecución del agente.

Solo se permitirá una ejecución activa por workspace.

## 12. API

Diseña una API REST pequeña y coherente.

Como referencia:

```text
POST   /api/workspaces
GET    /api/workspaces
GET    /api/workspaces/{id}
DELETE /api/workspaces/{id}

POST   /api/workspaces/{id}/prompt
GET    /api/workspaces/{id}/events
POST   /api/workspaces/{id}/questions/{question_id}/answer
POST   /api/workspaces/{id}/cancel

GET    /api/workspaces/{id}/diff
GET    /api/workspaces/{id}/logs
GET    /api/workspaces/{id}/health
```

Adapta esta propuesta si existe una alternativa claramente más sencilla.

La creación de un workspace y la ejecución del agente no deben bloquear una petición HTTP durante toda su duración.

Devuelve identificadores y estados que permitan seguir su evolución mediante SSE.

El worker tendrá su propia API interna, no accesible directamente desde el navegador.

El gestor deberá validar los identificadores y controlar qué worker corresponde a cada workspace.

## 13. Live Preview

La aplicación modificada debe poder visualizarse mediante un iframe integrado en el Playground.

La preview debe mostrar la aplicación real que se ejecuta dentro del contenedor.

No utilices HTML generado por el agente como sustituto de la aplicación real.

Cada workspace debe tener una URL de preview independiente.

Utiliza Vite para el frontend de demostración.

Configura Vite para:

- Permitir el acceso desde el proxy de preview.
- Habilitar hot module replacement.
- Reenviar `/api` al backend FastAPI del mismo sandbox.
- Utilizar puertos predecibles.
- Configurar explícitamente los hosts permitidos.

El backend utilizará `uvicorn --reload` para reflejar los cambios Python durante el desarrollo.

El gateway de preview debe soportar HTTP y los WebSockets necesarios para HMR.

El usuario debe poder:

- Ver la aplicación.
- Interactuar con ella.
- Recargar el iframe.
- Abrir la preview en una nueva pestaña.
- Observar los cambios realizados por el agente.

Si el agente modifica un componente React, el cambio debe aparecer sin necesidad de reconstruir manualmente la imagen Docker.

Si modifica el backend, el proceso de desarrollo debe recargar el código.

La preview debe tener un origen distinto al de la aplicación de control.

Para el PoC local, utiliza puertos u orígenes diferenciados, documentando las limitaciones de este aislamiento.

Configura el iframe con permisos mínimos.

No permitas que la aplicación de preview navegue libremente la ventana superior o acceda al DOM de la aplicación de control.

Configura las políticas de framing necesarias para que la preview pueda ser embebida únicamente donde corresponda.

No desactives indiscriminadamente CORS, CSP ni las protecciones de Vite para hacer funcionar el ejemplo.

## 14. Interfaz de usuario

Construye una interfaz visualmente atractiva pero minimalista.

No implementes un clon de VS Code ni un editor de código completo.

La pantalla principal debe tener:

### Header

- Nombre del proyecto: Coding Agent Playground.
- Selector de workspace.
- Estado del workspace.
- Botón para crear un workspace.
- Botón para destruirlo.

### Panel izquierdo

Chat interactivo con:

- Mensajes del usuario.
- Respuestas del agente.
- Indicador de actividad.
- Eventos relevantes de las herramientas.
- Formularios de grilling.
- Campo para enviar nuevas instrucciones.
- Botón de cancelación.

Las preguntas de `AskUserQuestion` deben renderizarse como formularios dinámicos integrados en la conversación.

### Panel derecho

Pestañas:

- Preview.
- Git Diff.
- Logs.

La pestaña Preview contendrá el iframe.

La pestaña Git Diff mostrará los cambios del repositorio.

La pestaña Logs mostrará los eventos relevantes del agente y los logs de la aplicación.

Permite cambiar de pestaña sin perder innecesariamente el estado del iframe.

### Diseño

- React y Tailwind.
- Colores neutros.
- Buena legibilidad.
- Apariencia de herramienta para desarrolladores.
- Sin animaciones innecesarias.
- Sin librerías de componentes pesadas.
- Sin gráficos decorativos.
- Sin pantallas de configuración complejas.

Prioriza una interfaz que resulte clara en capturas de pantalla para un artículo técnico.

## 15. Git y cambios

Cada workspace debe inicializarse a partir de un estado Git conocido.

El usuario debe poder consultar:

- Git status.
- Commit base.
- Ficheros modificados.
- Diff completo.
- Número de líneas añadidas y eliminadas.

El diff debe incluir también los archivos nuevos creados por el agente.

Ten en cuenta que un `git diff` convencional no incluye automáticamente los archivos untracked.

No dejes que el agente haga commits que oculten las modificaciones con respecto al estado inicial.

El worker o el gestor deben calcular los cambios respecto al commit base.

No ejecutes Git sobre el repositorio del Playground como parte de las operaciones del agente.

Opcionalmente, si puede implementarse sin introducir complejidad significativa, añade un botón para exportar los cambios como patch.

No implementes:

- GitHub OAuth.
- GitHub App.
- Git push.
- Creación de pull requests remotas.
- Merge automático.

La generación del diff es suficiente para validar que el trabajo del agente puede ser posteriormente convertido en una pull request mediante un servicio externo.

## 16. Autenticación del modelo

El proveedor de inferencia debe poder configurarse mediante variables de entorno.

Soporta preferentemente:

### AWS Bedrock

Utilizando los mecanismos oficiales de Claude Agent SDK.

Configuración orientativa:

```env
CLAUDE_CODE_USE_BEDROCK=1
AWS_REGION=eu-west-1
ANTHROPIC_MODEL=
```

Permite utilizar credenciales temporales de AWS según los mecanismos compatibles con el SDK.

El modelo o inference profile debe ser configurable.

No hardcodees identificadores de modelos que puedan no estar disponibles en todas las regiones.

### Anthropic API

Permite utilizar `ANTHROPIC_API_KEY` como alternativa si resulta sencillo hacerlo mediante la configuración oficial del SDK.

No implementes un sistema propio de abstracción de proveedores.

Utiliza la configuración nativa de Claude Agent SDK.

Incluye un `.env.example` sin secretos.

Nunca incluyas credenciales reales en el código, las imágenes Docker, los logs ni el repositorio.

No montes el directorio HOME completo del host ni sus configuraciones personales.

Documenta que, en este PoC, las credenciales de inferencia accesibles desde el sandbox también pueden resultar accesibles al código ejecutado dentro de él.

No presentes este modelo de credenciales como un aislamiento seguro para producción.

Un proxy de inferencia con credenciales externas sería una posible evolución posterior, no un requisito del PoC.

## 17. Seguridad y aislamiento

Este proyecto es una demostración local, no una plataforma multi-tenant preparada para producción.

Aun así, aplica medidas básicas reales de aislamiento.

El sandbox debe:

- Ejecutarse como usuario no root.
- No ejecutarse en modo privilegiado.
- No acceder al socket Docker.
- No montar el filesystem del host.
- No acceder a los repositorios personales del usuario.
- No acceder a los secretos del Playground.
- Tener límites de CPU, memoria y procesos.
- Utilizar `no-new-privileges`.
- Eliminar capabilities innecesarias.
- Utilizar un filesystem de trabajo independiente.
- No recibir credenciales Git con permisos de escritura.
- No exponer públicamente su API de control.

Utiliza una imagen y parámetros de ejecución controlados por el gestor.

El usuario no debe poder indicar arbitrariamente una imagen Docker, un montaje de volúmenes o una configuración privilegiada.

Siempre que sea viable sin comprometer la simplicidad del ejemplo, separa las redes de control y preview.

El acceso de red necesario para inferencia e instalación de dependencias debe quedar documentado.

No afirmes que la red del sandbox está restringida si no se ha implementado y comprobado realmente esa restricción.

No confíes en filtros de cadenas de comandos Bash como frontera de seguridad.

No confíes en el system prompt como mecanismo de aislamiento.

Ten en cuenta que:

- Docker comparte el kernel del host.
- El código del repositorio puede ejecutar acciones arbitrarias.
- Los scripts de instalación pueden ejecutar código.
- Los tests pueden ejecutar código.
- Los archivos del repositorio pueden contener prompt injections.
- Los procesos de preview pueden ser modificados por el agente.
- Los procesos del worker y de la aplicación que comparten un contenedor no están necesariamente aislados entre sí.

Explica estas limitaciones en el README.

No intentes resolver todos estos problemas con infraestructura adicional. Documenta qué sería necesario para evolucionar a producción.

El Playground debe estar disponible únicamente de forma local por defecto. No lo publiques en Internet.

## 18. Ciclo de vida y concurrencia

El worker debe permanecer vivo mientras exista su workspace.

Debe gestionar:

- Inicialización.
- Arranque de servicios.
- Disponibilidad de la preview.
- Sesión del agente.
- Ejecuciones sucesivas.
- Preguntas pendientes.
- Cancelación.
- Errores.
- Terminación de procesos.
- Destrucción del contenedor.

Estados orientativos:

```text
CREATING
STARTING
READY
RUNNING
WAITING_FOR_USER
FAILED
STOPPED
```

Utiliza los estados estrictamente necesarios.

No construyas un motor genérico de workflows.

Debe existir un mecanismo de cancelación que utilice las APIs oficiales del SDK.

Comprueba que cancelar una ejecución libera las preguntas pendientes y permite volver a utilizar el workspace cuando sea posible.

Evita procesos huérfanos de Vite, uvicorn o del SDK.

Implementa un timeout configurable para la ejecución del agente y las preguntas interactivas.

Si no es posible recuperar un workspace después de un error, permite destruirlo y crear uno nuevo.

## 19. Estructura del repositorio

Utiliza una estructura similar a:

```text
coding-agent-playground/
├── README.md
├── LICENSE
├── .gitignore
├── .env.example
├── compose.yaml
│
├── playground/
│   ├── backend/
│   │   ├── pyproject.toml
│   │   ├── uv.lock
│   │   ├── app/
│   │   └── tests/
│   └── frontend/
│       ├── package.json
│       ├── pnpm-lock.yaml
│       └── src/
│
├── sandbox/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── worker/
│   └── tests/
│
├── examples/
│   └── task-tracker/
│       ├── .workspace.yaml
│       ├── backend/
│       └── frontend/
│
└── tests/
    └── e2e/
```

Adapta la estructura si puedes simplificarla.

No crees directorios vacíos ni capas de arquitectura sin una responsabilidad concreta.

Evita clases base abstractas, factories genéricas, repositorios de datos y sistemas de inyección de dependencias innecesarios.

## 20. Experiencia de arranque

El proyecto debe poder arrancarse con un flujo similar a:

```bash
git clone <repository>
cd coding-agent-playground

cp .env.example .env

# Configure the inference provider

docker compose up --build
```

A partir de ese momento, el usuario debe poder abrir el Playground en el navegador y crear un workspace.

Si son necesarios pasos adicionales, justifica su necesidad y documéntalos.

La construcción de la imagen del sandbox debe formar parte de un procedimiento de arranque reproducible.

No dependas de imágenes locales preexistentes con nombres no documentados.

El entorno debe funcionar tanto en equipos ARM64, como los Mac con Apple Silicon, como en AMD64, siempre que las dependencias oficiales lo permitan.

No fuerces la emulación de AMD64 sin necesidad.

Incluye instrucciones claras para destruir los contenedores, redes y recursos creados por el PoC.

Comprueba que destruir un workspace no elimina los recursos de otros workspaces.

## 21. Pruebas

Incluye tests para los mecanismos centrales del PoC.

### Unit tests

Como mínimo:

- Creación y validación de workspaces.
- Transiciones básicas de estado.
- Registro de preguntas pendientes.
- Entrega de respuestas a `asyncio.Future`.
- Timeout de preguntas.
- Cancelación.
- Respuestas duplicadas.
- Respuestas asociadas a otro workspace.
- Serialización de eventos SSE.
- Recuperación de eventos después de una reconexión.
- Generación de diff, incluyendo archivos nuevos.

### Integration tests

Comprueba:

- Arranque del sandbox.
- Inicialización de Git.
- Arranque del backend de demostración.
- Arranque del frontend de demostración.
- Disponibilidad de la preview.
- Comunicación entre Playground y worker.
- Aislamiento entre dos workspaces.
- Destrucción de un workspace.

### End-to-end

Utiliza Playwright para comprobar las funcionalidades principales del navegador, incluyendo la carga del iframe y los formularios interactivos.

Los tests automatizados pueden utilizar un adaptador falso del SDK o fixtures controladas para validar determinísticamente la infraestructura.

Mantén esas simulaciones claramente separadas de la implementación real.

No permitas que el modo normal de funcionamiento utilice un agente simulado.

### Real SDK smoke test

Incluye una prueba de integración opcional contra el proveedor de inferencia real.

Esta prueba debe:

1. Crear un workspace.
2. Enviar instrucciones al agente.
3. Provocar una llamada real a `AskUserQuestion`.
4. Recoger y enviar una respuesta.
5. Continuar la ejecución.
6. Verificar que se han modificado archivos.
7. Comprobar el resultado de los tests.
8. Obtener el diff.

No ejecutes repetidamente esta prueba si implica costes significativos.

Si no dispones de credenciales válidas, deja la prueba preparada y proporciona el comando exacto para ejecutarla.

No declares que la integración real funciona si únicamente se han ejecutado tests con mocks.

## 22. Escenarios de aceptación

### Escenario A: modificación visual

Prompt:

> Change the application title to My Task Manager and give completed tasks a green background. Run the relevant checks.

Resultado esperado:

- Claude explora el repositorio.
- Modifica el frontend.
- Ejecuta las comprobaciones necesarias.
- El iframe refleja el cambio.
- Git Diff muestra las modificaciones.

### Escenario B: grilling interactivo

Prompt:

> Add a priority system to the task tracker. Before implementing anything, use AskUserQuestion to interview me about the requirements.

Resultado esperado:

- Claude genera preguntas reales.
- El Playground muestra formularios dinámicos.
- El agente permanece esperando.
- El usuario responde.
- La ejecución original continúa.
- Claude modifica la aplicación.
- Los cambios aparecen en la preview.

### Escenario C: modificación full stack

Prompt:

> Add a due date to tasks. Update both the backend and frontend, add the necessary tests and make overdue tasks visually distinguishable.

Resultado esperado:

- Se modifica Python.
- Se modifica React.
- Se añaden o actualizan tests.
- Se ejecutan las pruebas.
- La funcionalidad puede probarse desde el iframe.
- El diff refleja los cambios del backend y frontend.

### Escenario D: conversación multi-turn

Después del escenario anterior, introducir:

> Make overdue tasks appear at the top of the list.

Resultado esperado:

- Se mantiene la misma sesión de Claude.
- Se mantiene el código modificado.
- El agente comprende el contexto anterior.
- No se reinicializa el repositorio.
- El diff incluye todos los cambios acumulados.

### Escenario E: aislamiento

Crear dos workspaces del mismo proyecto.

Modificar uno mediante el agente.

Resultado esperado:

- El otro mantiene su código inicial.
- Las URLs de preview son independientes.
- Las preguntas de un workspace no pueden contestarse desde otro.
- Destruir un workspace no afecta al otro.

### Escenario F: cancelación y recuperación

Cancelar una ejecución mientras está activa o esperando una respuesta.

Resultado esperado:

- La ejecución se interrumpe.
- No quedan preguntas pendientes bloqueadas.
- El frontend recibe el estado correspondiente.
- El workspace puede reutilizarse o destruirse de forma controlada.

## 23. Documentación

El README es un entregable fundamental.

Debe estar escrito en inglés y contener:

- Descripción del PoC.
- Objetivos.
- Diagrama Mermaid de arquitectura.
- Requisitos.
- Configuración de AWS Bedrock.
- Configuración alternativa de Anthropic API.
- Instrucciones de instalación.
- Instrucciones de arranque.
- Instrucciones de limpieza.
- Explicación del ciclo de vida de un workspace.
- Explicación de `ClaudeSDKClient`.
- Explicación de `AskUserQuestion`.
- Diagrama de secuencia del grilling.
- Explicación de SSE.
- Funcionamiento del iframe y Vite HMR.
- Funcionamiento del diff Git.
- Ejemplos de prompts.
- Comandos para ejecutar los tests.
- Limitaciones conocidas.
- Consideraciones de seguridad.
- Posibles evoluciones hacia producción.

Incluye una sección titulada:

**What Claude Agent SDK provides, and what we had to build**

Explica claramente qué responsabilidades resuelve el SDK y cuáles corresponden a nuestra aplicación.

Esta distinción es importante para entender el valor real del SDK.

Incluye también una sección:

**What this PoC deliberately does not implement**

Debe explicar por qué no se han añadido autenticación real, bases de datos, persistencia distribuida, pull requests remotas, proxies de inferencia ni infraestructura de producción.

Si el entorno de ejecución lo permite, genera capturas reales de la aplicación utilizando Playwright.

No generes capturas ficticias.

Incluye una licencia MIT como licencia inicial del proyecto y menciona las dependencias de terceros que tengan sus propias condiciones de licencia.

## 24. Metodología de implementación

No empieces construyendo toda la interfaz sin validar antes los mecanismos esenciales.

Trabaja en fases pequeñas.

### Phase 1 — SDK validation

Crea un ejemplo mínimo ejecutable desde terminal que valide:

- `ClaudeSDKClient`.
- Conversación multi-turn.
- `AskUserQuestion`.
- Callback de permisos.
- Entrega de respuestas.
- Cancelación.

Si hay incompatibilidades, resuélvelas antes de continuar.

### Phase 2 — Sandbox

Implementa la imagen Docker y la aplicación de demostración.

Comprueba que Python y React funcionan dentro del contenedor.

Comprueba que el agente puede trabajar sobre el repositorio local.

### Phase 3 — Interactive Worker

Implementa FastAPI, la sesión del SDK, el streaming de eventos y las preguntas interactivas.

Valida el funcionamiento mediante curl o un cliente Python sencillo antes de añadir React.

### Phase 4 — Workspace Manager

Implementa la creación, comunicación y destrucción de workspaces.

Comprueba el aislamiento entre dos sandboxes.

### Phase 5 — Playground UI

Implementa:

- Chat.
- Streaming.
- Grilling.
- Preview.
- Diff.
- Logs.

Comprueba HMR y el acceso al backend desde la preview.

### Phase 6 — Validation and Documentation

Ejecuta los tests.

Realiza las pruebas end-to-end que permita el entorno.

Revisa el código buscando complejidad innecesaria.

Elimina código muerto y dependencias sin utilizar.

Completa el README.

En cada fase verifica el funcionamiento real antes de continuar.

No confundas la compilación correcta con una integración funcional.

## 25. Criterio de finalización

El PoC estará terminado cuando pueda demostrar, de principio a fin, este flujo:

1. Arrancar el Playground.
2. Crear un workspace.
3. Visualizar una aplicación Python y React en un iframe.
4. Enviar un prompt al agente.
5. Recibir preguntas interactivas generadas mediante `AskUserQuestion`.
6. Responderlas desde React.
7. Reanudar la misma ejecución de Claude.
8. Modificar el código real de la aplicación.
9. Ejecutar los tests correspondientes.
10. Visualizar los cambios mediante hot reload.
11. Consultar el diff Git.
12. Enviar un segundo prompt conservando el contexto.
13. Crear un workspace independiente.
14. Destruir los workspaces sin dejar recursos huérfanos.

## 26. Entrega final

Implementa el proyecto, no te limites a proponer una arquitectura.

Al terminar, proporciona:

- Resumen de lo implementado.
- Estructura final del repositorio.
- Decisiones técnicas relevantes.
- Comandos exactos de arranque.
- Un ejemplo concreto de demostración.
- Tests ejecutados y sus resultados reales.
- Diferenciación entre pruebas con mocks y pruebas con Claude real.
- Limitaciones y problemas pendientes.
- Cualquier desviación justificada de este prompt.

Si el entorno no dispone de Docker, navegador o credenciales de inferencia, implementa todo lo que sea posible y documenta claramente qué validaciones no se han podido realizar.

No inventes resultados de ejecución.

No amplíes el alcance con funcionalidades que no aporten valor a la validación del concepto.

Recuerda: queremos un PoC pequeño, elegante, comprensible, reproducible y realmente funcional que demuestre el valor de Claude Agent SDK para construir un entorno de desarrollo agéntico interactivo.