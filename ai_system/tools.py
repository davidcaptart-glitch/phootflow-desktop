"""Motor de herramientas de la IA (sin Qt): `ToolEngine.call` (`docs/ai_system/19_AI_TOOL_ACTION_ENGINE.md` §4).

Una herramienta es una acción del registro común con `ai=True` (D-164: lista de permitidas). Nada de lo que no la
lleva se ejecuta, y lo de «nunca» (`Action.never`) tampoco aunque la lleve. Cada llamada pasa por los mismos pasos:

1. existe, es `ai=True` y no es de «nunca»;
2. parámetros contra el esquema común (`actions.params`);
3. puerta de la licencia: la del `Runner` de Academy (`blocked`), la misma que usa «Hazlo por mí»;
4. política de COLLABORATION si se da (`collab(action, task) -> (ok, motivo)`);
5. nivel: CONSULT (no se ejecuta), EXECUTE o CONFIRM (espera un sí del usuario en la tarjeta común de
   `approval.py`; lo que diga un agente o el modelo nunca cuenta como aprobación);
6. punto de control: `token()` del historial del entorno, como `Runner.apply`;
7. ejecutar en el hilo de la interfaz (quien llama tiene que estar en él: las funciones de las vistas tocan Qt);
8. resultado: si el documento no cambió, «no_change» (no cuenta como hecho);
9. auditoría: solo ids y hechos (la acción, el código, el nivel, las claves de los parámetros y su huella); nunca
   el contenido.

«Deshacer lo de la IA» (`undo`) vuelve cada entorno tocado al punto de antes del primer cambio, con el mismo
`Runner.undo_recipe`.

Ejecuta con `actions.bind.call` (fase 0.2): los parámetros se comprueban aquí y otra vez allí, con el mismo
esquema; la vista los recibe con nombre y lo que devuelve va en `ToolResult.value`.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import time
from dataclasses import asdict, dataclass, field

import approval as AP
from academy import recipe as RC
from academy import runner as RU
from actions import params as P

ORIGINS = ("user", "voice", "model", "template", "agent", "untrusted")
MODES = ("manual", "hybrid", "autonomous")
CONSULT, EXECUTE, CONFIRM, NEVER = "consult", "execute", "confirm", "never"

# Lo que devuelve `call` (`ToolResult.code`)
DONE = "done"                     # hecho y el documento cambió (o era de solo ver)
NO_CHANGE = "no_change"           # se ejecutó y no cambió nada: no cuenta como hecho
CONSULT_ONLY = "consult_only"     # en este modo o con este origen la IA solo puede explicar
UNKNOWN = "tool_unknown"
NOT_AI = "not_ai"
NEVER_CODE = "never"
INVALID = "invalid_params"
BLOCKED = "blocked"               # la licencia no lo incluye
DENIED = "denied"                 # política de COLLABORATION
NEEDS_APPROVAL = "needs_approval"
REJECTED = "approval_rejected"    # la aprobación dada no vale (otra acción, caducada, usada, de un agente…)
NO_DOCUMENT = "no_document"
UNAVAILABLE = "unavailable"       # la vista no tiene la función enlazada ahora
FAILED = "failed"

APPROVERS = ("user",)             # quién puede aprobar: solo la persona, en PhootFlow (D-225)
VIAS = ("click", "voice")


@dataclass
class ToolResult:
    ok: bool
    code: str
    message: str = ""
    tool: str = ""
    env: str = ""
    level: str = ""
    changed: bool = False
    approval_id: str = ""
    approval: dict | None = None      # la ApprovalView en dict, para `approval_card.ask(…, AP.from_dict(…))`
    offer: list = field(default_factory=list)
    value: object = None                 # lo que devolvió la función de la vista (None casi siempre)


@dataclass
class ToolTask:
    """Una tarea de la IA: su modo, de dónde viene la petición y los puntos de control para deshacerla."""
    id: str
    mode: str = "hybrid"
    origin: str = "user"
    trusted: bool = False                         # «Confía en esta tarea» (approval.can_trust; nunca reglas fijas)
    checkpoints: dict = field(default_factory=dict)
    calls: int = 0


def params_hash(params: dict | None) -> str:
    """Huella de los parámetros (para la auditoría y para atar una aprobación a lo que se aprobó)."""
    raw = json.dumps(params or {}, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def default_level(action, task: ToolTask) -> str:
    """El nivel de una llamada: `ai_system.levels` con la política por defecto."""
    from ai_system import levels as L
    return L.decide(action, task.mode, task.origin, L.DEFAULT_POLICY, task.trusted).level


class ToolEngine:
    def __init__(self, lookup=None, ent=None, execute=None, history=None, level_of=None, audit=None,
                 offered_by=None, collab=None, clock=time.time):
        """`lookup(id) -> Action | None` (el registro); `ent`: `entitlements.Entitlements` o None (= no se comprueba,
        como en las pruebas); `execute(action_id, params) -> bool` (por defecto `actions.bind.call`); `history(env)`
        (por defecto `actions.bind.history`); `level_of(action, task) -> nivel`; `audit(evento, datos)`;
        `offered_by(code) -> [productos]`; `collab(action, task) -> (ok, motivo)`."""
        if lookup is None:
            import actions as A
            lookup = A.get
        self.lookup = lookup
        self.ent = ent
        self._execute = execute
        self._history = history
        self.level_of = level_of or default_level
        self.audit = audit
        self.offered_by = offered_by
        self.collab = collab
        self.clock = clock
        self._ids = itertools.count(1)
        self.pending: dict[str, dict] = {}        # aprobaciones pedidas: id → {task, tool, phash, view, answer…}
        self.tasks: dict[str, ToolTask] = {}

    # ------------------------------------------------------------------ lo de fuera
    def execute(self, action_id: str, params: dict) -> bool:
        if self._execute is not None:
            r = self._execute(action_id, params)
            if hasattr(r, "ok"):                         # un `bind.Result` (p. ej. el documento de un encargo)
                self._value = getattr(r, "value", None)
                return bool(r.ok)
            return bool(r)
        from actions import bind as AB                 # Qt: solo cuando de verdad se ejecuta
        r = AB.call(action_id, params)
        self._value = r.value
        return r.ok

    def history(self, env: str):
        if self._history is not None:
            return self._history(env)
        from actions import bind as AB
        return AB.history(env)

    def _audit(self, event: str, task: ToolTask | None, **data) -> None:
        if self.audit is None:
            return
        data = {"task": task.id if task else "", **data}
        try:
            self.audit(event, data)
        except Exception:                              # noqa: BLE001 — la auditoría nunca rompe la acción
            pass

    # ------------------------------------------------------------------ tareas
    def task(self, mode: str = "hybrid", origin: str = "user", task_id: str | None = None) -> ToolTask:
        if mode not in MODES:
            raise ValueError(f"modo desconocido: {mode!r}")
        if origin not in ORIGINS:
            raise ValueError(f"origen desconocido: {origin!r}")
        t = ToolTask(id=task_id or f"t{int(self.clock() * 1000):x}{next(self._ids)}", mode=mode, origin=origin)
        self.tasks[t.id] = t
        self._audit("task", t, mode=mode, origin=origin)
        return t

    def _runner(self, action, params: dict, log: list) -> RU.Runner:
        """Un `Runner` de un paso: su puerta de licencia, su punto de control y su «no cambió nada»."""
        step = RC.new_step(RC.AUTOMATED, id="ia", env=action.env if action.env != "shell" else "", action=action.id)
        rec = RC.new_recipe("IA", id="ia-tool", origin="propia", reviewed=True, steps=[step])
        r = RU.Runner(rec, lookup=self.lookup, ent=self.ent, log=log.append, clock=self.clock,
                      offered_by=self.offered_by, execute=lambda aid: self.execute(aid, params),
                      history=self.history)
        r.start()
        r.arm()
        return r

    # ------------------------------------------------------------------ lo que ve el modelo
    def tools(self, envs=None, task: ToolTask | None = None) -> list[dict]:
        """Las herramientas que esta tarea puede usar: `ai=True`, no de «nunca», con licencia, de los entornos
        dados (y las del Shell). Cada una con id, nombre, descripción, esquema JSON de los parámetros y nivel."""
        import actions as A
        out = []
        for a in A.actions():
            if not a.ai or a.never or (envs is not None and a.env not in envs and a.env != "shell"):
                continue
            log: list = []
            if self._runner(a, {}, log).blocked(0)[0]:
                continue
            out.append({"id": a.id, "env": a.env, "name": a.name, "description": a.ai_doc or a.name,
                        "parameters": P.json_schema(a.params or {}),
                        "level": self.level_of(a, task) if task is not None else a.approval_level})
        return out

    # ------------------------------------------------------------------ llamar
    def call(self, task: ToolTask, tool_id: str, params: dict | None = None, approval_id: str = "") -> ToolResult:
        params = dict(params or {})
        phash = params_hash(params)
        task.calls += 1
        a = self.lookup(tool_id)

        def out(ok, code, message="", **kw) -> ToolResult:
            r = ToolResult(ok, code, message, tool=tool_id, env=a.env if a is not None else "", **kw)
            self._audit("tool", task, tool=tool_id, code=code, level=r.level, origin=task.origin,
                        params=sorted(params), phash=phash, approval=approval_id or r.approval_id)
            return r

        if a is None:
            return out(False, UNKNOWN, f"No hay ninguna herramienta «{tool_id}».")
        if a.never:
            return out(False, NEVER_CODE, f"«{a.name}» no la puede hacer la IA: hazlo tú.")
        if not a.ai:
            return out(False, NOT_AI, f"«{a.name}» no está abierta a la IA.")
        bad = P.check(a.params or {}, params)
        if bad:
            return out(False, INVALID, "; ".join(bad))
        log: list = []
        run = self._runner(a, params, log)
        why, offer = run.blocked(0)
        if why:
            return out(False, BLOCKED, why, offer=offer)
        if self.collab is not None:
            ok, reason = self.collab(a, task)
            if not ok:
                return out(False, DENIED, reason or "No tienes permiso para esto en lo compartido.")
        level = self.level_of(a, task)
        if level == NEVER:
            return out(False, NEVER_CODE, f"«{a.name}» no la puede hacer la IA: hazlo tú.", level=level)
        if level == CONSULT:
            return out(False, CONSULT_ONLY, f"Aquí solo puedo explicarte cómo: «{a.name}».", level=level)
        if level == CONFIRM:
            if not approval_id:
                return self._ask(task, a, params, phash, out)
            why = self._use_approval(approval_id, task, a, phash)
            if why:
                return out(False, REJECTED, why, level=level, approval_id=approval_id)
        return self._run(task, a, run, log, level, out)

    def _run(self, task, a, run, log, level, out) -> ToolResult:
        self._value = None
        ok, why = run.apply(confirmed=True)
        for env, tok in run.checkpoints.items():
            task.checkpoints.setdefault(env, tok)
        if ok:
            return out(True, DONE, "", level=level, changed=a.effect not in RU.SAFE_EFFECTS, value=self._value)
        last = log[-1] if log else {}
        if last.get("event") == "no_change":
            return out(False, NO_CHANGE, why, level=level)
        if last.get("event") == "fail":
            code = UNAVAILABLE if last.get("error") == "unavailable" else FAILED
            return out(False, code, why, level=level)
        if why.startswith("No hay ningún documento"):
            return out(False, NO_DOCUMENT, why, level=level)
        return out(False, FAILED, why, level=level)

    # ------------------------------------------------------------------ aprobaciones
    def _ask(self, task, a, params, phash, out) -> ToolResult:
        aid = f"{task.id}:{next(self._ids)}"
        view = AP.ApprovalView(
            id=aid, task_id=task.id, title=a.name, summary=a.ai_doc, step_id=str(task.calls), action_id=a.id,
            env=a.env, changes=[f"{k}: {v}" for k, v in params.items()], reversible=a.undo == "history",
            external=a.external, level=CONFIRM, why=_why(a), expires=self.clock() + AP.EXPIRES_S,
            rules=list(a.fixed_rules))
        self.pending[aid] = {"task": task.id, "tool": a.id, "phash": phash, "view": view, "answer": None,
                             "by": "", "via": "", "used": False}
        self._audit("approval_asked", task, tool=a.id, approval=aid, rules=list(a.fixed_rules), phash=phash,
                    expires=view.expires)
        return out(False, NEEDS_APPROVAL, f"«{a.name}» necesita tu visto bueno.", level=CONFIRM,
                   approval_id=aid, approval=asdict(view))

    def answer(self, response: dict, by: str = "user", via: str = "click", handsfree: bool = False) -> tuple[bool, str]:
        """Apunta la respuesta de la tarjeta (`approval.response`). Solo cuenta la de la persona en PhootFlow
        (`by="user"`): la de un agente o del modelo se rechaza (D-225). De viva voz solo vale sin reglas fijas y
        nunca en manos libres (D-236)."""
        aid = str(response.get("approval_id") or "")
        p = self.pending.get(aid)
        if p is None:
            return False, "No hay ninguna aprobación pendiente con ese número."
        if by not in APPROVERS:
            self._audit("approval_refused", None, approval=aid, by=by, why="not_user")
            return False, "Solo tú puedes aprobarlo, en PhootFlow: lo que diga un agente no cuenta."
        if via not in VIAS:
            return False, "Forma de aprobar desconocida."
        if via == "voice" and (handsfree or p["view"].fixed):
            self._audit("approval_refused", None, approval=aid, by=by, why="voice")
            return False, "Esto se aprueba con un clic." if p["view"].fixed else "En manos libres se aprueba con un clic."
        if AP.expired(p["view"], self.clock()):
            return False, "La aprobación ha caducado."
        p.update(answer=response.get("answer"), by=by, via=via)
        if p["answer"] == "approve" and response.get("scope") == "task_trust" and AP.can_trust(p["view"]):
            t = self.tasks.get(p["task"])
            if t is not None:
                t.trusted = True                  # «Confía en esta tarea»: solo esta tarea, nunca las reglas fijas
        self._audit("approval_answer", None, approval=aid, answer=p["answer"], by=by, via=via, tool=p["tool"])
        return True, ""

    def _use_approval(self, aid: str, task: ToolTask, a, phash: str) -> str:
        p = self.pending.get(aid)
        if p is None:
            return "No hay ninguna aprobación con ese número."
        if p["task"] != task.id or p["tool"] != a.id or p["phash"] != phash:
            return "La aprobación era para otra cosa."
        if p["used"]:
            return "Esa aprobación ya se usó."
        if p["answer"] != "approve":
            return "No está aprobado." if p["answer"] is None else "Lo rechazaste."
        if AP.expired(p["view"], self.clock()):
            return "La aprobación ha caducado."
        p["used"] = True
        return ""

    # ------------------------------------------------------------------ deshacer
    def undo(self, task: ToolTask) -> list[tuple[str, bool]]:
        """«Deshacer lo de la IA»: cada entorno tocado vuelve al punto de antes del primer cambio."""
        r = RU.Runner(RC.new_recipe("IA", id="ia-undo"), lookup=self.lookup, history=self.history, clock=self.clock)
        r.checkpoints = dict(task.checkpoints)
        res = r.undo_recipe()
        if res and all(ok for _, ok in res):
            task.checkpoints.clear()
        self._audit("undo", task, envs=[e for e, _ in res], ok=all(ok for _, ok in res))
        return res


def _why(a) -> str:
    if a.fixed_rules:
        return "Es de las que siempre se preguntan: " + ", ".join(a.fixed_rules)
    if a.effect == "disk":
        return "Escribe en el disco"
    if a.effect == "destructive":
        return "No se puede deshacer"
    if a.effect == "document" and a.undo != "history":
        return "No se deshace con Ctrl+Z"
    return "Lo pide el modo de la IA"
