"""ACADEMY: ejecutor guiado de recetas, D1 (sin Qt). Diseño en `docs/academy_arquitectura.md` §4.5.

`Runner(receta)` lleva el paso actual y el estado de cada uno (pendiente, hecho, saltado) y de la ejecución
(lista, en curso, en pausa, terminada, cancelada). No toca ningún documento: dice qué hacer, comprueba los derechos
y sabe a dónde llevar al usuario («Llévame»), que hace el panel con el anfitrión (`Shell.switch`, la única puerta).

Qué hace «Llévame» en D1 (`take_me`):
- abre el entorno o workspace del paso (o el de su acción);
- si la acción solo cambia la vista (elegir herramienta, zoom, un panel: `effect` none/view), la lanza;
- si cambia el documento, **no** la lanza: el panel dice qué herramienta y qué teclas usar.

D2, «Hazlo por mí» (`mode`, `apply`): un paso asistido o automático se hace con la función del entorno
(`execute(id) -> bool`, la de `actions.bind.run`). Asistido = el panel pregunta antes; automático = sin pregunta, pero
siempre con un clic del usuario (nada se encadena solo). Lo que cambia el documento necesita el historial del entorno
(`history(env)` → adaptador con `token()`, `rollback(token)`, `describe()`; `actions.bind.history`): sin él, el paso
se pregunta como asistido. Antes del primer cambio se guarda un punto por entorno (`checkpoints`) y
`undo_recipe` vuelve a él (con el propio historial de la vista: Ctrl+Z lo rehace). Si la acción no cambió nada
(p. ej. agrupar sin nada elegido), el paso no se da por hecho. Lo de disco (`disk`) se pregunta siempre y no se
deshace con la receta.

Derechos: el entorno (`environment.<env>.access`), el workspace (`workspace.<id>.access`) y el `grant` de la acción.
Los códigos que el catálogo todavía no define (los `academy.*` propuestos) no se exigen.

Registro: cada ejecución escribe líneas JSON por un `log(entry)` (el almacén las guarda en
`academy\\ejecuciones\\`). Solo ids, tipos y hechos: nunca rutas ni contenido del proyecto.
"""
from __future__ import annotations

import time

import derechos as D
from academy import model as M
from academy import recipe as R
from textos import claro

PENDING, DONE, SKIPPED = "pending", "done", "skipped"
READY, RUNNING, PAUSED, FINISHED, CANCELLED = "ready", "running", "paused", "finished", "cancelled"
SAFE_EFFECTS = ("none", "view")       # lo que «Llévame» puede lanzar sin preguntar
AUTO, CONFIRM = "auto", "confirm"     # cómo se hace un paso con «Hazlo por mí» (`mode`)
_KNOWN_GRANTS = {code for code, _, _ in D.GRANTS}


def _env_grant(env: str) -> str | None:
    if env in D.ENVIRONMENTS:
        return D.env_grant(env)
    if env.startswith("ws:") and len(env) > 3:
        return f"workspace.{env[3:]}.access"
    return None


def _place_name(env: str) -> str:
    if env.startswith("ws:"):
        try:
            import workspaces as W
            w = W.get(env[3:])
            return w.name if w else env
        except Exception:
            return env
    return env.capitalize()


