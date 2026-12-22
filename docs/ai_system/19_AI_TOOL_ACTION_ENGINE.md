# 19 · PHOOTFLOW TOOL & ACTION ENGINE

Estado: **PROPOSED** sobre una base **EXISTING** (el registro común de acciones). Ningún cambio de código en esta fase.
Decisiones: D-163 (base = registro de acciones), D-164 (lista de lo que la IA puede llamar), D-165 (qué sale al
proveedor). Contratos en `19_AI_API_CONTRACTS.md` §3.

## 1. Idea

La IA **no hace clics**. Llama a operaciones oficiales y seguras de PhootFlow, que son las **mismas** que ya usan el
teclado, los menús, Ctrl+K y las recetas de Academy: el registro común de acciones (`actions/`). El motor no crea un
catálogo paralelo; **añade a cada acción lo que le falta para que la use una máquina** (parámetros, resultado,
riesgo, aprobación) y una capa de ejecución con validación, permisos y registro.

Así se cumple «no crear siete sistemas»: cada entorno declara sus operaciones en `actions/<entorno>.py` (ya lo hacen
los 7) y el motor es uno.

## 2. Lo que hay hoy (auditoría, 22/12/2026)

| Pieza | Estado | Dónde |
|---|---|---|
| `Action` (id estable, entorno, nombre, `kind`, teclas, `effect` none/view/document/disk/destructive, `undo` none/history/snapshot, `via`, `palette`, `grant`, `params`) | EXISTING | `actions/registry.py:29-44`, valores en :19-24 |
| Validación al registrar (id, entorno, kind, effect, undo, via, grant en `D.GRANTS`) | EXISTING | `registry.py:72-93` |
| **483 acciones** sin conflictos de teclas: graphics 77, edits 82, studio 35, events 20, fashion 35, flow 68, vector 126, shell 40 | EXISTING | `actions/*.py` (recuento cargando el registro) |
| Acciones con efecto `disk` 45, `destructive` 1 (`edits.file.reset_photo`) | EXISTING | idem |
| Acciones con `params` declarados | **0** (MISSING en datos) | El campo existe; nadie lo usa |
| Esquema de parámetros `number/int/bool/str/choice`, `min/max/choices/required` | EXISTING, pero **solo en Academy** | `academy/recipe.py:31`, `check_params` :182-208 |
| Funciones enlazadas por vista (`handlers(view)` → dict id → función **sin argumentos**) | EXISTING | `*_actions.py` de 6 módulos + `GraphicsView.action_handlers` |
| `AB.run(id)` ejecuta una acción (con `prepare`), avisa a oyentes before/after | EXISTING, **sin parámetros** | `actions/bind.py:99-111`, oyentes :56-74 |
| Deshacer de receta: `RecipeHistory` por entorno (`token()`, `rollback(token)`, `describe()`); el rollback es un paso más del historial | EXISTING en los 7 | `edits_actions.py:64-95`, `studio_actions.py:55-86`, `events_actions.py:61-103`, `fashion_actions.py:41-68`, `flow_actions.py:81-114`, `vector_actions.py:86-123`, `graphics.py:89-103` |
| Acciones de workspaces `ws:*` | **0** (MISSING). El registro y las recetas las admiten | `registry.py:57`, `recipe.py:219` |
| Historial por acciones (`history/live`) | EXISTING, **no instalado** en el Shell | `history/live.py:196-206`; sin uso en `app.py` ni `shell_wiring.py` |
| Huecos del oyente: teclas `via="host"` y menús de Graphics llaman a la función directamente | EXISTING (limitación) | `vector.py:1228-1240`, `graphics.py:850-853` |
| Operaciones técnicas de AI TO PRODUCTION (`ai_core/production/`, `actions/production.py`) | PROPOSED por el 17 (D-103) | No existen todavía |

Conclusión: la base sirve. Falta (1) parámetros y resultado, (2) una ejecución con validación y permisos, (3) las
acciones de workspaces y de AI TO PRODUCTION, (4) que todo pase por el mismo oyente.

## 3. Contrato de herramienta (prompt §8.1)

Una **herramienta** es una acción del registro con su ficha de máquina. Se propone ampliar `Action` con campos
**opcionales** (los 483 actuales siguen valiendo tal cual):

| Campo del prompt | Campo | Estado |
|---|---|---|
| Identificador | `id` (`graphics.object.group`) | EXISTING |
| Nombre | `name` | EXISTING |
| Descripción | `ai_doc`: una o dos frases para el modelo, en español; sin ella se usa `name` + `keywords` | PROPOSED |
| Parámetros | `params` con el esquema de `academy/recipe.py` (se **mueve** a `actions/` para que recetas e IA usen el mismo) | EXISTING el esquema, PROPOSED moverlo |
| Resultado | `result`: esquema del valor devuelto (`{changed: bool, outputs: [ruta], summary: str, ...}`) | PROPOSED |
| Permisos requeridos | entorno/workspace (por `id`) + `grant` | EXISTING |
| Entornos compatibles | `env` | EXISTING |
| Workspaces compatibles | `env = "ws:<id>"` | EXISTING (sin usar) |
| Coste estimado | `cost`: `local` (gratis), `provider` (llama a un modelo externo; el coste lo da el Model Registry) | PROPOSED |
| Deshacer | `undo` none/history/snapshot | EXISTING |
| Aprobación | `approval`: derivada (§5); se puede **endurecer** por acción, nunca relajar | PROPOSED |
| Límites | `limits`: p. ej. tamaño máximo, nº de archivos | PROPOSED |
| Riesgos | `effect` (none/view/document/disk/destructive) + `external: bool` (sale del equipo: compartir, enviar, publicar, llamar a un proveedor) | EXISTING + PROPOSED `external` |
| Visible para la IA | `ai: bool` (por defecto **False**: lista de permitidas) | PROPOSED (D-164) |

