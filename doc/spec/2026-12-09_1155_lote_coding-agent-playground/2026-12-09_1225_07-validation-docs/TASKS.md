# Tasks — Validación end-to-end, smoke test con el SDK real, README y entrega final

## T1: Proyecto de pruebas y fixture del stack

id: T1
status: planned
depends_on: []
files: [tests/pyproject.toml, pyproject.toml, uv.lock, tests/e2e/conftest.py, tests/e2e/.env.e2e, .gitignore]

Crear el miembro uv `tests/` (paquete `system-tests`, añadido a `members` de la raíz con el `uv.lock` raíz regenerado; pytest, pytest-playwright; marcadores `e2e`, `screenshots`, `smoke_real_sdk`) y la fixture de sesión de "Fixture de sesión" (comprobación de puertos, `.env` temporal, build de la base, `up`, esperas y `down` con comprobación de recursos huérfanos); ampliar `.gitignore`. `uv sync --frozen --all-packages && cd tests && uv run playwright install chromium && uv run pytest --collect-only -m e2e` debe pasar.

---

## T2: Agente falso e imagen e2e

id: T2
status: planned
depends_on: [T1]
files: [tests/e2e/fake_agent/, tests/e2e/e2e_main.py, tests/e2e/Dockerfile.sandbox-e2e, tests/e2e/compose.e2e.yaml]

Leer `sandbox/worker/main.py` y `sandbox/tests/fakes.py`, implementar el agente guionizado de la tabla (`My Task Manager`, `priority`, `wait`, `slow`, `remember`), el launcher, el Dockerfile y el override de compose. `docker compose -p cap-e2e -f compose.yaml -f tests/e2e/compose.e2e.yaml --env-file tests/e2e/.env.e2e config -q` debe pasar y la imagen e2e debe construirse.

---

## T3: Pruebas e2e y capturas

id: T3
status: planned
depends_on: [T2]
files: [tests/e2e/test_workspace_flow.py, tests/e2e/test_grilling.py, tests/e2e/test_isolation_cancel.py, tests/e2e/test_screenshots.py, docs/images/]

Escribir las pruebas 1-9 de "Pruebas Playwright" y las capturas, con la fixture que falla ante errores de consola o CSP; añadir `aria-label`/`role` mínimos en `playground/frontend/` solo si hacen falta. `cd tests && uv run pytest -m e2e -v` y `uv run pytest -m screenshots -v` deben pasar; comprobar los cinco PNG con `file docs/images/*.png`.

---

## T4: Smoke test con Claude real

id: T4
status: planned
depends_on: [T1]
files: [tests/smoke/test_real_sdk.py]

Escribir el test opt-in de "Smoke test con Claude real" con lectura SSE por `urllib`. Verificar que se omite sin credenciales con `cd tests && uv run pytest -m smoke_real_sdk -v -rs`. Con credenciales válidas y stack normal, ejecutarlo una vez con `RUN_REAL_SDK_TESTS=1` y anotar el resultado real; sin credenciales, registrar en HANDOFF.md que no se ejecutó.

---

## T5: README y licencia

id: T5
status: planned
depends_on: [T3, T4]
files: [README.md, LICENSE]

Leer los HANDOFF.md y FINDINGS.md de las specs anteriores y verificar cada afirmación contra el código antes de escribirla; redactar el README con todas las secciones y los dos títulos obligatorios exactos, los diagramas Mermaid, "Validation status" con resultados reales y capturas con su pie; generar "Third-party licenses" desde los metadatos reales de cada proyecto; escribir `LICENSE` MIT. `grep -n "^## What Claude Agent SDK provides, and what we had to build$\|^## What this PoC deliberately does not implement$" README.md` debe devolver las dos líneas.

---

## T6: Validación global

id: T6
status: planned
depends_on: [T5]
files: []

Ejecutar todas las suites de las specs 01-07 y la prueba desde cero de "Validación global y limpieza", los `grep` de secretos y de agente falso, y la comprobación de recursos huérfanos; registrar cada resultado real (incluidos los `not run` con su motivo). Si una validación falla, corregir con el cambio mínimo, repetir y registrar la corrección en HANDOFF.md.

---

## T7: Limpieza, informe final y cierre

id: T7
status: planned
depends_on: [T6]
files: [README.md]

Eliminar código muerto, dependencias sin usar y directorios vacíos detectados; comparar `tree` con `init.md` §19; recorrer los 14 pasos de §25; actualizar "Validation status" del README con los resultados finales; escribir el HANDOFF.md final con el informe de `init.md` §26 sin inventar resultados. Repetir los comandos de las suites afectadas por la limpieza y confirmar que siguen pasando.