class Runner:
    def __init__(self, recipe: dict, lookup=None, ent=None, app_version: str | None = None, log=None,
                 clock=time.time, offered_by=None, execute=None, history=None):
        """`lookup(id) -> Action | None` (el registro por defecto); `ent`: `entitlements.Entitlements` o None
        (= no se comprueba, como en las pruebas); `log(entry)`; `offered_by(code) -> [productos]`;
        `execute(action_id) -> bool` y `history(env) -> adaptador | None` para «Hazlo por mí» (sin `execute`, no
        se hace nada por el usuario)."""
        if lookup is None:
            import actions as A
            lookup = A.get
        self.recipe = R.clean_recipe(recipe)
        self.lookup = lookup
        self.ent = ent
        self.log = log
        self.clock = clock
        self._offered_by = offered_by
        self.plan = R.plan(self.recipe, lookup)
        self.states = [PENDING] * len(self.plan)
        self.index = 0
        self.status = READY
        self.too_new = bool(app_version) and R.too_new(self.recipe, app_version)
        self.execute = execute
        self.history = history
        self.checkpoints: dict[str, object] = {}     # entorno → punto de su historial antes del primer cambio
        self.applied: list[int] = []                 # pasos hechos por PhootFlow (vuelven a pendientes al deshacer)
        self.armed = False                           # el usuario ya sabe qué documento se va a tocar

    # ---------------------------------------------------------------- lectura
    @property
    def total(self) -> int:
        return len(self.plan)

    def progress(self) -> tuple[int, int]:
        """(pasos resueltos —hechos o saltados—, total)."""
        return sum(s != PENDING for s in self.states), self.total

    def env_of(self, i: int) -> str:
        """Dónde se hace el paso: el suyo, si no el de su acción (salvo las de la ventana)."""
        p = self.plan[i]
        env = p["step"]["env"]
        if not env and p["action"] is not None and p["action"].env != M.SHELL_ENV:
            env = p["action"].env
        return env

    def blocked(self, i: int) -> tuple[str, list[str]]:
        """(por qué no se puede hacer con esta licencia, productos que lo incluyen) o ("", [])."""
        if self.ent is None:
            return "", []
        codes = []
        g = _env_grant(self.env_of(i))
        if g:
            codes.append(g)
        a = self.plan[i]["action"]
        if a is not None and a.grant:
            codes.append(a.grant)
        for code in codes:
            if code in _KNOWN_GRANTS and not self.ent.allowed(code):
                offer = self._offered_by(code) if self._offered_by else []
                what = _place_name(self.env_of(i)) if code == g else (a.name if a else code)
                return f"Tu licencia no incluye {what}.", offer
        return "", []

    def take_me(self, i: int | None = None) -> dict:
        """Qué hace «Llévame» en el paso: {env, run (id de acción que se puede lanzar o None), hint (texto)}."""
        i = self.index if i is None else i
        p = self.plan[i]
        a = p["action"]
        env = self.env_of(i)
        run, hint = None, ""
        if a is not None and a.kind != "gesture":
            if a.effect in SAFE_EFFECTS:
                run = a.id
            else:
                keys = f" ({', '.join(a.keys[:1])})" if a.keys else ""
                hint = f"Usa «{a.name}»{keys}."
        elif a is not None:
            hint = f"{a.name}: {', '.join(a.keys[:1])}." if a.keys else a.name
        elif p["step"]["action"]:
            hint = "La herramienta de este paso no existe en esta versión: sigue el texto."
        return {"env": env, "run": run, "hint": hint}

    def _history(self, env: str):
        return self.history(env) if (self.history is not None and env) else None

    def mode(self, i: int | None = None) -> str | None:
        """«Hazlo por mí»: AUTO (sin pregunta), CONFIRM (se pregunta) o None (lo hace el usuario)."""
        i = self.index if i is None else i
        p = self.plan[i]
        a = p["action"]
        if (self.execute is None or a is None or a.kind == "gesture" or p["kind"] == R.MANUAL
                or self.blocked(i)[0]):
            return None
        if p["kind"] == R.ASSISTED or a.effect not in SAFE_EFFECTS + ("document",):
            return CONFIRM
        if a.effect == "document" and (a.undo != "history" or self._history(self.env_of(i)) is None):
            return CONFIRM                           # sin poder deshacerlo con la receta: se pregunta
        return AUTO

    def changes_document(self, i: int | None = None) -> bool:
        a = self.plan[self.index if i is None else i]["action"]
        return a is not None and a.effect not in SAFE_EFFECTS

    def needs_warning(self, i: int | None = None) -> bool:
        """Antes del primer paso que cambia algo: decir qué documento se va a tocar."""
        return not self.armed and self.changes_document(i)

    def target(self, i: int | None = None) -> str:
        """Qué documento tocaría el paso, según su entorno ("" si no se sabe)."""
        h = self._history(self.env_of(self.index if i is None else i))
        try:
            return h.describe() if h is not None else ""
        except Exception:
            return ""

    def current(self) -> dict | None:
        """Todo lo que el panel enseña del paso actual."""
        if not self.plan:
            return None
        i = self.index
        p = self.plan[i]
        why, offer = self.blocked(i)
        return {"i": i, "n": self.total, "step": p["step"], "kind": p["kind"], "reason": p["reason"],
                "action": p["action"], "state": self.states[i], "blocked": why, "offer": offer,
                "take_me": self.take_me(i), "first": i == 0, "last": i == self.total - 1,
                "mode": self.mode(i)}

    # ---------------------------------------------------------------- cambios
    def _log(self, event: str, i: int | None = None, **kw):
        if self.log is None:
            return
        e = {"t": round(self.clock(), 3), "recipe": self.recipe["id"], "version": self.recipe["version"],
             "event": event}
        if i is not None:
            s = self.plan[i]["step"]
            e.update(step=s["id"], kind=self.plan[i]["kind"], action=s["action"])
        e.update(kw)
        try:
            self.log(e)
        except OSError:
            pass                       # sin poder escribir el registro, la receta sigue

    def start(self) -> dict | None:
        if self.status == READY:
            self.status = RUNNING if self.plan else FINISHED
            self._log("start", steps=self.total)
        return self.current()

    def _advance(self):
        nxt = next((j for j in range(self.index + 1, self.total) if self.states[j] == PENDING), None)
        if nxt is None:
            nxt = next((j for j in range(self.total) if self.states[j] == PENDING), None)
        if nxt is None:
            self.status = FINISHED
            self._log("finish", done=sum(s == DONE for s in self.states), skipped=sum(s == SKIPPED for s in self.states))
        else:
            self.index = nxt

    def _active(self):
        if self.status not in (RUNNING, PAUSED):
            raise RuntimeError(f"la receta no está en curso ({self.status})")
        self.status = RUNNING

    def done(self) -> dict | None:
        """Paso hecho: al siguiente pendiente (o se termina)."""
        self._active()
        self.states[self.index] = DONE
        self._log("done", self.index)
        self._advance()
        return self.current()

    def skip(self) -> dict | None:
        self._active()
        self.states[self.index] = SKIPPED
        self._log("skip", self.index)
        self._advance()
        return self.current()

    def back(self) -> dict | None:
        """Al paso anterior, que vuelve a quedar pendiente."""
        self._active()
        if self.index > 0:
            self.index -= 1
            self.states[self.index] = PENDING
            self._log("back", self.index)
        return self.current()

    def goto(self, i: int) -> dict | None:
        self._active()
        if not 0 <= i < self.total:
            raise IndexError(i)
        self.index = i
        self.states[i] = PENDING
        self._log("goto", i)
        return self.current()

    def took_me(self, ok: bool, ran: str | None = None):
        """El panel avisa de lo que hizo «Llévame» (para el registro)."""
        self._log("take_me", self.index, ok=bool(ok), ran=ran)

    def arm(self):
        """El usuario aceptó el aviso de qué se va a cambiar."""
        self.armed = True
        self._log("arm", self.index)

    def apply(self, confirmed: bool = False) -> tuple[bool, str]:
        """Hace el paso actual por el usuario. (hecho, por qué no). El panel ya ha abierto su entorno."""
        self._active()
        i = self.index
        mode = self.mode(i)
        if mode is None:
            return False, "Este paso lo haces tú."
        if mode == CONFIRM and not confirmed:
            return False, "Falta confirmarlo."
        a = self.plan[i]["action"]
        env = self.env_of(i)
        h = self._history(env) if a.effect == "document" else None
        before = None
        if h is not None:
            before = h.token()
            if before is None:
                return False, f"No hay ningún documento abierto en {_place_name(env)}."
            self.checkpoints.setdefault(env, before)
        try:
            ok = bool(self.execute(a.id))
        except Exception as e:                       # la función del entorno falló: se dice y no se da por hecho
            self._log("fail", i, error=type(e).__name__)
            return False, f"No se pudo hacer «{a.name}»: {claro(e)}"
        if not ok:
            self._log("fail", i, error="unavailable")
            return False, f"«{a.name}» no se puede hacer desde aquí ahora: hazlo tú en {_place_name(env)}."
        if h is not None and h.token() == before:
            self._log("no_change", i)
            return False, f"«{a.name}» no cambió nada: quizá falta elegir algo antes."
        self.states[i] = DONE
        if i not in self.applied:
            self.applied.append(i)
        self._log("apply", i, confirmed=bool(confirmed))
        self._advance()
        return True, ""

    @property
    def can_undo(self) -> bool:
        return bool(self.checkpoints)

    def undo_recipe(self) -> list[tuple[str, bool]]:
        """Vuelve cada entorno tocado al punto de antes del primer cambio. [(entorno, se pudo)]. Los pasos que hizo
        PhootFlow vuelven a pendientes y la receta sigue en el primero de ellos."""
        out = []
        for env, tok in self.checkpoints.items():
            h = self._history(env)
            try:
                ok = bool(h.rollback(tok)) if h is not None else False
            except Exception:
                ok = False
            out.append((env, ok))
        self._log("undo_recipe", ok=all(ok for _, ok in out), envs=[e for e, _ in out])
        if all(ok for _, ok in out):
            self.checkpoints.clear()
            for i in self.applied:
                self.states[i] = PENDING
            if self.applied:
                self.index = min(self.applied)
                if self.status == FINISHED:
                    self.status = RUNNING
            self.applied = []
        return out

    def pause(self):
        if self.status == RUNNING:
            self.status = PAUSED
            self._log("pause", self.index)

    def resume(self) -> dict | None:
        if self.status == PAUSED:
            self.status = RUNNING
            self._log("resume", self.index)
        return self.current()

    def cancel(self):
        if self.status in (READY, RUNNING, PAUSED):
            self.status = CANCELLED
            self._log("cancel", self.index if self.plan else None)
