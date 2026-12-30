"""La conversación con la mascota (Qt; D-538): saluda, propone, contesta con `assistant_help` y, si se le dice «Hazlo», lo hace.

No es otra IA ni otro ejecutor: `Hazlo` lleva la receta con `academy.runner.Runner`, el de «Hazlo por mí» de Academy, así que
- lo que escribe en el disco, sale del equipo o no se deshace pregunta con la tarjeta de aprobación de siempre (`approval_card`);
- antes del primer cambio se dice qué se va a cambiar;
- los pasos que solo puede dar la persona se le dicen y se espera;
- «Parar» corta entre un paso y el siguiente, y «Deshacer» vuelve al punto de antes con el historial del módulo.
Si no lo sabe, lo dice; y si está el encargo a la IA (`ai_order_host.offered`), ofrece llevarlo allí, donde se confirma."""
from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QMenu, QWidget

import assistant_help as H
import module_cards as MC
import settings_link as SL
import theme as T

tr = SL.tr
START_MS = 700          # los tres puntos se ven y da tiempo a «Parar»
STEP_MS = 350
READ_S = 5.0            # lo que se queda contándolo antes de volver a sentarse
RING_MS = 4000


def _folded(s: str) -> str:
    return MC.fold((s or "").replace("&", "").split("\n")[0].split("    ")[0]).split("(")[0].strip(" .…:")


class Ring(QWidget):
    """Un marco alrededor de un botón: «está aquí»."""

    def __init__(self, target: QWidget):
        w = target.window()
        super().__init__(w)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setGeometry(QRect(target.mapTo(w, QPoint(0, 0)), target.size()).adjusted(-6, -6, 6, 6))
        self.show()
        self.raise_()
        QTimer.singleShot(RING_MS, self, self.close)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.VIOLET_LIGHT), 3))
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 9, 9)


def find_button(root: QWidget, name: str) -> QWidget | None:
    """El botón a la vista que se llama así, por su texto, su nombre o su ayuda."""
    want, best = _folded(name), None
    for b in root.findChildren(QAbstractButton):
        if b.isVisible() and b.visibleRegion().boundingRect().width() > 6:
            names = [_folded(x) for x in (b.text(), b.accessibleName(), b.toolTip())]
            if want in names:
                return b
            if best is None and any(n and n.startswith(want + " ") for n in names):
                best = b
    return best


def menu_path(root: QWidget, action_id: str, name: str) -> list:
    """Los menús por los que se llega («Objeto», «Alinear»…); [] si no está en ninguno que ya exista."""
    want = _folded(name)
    for m in root.findChildren(QMenu):
        for a in m.actions():
            if a.data() == action_id or (not a.menu() and _folded(a.text().split("\t")[0]) == want):
                path, at = [], m
                while isinstance(at, QMenu) and len(path) < 5:
                    if at.title():
                        path.insert(0, at.title().replace("&", ""))
                    at = at.parentWidget()
                return path + [a.text().split("\t")[0].replace("&", "")] if path else []
    return []


