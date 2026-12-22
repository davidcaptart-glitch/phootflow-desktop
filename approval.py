"""Aprobaciones (sin Qt; `ApprovalView` de 19_AI_API_CONTRACTS.md §7.1). Lo pinta `approval_card.ApprovalCard`; vale para
el AI SYSTEM y para «Hazlo por mí» de Academy (`from_recipe_step`).

- Respuestas: `approve`, `reject` (salta el paso; la tarea sigue si puede), `change` (texto o parámetros nuevos, que se
  vuelven a validar) y `cancel_task`.
- Sin respuesta caduca (`expired`) y la tarea se pausa: **nunca** se ejecuta sola.
- «Confía en esta tarea» (`scope task_trust`) solo vale dentro de la tarea y nunca para las reglas fijas: compartir,
  enviar, fabricar, borrar, coste y sacar archivos del equipo (`can_trust`). No hay «recordar para la sesión»."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

SCOPES = ("plan", "step", "task_trust")
LEVELS = ("execute", "confirm")
ANSWERS = ("approve", "reject", "change", "cancel_task")
FIXED_RULES = ("share", "send", "manufacture", "delete", "cost", "external")   # nunca con «Confía en esta tarea»
EXPIRES_S = 24 * 3600


@dataclass
class ApprovalView:
    id: str
    task_id: str
    title: str
    summary: str = ""
    step_id: str | None = None
    scope: str = "step"
    action_id: str | None = None
    env: str = ""
    changes: list = field(default_factory=list)
    files: list = field(default_factory=list)
    reversible: bool = True
    external: bool = False
    cost_estimate_eur: float | None = None
    level: str = "confirm"
    why: str = ""
    preview_ref: str | None = None
    expires: float = 0.0
    rules: list = field(default_factory=list)       # reglas fijas que tocan (FIXED_RULES)

    @property
    def fixed(self) -> list:
        """Las reglas fijas que tocan este paso (también las que se deducen de los datos)."""
        r = set(self.rules) & set(FIXED_RULES)
        if self.external:
            r.add("external")
        if self.cost_estimate_eur:
            r.add("cost")
        return sorted(r)


def from_dict(d: dict, now: float | None = None) -> ApprovalView:
    """Del JSON del motor, limpiando lo que no vale (scope/level desconocidos → los seguros)."""
    now = time.time() if now is None else now
    cost = d.get("cost_estimate_eur")
    try:
        cost = None if cost is None else float(cost)
    except Exception:
        cost = None
    try:
        expires = float(d.get("expires") or 0) or now + EXPIRES_S
    except Exception:
        expires = now + EXPIRES_S
    return ApprovalView(id=str(d.get("id") or ""), task_id=str(d.get("task_id") or ""),
                        title=str(d.get("title") or ""), summary=str(d.get("summary") or ""),
                        step_id=d.get("step_id"), scope=d.get("scope") if d.get("scope") in SCOPES else "step",
                        action_id=d.get("action_id"), env=str(d.get("env") or ""),
                        changes=[str(x) for x in d.get("changes") or []], files=[str(x) for x in d.get("files") or []],
                        reversible=bool(d.get("reversible", False)), external=bool(d.get("external", False)),
                        cost_estimate_eur=cost, level=d.get("level") if d.get("level") in LEVELS else "confirm",
                        why=str(d.get("why") or ""), preview_ref=d.get("preview_ref"), expires=expires,
                        rules=[r for r in d.get("rules") or [] if r in FIXED_RULES])


def can_trust(v: ApprovalView) -> bool:
    """¿Se puede ofrecer «Confía en esta tarea»? Solo con tarea y sin ninguna regla fija."""
    return bool(v.task_id) and not v.fixed


def expired(v: ApprovalView, now: float | None = None) -> bool:
    return bool(v.expires) and (time.time() if now is None else now) >= v.expires


def response(v: ApprovalView, answer: str, text: str = "", params: dict | None = None, trust: bool = False) -> dict:
    """La respuesta para el motor. `trust` solo cuenta con `approve` y si `can_trust`."""
    if answer not in ANSWERS:
        raise ValueError(answer)
    if expired(v) and answer == "approve":
        raise ValueError("expired")
    r = {"approval_id": v.id, "task_id": v.task_id, "step_id": v.step_id, "answer": answer, "at": time.time()}
    if answer == "change":
        r["text"] = text
        r["params"] = dict(params or {})
    if answer == "approve" and trust and can_trust(v):
        r["scope"] = "task_trust"
    return r


def from_recipe_step(recipe: dict, step: dict, index: int, plan_kind: str = "assisted", why: str = "",
                     action=None) -> ApprovalView:
    """Un paso de una receta de Academy que «Hazlo por mí» tiene que preguntar, como tarjeta de aprobación.
    `action` = la del plan del ejecutor; sin ella se busca en el registro."""
    a = action
    if a is None and step.get("action"):
        from actions import registry as R
        a = R.get(step["action"])
    name = a.name if a is not None else (step.get("text_md") or "Paso")
    effect = getattr(a, "effect", "") if a is not None else ""
    rules = []
    if effect == "destructive":          # no se deshace: regla fija «borrar»
        rules.append("delete")
    undo = getattr(a, "undo", "") if a is not None else ""
    return ApprovalView(id=f"{recipe.get('id', 'receta')}:{index}", task_id=str(recipe.get("id") or ""),
                        title=str(name), summary=str(step.get("text_md") or ""), step_id=str(index),
                        action_id=step.get("action"), env=str(step.get("env") or ""),
                        changes=[f"{k}: {v}" for k, v in (step.get("params") or {}).items()],
                        reversible=undo == "history", level="confirm" if plan_kind != "automated" else "execute",
                        why=why or ("La receta pide confirmarlo" if step.get("confirm") else
                                    "No se puede deshacer con Ctrl+Z" if undo != "history" else
                                    "La receta no está revisada"),
                        expires=time.time() + EXPIRES_S, rules=rules)
