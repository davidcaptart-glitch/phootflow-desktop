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
