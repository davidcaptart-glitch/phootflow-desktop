"""ACADEMY: editor de recetas (C2). Diseño en `docs/academy_arquitectura.md` §4.4–4.5; estilo de
`docs/estilo_comun.md` (solo tokens y objectName de `theme.QSS`, `ui.section`, `icons.icon`).

`RecipeEditor(store, receta=None, parent)`: a la izquierda los pasos (añadir, duplicar, subir, bajar, quitar,
arrastrar para ordenar); a la derecha el paso elegido: tipo pedido (manual, asistido, automático), entorno, acción
del registro con buscador, parámetros generados con el esquema de la acción, texto en Markdown y «pedir
confirmación». Debajo de cada paso, **cómo se hará de verdad** (`academy.recipe.plan`: lo pedido no es lo que se
hace). Arriba, los datos de la receta y sus tutoriales. No guarda sin nombre; lo demás que valida mal se avisa y se
puede guardar igual. Conserva claves que no conoce, en la receta y en cada paso.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                               QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

import derechos as D
import icons as I
import ui as UI
from academy import model as M
from academy import recipe as R
from academy import store as S

KIND_NAMES = {R.MANUAL: "Manual", R.ASSISTED: "Asistido", R.AUTOMATED: "Automático"}
KIND_HELP = {R.MANUAL: "Se lee y lo haces tú. No cambia nada.",
             R.ASSISTED: "PhootFlow lo prepara (entorno, herramienta, valores) y tú confirmas.",
             R.AUTOMATED: "PhootFlow lo hace solo, si se puede deshacer."}
BLOCKING = ("sin nombre", "id no válido")
ROLE = Qt.UserRole


def env_label(env: str) -> str:
    from actions.bind import ENV_NAMES
    if env.startswith("ws:"):
        try:
            import workspaces as W
            w = W.get(env[3:])
            return w.name if w else env
        except Exception:
            return env
    return ENV_NAMES.get(env, env) if env else "Cualquiera"


def env_choices() -> list[str]:
    """Entornos para un paso: ninguno, los 7, la ventana (shell) y los workspaces que se pueden abrir."""
    import video_shell
    out = ["", *D.APP_ENVIRONMENTS, *(r[0] for r in video_shell.rail()), M.SHELL_ENV]
    try:
        import workspaces as W
        out += [f"ws:{w.id}" for w in W.all_workspaces()]
    except Exception:
        pass
    return out


class ParamsForm(QWidget):
    """Campos para los parámetros de una acción, según su esquema. Los valores que el esquema no conoce se
    conservan (se muestran como aviso) para no perder nada de una receta de otra versión."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.form = QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.fields: dict[str, tuple[str, QWidget]] = {}
        self.extra: dict = {}
        self.on_change = None

    def set_action(self, action, values: dict):
        while self.form.rowCount():
            self.form.removeRow(0)
        self.fields = {}
        schema = (getattr(action, "params", None) or {}) if action is not None else {}
        self.extra = {k: v for k, v in values.items() if k not in schema}
        if not schema:
            lab = QLabel("Esta acción no tiene parámetros." if action is not None else "Sin acción, sin parámetros.")
            lab.setObjectName("faint")
            self.form.addRow(lab)
        for name, spec in schema.items():
            spec = spec if isinstance(spec, dict) else {}
            t, v = spec.get("type", "str"), values.get(name, spec.get("default"))
            if t in ("number", "int"):
                w = QSpinBox() if t == "int" else QDoubleSpinBox()
                if t == "number":
                    w.setDecimals(2)
                lo, hi = spec.get("min", -1e6), spec.get("max", 1e6)
                w.setRange(int(lo) if t == "int" else float(lo), int(hi) if t == "int" else float(hi))
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    w.setValue(int(v) if t == "int" else float(v))
                w.valueChanged.connect(self._changed)
            elif t == "bool":
                w = QCheckBox()
                w.setChecked(bool(v))
                w.toggled.connect(self._changed)
            elif t == "choice":
                w = QComboBox()
                for c in spec.get("choices") or ():
                    w.addItem(str(c), c)
                i = w.findData(v)
                w.setCurrentIndex(max(0, i))
                w.currentIndexChanged.connect(self._changed)
            else:
                w = QLineEdit(v if isinstance(v, str) else "")
                w.textChanged.connect(self._changed)
            self.fields[name] = (t, w)
            self.form.addRow(spec.get("label", name), w)
        if self.extra:
            lab = QLabel("Se conservan valores que esta versión no conoce: " + ", ".join(sorted(self.extra)))
            lab.setObjectName("faint")
            lab.setWordWrap(True)
            self.form.addRow(lab)

    def _changed(self, *_):
        if self.on_change:
            self.on_change()

    def values(self) -> dict:
        out = dict(self.extra)
        for name, (t, w) in self.fields.items():
            if t in ("number", "int"):
                out[name] = w.value()
            elif t == "bool":
                out[name] = w.isChecked()
            elif t == "choice":
                out[name] = w.currentData()
            else:
                out[name] = w.text()
        return out