**Lista de permitidas, no de prohibidas (D-164):** una acción solo es herramienta si declara `ai=True`. Las 483 de hoy
no lo hacen: se abren por lotes revisados, empezando por las de `effect` none/view/document con `undo="history"`.

### 3.1 Nunca son herramientas

Aunque alguien ponga `ai=True`, el motor las rechaza:

- borrar originales o vaciar descartadas (`delete_discards`, `trash_originals`): reglas que no se rompen (CLAUDE.md);
- licencias, compras, pagos, claves de API, permisos de COLLABORATION (cambiar roles), Ajustes de privacidad (caras,
  envío de errores, INSIGHTS);
- abrir archivos o URLs arbitrarios fuera de las carpetas del proyecto (solo rutas que el Context Engine haya dado);
- ejecutar código, scripts o comandos del sistema.

## 4. Ejecución (`ToolEngine.call`)

```
call(tool_id, params, ctx) →
  1. existe y es ai=True                  → si no: error «tool_unknown» (el modelo lo ve; no se ejecuta nada)
  2. valida params contra el esquema      → «invalid_params» con el detalle (sin ejecutar)
  3. puerta de licencia: gate.target_access(env, ent) + grant    → «blocked» + motivo + oferta (como Runner.blocked)
  4. política de COLLABORATION si toca algo compartido: collab.policy.decide(ctx, acción) → «denied»
  5. Approval Engine: ¿hace falta confirmación? → WAITING_APPROVAL (no se ejecuta hasta el sí)
  6. checkpoint: token = AB.history(env).token()  (como academy/runner.apply)
  7. ejecutar en el hilo de la interfaz: AB.run(id, params) → función del módulo
  8. resultado: comparar token; si no cambió nada → «no_change» (como el Runner: no cuenta como hecho)
  9. registrar en el AI Audit Log (parámetros filtrados) y en history/live (si está instalado)
```

Esto es exactamente lo que ya hace `academy/runner.Runner.apply` (`runner.py:265-299`) para un paso de receta, más
parámetros, política de COLLABORATION y registro. Por eso el AI Agent Runtime **reutiliza el Runner** como ejecutor de
pasos en lugar de escribir otro (`19_AI_AGENT_RUNTIME.md`).

### 4.1 Cambios necesarios en `actions/bind.py` (para la fase de implementación)

1. `run(action_id, external=True, params=None)`; las funciones de `handlers(view)` aceptan `**params` cuando la acción
   declara `params`. Las que no declaran nada se siguen llamando sin argumentos.
2. Devolver el resultado de la función (hoy `run` devuelve bool).
3. Que las teclas `via="host"` y los menús de Graphics pasen por `_call`/`run` para que el oyente lo vea todo. Esto lo
   pide también el 18 (INSIGHTS cuenta acciones con el mismo oyente) y el historial (`history/live`): **una sola
   corrección sirve a los tres**.
4. Instalar `history/live` en el Shell (D-95…D-134 aprobados; hoy sin instalar).

### 4.2 Hilos

Las funciones de las vistas tocan Qt: se ejecutan en el hilo principal. El Orchestrator corre fuera y pide la
ejecución por una cola hacia el hilo principal (señal Qt). Lo pesado (vectorizar, ampliar, quitar fondo) ya va en
hilos propios de cada motor (`ai_core/jobs.JobQueue`, `vectorize_ui`, `fx_ui`): la herramienta **lanza** el trabajo y
devuelve un `job_id`; el Task Manager espera su final.

## 5. Riesgo → aprobación (por defecto)

| `effect` / `external` | Deshacer | Nivel (Approval Engine) |
|---|---|---|
| none, view | — | EXECUTE (sin preguntar) |
| document | `history` | EXECUTE; el plan entero se puede deshacer con «Deshacer lo de la IA» (checkpoints) |
| document | none/snapshot | CONFIRM |
| disk (exportar, guardar archivo nuevo) | — | CONFIRM la primera vez en la tarea; nunca pisa (las acciones de disco de PhootFlow ya no pisan) |
| destructive | — | CONFIRM siempre, con texto de lo que se pierde |
| `external` (compartir, invitar, publicar, enviar a fabricación, llamar a un proveedor con archivos) | — | CONFIRM siempre |
| con coste por encima del umbral | — | CONFIRM |

