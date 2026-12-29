"""ACADEMY E1 · editor de atajos de teclado (widget aparte; su sitio es Ajustes › Atajos, que pone la sesión de
diseño). Usa `academy.shortcuts` para perfiles, conflictos y teclas en vigor; colores y estilo, de `theme.py`.

    ed = ShortcutsEditor(cfg_dir)          # perfil, buscador, módulo, tabla y «Cambiar…» / «Por defecto»
    ed.changed.connect(...)                # tras guardar o cambiar de perfil

`ask_keys(parent, perfil, id)` es el diálogo de una acción: captura la tecla, dice con qué chocaría y no deja
guardar un conflicto nuevo. Los avisos y preguntas pasan por `_info`/`_ask`/`_ask_text`/`_ask_path`
(sustituibles en las pruebas).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView,
                               QInputDialog, QKeySequenceEdit, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from academy import shortcuts as SC
from actions import bind as AB
from actions import registry as R
from textos import claro

ALL = "Todos los módulos"
APPLY_NOTE = "Los cambios valen del todo al volver a abrir PhootFlow."


def _label(text: str, kind: str = "muted") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(kind)
    lab.setWordWrap(True)
    return lab


class KeyDialog(QDialog):
    """Teclas de una acción: la principal y, si hay, otra; dice con qué chocarían."""

    def __init__(self, profile: dict, aid: str, parent=None):
        super().__init__(parent)
        self.profile, self.aid = profile, aid
        a = R.get(aid)
        self.setWindowTitle("Cambiar la tecla")
        v = QVBoxLayout(self)
        v.addWidget(QLabel(f"{AB.ENV_NAMES.get(a.env, a.env)} › {a.name}"))
        v.addWidget(_label("Por defecto: " + (AB.display_keys(a.keys) or "sin tecla")))
        cur = SC.effective(aid, profile)
        self.edits = []
        for i in range(2):
            e = QKeySequenceEdit(QKeySequence(cur[i]) if i < len(cur) else QKeySequence())
            e.setMaximumSequenceLength(1)
            e.keySequenceChanged.connect(self._check)
            self.edits.append(e)
            v.addWidget(e)
        self.warn = _label("", "warn")
        v.addWidget(self.warn)
        row = QHBoxLayout()
        none = QPushButton("Sin tecla")
        none.clicked.connect(lambda: [e.clear() for e in self.edits])
        dflt = QPushButton("Por defecto")
        dflt.clicked.connect(self._default)
        row.addWidget(none)
        row.addWidget(dflt)
        row.addStretch(1)
        v.addLayout(row)
        self.box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.box.button(QDialogButtonBox.Ok).setObjectName("primary")
        self.box.accepted.connect(self.accept)
        self.box.rejected.connect(self.reject)
        v.addWidget(self.box)
        self._check()

    def _default(self) -> None:
        keys = R.get(self.aid).keys
        for i, e in enumerate(self.edits):
            e.setKeySequence(QKeySequence(keys[i]) if i < len(keys) else QKeySequence())

    def keys(self) -> list[str]:
        out = []
        for e in self.edits:
            s = e.keySequence().toString(QKeySequence.PortableText)
            if s:
                out.append(s)
        return SC.normalize(out)

    def problems(self) -> list[str]:
        out = []
        for k in self.keys():
            for other in SC.clashes(self.profile, self.aid, k):
                b = R.get(other)
                out.append(f"«{AB.display_keys([k])}» ya es «{b.name}» ({AB.ENV_NAMES.get(b.env, b.env)})")
        return out

    def _check(self, *_) -> None:
        p = self.problems()
        self.warn.setText("\n".join(p))
        self.box.button(QDialogButtonBox.Ok).setEnabled(not p)


def ask_keys(parent, profile: dict, aid: str) -> list[str] | None:
    dlg = KeyDialog(profile, aid, parent)
    return dlg.keys() if dlg.exec() == QDialog.Accepted else None


class ShortcutsEditor(QWidget):
    changed = Signal()

    def retone(self, tone: str) -> None:
        """Con la letra del marco nuevo, los cinco botones del perfil no cabían en 1366: menos relleno."""
        for b in (self.btn_new, self.btn_duplicate, self.btn_delete, self.btn_export, self.btn_import):
            b.setStyleSheet("padding: 0 4px;" if tone else "")
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon if tone else QComboBox.AdjustToContentsOnFirstShow)
        self.combo.setMinimumContentsLength(6 if tone else 0)

    def __init__(self, cfg_dir: str, parent=None):
        super().__init__(parent)
        self.cfg = cfg_dir
        R.load_builtin()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(QLabel("Perfil"))
        self.combo = QComboBox()
        self.combo.activated.connect(self._pick)
        top.addWidget(self.combo, 1)
        for text, fn in (("Nuevo…", self.new), ("Duplicar…", self.duplicate), ("Borrar", self.delete),
                         ("Exportar…", self.export), ("Importar…", self.import_)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
            setattr(self, "btn_" + fn.__name__.rstrip("_"), b)
        v.addLayout(top)
        self.inspired = _label("")
        v.addWidget(self.inspired)
        flt = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar una acción o una tecla…")
        self.search.textChanged.connect(self.refresh)
        self.module = QComboBox()
        self.module.addItem(ALL, None)
        for e in R.envs():
            if any(a.keys or SC.editable(a) for a in R.actions(e)):
                self.module.addItem(AB.ENV_NAMES.get(e, e), e)
        self.module.currentIndexChanged.connect(self.refresh)
        flt.addWidget(self.search, 1)
        flt.addWidget(self.module)
        v.addLayout(flt)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["MÓDULO", "ACCIÓN", "TECLAS"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.cellDoubleClicked.connect(lambda r, c: self.edit_row(r))
        v.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        self.btn_change = QPushButton("Cambiar…")
        self.btn_change.setObjectName("primary")
        self.btn_change.clicked.connect(lambda: self.edit_row(self.table.currentRow()))
        self.btn_reset = QPushButton("Por defecto")
        self.btn_reset.clicked.connect(self.reset_row)
        self.note = _label(APPLY_NOTE)
        bottom.addWidget(self.btn_change)
        bottom.addWidget(self.btn_reset)
        bottom.addWidget(self.note, 1)
        v.addLayout(bottom)
        self.fill_profiles()

    # ------------------------------------------------------------------ avisos (sustituibles)
    def _info(self, text: str) -> None:
        QMessageBox.information(self, "Atajos de teclado", text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, "Atajos de teclado", text) == QMessageBox.Yes

    def _ask_text(self, label: str, text: str = "") -> str | None:
        s, ok = QInputDialog.getText(self, "Atajos de teclado", label, text=text)
        return s.strip() if ok and s.strip() else None

    def _ask_path(self, save: bool, name: str = "") -> str | None:
        flt = f"Perfil de atajos (*{SC.EXPORT_EXT})"
        if save:
            p, _ = QFileDialog.getSaveFileName(self, "Exportar el perfil", name + SC.EXPORT_EXT, flt)
        else:
            p, _ = QFileDialog.getOpenFileName(self, "Importar un perfil", "", flt)
        return p or None

    def _ask_keys(self, aid: str) -> list[str] | None:
        return ask_keys(self, self.profile, aid)

    # ------------------------------------------------------------------ perfiles
    @property
    def profile(self) -> dict:
        return SC.get(self.cfg, self.combo.currentData()) or {"id": SC.DEFAULT, "bindings": {}}

    def fill_profiles(self, select: str | None = None) -> None:
        act = SC.active_id(self.cfg)
        select = select or act
        self.combo.blockSignals(True)
        self.combo.clear()
        for pid, p in SC.profiles(self.cfg).items():
            tag = " (en uso)" if pid == act else ""
            self.combo.addItem(p["name"] + tag, pid)
        i = self.combo.findData(select)
        self.combo.setCurrentIndex(max(0, i))
        self.combo.blockSignals(False)
        self._pick()

    def _pick(self, *_) -> None:
        p = self.profile
        if SC.active_id(self.cfg) != p["id"]:
            SC.set_active(self.cfg, p["id"])
            self.fill_profiles(p["id"])
            self.changed.emit()
            return
        self.inspired.setText(f"Parecido a {p['inspired_by']}" if p.get("inspired_by") else "")
        self.inspired.setVisible(bool(p.get("inspired_by")))
        self.btn_delete.setEnabled(p.get("origin") in ("propio", "modificado"))
        self.btn_delete.setText("Restaurar" if p.get("origin") == "modificado" else "Borrar")
        self.refresh()

    def new(self) -> None:
        name = self._ask_text("Nombre del perfil nuevo:")
        if name:
            p = SC.new_profile(self.cfg, name)
            SC.set_active(self.cfg, p["id"])
            self.fill_profiles(p["id"])
            self.changed.emit()

    def duplicate(self) -> None:
        name = self._ask_text("Nombre de la copia:", self.profile["name"] + " (copia)")
        if name:
            p = SC.new_profile(self.cfg, name, base=self.profile["id"])
            SC.set_active(self.cfg, p["id"])
            self.fill_profiles(p["id"])
            self.changed.emit()

    def delete(self) -> None:
        p = self.profile
        what = "volver a las teclas de siempre de" if p.get("origin") == "modificado" else "borrar"
        if self._ask(f"¿Seguro que quieres {what} «{p['name']}»?"):
            SC.delete(self.cfg, p["id"])
            self.fill_profiles()
            self.changed.emit()

    def export(self) -> None:
        path = self._ask_path(True, self.profile["id"])
        if path:
            self._info("Guardado en " + SC.export(self.cfg, self.profile["id"], path))

    def import_(self) -> None:
        path = self._ask_path(False)
        if not path:
            return
        try:
            p = SC.import_file(self.cfg, path)
        except (OSError, ValueError) as e:
            self._info(f"No se pudo importar: {claro(e)}")
            return
        SC.set_active(self.cfg, p["id"])
        self.fill_profiles(p["id"])
        self.changed.emit()
        bad = SC.new_conflicts(p)
        if bad:
            self._info(f"Este perfil tiene {len(bad)} teclas que hacen dos cosas a la vez; cámbialas aquí.")

    # ------------------------------------------------------------------ tabla
    def refresh(self, *_) -> None:
        self.rows = SC.rows(self.profile, self.module.currentData(), self.search.text())
        # «ajustar al contenido» vuelve a medir la columna entera con cada celda: con cientos de atajos, 25 s
        hh = self.table.horizontalHeader()
        modes = [hh.sectionResizeMode(c) for c in range(self.table.columnCount())]
        for c in range(self.table.columnCount()):
            hh.setSectionResizeMode(c, QHeaderView.Fixed)
        self.table.setUpdatesEnabled(False)
        try:
            self._fill_rows()
        finally:
            for c, m in enumerate(modes):
                hh.setSectionResizeMode(c, m)                 # se mide una vez, ya lleno
            self.table.setUpdatesEnabled(True)

    def _fill_rows(self) -> None:
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            keys = AB.display_keys(r["keys"]) or "—"
            cells = [r["module"], r["name"], keys + ("  •" if r["changed"] else "")]
            for j, text in enumerate(cells):
                it = QTableWidgetItem(text)
                if not r["editable"]:
                    it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
                    it.setToolTip(SC.FIXED_WHY)
                elif r["changed"]:
                    it.setToolTip("Por defecto: " + (AB.display_keys(r["default"]) or "sin tecla"))
                self.table.setItem(i, j, it)

    def _row(self, i: int) -> dict | None:
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def _store(self, p: dict) -> bool:
        try:
            SC.save(self.cfg, p)
        except SC.ShortcutError as e:
            self._info(claro(e))
            return False
        self.fill_profiles(p["id"])
        self.changed.emit()
        return True

    def edit_row(self, i: int) -> None:
        r = self._row(i)
        if r is None:
            return
        if not r["editable"]:
            self._info(SC.FIXED_WHY)
            return
        keys = self._ask_keys(r["id"])
        if keys is not None:
            self._store(SC.set_keys(self.profile, r["id"], keys))

    def reset_row(self) -> None:
        r = self._row(self.table.currentRow())
        if r is not None and r["editable"] and r["changed"]:
            self._store(SC.set_keys(self.profile, r["id"], R.get(r["id"]).keys))
