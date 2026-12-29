"""Selector contextual de «Abrir carpeta» (WORKSPACE CONTEXT ENGINE, fase 3; Qt).

`ContextPicker(carpeta, derechos)`: arriba, el destino **recomendado** (tarjeta con icono, nombre, qué es, los
motivos, la confianza y de dónde sale: nombre de la carpeta, análisis de Events, IA local, tu regla…); debajo,
**los demás** que la licencia deja abrir, en chips por familias (entornos, Events por tipo de sesión, espacios
especializados); y, en gris, lo que encajaría pero no se puede abrir (`Recommendation.missed`). Nada de lo que la
licencia no da sale como elegible.

Primero se recomienda con lo instantáneo (nombre, archivos, análisis guardado) y el EXIF de la muestra se lee en un
hilo: si cambia la recomendación y el usuario aún no ha tocado nada, se actualiza. La IA sobre miniaturas (nivel
4) no se usa aquí todavía.

Lo usa `app.ModeDialog`; la decisión (abrir, aplicar el tipo de sesión) es del `Shell`.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QDialog, QLabel, QVBoxLayout, QWidget

import icons as I

import session_setup_ui as SSUI
import ui as UI
from workspace_context import recommend as RC
from workspace_context import signals as S
from workspace_context import targets as T
from workspace_context.model import ENVIRONMENT, SESSION_TYPE, WORKSPACE
from textos import claro

SOURCE_LABEL = {
    "proyecto": "lo que usaste en esta carpeta", "regla": "tu regla", "memoria": "lo que sueles elegir",
    "nombre": "el nombre de la carpeta", "archivos": "los archivos de la carpeta",
    "análisis": "el análisis de Events", "ia": "la IA local", "metadatos": "las fotos",
}
GROUPS = ((ENVIRONMENT, "Entornos"), (SESSION_TYPE, "Events por tipo de sesión"),
          (WORKSPACE, "Espacios especializados"))



class _Bridge(QObject):
    done = Signal(object)


def confidence_text(rec) -> str:
    src = SOURCE_LABEL.get(rec.source, rec.source)
    return f"Confianza {round(rec.confidence * 100)} %" + (f" · por {src}" if src else "")


class ContextPicker(QWidget):
    """Elige dónde abrir una carpeta. `selected()` = el Target elegido; `chosen` al cambiar,
    `activated` con doble clic en la tarjeta recomendada (abrir ya)."""
    chosen = Signal(object)
    activated = Signal(object)

    def __init__(self, folder: str, ent, parent=None, deep: bool = True, default: str = "env:events",
                 saved: str = "", store=None, rules_dir: str = ""):
        super().__init__(parent)
        self.setStyleSheet(SSUI._QSS)   # las tarjetas del panel «¿Cómo editar?»; nada propio
        self.folder = folder
        self.disc = T.discover(ent)
        self.sig = S.collect(folder, deep=False)
        self.saved = saved   # destino guardado en la carpeta (workspace_context.project): manda sobre lo demás
        self.rules_dir = rules_dir   # carpeta de reglas.json (workspace_context.rules); '' = sin reglas
        self.rec = self._recommend(self.sig)
        self._touched = False
        self._default = default
        self.store = store   # profiles.Store (perfiles de trabajo); sin él no se enseñan
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, object] = {}   # id del destino (o «perfil:<id>») -> botón (tarjeta o chip)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(4)
        self._build()
        if deep and self.sig.n_photos:
            self._start_deep()

    def _recommend(self, sig):
        from workspace_context import memory as MM
        from workspace_context import rules as RU
        from workspace_context.model import MEMORY
        extra = MM.evidence(self.rules_dir, self.folder) if self.rules_dir else []
        rec = RC.recommend(sig, self.disc, extra=extra, saved=self.saved)
        if self.rules_dir:
            hit, notes = RU.evaluate(RU.load(self.rules_dir), self.folder, sig.exts, self.disc)
            rec = RC.apply_rule(rec, hit, notes)
            if rec.target is not None and rec.source == MEMORY and not rec.profile:
                rec.profile = MM.preferred_profile(self.rules_dir, self.folder, rec.target.id)
        return rec

    def manage_memory(self):
        MemoryDialog(self.rules_dir, self).exec()
        self.rec = self._recommend(self.sig)
        if not self._touched:
            self._clear()
            self._build()
            t = self.selected()
            if t is not None:
                self.chosen.emit(t)

    # ------------------------------------------------------------ construcción
    def _clear(self):
        for b in list(self.group.buttons()):
            self.group.removeButton(b)
        self.buttons.clear()
        while self.v.count():
            it = self.v.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()

    def _build(self):
        rec = self.rec
        w, lay = SSUI._section("Recomendado" if rec.target else "¿Dónde trabajamos?")
        self.card = None
        if rec.target is not None:
            t = rec.target
            card = SSUI.OptionCard(t.icon, t.name, t.tip)
            card.setToolTip(t.tip)
            self._add(card, t)
            card.installEventFilter(self)
            self.card = card
            lay.addWidget(card)
            if rec.reasons:
                r = QLabel(" · ".join(rec.reasons))
                r.setObjectName("muted")
                r.setWordWrap(True)
                lay.addWidget(r)
            badge = QLabel(confidence_text(rec))
            badge.setObjectName("faint")
            lay.addWidget(badge)
        else:
            m = QLabel("Sin pistas claras en esta carpeta: elige dónde quieres trabajar.")
            m.setObjectName("muted")
            m.setWordWrap(True)
            lay.addWidget(m)
        for note in rec.notes[:2]:
            m = QLabel(note)
            m.setObjectName("faint")
            m.setWordWrap(True)
            lay.addWidget(m)
        for miss in rec.missed[:2]:
            m = QLabel(f"{miss['name']} encajaría: {miss['message']}")
            m.setObjectName("faint")
            m.setWordWrap(True)
            lay.addWidget(m)
        self.v.addWidget(w)
        rec_id = rec.target.id if rec.target else ""
        self._build_profiles(rec_id)
        alt = {s.target.id for s in rec.alternatives}
        for kind, title in GROUPS:
            items = [t for t in self.disc.available if t.kind == kind and t.id != rec_id]
            if not items:
                continue
            # primero las alternativas con alguna pista, luego el resto en su orden
            items.sort(key=lambda t: (t.id not in alt,))
            gw, gl = SSUI._section("Otros · " + title if rec.target else title)
            chips = []
            for t in items:
                # en su grupo, el tipo de sesión sin «Events · » delante
                label = t.name.split(" · ", 1)[-1] if kind == SESSION_TYPE else t.name
                c = UI.chip(label, t.icon, t.tip)
                self._add(c, t)
                chips.append(c)
            gl.addWidget(UI.flow(chips, 6))
            self.v.addWidget(gw)
        self.v.addStretch(1)
        first = rec_id or (self._default if self._default in self.buttons else "")
        if rec.profile and "perfil:" + rec.profile in self.buttons:
            first = "perfil:" + rec.profile   # la regla trae su perfil
        if first:
            self.buttons[first].setChecked(True)

    def _build_profiles(self, rec_id: str):
        """Perfiles de trabajo: destino + ajustes guardados. Los que la licencia no abre, en gris con el motivo."""
        if self.store is None:
            return
        from workspace_context import profiles as PR
        from PySide6.QtWidgets import QHBoxLayout, QPushButton
        w, lay = SSUI._section("Perfiles de trabajo")
        chips = []
        fam = {rec_id} | ({f"events:{self.rec.target.session_type}"} if self.rec.target is not None
                          and self.rec.target.session_type else set())
        profs = sorted(self.store.all(), key=lambda p: (p["target"] not in fam,))
        for p in profs:
            ok, why = PR.access(p, self.disc)
            t = PR.effective_target(p, self.disc)
            tip = p.get("desc") or p["name"]
            if t is not None:
                tip += f"\nSe abre en {t.name}."
            if why:
                tip += "\n" + why
            c = UI.chip(p["name"], p.get("icon") or "sliders", tip)
            if ok and t is not None:
                self._add(c, t, p["id"])
            else:
                c.setEnabled(False)   # un perfil no concede nada
            chips.append(c)
        manage = QPushButton("Gestionar perfiles…")
        manage.setObjectName("ghost")
        manage.clicked.connect(self.manage_profiles)
        side = QVBoxLayout()
        side.addWidget(manage)
        if self.rules_dir:
            rules = QPushButton("Reglas…")
            rules.setObjectName("ghost")
            rules.setToolTip("Si la carpeta se llama… o está en…, ábrela en… (mandan sobre lo que adivina PhootFlow)")
            rules.clicked.connect(self.manage_rules)
            side.addWidget(rules)
            learned = QPushButton("Lo aprendido…")
            learned.setObjectName("ghost")
            learned.setToolTip("Lo que PhootFlow recuerda de lo que sueles elegir; se puede apagar u olvidar")
            learned.clicked.connect(self.manage_memory)
            side.addWidget(learned)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(UI.flow(chips, 6) if chips else QLabel("Todavía no hay perfiles."), 1)
        row.addLayout(side)
        lay.addLayout(row)
        self.v.addWidget(w)

    def manage_profiles(self):
        key = self._checked_key()
        ProfileManager(self.store, self.disc, self, current=self.selected()).exec()
        self._clear()
        self._build()
        if key in self.buttons:
            self.buttons[key].setChecked(True)
        t = self.selected()
        if t is not None:
            self.chosen.emit(t)

    def manage_rules(self):
        t = self.selected()
        p = self.selected_profile()
        RulesManager(self.rules_dir, self.disc, self.store, self, folder=self.folder,
                     target=t.id if t is not None else "", profile=p["id"] if p else "").exec()
        self.rec = self._recommend(self.sig)
        self._touched = False
        self._clear()
        self._build()
        t = self.selected()
        if t is not None:
            self.chosen.emit(t)

    def _checked_key(self) -> str:
        b = self.group.checkedButton()
        if b is None:
            return ""
        return f"perfil:{b.property('profile')}" if b.property("profile") else b.property("target")

    def _add(self, button, target, profile: str = ""):
        button.setProperty("target", target.id)
        button.setProperty("profile", profile)
        button.setCheckable(True)
        self.group.addButton(button)
        self.buttons["perfil:" + profile if profile else target.id] = button
        button.clicked.connect(lambda _=False, t=target: self._pick(t))

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.card and ev.type() == QEvent.MouseButtonDblClick:
            self.activated.emit(self.rec.target)
            return True
        return super().eventFilter(obj, ev)

    def _pick(self, target):
        self._touched = True
        self.chosen.emit(target)

    # ------------------------------------------------------------ estado
    def selected(self):
        b = self.group.checkedButton()
        return T.get(b.property("target")) if b is not None else None

    def selected_profile(self) -> dict | None:
        """El perfil de trabajo elegido, o None si se eligió un destino sin más."""
        b = self.group.checkedButton()
        pid = b.property("profile") if b is not None else ""
        return self.store.get(pid) if pid and self.store is not None else None

    def select(self, target_id: str) -> bool:
        b = self.buttons.get(target_id)
        if b is None:
            return False
        b.setChecked(True)
        self._pick(T.get(target_id))
        return True

    # ------------------------------------------------------------ EXIF en un hilo
    def _start_deep(self):
        bridge = _Bridge()
        bridge.done.connect(self._deep_done)
        self._bridge = bridge
        folder = self.folder

        def run():
            try:
                sig = S.collect(folder, deep=True)
            except Exception:  # noqa: BLE001  (la recomendación rápida ya está puesta)
                return
            try:
                bridge.done.emit(sig)
            except RuntimeError:  # el diálogo ya se cerró
                pass

        threading.Thread(target=run, daemon=True, name="ctx-exif").start()

    def _deep_done(self, sig):
        self.sig = sig
        rec = self._recommend(sig)
        same = (rec.target.id if rec.target else "") == (self.rec.target.id if self.rec.target else "")
        if self._touched or same:
            self.rec = rec if same and not self._touched else self.rec
            return
        self.rec = rec
        self._clear()
        self._build()
        if rec.target is not None:
            self.chosen.emit(rec.target)


class ProfileManager(QDialog):
    """Perfiles de trabajo: nuevo (desde lo elegido o desde un tipo de sesión), editar, duplicar, borrar o
    restaurar el incluido, exportar e importar `.pfperfil`. Nada se aplica aquí: solo se guardan."""

    def __init__(self, store, disc, parent=None, current=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QHBoxLayout, QListWidget, QPushButton
        self.store, self.disc, self.current = store, disc, current
        self.setWindowTitle("Perfiles de trabajo")
        self.resize(620, 460)
        v = QVBoxLayout(self)
        intro = QLabel("Un perfil dice dónde se abre una carpeta y con qué ajustes guardados de Events. "
                       "No da acceso a nada que tu licencia no incluya.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        v.addWidget(intro)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(lambda _r: self._sync())
        self.list.itemDoubleClicked.connect(lambda _i: self.edit())
        row.addWidget(self.list, 1)
        col = QVBoxLayout()
        self.b = {}
        for key, text, fn in (("new", "Nuevo…", self.new), ("type", "Desde un tipo de sesión…", self.from_type),
                              ("edit", "Editar…", self.edit), ("dup", "Duplicar", self.duplicate),
                              ("del", "Borrar", self.delete), ("exp", "Exportar…", self.export),
                              ("imp", "Importar…", self.import_)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            col.addWidget(b)
            self.b[key] = b
        col.addStretch(1)
        row.addLayout(col)
        v.addLayout(row, 1)
        self.info = QLabel("")
        self.info.setObjectName("faint")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        close = QPushButton("Cerrar")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        v.addWidget(close, 0, Qt.AlignRight)
        self._fill()
        import shell_inside_old as OLD
        OLD.wear(self)

    # ------------------------------------------------------------ lista
    def _fill(self, select: str = ""):
        from PySide6.QtWidgets import QListWidgetItem
        from workspace_context import profiles as PR
        self.list.clear()
        for p in self.store.all():
            ok, _why = PR.access(p, self.disc)
            it = QListWidgetItem(I.icon(p.get("icon") or "sliders"),
                                 p["name"] + ("" if ok else "  (no está en tu licencia)"))
            it.setData(Qt.UserRole, p["id"])
            self.list.addItem(it)
            if p["id"] == select:
                self.list.setCurrentItem(it)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self._sync()

    def _pid(self) -> str:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it is not None else ""

    def _sync(self):
        from workspace_context import profiles as PR
        import session_presets as SP
        pid = self._pid()
        p = self.store.get(pid) if pid else None
        for k in ("edit", "dup", "del", "exp"):
            self.b[k].setEnabled(p is not None)
        if p is None:
            self.info.setText("")
            return
        builtin = pid in self.store.builtin()
        mine = self.store.is_user(pid)
        self.b["del"].setText("Restaurar el incluido" if builtin and mine else "Borrar")
        self.b["del"].setEnabled(mine)
        t = PR.effective_target(p, self.disc) or T.get(p["target"])
        bits = [p.get("desc", ""), f"Se abre en {t.name}." if t is not None else "",
                f"Ajustes guardados: {p['events']['preset']}." if p["events"]["preset"] else "",
                ("Además: " + SP.describe(p["events"]["values"])) if p["events"]["values"] else "",
                {"incluido": "Incluido en PhootFlow.", "importado": "Importado."}.get(
                    p["origin"], "Tuyo." if not builtin else "Tu versión de un perfil incluido.")]
        bits += PR.access(p, self.disc)[1:]
        bits += PR.validate(p, self.store.cfg_dir)
        self.info.setText(" ".join(b for b in bits if b))

    # ------------------------------------------------------------ acciones
    def new(self):
        t = self.current
        p = {"name": "", "target": t.id if t is not None else "env:events", "icon": t.icon if t else "sliders",
             "events": {"preset": "", "values": {}}}
        d = ProfileEditor(p, self.store, self.disc, self, new=True)
        if d.exec() == QDialog.Accepted:
            p = self.store.create(**{k: v for k, v in d.result_profile().items() if k not in ("events",)},
                                  preset=d.result_profile()["events"]["preset"])
            self._fill(p["id"])

    def from_type(self):
        from PySide6.QtWidgets import QInputDialog
        import session_setup as SS
        types = [t for t in SS.TYPES if t.key != SS.AUTO]
        name, ok = QInputDialog.getItem(self, "Perfil desde un tipo de sesión", "Tipo de sesión:",
                                        [t.label for t in types], 0, False)
        if ok:
            st = next(t for t in types if t.label == name)
            self._fill(self.store.from_session_type(st.key)["id"])

    def edit(self):
        p = self.store.get(self._pid())
        if p is None:
            return
        d = ProfileEditor(p, self.store, self.disc, self)
        if d.exec() == QDialog.Accepted:
            self._fill(self.store.save(d.result_profile())["id"])

    def duplicate(self):
        if self._pid():
            self._fill(self.store.duplicate(self._pid())["id"])

    def delete(self):
        pid = self._pid()
        p = self.store.get(pid)
        if p is None or not self.store.is_user(pid):
            return
        restore = pid in self.store.builtin()
        q = (f"¿Volver al perfil incluido «{p['name']}»? Se pierden tus cambios." if restore
             else f"¿Borrar el perfil «{p['name']}»? Las carpetas y los ajustes guardados no se tocan.")
        if ask(self, q):
            self.store.delete(pid)
            self._fill(pid if restore else "")

    def export(self):
        from PySide6.QtWidgets import QFileDialog
        pid = self._pid()
        if not pid:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Exportar perfil", pid + ".pfperfil",
                                              "Perfil de PhootFlow (*.pfperfil)")
        if path:
            self.store.export(pid, path)

    def import_(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        path, _ = QFileDialog.getOpenFileName(self, "Importar perfil", "", "Perfil de PhootFlow (*.pfperfil)")
        if not path:
            return
        try:
            p, notes = self.store.import_file(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Importar perfil", f"No se pudo importar:\n{claro(e)}")
            return
        self._fill(p["id"])
        if notes:
            QMessageBox.information(self, "Importar perfil", "\n".join(notes))


def ask(parent, question: str) -> bool:
    """Confirmación (sustituible en pruebas)."""
    from PySide6.QtWidgets import QMessageBox
    return QMessageBox.question(parent, "Perfiles de trabajo", question) == QMessageBox.Yes


class ProfileEditor(QDialog):
    """Nombre, descripción, dónde se abre y qué ajustes guardados de Events usa. Lo demás del perfil se conserva."""

    def __init__(self, profile: dict, store, disc, parent=None, new: bool = False):
        super().__init__(parent)
        from PySide6.QtWidgets import QComboBox, QDialogButtonBox, QFormLayout, QLineEdit
        import session_presets as SP
        self.p = dict(profile)
        self.setWindowTitle("Nuevo perfil" if new else "Editar perfil")
        self.resize(480, 0)
        f = QFormLayout(self)
        self.name = QLineEdit(self.p.get("name", ""))
        self.name.setPlaceholderText("Por ejemplo: Concierto editorial")
        self.desc = QLineEdit(self.p.get("desc", ""))
        self.target = QComboBox()
        for t in disc.available:
            self.target.addItem(I.icon(t.icon), t.name, t.id)
        for a in disc.locked:   # se puede elegir (el perfil se guarda), pero se ve que no se abre
            self.target.addItem(I.icon("lock"), a.target.name + " (no está en tu licencia)", a.target.id)
        i = self.target.findData(self.p.get("target", ""))
        self.target.setCurrentIndex(max(i, 0))
        self.preset = QComboBox()
        self.preset.addItem("Ninguno (los que haya en Events)", "")
        for n in SP.all_presets(store.cfg_dir):
            self.preset.addItem(n, n)
        cur = (self.p.get("events") or {}).get("preset", "")
        if cur and self.preset.findData(cur) < 0:
            self.preset.addItem(cur + " (no existe en este equipo)", cur)
        self.preset.setCurrentIndex(max(self.preset.findData(cur), 0))
        f.addRow("Nombre", self.name)
        f.addRow("Descripción", self.desc)
        f.addRow("Se abre en", self.target)
        f.addRow("Ajustes de Events", self.preset)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Guardar")
        box.accepted.connect(self._ok)
        box.rejected.connect(self.reject)
        f.addRow(box)
        import shell_inside_old as OLD
        OLD.wear(self)

    def _ok(self):
        if not self.name.text().strip():
            self.name.setFocus()
            return
        self.accept()

    def result_profile(self) -> dict:
        p = dict(self.p)
        p["name"] = self.name.text().strip()
        p["desc"] = self.desc.text().strip()
        p["target"] = self.target.currentData()
        t = T.get(p["target"])
        if t is not None and (not p.get("icon") or p.get("icon") == "sliders"):
            p["icon"] = t.icon
        ev = dict(p.get("events") or {})
        ev["preset"] = self.preset.currentData() or ""
        ev.setdefault("values", {})
        p["events"] = ev
        return p


class RulesManager(QDialog):
    """Reglas del usuario, en orden de prioridad (gana la primera que coincide): nueva (desde esta carpeta),
    editar, activar, subir/bajar, borrar, y el interruptor general. Solo eligen dónde abrir: nunca hacen nada."""

    def __init__(self, cfg_dir: str, disc, store=None, parent=None, folder: str = "", target: str = "",
                 profile: str = ""):
        super().__init__(parent)
        from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QListWidget, QPushButton
        from workspace_context import rules as RU
        self.RU, self.cfg_dir, self.disc, self.store = RU, cfg_dir, disc, store
        self.folder, self.target, self.profile = folder, target, profile
        self.data = RU.load(cfg_dir)
        self.setWindowTitle("Reglas para abrir carpetas")
        self.resize(640, 460)
        v = QVBoxLayout(self)
        intro = QLabel("Si una carpeta cumple una regla, se propone abrirla donde dice la regla, por encima de lo "
                       "que adivina PhootFlow (nombre, análisis, IA). Gana la primera de la lista. Una carpeta que "
                       "ya trabajaste se abre donde la dejaste.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.on = QCheckBox("Usar mis reglas")
        self.on.setChecked(self.data["enabled"])
        self.on.toggled.connect(self._toggle_all)
        v.addWidget(self.on)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(lambda _r: self._sync())
        self.list.itemDoubleClicked.connect(lambda _i: self.edit())
        self.list.itemChanged.connect(self._checked)
        row.addWidget(self.list, 1)
        col = QVBoxLayout()
        self.b = {}
        for key, text, fn in (("new", "Nueva…", self.new), ("here", "Desde esta carpeta…", self.from_folder),
                              ("edit", "Editar…", self.edit), ("up", "Subir", lambda: self.move(-1)),
                              ("down", "Bajar", lambda: self.move(1)), ("del", "Borrar", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            col.addWidget(b)
            self.b[key] = b
        self.b["here"].setEnabled(bool(folder))
        col.addStretch(1)
        row.addLayout(col)
        v.addLayout(row, 1)
        close = QPushButton("Cerrar")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        v.addWidget(close, 0, Qt.AlignRight)
        self._fill()
        import shell_inside_old as OLD
        OLD.wear(self)

    def _save(self):
        self.RU.save(self.cfg_dir, self.data)

    def _fill(self, row: int = 0):
        from PySide6.QtWidgets import QListWidgetItem
        self.list.blockSignals(True)
        self.list.clear()
        for r in self.data["rules"]:
            it = QListWidgetItem(f"{r['name']} — {self.RU.describe(r)}" + ("  · sin preguntar" if r["direct"] else ""))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if r["enabled"] else Qt.Unchecked)
            self.list.addItem(it)
        self.list.blockSignals(False)
        if self.list.count():
            self.list.setCurrentRow(min(max(row, 0), self.list.count() - 1))
        self._sync()

    def _sync(self):
        i = self.list.currentRow()
        has = 0 <= i < len(self.data["rules"])
        for k in ("edit", "del"):
            self.b[k].setEnabled(has)
        self.b["up"].setEnabled(has and i > 0)
        self.b["down"].setEnabled(has and i < len(self.data["rules"]) - 1)
        self.list.setEnabled(self.data["enabled"])

    def _toggle_all(self, on: bool):
        self.data["enabled"] = on
        self._save()
        self._sync()

    def _checked(self, item):
        i = self.list.row(item)
        self.data["rules"][i]["enabled"] = item.checkState() == Qt.Checked
        self._save()

    def _editor(self, rule: dict, new: bool) -> dict | None:
        d = RuleEditor(rule, self.disc, self.store, self, new=new)
        return d.result_rule() if d.exec() == QDialog.Accepted else None

    def new(self):
        r = self._editor(self.RU.clean_rule({"then": {"target": self.target, "profile": self.profile}}), True)
        if r is not None:
            self.data["rules"].append(r)
            self._save()
            self._fill(len(self.data["rules"]) - 1)

    def from_folder(self):
        r = self._editor(self.RU.suggest_from_folder(self.folder, self.target, self.profile), True)
        if r is not None:
            self.data["rules"].append(r)
            self._save()
            self._fill(len(self.data["rules"]) - 1)

    def edit(self):
        i = self.list.currentRow()
        if not 0 <= i < len(self.data["rules"]):
            return
        r = self._editor(self.data["rules"][i], False)
        if r is not None:
            self.data["rules"][i] = r
            self._save()
            self._fill(i)

    def move(self, step: int):
        i = self.list.currentRow()
        j = i + step
        rules = self.data["rules"]
        if 0 <= i < len(rules) and 0 <= j < len(rules):
            rules[i], rules[j] = rules[j], rules[i]
            self._save()
            self._fill(j)

    def delete(self):
        i = self.list.currentRow()
        if 0 <= i < len(self.data["rules"]) and ask(self, f"¿Borrar la regla «{self.data['rules'][i]['name']}»?"):
            del self.data["rules"][i]
            self._save()
            self._fill(i)


class RuleEditor(QDialog):
    """Nombre, condiciones (separadas por comas), dónde abrir, con qué perfil y si se abre sin preguntar."""

    def __init__(self, rule: dict, disc, store=None, parent=None, new: bool = False):
        super().__init__(parent)
        from PySide6.QtWidgets import QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QLineEdit
        self.r = dict(rule)
        self.setWindowTitle("Nueva regla" if new else "Editar regla")
        self.resize(520, 0)
        f = QFormLayout(self)
        w = self.r["when"]
        self.name = QLineEdit(self.r["name"] if not new or self.r["name"] != "Regla sin nombre" else "")
        self.name.setPlaceholderText("Por ejemplo: Conciertos")
        self.c_name = QLineEdit(", ".join(w["name_contains"]))
        self.c_name.setPlaceholderText("concierto, sala, festival")
        self.c_path = QLineEdit(", ".join(w["path_contains"]))
        self.c_path.setPlaceholderText("Clientes\\Bodas")
        self.c_ext = QLineEdit(", ".join(w["exts"]))
        self.c_ext.setPlaceholderText(".pfvector, .nef")
        self.target = QComboBox()
        for t in disc.available:
            self.target.addItem(I.icon(t.icon), t.name, t.id)
        for a in disc.locked:
            self.target.addItem(I.icon("lock"), a.target.name + " (no está en tu licencia)", a.target.id)
        self.target.setCurrentIndex(max(self.target.findData(self.r["then"]["target"]), 0))
        self.profile = QComboBox()
        self.profile.addItem("Ninguno", "")
        for p in (store.all() if store is not None else []):
            self.profile.addItem(I.icon(p.get("icon") or "sliders"), p["name"], p["id"])
        self.profile.setCurrentIndex(max(self.profile.findData(self.r["then"]["profile"]), 0))
        self.direct = QCheckBox("Abrir sin preguntar (sin el selector)")
        self.direct.setChecked(self.r["direct"])
        self.err = QLabel("")
        self.err.setObjectName("faint")
        f.addRow("Nombre", self.name)
        f.addRow("El nombre contiene", self.c_name)
        f.addRow("La ruta contiene", self.c_path)
        f.addRow("Hay archivos", self.c_ext)
        f.addRow("Abrir en", self.target)
        f.addRow("Con el perfil", self.profile)
        f.addRow("", self.direct)
        f.addRow("", self.err)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Guardar")
        box.accepted.connect(self._ok)
        box.rejected.connect(self.reject)
        f.addRow(box)
        import shell_inside_old as OLD
        OLD.wear(self)

    def _ok(self):
        if not self.name.text().strip():
            self.err.setText("Ponle un nombre.")
            return
        if not (self.c_name.text().strip() or self.c_path.text().strip() or self.c_ext.text().strip()):
            self.err.setText("Hace falta al menos una condición.")
            return
        self.accept()

    def result_rule(self) -> dict:
        from workspace_context import rules as RU
        r = dict(self.r)
        r["name"] = self.name.text().strip()
        r["when"] = {**r.get("when", {}), "name_contains": self.c_name.text(), "path_contains": self.c_path.text(),
                     "exts": self.c_ext.text()}
        r["then"] = {**r.get("then", {}), "target": self.target.currentData(),
                     "profile": self.profile.currentData() or ""}
        r["direct"] = self.direct.isChecked()
        return RU.clean_rule(r)


class MemoryDialog(QDialog):
    """«Lo aprendido»: qué recuerda PhootFlow de tus elecciones (workspace_context.memory), apagarlo y olvidarlo.
    Solo palabras de nombres de carpeta y lo que elegiste; nunca fotos ni rutas completas."""

    def __init__(self, cfg_dir: str, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QListWidget, QPushButton
        from workspace_context import memory as MM
        self.MM, self.cfg_dir = MM, cfg_dir
        self.setWindowTitle("Lo que PhootFlow ha aprendido")
        self.resize(560, 420)
        v = QVBoxLayout(self)
        intro = QLabel("Cada vez que eliges dónde abrir una carpeta, PhootFlow recuerda las palabras de su nombre y "
                       "lo que elegiste, para proponerlo la próxima vez. Solo en este equipo. Tus reglas y las "
                       "carpetas ya trabajadas mandan sobre esto, y nunca abre nada solo.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.on = QCheckBox("Aprender de lo que elijo")
        self.on.setChecked(MM.load(cfg_dir)["enabled"])
        self.on.toggled.connect(lambda on: MM.set_enabled(cfg_dir, on))
        v.addWidget(self.on)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(lambda _r: self._sync())
        row.addWidget(self.list, 1)
        col = QVBoxLayout()
        self.b_word = QPushButton("Olvidar esta palabra")
        self.b_word.clicked.connect(self.forget_word)
        self.b_all = QPushButton("Olvidar todo lo aprendido…")
        self.b_all.clicked.connect(self.forget_all)
        col.addWidget(self.b_word)
        col.addWidget(self.b_all)
        col.addStretch(1)
        row.addLayout(col)
        v.addLayout(row, 1)
        close = QPushButton("Cerrar")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        v.addWidget(close, 0, Qt.AlignRight)
        self._fill()
        import shell_inside_old as OLD
        OLD.wear(self)

    def _fill(self):
        from PySide6.QtWidgets import QListWidgetItem
        self.list.clear()
        for r in self.MM.summary(self.cfg_dir):
            t = T.get(r["target"])
            it = QListWidgetItem(f"«{r['word']}» → {t.name if t else r['target']}   ({r['n']} veces, {r['last']})")
            it.setData(Qt.UserRole, r["word"])
            self.list.addItem(it)
        if not self.list.count():
            self.list.addItem("Todavía no ha aprendido nada.")
            self.list.item(0).setFlags(Qt.NoItemFlags)
        self._sync()

    def _word(self) -> str:
        it = self.list.currentItem()
        return (it.data(Qt.UserRole) or "") if it is not None else ""

    def _sync(self):
        self.b_word.setEnabled(bool(self._word()))
        self.b_all.setEnabled(bool(self.MM.summary(self.cfg_dir)))

    def forget_word(self):
        w = self._word()
        if w:
            self.MM.forget(self.cfg_dir, w)
            self._fill()

    def forget_all(self):
        if ask(self, "¿Olvidar todo lo aprendido? Tus reglas, perfiles y carpetas ya trabajadas no cambian."):
            self.MM.forget(self.cfg_dir)
            self._fill()