class RecipeEditor(QDialog):
    def __init__(self, store: S.Store, recipe: dict | None = None, parent=None):
        super().__init__(parent)
        self.store = store
        self.orig = copy.deepcopy(recipe) if recipe else None
        self.r = copy.deepcopy(recipe) if recipe else R.new_recipe("")
        self.steps: list[dict] = [dict(s) for s in self.r["steps"]]
        self.cur = -1
        self._loading = False
        self.saved: dict | None = None
        self.setWindowTitle("Academy · " + ("Editar receta" if recipe else "Nueva receta"))
        self.resize(1060, 720)

        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(12)
        head = QLabel("Receta")
        head.setObjectName("h1")
        v.addWidget(head)
        note = QLabel("Una receta es una lista de pasos. Cada paso dice qué hacer y, si quieres, qué herramienta de "
                      "PhootFlow lo hace. Nunca lleva código: lo que no se puede deshacer siempre pide confirmación.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addWidget(self._build_info())

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_steps())
        split.addWidget(self._build_step_editor())
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([330, 700])
        v.addWidget(split, 1)

        self.problems_lab = QLabel()
        self.problems_lab.setObjectName("muted")
        self.problems_lab.setWordWrap(True)
        v.addWidget(self.problems_lab)
        row = QHBoxLayout()
        row.addStretch(1)
        b_cancel = QPushButton("Cancelar")
        b_cancel.setObjectName("ghost")
        b_cancel.clicked.connect(self.reject)
        self.b_save = QPushButton("Guardar receta")
        self.b_save.setObjectName("primary")
        self.b_save.clicked.connect(lambda: self.save())
        row.addWidget(b_cancel)
        row.addWidget(self.b_save)
        v.addLayout(row)

        self._refresh_list()
        self.lst.setCurrentRow(0 if self.steps else -1)
        self._show_step(self.lst.currentRow())     # la lista ya tenía esa fila: no avisa sola
        self._refresh_problems()

    # ------------------------------------------------------------------ datos de la receta
    def _build_info(self) -> QWidget:
        box, lay = UI.section("Datos de la receta")
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        self.e_name = QLineEdit(self.r["name"])
        self.e_name.setPlaceholderText("Por ejemplo: «Logotipo a partir de un boceto»")
        self.e_desc = QLineEdit(self.r["description"])
        self.e_desc.setPlaceholderText("Para qué sirve, en una línea")
        self.e_inputs = QLineEdit(self.r["inputs"])
        self.e_inputs.setPlaceholderText("Qué necesitas antes de empezar (una foto, un boceto…)")
        self.e_result = QLineEdit(self.r["result"])
        self.e_result.setPlaceholderText("Qué tendrás al terminar")
        for lab, w in (("Nombre", self.e_name), ("Descripción", self.e_desc), ("Necesitas", self.e_inputs),
                       ("Resultado", self.e_result)):
            form.addRow(lab, w)
            w.textChanged.connect(self._refresh_problems)
        self.tut = QComboBox()
        self.tut.addItem("Añadir un tutorial relacionado…", None)
        for t in self.store.tutorials():
            self.tut.addItem(t["title"], t["id"])
        self.tut.activated.connect(self._add_tutorial)
        self.tut_chips = QWidget()
        self.tut_flow = UI.FlowLayout(self.tut_chips)
        trow = QVBoxLayout()
        trow.addWidget(self.tut)
        trow.addWidget(self.tut_chips)
        form.addRow("Tutoriales", trow)
        lay.addLayout(form)
        self.tutorials = list(self.r["tutorials"])
        self._refresh_tutorials()
        return box

    def _add_tutorial(self, i: int):
        tid = self.tut.itemData(i)
        self.tut.setCurrentIndex(0)
        if tid and tid not in self.tutorials:
            self.tutorials.append(tid)
            self._refresh_tutorials()

    def _refresh_tutorials(self):
        while self.tut_flow.count():
            w = self.tut_flow.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for tid in self.tutorials:
            t = self.store.get(tid)
            b = UI.chip((t["title"] if t else tid) + "  ×", None, "Quitar de la receta", checkable=False)
            b.clicked.connect(lambda _=False, tid=tid: (self.tutorials.remove(tid), self._refresh_tutorials()))
            self.tut_flow.addWidget(b)
        self._refresh_problems()

    # ------------------------------------------------------------------ lista de pasos
    def _build_steps(self) -> QWidget:
        box, lay = UI.section("Pasos")
        self.lst = QListWidget()
        self.lst.setWordWrap(True)
        self.lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lst.setDragDropMode(QAbstractItemView.InternalMove)
        self.lst.setDefaultDropAction(Qt.MoveAction)
        self.lst.currentRowChanged.connect(self._show_step)
        self.lst.model().rowsMoved.connect(self._reordered)
        lay.addWidget(self.lst, 1)
        row = QHBoxLayout()
        for name, tip, fn in (("plus", "Añadir un paso", self.add_step), ("dupes", "Duplicar el paso", self.dup_step),
                              ("up", "Subir", lambda: self.move_step(-1)), ("down", "Bajar", lambda: self.move_step(1)),
                              ("trash", "Quitar el paso", self.remove_step)):
            b = UI.icon_button(name, tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        self.b_from = QPushButton("Desde un tutorial…")
        self.b_from.setToolTip("Pega el texto y el enlace de un tutorial y saca un borrador de pasos (sin IA)")
        self.b_from.clicked.connect(lambda: self.add_draft())
        row.addWidget(self.b_from)
        lay.addLayout(row)
        return box

    def add_draft(self, draft=None) -> bool:
        """Añade los pasos de un borrador del analizador (F1). La receta pasa a «importada» y sin revisar."""
        if draft is None:
            from academy.ui import analyze_ui
            draft = analyze_ui.ask(self)
        if draft is None or not draft.recipe["steps"]:
            return False
        d = draft.recipe
        if not self.e_name.text().strip():
            self.e_name.setText(d["name"])
        if not self.e_desc.text().strip():
            self.e_desc.setText(d["description"])
        self.r.update(origin="importada", reviewed=False, needs_review=True)
        if d.get("source"):
            self.r["source"] = d["source"]
        self.steps += [dict(s) for s in d["steps"]]
        self._refresh_list()
        self.lst.setCurrentRow(len(self.steps) - len(d["steps"]))
        self._refresh_problems()
        return True

    def _step_text(self, i: int, s: dict, p: dict | None) -> str:
        a = p["action"] if p else None
        what = s["text_md"].splitlines()[0][:60] if s["text_md"] else (a.name if a else (s["action"] or "Paso vacío"))
        kind = KIND_NAMES[p["kind"]] if p else KIND_NAMES[s["kind"]]
        where = env_label(s["env"]) if s["env"] else ""
        return f"{i + 1}. {what}\n    {kind}" + (f" · {where}" if where else "") + \
            ("  (rebajado)" if p and p["kind"] != s["kind"] else "")

    def _plan(self) -> list[dict]:
        return R.plan(self.collect())

    def _refresh_list(self):
        plan = self._plan()
        self.lst.blockSignals(True)
        row = self.lst.currentRow()
        self.lst.clear()
        for i, s in enumerate(self.steps):
            it = QListWidgetItem(self._step_text(i, s, plan[i] if i < len(plan) else None))
            it.setData(ROLE, i)
            it.setIcon(I.icon({R.MANUAL: "info", R.ASSISTED: "hand", R.AUTOMATED: "zap"}[
                plan[i]["kind"] if i < len(plan) else s["kind"]], 16))
            self.lst.addItem(it)
        self.lst.setCurrentRow(min(row, len(self.steps) - 1))
        self.lst.blockSignals(False)

    def _reordered(self, *_):
        order = [self.lst.item(i).data(ROLE) for i in range(self.lst.count())]
        self.steps = [self.steps[i] for i in order]
        self.cur = self.lst.currentRow()
        self._refresh_list()
        self._refresh_problems()

    def add_step(self):
        env = self.steps[self.cur]["env"] if 0 <= self.cur < len(self.steps) else ""
        ids = {s["id"] for s in self.steps}
        n = len(self.steps) + 1
        while f"p{n}" in ids:
            n += 1
        self.steps.insert(self.cur + 1 if self.cur >= 0 else len(self.steps), R.new_step(R.MANUAL, id=f"p{n}", env=env))
        self._after_change(self.cur + 1 if self.cur >= 0 else len(self.steps) - 1)

    def dup_step(self):
        if not 0 <= self.cur < len(self.steps):
            return
        s = copy.deepcopy(self.steps[self.cur])
        s["id"] = None
        self.steps.insert(self.cur + 1, s)
        self.steps = R.clean_recipe({"name": "x", "steps": self.steps})["steps"]
        self._after_change(self.cur + 1)

    def move_step(self, d: int):
        i, j = self.cur, self.cur + d
        if 0 <= i < len(self.steps) and 0 <= j < len(self.steps):
            self.steps[i], self.steps[j] = self.steps[j], self.steps[i]
            self._after_change(j)

    def remove_step(self):
        if 0 <= self.cur < len(self.steps):
            del self.steps[self.cur]
            self._after_change(min(self.cur, len(self.steps) - 1))

    def _after_change(self, row: int):
        self._refresh_list()
        self.lst.blockSignals(True)
        self.lst.setCurrentRow(row)
        self.lst.blockSignals(False)
        self._show_step(self.lst.currentRow())     # siempre: con la misma fila, la lista no avisa
        self._refresh_problems()

    # ------------------------------------------------------------------ el paso elegido
    def _build_step_editor(self) -> QWidget:
        box, lay = UI.section("Paso")
        self.step_box = box
        self.seg = QFrame()
        self.seg.setObjectName("segBar")
        sl = QHBoxLayout(self.seg)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(2)
        self.kind_btns = {}
        for k in R.KINDS:
            b = QPushButton(KIND_NAMES[k])
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setToolTip(KIND_HELP[k])
            b.clicked.connect(lambda _=False, k=k: self._set_kind(k))
            sl.addWidget(b)
            self.kind_btns[k] = b
        lay.addWidget(self.seg)
        self.kind_help = QLabel()
        self.kind_help.setObjectName("faint")
        self.kind_help.setWordWrap(True)
        lay.addWidget(self.kind_help)

        form = QFormLayout()
        self.c_env = QComboBox()
        for e in env_choices():
            self.c_env.addItem(env_label(e), e)
        self.c_env.currentIndexChanged.connect(self._env_changed)
        form.addRow("Entorno", self.c_env)
        self.q_action = QLineEdit()
        self.q_action.setPlaceholderText("Buscar una herramienta o acción…")
        self.q_action.textChanged.connect(self._fill_actions)
        self.l_action = QListWidget()
        self.l_action.setMinimumHeight(140)
        self.l_action.setMaximumHeight(200)
        self.l_action.currentItemChanged.connect(self._action_picked)
        acol = QVBoxLayout()
        acol.addWidget(self.q_action)
        acol.addWidget(self.l_action)
        self.unknown_action = QLabel()
        self.unknown_action.setObjectName("faint")
        self.unknown_action.setWordWrap(True)
        acol.addWidget(self.unknown_action)
        form.addRow("Acción", acol)
        self.params = ParamsForm()
        self.params.on_change = self._step_edited
        form.addRow("Valores", self.params)
        lay.addLayout(form)

        t = QLabel("Explicación (Markdown)")
        t.setObjectName("meta")
        lay.addWidget(t)
        self.e_text = QPlainTextEdit()
        self.e_text.setPlaceholderText("Qué hacer en este paso, con tus palabras. Lo verá quien siga la receta.")
        self.e_text.textChanged.connect(self._step_edited)
        lay.addWidget(self.e_text, 1)
        self.c_confirm = QCheckBox("Pedir confirmación antes de este paso aunque se pueda hacer solo")
        self.c_confirm.toggled.connect(self._step_edited)
        lay.addWidget(self.c_confirm)
        self.effective = QLabel()
        self.effective.setObjectName("muted")
        self.effective.setWordWrap(True)
        lay.addWidget(self.effective)
        return box

    def _show_step(self, row: int):
        self.cur = row
        has = 0 <= row < len(self.steps)
        for w in self.step_box.findChildren(QWidget):
            w.setEnabled(has)
        if not has:
            self.effective.setText("Añade un paso con ＋.")
            return
        s = self.steps[row]
        self._loading = True
        for k, b in self.kind_btns.items():
            b.setChecked(k == s["kind"])
        self.kind_help.setText(KIND_HELP[s["kind"]])
        i = self.c_env.findData(s["env"])
        if i < 0:
            self.c_env.addItem(s["env"] + " (desconocido)", s["env"])
            i = self.c_env.count() - 1
        self.c_env.setCurrentIndex(i)
        self.q_action.clear()
        self._fill_actions()
        self.e_text.setPlainText(s["text_md"])
        self.c_confirm.setChecked(s["confirm"])
        self._loading = False
        self._show_params()
        self._show_effective()

    def _actions_for(self, env: str) -> list:
        import actions as A
        return [a for a in A.actions() if not env or a.env in (env, A.SHELL)]

    def _fill_actions(self, *_):
        if not 0 <= self.cur < len(self.steps):
            return
        s = self.steps[self.cur]
        q = M.fold(self.q_action.text())
        was = self._loading
        self._loading = True
        self.l_action.clear()
        none = QListWidgetItem("Sin acción (solo texto)")
        none.setData(ROLE, None)
        self.l_action.addItem(none)
        sel = none
        for a in self._actions_for(s["env"]):
            if q and q not in M.fold(f"{a.name} {a.keywords} {a.id}"):
                continue
            label = a.name if s["env"] else f"{env_label(a.env)} › {a.name}"
            if a.keys:
                from actions.bind import display_keys
                label += f"    {display_keys(a.keys[:1])}"
            it = QListWidgetItem(I.icon(a.icon or a.env, 16), label)
            it.setData(ROLE, a.id)
            it.setToolTip(a.id)
            self.l_action.addItem(it)
            if a.id == s["action"]:
                sel = it
        self.l_action.setCurrentItem(sel)
        self.unknown_action.setText(
            f"La acción «{s['action']}» no existe en esta versión: se conserva y el paso se hará como manual."
            if s["action"] and self._lookup(s["action"]) is None else "")
        self._loading = was

    @staticmethod
    def _lookup(aid):
        import actions as A
        return A.get(aid)

    def _set_kind(self, k: str):
        if 0 <= self.cur < len(self.steps):
            self.steps[self.cur]["kind"] = k
            for kk, b in self.kind_btns.items():
                b.setChecked(kk == k)
            self.kind_help.setText(KIND_HELP[k])
            self._after_step_edit()

    def _env_changed(self, *_):
        if self._loading or not 0 <= self.cur < len(self.steps):
            return
        s = self.steps[self.cur]
        s["env"] = self.c_env.currentData() or ""
        a = self._lookup(s["action"]) if s["action"] else None
        if a is not None and s["env"] and a.env not in (s["env"], M.SHELL_ENV):
            s["action"], s["params"] = None, {}           # la acción era de otro entorno
            self._show_params()
        self._fill_actions()
        self._after_step_edit()

    def _action_picked(self, it, _prev=None):
        if self._loading or it is None or not 0 <= self.cur < len(self.steps):
            return
        s = self.steps[self.cur]
        aid = it.data(ROLE)
        if aid == s["action"]:
            return
        s["action"], s["params"] = aid, {}
        a = self._lookup(aid) if aid else None
        if a is not None and not s["env"] and a.env != M.SHELL_ENV:
            s["env"] = a.env
            self._loading = True
            self.c_env.setCurrentIndex(max(0, self.c_env.findData(a.env)))
            self._loading = False
        if aid is None and s["kind"] != R.MANUAL:
            self._set_kind(R.MANUAL)
        self.unknown_action.setText("")
        self._show_params()
        self._after_step_edit()

    def _show_params(self):
        s = self.steps[self.cur]
        self.params.set_action(self._lookup(s["action"]) if s["action"] else None, s["params"])

    def _step_edited(self, *_):
        if self._loading or not 0 <= self.cur < len(self.steps):
            return
        s = self.steps[self.cur]
        s["text_md"] = self.e_text.toPlainText()
        s["confirm"] = self.c_confirm.isChecked()
        s["params"] = self.params.values() if s["action"] else {}
        self._after_step_edit()

    def _after_step_edit(self):
        it = self.lst.item(self.cur)
        if it is not None:
            plan = self._plan()
            p = plan[self.cur] if self.cur < len(plan) else None
            it.setText(self._step_text(self.cur, self.steps[self.cur], p))
        self._show_effective()
        self._refresh_problems()

    def _show_effective(self):
        if not 0 <= self.cur < len(self.steps):
            return
        plan = self._plan()
        p = plan[self.cur] if self.cur < len(plan) else None
        if p is None:
            return
        txt = f"Se hará como: {KIND_NAMES[p['kind']]}."
        if p["reason"]:
            txt += f" Pediste {KIND_NAMES[self.steps[self.cur]['kind']].lower()}, pero {p['reason']}."
        self.effective.setText(txt)

    # ------------------------------------------------------------------ guardar
    def collect(self) -> dict:
        base = dict(self.r)
        base.update(name=self.e_name.text().strip(), description=self.e_desc.text().strip(),
                    inputs=self.e_inputs.text().strip(), result=self.e_result.text().strip(),
                    tutorials=list(self.tutorials), steps=[dict(s) for s in self.steps])
        base["envs"] = [e for e in base.get("envs", []) if e in R.envs_of({"steps": base["steps"]})]
        return R.clean_recipe(base)

    def problems(self) -> tuple[list[str], list[str]]:
        p = self.store.recipe_problems(self.collect())
        block = [x for x in p if x.startswith(BLOCKING)]
        return block, [x for x in p if x not in block]

    def _refresh_problems(self, *_):
        if not hasattr(self, "b_save"):          # aún construyéndose: se calcula al final de __init__
            return
        block, warn = self.problems()
        if not block and not warn:
            self.problems_lab.setText("Todo en orden.")
        else:
            self.problems_lab.setText("Revisa: " + " · ".join(block + warn))
        self.b_save.setEnabled(not block)

    def save(self, confirm: bool = True) -> bool:
        block, warn = self.problems()
        if block:
            if confirm:
                QMessageBox.warning(self, "Academy", "No se puede guardar todavía:\n• " + "\n• ".join(block))
            return False
        if warn and confirm and QMessageBox.question(
                self, "Academy", "La receta tiene avisos:\n• " + "\n• ".join(warn) + "\n\n¿Guardarla igualmente?") \
                != QMessageBox.Yes:
            return False
        self.saved = self.store.save_recipe(self.collect())
        self.accept()
        return True


def edit_recipe(store: S.Store, recipe: dict | None = None, parent=None) -> dict | None:
    """Abre el editor; devuelve la receta guardada o None."""
    dlg = RecipeEditor(store, recipe, parent)
    dlg.exec()
    return dlg.saved
