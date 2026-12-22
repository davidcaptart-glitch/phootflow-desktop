# 19 · Contratos internos del AI SYSTEM

Estado: **PROPOSED**. Son contratos **dentro del programa** (Python, sin Qt salvo la interfaz), porque no hay servidor
de IA (D-160). Nombres de módulo propuestos bajo `ai_system/`. Ningún endpoint HTTP propio.

## 1. Paquete

```
ai_system/
  connectors/  base.py, templates.py, anthropic.py, openai.py, gemini.py   # 19_AI_PROVIDER_CONNECTORS
  registry.py      # modelos y conectores                                  # 19_AI_MODEL_REGISTRY
  router.py        # elección de modelo                                     # idem §4
  context.py       # ámbitos y filtro                                       # 19_AI_CONTEXT_ENGINE
  tools.py         # ToolEngine sobre actions/                              # 19_AI_TOOL_ACTION_ENGINE
  approval.py      # niveles y políticas                                    # 19_AI_APPROVAL_ENGINE
  orchestrator.py  # intención → plan                                      # 19_AI_ORCHESTRATOR
  runtime.py       # ejecución sobre academy.runner                         # 19_AI_AGENT_RUNTIME
  tasks.py         # persistencia y estados                                 # 19_AI_TASK_MANAGER
  usage.py         # consumo y topes                                        # 19_AI_USAGE_MANAGER
  audit.py         # registro solo-añadir                                   # 19_AI_DATA_MODEL §4
  secrets.py       # filtro de secretos para registros
ai_system_ui/      # selector de modo, asistente, panel, Control Center    # 19_AI_CONVERSATION_INTERFACE
```

Sin Qt en `ai_system/` (como `ai_core`, `actions/registry`, `academy/recipe`), para probarlo sin ventana.

## 2. Tipos comunes

```python
@dataclass
class Gate:            # resultado de una puerta
    ok: bool
    code: str          # ok | tool_unknown | invalid_params | blocked | denied | needs_approval | budget
    message: str       # en español, para el usuario
    offer: list[str]   # productos que lo abren (como Runner.blocked / gate.Access.offer)

@dataclass
class ToolSpec:        # lo que ve el modelo
    id: str; doc: str; params: dict  # esquema JSON
    level: str         # consult | execute | confirm (calculado para este usuario y tarea)

@dataclass
class ToolResult:
    ok: bool; changed: bool; summary: str      # el summary es lo único que vuelve al modelo
    outputs: list[str]                          # rutas o ids de LIBRARY
    job_id: str | None; warnings: list[str]; error: str | None
```

## 3. Tool & Action Engine

```python
tools.list_for(ctx: Context, ent: Entitlements, env: str | None) -> list[ToolSpec]
tools.check(tool_id: str, params: dict, ctx: Context, ent) -> Gate          # sin ejecutar
tools.call(tool_id: str, params: dict, ctx: Context, ent, task_id: str) -> ToolResult
```

Requiere en `actions/`:

```python
# registry.py: Action gana campos opcionales
ai: bool = False; ai_doc: str = ""; result: dict = {}; cost: str = "local"
external: bool = False; approval: str | None = None; limits: dict = {}
# bind.py
run(action_id, external=True, params: dict | None = None) -> object   # hoy -> bool, sin params
```

`params` usa el esquema de `academy/recipe.py` (`number/int/bool/str/choice`, `min/max/choices/required`), movido a
`actions/params.py` para que Academy y la IA compartan validador.

## 4. Conectores

```python
class Connector(Protocol):
    id: str; name: str; local: bool; caps: frozenset[str]
    def status(self) -> Status: ...
    def check(self) -> Status: ...
    def models(self) -> list[ModelInfo]: ...
    def chat(self, req: ChatRequest, cancel: threading.Event, on_delta=None) -> ChatResult: ...
    def estimate(self, req: ChatRequest) -> Estimate: ...
    def revoke(self) -> None: ...

@dataclass
class ChatRequest:
    messages: list[Msg]            # role, text, origin (typed | data)
    tools: list[ToolSpec]
    schema: dict | None            # salida estructurada
    attachments: list[Attachment]  # solo los aprobados; Attachment(kind, bytes_ref, mime, w, h)
    max_out: int; temperature: float | None

@dataclass
class ChatResult:
    text: str; tool_calls: list[dict]; usage: dict  # tal cual del proveedor
    model: str; request_id: str; ms: int; finish: str
```

## 5. Orchestrator, runtime y tareas

```python
orchestrator.interpret(text: str, ctx, ent, connector="auto") -> Interpretation   # Hits + plan opcional
orchestrator.plan(goal, ctx, ent) -> Plan          # Plan = receta de Academy ampliada (dict) validada
runtime.start(plan, ctx, ent, mode) -> task_id
runtime.approve(task_id, approval_id, answer: str, changes: dict | None)
runtime.pause(task_id); runtime.resume(task_id); runtime.cancel(task_id)
runtime.rollback(task_id) -> list[str]             # entornos devueltos al checkpoint
tasks.get(task_id) -> TaskView; tasks.list(filter) -> list[TaskView]; tasks.on_change(fn)
```

