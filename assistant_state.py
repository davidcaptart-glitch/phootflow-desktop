"""Estado del asistente (sin Qt; 19_AI_API_CONTRACTS.md §7.1, tabla de prioridades).

`assistant_state(ctx, now)` calcula el estado de los 8 a partir de lo que pasa (la tarea en foco, si el usuario escribe,
si hay una sugerencia pendiente). Por prioridad gana el primero que se cumple:
error > waiting_approval > listening > thinking > working > completed > suggesting > idle.

- `error` dura como mínimo `ERROR_MIN_S` y hasta que el usuario lo ve (`error_seen`).
- `completed` dura `COMPLETED_TTL_S` y vuelve a idle.
- `suggesting` solo en Proactivo (lo decide quien llama: `suggestion` vacío si no toca).

Mientras no hay motor de IA, `Simulator` recorre los estados con mensajes de ejemplo para probar la mascota, la nube
y los distintivos («Asistente: probar los estados» en Ctrl+K)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

STATES = ("idle", "listening", "thinking", "working", "suggesting", "waiting_approval", "completed", "error")
ERROR_MIN_S = 6.0
COMPLETED_TTL_S = 2.0

ERROR_TASK = {"failed", "blocked"}
ASK_TASK = {"waiting_approval", "needs_input"}
THINK_TASK = {"planning"}
WORK_TASK = {"running", "waiting_external"}
DONE_TASK = {"completed", "completed_with_warnings", "rolled_back"}


@dataclass
class Context:
    """Lo que el motor sabe ahora. Las marcas de tiempo son de `time.time()`."""
    task_state: str = ""            # estado de la tarea en foco (14 del contrato) o ""
    task_id: str = ""
    task_since: float = 0.0         # cuándo cambió a ese estado
    connector_error: bool = False
    error_seen: bool = False        # el usuario ya vio el error
    typing: bool = False            # escribe en la nube
    waiting_model: bool = False     # esperando la respuesta del modelo o de las plantillas
    step_running: bool = True       # con waiting_external: hay un paso en marcha
    suggestion: str = ""            # texto de la sugerencia proactiva pendiente
    message: str = ""


@dataclass
class AssistantState:
    state: str
    since: float
    task_id: str = ""
    message: str = ""
    ttl_s: float = 0.0
    extra: dict = field(default_factory=dict)


def assistant_state(ctx: Context, now: float | None = None) -> AssistantState:
    now = time.time() if now is None else now
    ts, since = ctx.task_state, ctx.task_since or now
    if ts in ERROR_TASK or ctx.connector_error:
        if not ctx.error_seen or now - since < ERROR_MIN_S:
            return AssistantState("error", since, ctx.task_id, ctx.message, ERROR_MIN_S)
    if ts in ASK_TASK:
        return AssistantState("waiting_approval", since, ctx.task_id, ctx.message,
                              extra={"ask": "answer" if ts == "needs_input" else "approve"})
    if ctx.typing:
        return AssistantState("listening", now, ctx.task_id)
    if ts in THINK_TASK or ctx.waiting_model:
        return AssistantState("thinking", since, ctx.task_id, ctx.message)
    if ts == "running" or (ts == "waiting_external" and ctx.step_running):
        return AssistantState("working", since, ctx.task_id, ctx.message)
    if ts in DONE_TASK and now - since < COMPLETED_TTL_S:
        return AssistantState("completed", since, ctx.task_id, ctx.message, COMPLETED_TTL_S)
    if ctx.suggestion:
        return AssistantState("suggesting", now, "", ctx.suggestion)
    return AssistantState("idle", now)


# Recorrido de prueba: (segundos, contexto, texto de la nube).
DEMO = (
    (2.5, Context(), "Hola, soy tu asistente. Aquí verás lo que hago."),
    (2.0, Context(typing=True), "Te escucho…"),
    (2.5, Context(task_state="planning", task_id="demo"), "Pensando cómo hacerlo…"),
    (3.0, Context(task_state="running", task_id="demo"), "Aplicando el estilo a 24 fotos…"),
    (3.5, Context(task_state="waiting_approval", task_id="demo"),
     "Quiero mover 3 fotos a Descartadas. ¿Te parece bien?"),
    (2.0, Context(task_state="completed", task_id="demo"), "Hecho. Puedes deshacerlo con Ctrl+Z."),
    (3.5, Context(suggestion="Hay 6 fotos con los ojos cerrados. ¿Las marco para revisar?"), ""),
    (3.0, Context(task_state="failed", task_id="demo"), "No he podido abrir la carpeta: ya no está."),
    (1.5, Context(), ""),
)


class Simulator:
    """Recorre `DEMO` con un reloj; `state(now)` da el estado de ese momento (None al acabar)."""

    def __init__(self, start: float | None = None, demo=DEMO):
        self.start = time.time() if start is None else start
        self.demo = demo

    def total(self) -> float:
        return sum(d for d, _c, _t in self.demo)

    def state(self, now: float | None = None) -> AssistantState | None:
        now = time.time() if now is None else now
        t = now - self.start
        acc = 0.0
        for dur, ctx, text in self.demo:
            if t < acc + dur:
                c = Context(**{**ctx.__dict__, "task_since": self.start + acc, "message": text or ctx.message})
                return assistant_state(c, now)
            acc += dur
        return None
