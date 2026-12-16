"""ACADEMY: panel flotante del ejecutor de recetas (D1). Estilo de `docs/estilo_comun.md`.

`RunnerPanel(store, receta, host)` es una ventana de herramienta pegada al lado derecho del Shell: el proyecto
sigue delante y el usuario trabaja mientras lee. Enseña el paso actual (texto, tipo, por qué se rebajó, derechos),
«Llévame» (abre el entorno con `host.switch` —la puerta de la licencia— y, si la acción solo cambia la vista, la
lanza con `actions.bind.run`), Atrás, Saltar y Hecho; abajo, todos los pasos para saltar a cualquiera. Cerrar con la
receta a medias la cancela (queda en el registro). No cambia el documento: eso es D2.
"""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar, QPushButton,
                               QTextBrowser, QVBoxLayout, QWidget)

import icons as I
from academy import recipe as R
from academy import runner as RN
from academy.ui.common import token_palette

KIND_NAMES = {R.MANUAL: "Manual", R.ASSISTED: "Asistido", R.AUTOMATED: "Automático"}
STATE_ICON = {RN.PENDING: "info", RN.DONE: "check", RN.SKIPPED: "minus"}


def _plain(md: str) -> str:
    """Una línea de Markdown sin marcas, para la lista de pasos."""
    md = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", md)
    return re.sub(r"[*_`#>]+", "", md).strip()


def _place(env: str) -> str:
    from academy.ui.builder import env_label
    return env_label(env)