## 6. Contexto, aprobación, uso

```python
context.build(scopes: set[str], shell, ent, provider_local: bool) -> Context   # ya filtrado
context.publish(view) -> dict        # cada vista implementa ai_context() -> dict
approval.level(tool: ToolSpec, ctx, task) -> str
approval.policy() -> dict; approval.set_policy(key, value)
usage.record(row: dict); usage.month(by="provider|model|env|task") -> list
usage.allow(estimate) -> Gate        # topes
```

## 7. Interfaz (Qt)

```python
ai_system_ui.ModeSwitch(shell)               # en MenuStrip.add_right
ai_system_ui.Assistant(shell)                # personaje + nube; set_state(IDLE|LISTENING|...)
ai_system_ui.AIPanel(shell)                  # fold_panel.Fold a la derecha
ai_system_ui.ControlCenter(shell)            # pantalla del Shell (como LibraryScreen)
shell.ai_mode() -> str; shell.set_ai_mode(mode)
```

Señales Qt para cambios de tarea (`taskChanged(task_id)`), deltas de texto (`delta(session_id, text)`) y estado del
personaje.

## 7.1 Contrato de estados para la interfaz (un solo juego, acordado con la sesión de diseño)

La interfaz **no inventa estados**: pinta los del motor. Hay tres capas, cada una calculada a partir de la anterior.

**1 · Tarea** (`ai_task.status`, `19_AI_TASK_MANAGER.md` §3; en minúsculas en el contrato):
`created, planning, needs_input, waiting_approval, queued, running, waiting_external, paused, blocked, completed,
completed_with_warnings, failed, cancelled, rolled_back`.
- `blocked` = la licencia o un permiso no dejan seguir (con motivo y oferta).
- Esperar a otra tarea o a un paso anterior **no** es `blocked`: es `queued` (tarea) o `pending` (paso).

**2 · Paso del plan** (`ai_step.status`): `pending, ready, waiting_approval, running, waiting_external, done,
no_change, skipped, blocked, failed`. Amplía `PENDING/DONE/SKIPPED` de `academy/runner.py:35`.

Agrupación visual (solo para color e icono; el texto muestra el estado exacto):

| Grupo | Estados |
|---|---|
| espera | created, planning, queued, pending, ready, paused |
| en marcha | running |
| te necesita | needs_input, waiting_approval |
| fuera | waiting_external |
| bien | completed, done, no_change, skipped, rolled_back |
| con avisos | completed_with_warnings |
| parado | blocked, failed, cancelled |

**3 · Asistente** (8 estados del ADDENDUM, semánticos y sin relación con ninguna mascota): `idle, listening,
thinking, working, suggesting, waiting_approval, completed, error`. Los calcula el motor con
`assistant_state(conversación, tarea_en_foco) -> AssistantState` (`state`, `since`, `task_id`, `message`, `ttl_s`).
Por prioridad, gana el primero que se cumple:

| Prioridad | Condición | Estado del asistente |
|---|---|---|
| 1 | La tarea en foco pasa a `failed` o `blocked`, o falla el conector (hasta que el usuario lo vea; mínimo 6 s) | `error` |
| 2 | Tarea en foco en `waiting_approval` o `needs_input` | `waiting_approval` (la nube dice cuál: aprobar o responder) |
| 3 | El usuario está escribiendo en la nube | `listening` |
| 4 | `planning`, o esperando la respuesta del modelo o del intérprete de plantillas | `thinking` |
| 5 | `running` o `waiting_external` con un paso en marcha | `working` |
| 6 | Acaba de pasar a `completed`, `completed_with_warnings` o `rolled_back` (`ttl_s` = 2) | `completed` |
| 7 | Hay una sugerencia proactiva pendiente (solo PROACTIVO, D-171) | `suggesting` |
| 8 | Lo demás (`queued`, `paused`, sin tarea) | `idle` |

`tarea_en_foco` es la que el usuario mira en el panel o, si no mira ninguna, la última que cambió. Una tarea en segundo
plano que pide aprobación también pone `waiting_approval`.

**Mascota = recurso intercambiable**, nunca parte del motor. Es un paquete de datos en
`assets/ai/mascotas/<id>/mascota.json` (las del usuario o las de más adelante, en `%APPDATA%\PhootFlow\ia\mascotas`):

```json
{"id": "pula", "name": "Pula", "tagline": "Tu compañero creativo",
 "poses": {"idle": "idle.webp", "working": "working.webp", "speaking": "speaking.webp"},
 "transitions": {"idle>working": "a.webp", "working>idle": "b.webp", "idle>speaking": "c.webp", "speaking>idle": "c.webp#rev"},
 "states": {"idle": "idle", "listening": "idle", "thinking": "working", "working": "working",
            "suggesting": "speaking", "waiting_approval": "speaking", "completed": "speaking", "error": "speaking"},
 "badges": {"listening": "waves", "thinking": "dots", "suggesting": "bulb", "waiting_approval": "hand", "completed": "check", "error": "warn"}}
```