Es la misma regla que `academy/recipe.effective_kind` y `runner.mode` (`recipe.py:144-163`, `runner.py:145-157`),
ampliada con `external` y coste.

## 6. Herramientas compartidas y por entorno (prompt §16)

**Compartidas** (entorno `shell`, ya existen o están en el registro): `shell.open_in.<entorno>`,
`shell.send.<destino>`, `shell.back` (`actions/shell_links.py`), `library.*` (`actions/library.py`),
`shell.settings.<sección>` (solo **abrir** Ajustes, nunca cambiarlos).

**Nuevas compartidas propuestas** (no existen): `shell.context.read` (lo que ve el usuario, del Context Engine),
`library.search`, `library.card`, `ai.job.status`, `ai.task.report`. Todas de solo lectura.

**Por entorno, contrastado con lo que existe:**

| Entorno | Ejemplo del prompt | Qué hay de verdad | Estado |
|---|---|---|---|
| EVENTS | organizar sesiones, clasificar, seleccionar, galerías | 20 acciones (marcas, favorita, exportar…); `analyze`/`cull`/`export_many` del motor; galerías por `collab/transport` | Acciones EXISTING; «analizar sesión» y «exportar» como herramientas con parámetros: PROPOSED |
| STUDIO | analizar, recomendar ajustes, recetas | 35 acciones; presets; `propagate`; `SE.render` | EXISTING (sin params). «Recomendar ajustes» = la IA lee el análisis, **no** existe un recomendador |
| EDITS | retocar, componer, separar objetos | 82 acciones; capas paramétricas; «Retoque de retrato en un clic»; selecciones por partes | EXISTING |
| GRAPHICS | composiciones, plantillas, formatos, variantes | 77 acciones; 47 plantillas; `G.reflow` («Redimensionar»); `graphics_magic` | EXISTING |
| VECTOR | vectorizar, geometría, separar colores, preparar | 126 acciones; `ai_core.vectorize`; Buscatrazos; exportar PDF/EPS/DXF | EXISTING; «separar colores» no existe como operación |
| FLOW | procesos, entregas, proyectos, revisiones | 68 acciones; STORY; preflight; `flow_share` | EXISTING |
| FASHION | propuestas, personalizar, producción | 35 acciones; «Enviar a DTF»; ficha técnica | EXISTING |
| Workspaces | DTF, TATTOO, BRAND… | Sus motores sin Qt existen (`dtf/prep.py`, `dtf/white.py`, `dtf/sheet.py`, `brand_core/check.py`…) pero **ninguna acción registrada** | MISSING (registrar `ws:<id>.*` es trabajo de cada workspace) |
| AI TO PRODUCTION | upscale, vectorizar, preflight, DTF, color, export | Motores sueltos + diseño del 17 (`actions/production.py`) | PROPOSED por el 17; el 19 solo las **llama** |

## 7. Operaciones compuestas (prompt §8.2)

«Prepara esta imagen para DTF» no es una herramienta nueva: es un **plan** de herramientas, y la mayoría de sus pasos
son del 17. El Orchestrator compone; los motores ejecutan:

1. `ai.analyze_asset` (lectura: tamaño, ppp, alfa) → `production_core.effective_dpi`, `alpha_stats` (EXISTING)
2. `production.segment` si hace falta quitar fondo → fachada del 17 (D-108, PROPOSED)
3. `production.upscale` → Real-ESRGAN (`fx_engine`) (EXISTING el motor)
4. `ws:dtf.prep.apply` (pasos de `dtf/prep.py`), `ws:dtf.white.build`, `ws:dtf.preflight` (motores EXISTING, acciones MISSING)
5. `production.preflight` y presentar

Si un paso no tiene herramienta, el plan lo marca **manual** con el texto de qué hacer y «Llévame» (como Academy:
`runner.take_me`). La IA nunca dice que algo está hecho si no lo hizo una herramienta.

## 8. Qué ve el proveedor externo de las herramientas

Solo la **lista filtrada** para esta tarea: herramientas `ai=True` del entorno actual + compartidas + las del destino
del plan, que el usuario puede usar (licencia) — normalmente 20–60, nunca las 483. Cada una con `id`, `ai_doc` y el
esquema JSON de `params`. Nunca rutas internas, claves, ids de licencia ni el contenido de archivos (D-165). El formato
concreto de «tool use» de cada proveedor lo traduce el conector (`19_AI_PROVIDER_CONNECTORS.md` §4).

## 9. Exponer las herramientas fuera (MCP)

Opcional y **más adelante** (D-179): un servidor MCP local que publique estas mismas herramientas para agentes externos
(Claude Desktop, otros). Mismo motor, mismas puertas, mismo registro. No se propone para la v1.

## 10. Criterios de aceptación

- Ninguna herramienta nueva duplica una acción del registro ni un motor del 17.
- Toda llamada pasa por los pasos 1–9 del §4; una prueba cubre cada rechazo (desconocida, params, licencia, política,
  aprobación).
- Con `ai=False` en todas, la IA no puede ejecutar nada (solo leer contexto y proponer).
- Deshacer lo de la IA devuelve los documentos al checkpoint (pruebas como `tests/test_academy_doitforme.py`).