class RunnerPanel(QDialog):
    def __init__(self, store, recipe: dict, host=None, parent=None, ent=None, app_version: str | None = None):
        super().__init__(parent, Qt.Tool)       # diálogo (lo pinta el tema) y no modal: se trabaja con él abierto
        self.setModal(False)
        self.store, self.host = store, host
        if ent is None and host is not None and hasattr(host, "_entitlements"):
            ent = host._entitlements()
        log = store.run_logger(recipe["id"]) if recipe.get("id") else None
        import entitlements as EN
        self.run = RN.Runner(recipe, ent=ent, log=log, app_version=app_version, offered_by=EN.offered_by)
        self.setWindowTitle("Academy · " + (recipe.get("name") or "Receta"))
        self.resize(380, 620)

        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        self.title = QLabel(self.run.recipe["name"] or "Receta")
        self.title.setObjectName("h1")
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.meta = QLabel()
        self.meta.setObjectName("meta")
        v.addWidget(self.meta)
        self.bar = QProgressBar()
        self.bar.setRange(0, max(1, self.run.total))
        v.addWidget(self.bar)
        if self.run.too_new:
            lab = QLabel("Esta receta es de una versión más nueva de PhootFlow: algún paso puede no estar.")
            lab.setObjectName("muted")
            lab.setWordWrap(True)
            v.addWidget(lab)

        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QVBoxLayout(self.banner)
        bl.setContentsMargins(10, 8, 10, 8)
        self.banner_lab = QLabel()
        self.banner_lab.setWordWrap(True)
        bl.addWidget(self.banner_lab)
        v.addWidget(self.banner)

        self.text = QTextBrowser()
        self.text.setOpenLinks(False)
        token_palette(self.text)
        v.addWidget(self.text, 1)
        self.hint = QLabel()
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)
        self.why = QLabel()
        self.why.setObjectName("faint")
        self.why.setWordWrap(True)
        v.addWidget(self.why)

        row = QHBoxLayout()
        self.b_take = QPushButton("  Llévame")
        self.b_take.setIcon(I.icon("open", 16))
        self.b_take.setObjectName("ghost")
        self.b_take.clicked.connect(self.take_me)
        self.b_back = QPushButton("Atrás")
        self.b_back.setObjectName("ghost")
        self.b_back.clicked.connect(lambda: self._do(self.run.back))
        self.b_skip = QPushButton("Saltar")
        self.b_skip.setObjectName("ghost")
        self.b_skip.clicked.connect(lambda: self._do(self.run.skip))
        row.addWidget(self.b_take)
        row.addStretch(1)
        row.addWidget(self.b_back)
        row.addWidget(self.b_skip)
        v.addLayout(row)
        self.b_done = QPushButton("Hecho, siguiente")
        self.b_done.setObjectName("primary")
        self.b_done.clicked.connect(self._done_or_close)
        v.addWidget(self.b_done)

        t = QLabel("PASOS")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.steps = QListWidget()
        self.steps.setMaximumHeight(150)
        self.steps.setWordWrap(True)
        self.steps.itemClicked.connect(lambda it: self._do(lambda: self.run.goto(self.steps.row(it))))
        v.addWidget(self.steps)

        self.run.start()
        self.refresh()

    # ---------------------------------------------------------------- acciones
    def _do(self, fn):
        if self.run.status in (RN.RUNNING, RN.PAUSED):
            fn()
        self.refresh()

    def _done_or_close(self):
        if self.run.status == RN.FINISHED:
            self.close()
        else:
            self._do(self.run.done)

    def take_me(self) -> bool:
        """Abre el entorno del paso y, si la acción solo cambia la vista, la lanza. False si no se pudo entrar."""
        tm = self.run.take_me()
        ok, ran = True, None
        if tm["env"] and self.host is not None and hasattr(self.host, "switch"):
            ok = bool(self.host.switch(tm["env"]))
        if ok and tm["run"]:
            import actions.bind as AB
            ran = tm["run"] if AB.run(tm["run"]) else None
            if ran is None:
                self.hint.setText(f"Abre la herramienta «{self.run.plan[self.run.index]['action'].name}» "
                                  "en este entorno.")
        self.run.took_me(ok, ran)
        return ok

    # ---------------------------------------------------------------- vista
    def refresh(self):
        done, total = self.run.progress()
        self.bar.setValue(done)
        self._fill_steps()
        if self.run.status == RN.FINISHED:
            skipped = sum(s == RN.SKIPPED for s in self.run.states)
            self.meta.setText(f"Terminada · {total} pasos" + (f" · {skipped} saltados" if skipped else ""))
            self.text.setMarkdown("## Receta terminada\n\n" + (self.run.recipe["result"] and
                                                              f"Resultado: {self.run.recipe['result']}" or ""))
            self.banner.hide()
            self.hint.setText("")
            self.why.setText("")
            for b in (self.b_take, self.b_back, self.b_skip):
                b.setEnabled(False)
            self.b_done.setText("Cerrar")
            return
        c = self.run.current()
        if c is None:
            self.meta.setText("La receta no tiene pasos.")
            for b in (self.b_take, self.b_back, self.b_skip, self.b_done):
                b.setEnabled(False)
            self.banner.hide()
            return
        env = self.run.env_of(c["i"])
        self.meta.setText(f"Paso {c['i'] + 1} de {c['n']} · {KIND_NAMES[c['kind']]}" +
                          (f" · {_place(env)}" if env else ""))
        a = c["action"]
        body = c["step"]["text_md"] or (a.name if a else "")
        self.text.setMarkdown(body)
        tm = c["take_me"]
        hint = tm["hint"]
        if c["kind"] != R.MANUAL and a is not None and a.effect not in RN.SAFE_EFFECTS:
            hint = (hint + " " if hint else "") + "Por ahora lo haces tú: PhootFlow te lleva a la herramienta."
        self.hint.setText(hint)
        self.why.setText(f"Pedido como {KIND_NAMES[c['step']['kind']].lower()}: {c['reason']}." if c["reason"] else "")
        if c["blocked"]:
            self.banner_lab.setText(c["blocked"] + (f" Lo incluye: {', '.join(c['offer'])}." if c["offer"] else ""))
            self.banner.show()
        else:
            self.banner.hide()
        self.b_take.setEnabled(bool(tm["env"] or tm["run"]) and not c["blocked"])
        self.b_back.setEnabled(not c["first"])
        self.b_skip.setEnabled(True)
        self.b_done.setEnabled(True)
        self.b_done.setText("Hecho, terminar" if self.run.progress()[0] == total - 1 else "Hecho, siguiente")

    def _fill_steps(self):
        self.steps.blockSignals(True)
        self.steps.clear()
        for i, p in enumerate(self.run.plan):
            s = p["step"]
            title = (_plain(s["text_md"].splitlines()[0]) if s["text_md"] else
                     (p["action"].name if p["action"] else s["action"] or "Paso"))[:70]
            it = QListWidgetItem(I.icon(STATE_ICON[self.run.states[i]], 14), f"{i + 1}. {title}")
            self.steps.addItem(it)
        if self.run.status != RN.FINISHED:
            self.steps.setCurrentRow(self.run.index)
        self.steps.blockSignals(False)

    def place_beside(self, w: QWidget):
        """Pegado al borde derecho de la ventana principal, sin taparla entera."""
        g = w.frameGeometry()
        self.move(g.right() - self.width() - 24, g.top() + 90)

    def closeEvent(self, e):
        self.run.cancel()                 # a medias = cancelada (queda en el registro); terminada no cambia
        super().closeEvent(e)

    def reject(self):                     # Esc
        self.run.cancel()
        super().reject()


def run_recipe(store, recipe: dict, host=None, parent=None, app_version: str | None = None) -> RunnerPanel:
    """Abre el panel del ejecutor para una receta y lo devuelve (el anfitrión guarda la referencia)."""
    p = RunnerPanel(store, recipe, host=host, parent=parent, app_version=app_version)
    if parent is not None:
        p.place_beside(parent)
    p.show()
    p.raise_()
    return p