- `states` traduce cada uno de los 8 estados a una **pose** de la mascota. Lo que la pose no expresa lo dice el
  **distintivo** junto a la nube (`badges`), que pinta la interfaz igual para todas las mascotas. `working` no lleva distintivo (la pose ya lo dice); `listening` lleva ondas, como en la guía visual de Pula. Una mascota con más
  poses (p. ej. una propia de `thinking`) solo cambia su `states`. Una pose que falta cae en `idle`.
- Las transiciones se reproducen una vez, al cambiar de pose. Si no hay transición para ese cambio, se corta directo.
- **Pula** (elegida por ahora): 3 poses y 4 transiciones a partir de los 6 clips de `00 - GESTION/Pula/` (sentado y
  jadeando = idle; teclear = working; ladrar = speaking; «transitions to working», «transitioning from working» e
  «idle ↔ speaking»). Los clips son H.264 de 720p a 24 fps, 4 s, **sin alfa** y sobre gris claro. Hay que exportar
  versiones con transparencia (WebP/APNG, < 1 MB por pose) antes de meterlos en `assets/`. Se usan los generados con Gemini (D-170 B); los que lleven la marca visible «Veo»
  se vuelven a generar, no se recortan.
- **DIXI** y **VALLY** (antes MALL-E, D-169): paquetes alternativos con el mismo formato, aún sin vídeos (VALLY, tras la revisión de marcas de D-169).
- Elección en QSettings `ai/mascot` (por defecto `pula`); comportamiento en `ai/assistant` (`hidden`, `on_demand`,
  `proactive` por defecto, D-171 B). `ai/mode` se elige en la bienvenida con `hybrid` recomendado (D-172 C). La mascota y su nube solo aparecen en **HYBRID**. En AUTONOMOUS manda el Control Center.
- «Reducir movimiento» del sistema: solo el primer fotograma de cada pose, sin transiciones.

**Tarjeta de aprobación** (`ApprovalView`, de `ai_approval` + el paso):
`{id, task_id, step_id|null, scope: plan|step|task_trust, action_id|null, env, title, summary, changes: [texto],
files: [rutas del proyecto], reversible: bool (undo != none), external: bool (algo sale del equipo o va a otra
persona), cost_estimate_eur|null, level: execute|confirm, why: texto (por qué pregunta: regla fija, política, coste,
origen no confiable), preview_ref|null, expires}`.
Respuestas: `approve`, `reject` (salta ese paso; la tarea sigue si puede), `change` (con texto, o con parámetros
nuevos que vuelven a validarse), y `cancel_task` aparte. Las que no se responden caducan (`expired`) y la tarea pasa a
`paused`; **nunca** se ejecuta sola. «Recordar» es «Confía en esta tarea» (`scope: task_trust`): vale solo dentro de
la tarea y nunca para las reglas fijas (compartir, enviar, fabricar, borrar, coste, sacar archivos del equipo). No hay
«recordar para la sesión».

**Consumo para la interfaz** (`UsageView`): por tarea `cost_est_eur` (antes, «≈»), `cost_real_eur|null` (después, si
David ha escrito el precio del modelo), `tokens_in`, `tokens_out`, `connector`, `model`; por mes, totales por
proveedor y los topes del usuario. Límites del plan (D-167 A): `tasks_running/limit`, `background allowed`,
`max_steps`. **Las consultas no se cuentan contra el plan**: con BYOK las paga el usuario a su proveedor. Si un día
hay créditos de PhootFlow (D-161), se añadirá `credits` (null hasta entonces).

## 8. Acciones nuevas del registro (Ctrl+K y Academy)

`shell.ai.mode.manual|hybrid|ai`, `shell.ai.assistant.toggle`, `shell.ai.panel`, `shell.ai.control_center`,
`shell.ai.ask` (abre la nube con el foco), `shell.ai.undo_task` (deshacer lo de la IA), `shell.settings.ai` (ya existe
la sección: abrirla). Todas `palette=True`, sin teclas por defecto salvo la del asistente (propuesta).

## 9. Con COLLABORATION y AI TO PRODUCTION

El 19 **no define** contratos de esos sistemas: llama a los suyos.

- COLLABORATION: `collab.policy.decide`, `collab.shares.plan/publish`, `collab.spaces.invite`, `entity_hub.decide`,
  `flow_share` (EXISTING), y los del 16 (`16_COLLABORATION_API_CONTRACTS.md`, PROPOSED).
- AI TO PRODUCTION: `17_AI_TO_PRODUCTION_API_CONTRACTS.md` (PROPOSED) a través de sus acciones `production.*`.

## 10. MCP (más adelante, D-179)

Si se aprueba, `ai_system/mcp_server.py` publicaría `tools.list_for`/`tools.call` como servidor MCP local (stdio), con
las mismas puertas. Nada en la v1.