class Chat(QObject):
    def __init__(self, a):
        super().__init__(a)
        self.a, self.shell = a, a.shell
        self.said, self.answer, self.run = "", None, None
        self.after: dict = {}                      # cómo quedó cada documento al terminar: para saber si se ha tocado después
        self._store = None
        self._next = QTimer(self, singleShot=True, timeout=self._step)
        self._rest = QTimer(self, singleShot=True, timeout=self._sit)
        b = a.bubble
        b.sent.connect(self.send)
        b.pressed.connect(self.press)
        b.closed.connect(self.close)

    # ------------------------------------------------------------------ lo que hay alrededor
    @property
    def env(self) -> str:
        return getattr(self.shell, "env", "") or ""

    @property
    def store(self):
        if self._store is None:
            from academy.store import Store
            self._store = Store(self.a.cfg)
        return self._store

    def ent(self):
        f = getattr(self.shell, "_entitlements", None)
        return f() if callable(f) else None

    def doc(self) -> str:
        """Lo que se tiene abierto, como lo llama su historial."""
        import actions.bind as AB
        h = AB.history(self.env)
        try:
            return h.describe() if h is not None and h.token() is not None else ""
        except Exception:
            return ""

    @property
    def busy(self) -> bool:
        return self._next.isActive()

    # ------------------------------------------------------------------ hablar
    def _say(self, text: str, buttons=(), chips=(), ask: str = "", steps: str = "", state: str = "speaking", said: str | None = None) -> None:
        import assistant_ui as AU
        a = self.a
        a.bubble_open = True
        work = state == "working"
        a.bubble.max_h = max(240, a.parentWidget().height() - a.side - a.home[1] - 70)
        a.bubble.say(a.mascot.name if a.mascot else "", text, self.said if said is None else said, steps, buttons, chips, ask, work, AU._reduced(self.shell.s))
        a.bubble.show()
        a.talk(state)
        self._rest.stop()
        if not work:
            self._rest.start(int(1000 * max(READ_S, len(text) / 16)))

    def _sit(self) -> None:
        if not self.busy:
            self.a.talk("idle")

    def open(self) -> None:
        """Se pulsa la mascota: saluda y propone algo para lo que hay abierto. Si estaba a medias, sigue donde estaba."""
        a = self.a
        if a.state.message and a.state.state in ("suggesting", "waiting_approval", "error"):
            a.bubble_open = True
            a.bubble.set_content(a.mascot.name if a.mascot else "", a.state.state, a.state.message)
            a.bubble.show()
            return
        self.said, self.answer = "", None
        if self.run is not None and self.run.status == "running":
            self._turn()
            return
        self._say(H.greeting(self.doc()), chips=H.hints(self.env), ask=tr("Escríbeme aquí…"))
        self.focus()

    def focus(self) -> None:
        self.a.bubble.write.setFocus(Qt.OtherFocusReason)

    def close(self) -> None:
        a = self.a
        a.bubble_open = False
        a.bubble.hide()
        if not self.busy:
            a.talk("idle")
        a._place()

    def send(self, text: str) -> None:
        if self.busy:
            return
        self._drop()
        self.said = text.strip()
        self.answer = H.ask(self.said, self.env, self.store, self.ent())
        self._offer(H.asks(self.said))

    def _offer(self, how: bool = False) -> None:
        a = self.answer
        if not a.knows:
            if a.kind == "maybe":
                self._say(a.text, chips=a.options, buttons=self._ai_button(), ask=tr("O dímelo de otra forma…"))
            else:
                self._say(a.text, buttons=self._ai_button() if a.kind == "none" else (), ask=tr("Escríbeme aquí…"))
            return
        does = self._can_do()
        text, buttons = a.text, []
        if does:
            if how:
                text += " " + tr("Te lo digo, o lo hago yo.")
            else:
                text += " " + self._warning() + tr("¿Lo hago?")
            buttons.append(("do", tr("Hazlo")))
        if a.env or a.guide:
            buttons.append(("show", tr("Enséñame")))
        if a.steps and not how:
            buttons.append(("how", tr("Dime cómo")))
        self._say(text, buttons, ask=tr("O dime otra cosa…"), steps=self._steps() if how else "")

    def _steps(self) -> str:
        s = self.answer.steps
        if s and s[0].endswith(":") and len(s[0]) < 90:                  # el título de la parte de la guía
            return s[0] + "\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(s[1:], 1))
        return "\n".join(f"{i}. {x}" for i, x in enumerate(s, 1)) if len(s) > 1 else "".join(s)

    def _ai_button(self) -> list:
        try:
            import ai_order_host as AOH
            return [("ai", tr("Encargárselo a la IA"))] if AOH.offered(self.shell) is not None else []
        except Exception:
            return []

    def _can_do(self) -> bool:
        """¿Hay algo que pueda hacer? Una guía suelta o una acción que nadie ha enlazado, no."""
        r = self.answer.recipe
        if not r:
            return False
        if self.answer.kind == "action" and self.answer.env in ("", "shell", self.env):
            import actions.bind as AB
            return AB.handler(self.answer.action) is not None
        return any(s.get("action") for s in r["steps"])

    def _warning(self) -> str:
        """Qué se va a cambiar, dicho antes de tocarlo."""
        run = self._runner()
        if run.changes_document() and run.env_of(0) == self.env and self.doc():
            return tr("Cambiará {what}.").format(what=self.doc()) + " "
        return ""

    # ------------------------------------------------------------------ los botones
    def press(self, key: str) -> None:
        {"do": self.do, "how": self.how, "show": self.show_me, "stop": self.stop, "ok": self.ok, "undo": self.undo, "undo_all": lambda: self.undo(True),
         "done": self.done, "go": self.go_on, "drop": self.stop, "ai": self.to_ai, "guide": self.open_guide}[key]()

    def how(self) -> None:
        self._offer(True)

    def ok(self) -> None:
        self._drop()
        self.said = ""
        self.close()

    def to_ai(self) -> None:
        """Al encargo a la IA de siempre, con lo escrito puesto: allí se elige el nivel y se confirma. Aquí no se manda nada."""
        import shell_welcome_host as WH
        text = self.said
        self.close()
        WH.show(self.shell, order=True)
        import ai_order_ui as OU
        for box in self.shell.welcome.findChildren(OU.OrderBox):
            box.edit.setPlainText(text)
            box.edit.setFocus()
            break

    def open_guide(self) -> None:
        if self.answer.guide and hasattr(self.shell, "open_academy"):
            self.shell.open_academy().open_tutorial(self.answer.guide)

    def _enter(self, env: str) -> bool:
        if not env or env in ("shell", self.env):
            return True
        return bool(getattr(self.shell, "switch", lambda _e: False)(env))

    def show_me(self) -> None:
        """Lleva al sitio y lo señala. Con pasos que seguir, la receta guiada o la guía de Academy."""
        a = self.answer
        if a.kind == "guide":
            self.open_guide()
            return
        if a.kind == "recipe" and a.recipe.get("id") and hasattr(self.shell, "run_recipe"):
            self.close()
            self.shell.run_recipe(a.recipe["id"])
            return
        place = MC.cards().get(a.env, {}).get("name") or a.env
        if not self._enter(a.env):
            self._say(tr("No he podido abrir {place}.").format(place=place), ask=tr("Escríbeme aquí…"))
            return
        if a.kind == "module":
            self._say(tr("Ya estás en {place}. ¿Qué hacemos?").format(place=place), chips=H.hints(a.env), ask=tr("Escríbeme aquí…"))
            return
        from actions import registry as R
        act = R.get(a.action)
        root = self.shell.window()
        b, path = find_button(root, act.name), menu_path(root, act.id, act.name)
        if act.kind == "tool":
            import actions.bind as AB
            AB.run(act.id)                                       # elegir una herramienta no cambia nada
        if b is not None:
            Ring(b)
            text = tr("Es este botón: te lo he marcado.")
        elif path:
            text = tr("Está en {path}.").format(path=" › ".join(path))
        else:
            text = tr("No está a la vista, pero llegas así:")
        self._say(text, [("do", tr("Hazlo"))] if self._can_do() else [], ask=tr("O dime otra cosa…"), steps="" if b is not None or path else self._steps())

    # ------------------------------------------------------------------ hacerlo
    def _runner(self):
        import actions.bind as AB
        import entitlements as EN
        from academy.runner import Runner
        r = self.answer.recipe
        log = self.store.run_logger(r["id"]) if self.answer.kind == "recipe" and r.get("id") else None
        return Runner(r, ent=self.ent(), log=log, offered_by=EN.offered_by, execute=lambda aid: AB.run(aid), history=AB.history)

    def do(self) -> None:
        warned = self._warning() != ""                          # ya se ha dicho qué va a cambiar
        self.run = self._runner()
        self.run.start()
        if warned and not H.asks(self.said):
            self.run.arm()
        self._work()

    def _work(self) -> None:
        self._say(tr("Estoy en ello…"), [("stop", tr("Parar"))], state="working")
        self._next.start(START_MS if not self.run.applied else STEP_MS)

    def _step(self) -> None:
        """Un paso. Lo que hay que preguntar se pregunta; lo que tiene que hacer la persona, se le dice."""
        from academy import runner as RN
        run = self.run
        if run is None:
            return
        if run.status == RN.FINISHED:
            self._finished()
            return
        c = run.current()
        if c["blocked"]:
            self._halt(c["blocked"])
            return
        env = run.env_of(c["i"])
        if not self._enter(env):
            self._halt(tr("No he podido abrir {place}.").format(place=RN._place_name(env)))
            return
        if c["mode"] is None:
            self._turn()
            return
        if run.needs_warning():
            what = run.target() or tr("lo que tengas abierto en {place}").format(place=RN._place_name(env))
            h = run._history(env)
            if h is not None and h.token() is None:
                self._halt(tr("Primero abre algo en {place} y me lo vuelves a decir.").format(place=RN._place_name(env)))
                return
            self._say(tr("Voy a cambiar {what}. ¿Sigo?").format(what=what), [("go", tr("Sigue")), ("drop", tr("Mejor no"))])
            return
        sure = False
        if c["mode"] == RN.CONFIRM:
            got = self._approve(c, env)
            if got == "reject":
                run.skip()
                self._work()
                return
            if got != "approve":
                self._halt(tr("Vale, no lo hago."))
                return
            sure = True
        ok, why = run.apply(sure)
        if not ok:
            self._halt(why)
        elif run.status == RN.FINISHED:
            self._finished()
        else:
            self._work()

    def _approve(self, c: dict, env: str) -> str:
        import actions.bind as AB
        import approval as AP
        import approval_card as AC
        view = AP.from_recipe_step(self.run.recipe, c["step"], c["i"], c["kind"], why=c.get("reason") or "", action=c["action"])
        view.reversible = c["action"].effect in ("none", "view") or (c["action"].effect == "document" and AB.history(env) is not None)
        return (AC.ask(self.shell, view, allow_change=False) or {}).get("answer") or ""

    def _turn(self) -> None:
        """Le toca a la persona."""
        c = self.run.current()
        a = c["action"]
        self._say(tr("Ahora te toca a ti (paso {i} de {n}):").format(i=c["i"] + 1, n=c["n"]), [("done", tr("Hecho")), ("drop", tr("Parar"))],
                  steps=H.plain(c["step"]["text_md"]) or (a.name if a is not None else ""))

    def done(self) -> None:
        self.run.done()
        self._work()

    def go_on(self) -> None:
        self.run.arm()
        self._work()

    def _marks(self) -> dict:
        import actions.bind as AB
        return {e: AB.history(e).token() for e in self.run.checkpoints if AB.history(e) is not None}

    def _finished(self) -> None:
        self.after = self._marks()
        r = self.run.recipe
        what = (r.get("result") or r["name"]).rstrip(".")
        undo = [("undo", tr("Deshacer"))] if self.run.can_undo else []
        self._say(tr("Hecho: {what}.").format(what=what), [("ok", tr("Vale"))] + undo, ask=tr("¿Algo más?"), said="", state="completed")

    def _halt(self, why: str) -> None:
        """No sigue: dice por qué, y lo ya hecho se puede deshacer."""
        self._next.stop()
        self.run.cancel()
        self.after = self._marks()
        undo = [("undo", tr("Deshacer lo hecho"))] if self.run.can_undo else []
        show = [("show", tr("Enséñame"))] if self.answer is not None and self.answer.env and not undo else []
        self._say(why, undo or show, ask=tr("O dime otra cosa…"))

    def stop(self) -> None:
        self._halt(tr("Parado. No sigo."))

    def undo(self, sure: bool = False) -> None:
        """Vuelve a como estaba. Si se ha seguido trabajando encima, se pregunta: eso también se perdería."""
        if self.run is None or not self.run.can_undo:
            return
        if not sure and self._marks() != self.after:
            self._say(tr("Has cambiado cosas después. Si lo deshago, también se van (Ctrl+Z las recupera)."),
                      [("undo_all", tr("Deshacer todo")), ("ok", tr("Dejarlo"))])
            return
        bad = [e for e, ok in self.run.undo_recipe() if not ok]
        self._drop()
        self._say(tr("No he podido: ese documento ya no está abierto.") if bad else tr("Deshecho: está como antes."), ask=tr("¿Probamos otra cosa?"), said="")

    def _drop(self) -> None:
        self._next.stop()
        if self.run is not None:
            self.run.cancel()
        self.run = None
