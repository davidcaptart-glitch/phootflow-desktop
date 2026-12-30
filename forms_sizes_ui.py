"""«Tamaños» en la ventana de FORMS: la tabla de una pieza y sus tallas, comprobarlas todas y guardarlas todas para otros programas. Lo que guarda cada fila es de
`forms.sizes`; aquí se trabaja sobre una copia y la pieza no cambia hasta «Usar este tamaño»."""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QMenu, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import settings_link as SL
import shell_inside as IN
import render_icons as RI
import theme as T
from forms import doc as D
from forms import draft as DR
from forms import sizes as SZ
from textos import claro

tr = SL.tr
NAME = 0
QSS = f"""
QTableWidget#fmSizes {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 9px; outline: 0; gridline-color: {T.LINE}; }}
QTableWidget#fmSizes::item {{ border: 0; padding: 0 10px; }}
QTableWidget#fmSizes::item:selected {{ background: {T.SURFACE_3}; color: {RI.STRONG}; }}
QTableWidget#fmSizes QHeaderView::section {{ background: {T.SURFACE}; border: 0; border-bottom: 1px solid {T.LINE}; color: {T.MUTED}; padding: 7px 10px; font-size: 11.5px; font-weight: 600; }}
"""


def box_text(bodies: list[dict]) -> str:
    """«60 × 40 × 5 mm», lo que ocupa todo junto."""
    from forms_view import num
    lo = [min(b["bbox"][0][k] for b in bodies) for k in range(3)]
    hi = [max(b["bbox"][1][k] for b in bodies) for k in range(3)]
    return " × ".join(num(b - a) for a, b in zip(lo, hi)) + " mm"


def fill(ui) -> None:
    """Lo de los tamaños en «Parámetros»: cuál es el de ahora y la puerta a la tabla."""
    from forms_panels import button, label
    v = ui.v
    rows = SZ.rows(v.part)
    ui.size_box = None
    if rows:
        c = ui.size_box = QComboBox()
        c.setAccessibleName(tr("Tamaño"))
        for r in rows:
            c.addItem(r["name"], r["id"])
        c.setCurrentIndex(max(0, c.findData(v.part["sizes"]["now"])))
        c.activated.connect(lambda i: v.use_size(c.itemData(i)))
        ui._row("Tamaño", c)
    ui.size_btn = button("Tabla de tamaños…" if rows else "Hacerla en varios tamaños…", v.sizes_dialog, "Una fila por tamaño, con lo que valen sus medidas y lo que lleva cada uno")
    ui.size_btn.setEnabled(bool(v.part["params"]))
    ui.p_lay.addWidget(ui.size_btn)


class SizesDialog(QDialog):
    def __init__(self, view):
        from forms_panels import button, label
        super().__init__(view)
        self.v, self.p, self.said, self.busy = view, copy.deepcopy(view.part), {}, False
        self.first = "sizes" not in self.p
        if self.first:
            SZ.add(self.p)
        SZ.sync(self.p)
        self.setWindowTitle(tr("Tamaños"))
        self.setStyleSheet(view.styleSheet() + QSS)
        self.setMinimumSize(720, 440)
        self.resize(900, 520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(10)
        lay.addWidget(label("Una pieza, varios tamaños", "fmTitle", False))
        lay.addWidget(label("Cada columna es una medida con nombre: escribe un número o una cuenta. La pieza no cambia hasta que uses un tamaño.", "fmBody"))
        t = self.table = QTableWidget()
        t.setObjectName("fmSizes")
        t.setAccessibleName(tr("Tamaños de la pieza"))
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(38)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.itemChanged.connect(self._wrote)
        t.itemSelectionChanged.connect(self._state)
        lay.addWidget(t, 1)
        row = QHBoxLayout()
        self.b_add = button("＋  Otro tamaño", self.add, "Igual que el elegido, para cambiarle lo que toque")
        self.b_has = button("Qué lleva…", self.ask_ops, "Operaciones que este tamaño no lleva: un agujero, una pestaña")
        self.b_off = button("Quitar", self.remove, "Quita el tamaño elegido. La pieza no se borra")
        self.b_check = button("Comprobar todos", self.check, "Hace cada tamaño y dice cuánto mide, o qué falla")
        self.b_save = button("Guardar todos…", self.save_all, "Un archivo por tamaño: STEP, STL, 3MF…")
        for b in (self.b_add, self.b_has, self.b_off):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.b_check)
        row.addWidget(self.b_save)
        lay.addLayout(row)
        self.say = label("", "fmHint")
        lay.addWidget(self.say)
        end = QHBoxLayout()
        end.addStretch(1)
        self.b_no = button("Cancelar", self.reject)
        self.b_keep = button("Guardar la tabla", self.keep, "La pieza se queda en el tamaño en que estaba")
        self.b_use = button("Usar este tamaño", self.use, "", True)
        for b in (self.b_no, self.b_keep, self.b_use):
            end.addWidget(b)
        lay.addLayout(end)
        for b in (self.b_add, self.b_has, self.b_off, self.b_check, self.b_save, self.b_no, self.b_keep, self.b_use):
            b.setAutoDefault(False)
        self._dress(lay)
        self.show_rows(self.p["sizes"]["now"])
        self.table.setFocus()

    def _dress(self, lay) -> None:
        """Con el marco nuevo, su letra, sus medidas y el color de FORMS; sin él, como las demás ventanas de FORMS."""
        if not IN.on(self.v):
            return
        fc = self.v.window().frame_c
        self.b_use.setObjectName("inMain")
        for i, name in ((0, "inTitle"), (1, "inSoft")):
            lay.itemAt(i).widget().setObjectName(name)
        self.say.setObjectName("inSoft")
        text, high = T.ui_css(T.UI_TEXT), 48 if fc.mode == "touch" else 40
        self.table.verticalHeader().setDefaultSectionSize(high)
        self.setStyleSheet(self.styleSheet() + f"""
QTableWidget#fmSizes, QTableWidget#fmSizes QHeaderView::section, QTableWidget#fmSizes QLineEdit {{ {text} font-size: 15px; }}
QTableWidget#fmSizes QHeaderView::section {{ color: {T.TEXT_SOFT}; font-size: 14px; }}
QTableWidget#fmSizes QLineEdit {{ border-radius: 0; min-height: 0; padding: 0 8px; }}
QTableWidget#fmSizes::item:selected {{ background: {T.SURFACE_3}; color: {RI.STRONG}; }}
QDialog {{ background: {T.SURFACE}; }}
""")
        IN.dress(self, "forms", fc.shade("forms"), fc.mode or "mouse")       # lo último: al cambiar el aspecto se rehace desde esta hoja

    # --- la tabla
    def ids(self) -> list[str]:
        return [r["id"] for r in SZ.rows(self.p)]

    def sid(self) -> str:
        i, ids = self.table.currentRow(), self.ids()
        return ids[i] if 0 <= i < len(ids) else ids[0]

    def show_rows(self, sid: str = "") -> None:
        from forms_panels import written
        t, names, sid = self.table, list(self.p["params"]), sid or self.sid()
        has = bool(self.p["sizes"]["ops"])
        self.cols = [None, *names, *(["ops"] if has else []), "out"]
        t.blockSignals(True)
        t.setColumnCount(len(self.cols))
        t.setHorizontalHeaderLabels([tr("Tamaño"), *names, *([tr("No lleva")] if has else []), tr("Cómo sale")])
        t.setRowCount(len(self.ids()))
        for i, r in enumerate(SZ.rows(self.p)):
            out, bad = self.said.get(r["id"], ("", False))
            ops = ", ".join(self.v.op_name(k) for k in r["off"]) or "—"
            for j, x in enumerate([r["name"], *(written(r["values"][k]) for k in names), *([ops] if has else []), out]):
                it = QTableWidgetItem(x)
                it.setSizeHint(QSize(90, 38))
                if j > len(names):
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                    it.setForeground(QColor(T.DANGER if bad and self.cols[j] == "out" else T.TEXT_SOFT))
                    it.setToolTip(x)
                t.setItem(i, j, it)
        h = t.horizontalHeader()
        for j in range(len(self.cols)):
            h.setSectionResizeMode(j, QHeaderView.Stretch if self.cols[j] == "out" else QHeaderView.ResizeToContents)
        t.setCurrentCell(self.ids().index(sid) if sid in self.ids() else 0, 0)
        t.blockSignals(False)
        self._state()

    def _state(self) -> None:
        for b in (self.b_add, self.b_has, self.b_check, self.b_save, self.b_keep, self.b_use):
            b.setEnabled(not self.busy)
        self.b_off.setEnabled(not self.busy and len(self.ids()) > 1)
        self.table.setEnabled(not self.busy)

    def _wrote(self, it) -> None:
        sid, name = self.ids()[it.row()], self.cols[it.column()]
        if name == "out" or name == "ops":                     # no se escriben: solo ha cambiado su color
            return
        self.say.setText("")
        try:
            if name is None:
                SZ.rename(self.p, sid, it.text())
            else:
                SZ.set_value(self.p, sid, name, self.read(it.text()))
                self.said.pop(sid, None)
        except ValueError as e:
            self.say.setText(claro(e))
        self.show_rows(sid)

    def read(self, text: str):
        if not text.strip():
            raise ValueError("Falta la medida: escríbela, o déjala como en otro tamaño")
        n = DR.number(text.strip().removesuffix("mm").strip())
        return text.strip().replace(",", ".") if n is None else n

    def add(self) -> None:
        try:
            self.show_rows(SZ.add(self.p, like=self.sid()))
        except ValueError as e:
            self.say.setText(claro(e))
            return
        self.table.editItem(self.table.item(self.table.currentRow(), NAME))

    def remove(self) -> None:
        sid = self.sid()
        self.said.pop(sid, None)
        SZ.remove(self.p, sid)
        self.show_rows(self.p["sizes"]["now"])

    def ops_menu(self) -> QMenu:
        sid, m = self.sid(), QMenu(self)
        for f in self.p["features"]:
            if f["type"] in ("sketch", "helper"):
                continue
            a = m.addAction(self.v.op_name(f["id"]))
            a.setCheckable(True)
            a.setChecked(SZ.has_op(self.p, sid, f))
            a.toggled.connect(lambda on, k=f["id"]: self.set_op(sid, k, on))
        return m

    def ask_ops(self) -> None:
        self.ops_menu().popup(self.b_has.mapToGlobal(self.b_has.rect().bottomLeft()))

    def set_op(self, sid: str, fid: str, on: bool) -> None:
        SZ.set_op(self.p, sid, fid, on)
        self.said.pop(sid, None)
        self.show_rows(sid)

    # --- todos a la vez
    def _work(self, one, done, text: str) -> None:
        """`one(id, pieza)` con cada tamaño, en otro hilo: un fallo no para los demás."""
        v, todo = self.v, [(k, SZ.at(self.p, k)) for k in self.ids()]

        def go():
            out = {}
            for k, p in todo:
                if v.cancel.is_set():
                    break
                try:
                    out[k] = one(k, p)
                except Exception as e:                         # noqa: BLE001 - se dice en su fila
                    out[k] = e
            return out

        def end(got, err):
            self.busy = False
            self.b_no.setText(tr("Cancelar"))
            if err is not None:
                self.say.setText(claro(err))
            else:
                done(got)
            self.show_rows()
        if v.work(go, end, text):
            self.busy = True
            self.say.setText(tr(text))
            self.b_no.setText(tr("Parar"))
            self._state()

    def check(self) -> None:
        s = self.v.s

        def one(_k, p):
            r = s.engine.call("rebuild", {**D.plan(p, common=s.doc["params"], files=s.files), "simple": True})
            return r["failed"][0]["message"] if r["failed"] else "", box_text(r["bodies"]) if r["bodies"] else tr("Sin volumen")

        def done(got):
            for k, r in got.items():
                self.said[k] = (claro(r), True) if isinstance(r, Exception) else (claro(r[0]), True) if r[0] else (r[1], False)
            bad = sum(b for _t, b in self.said.values())
            self.say.setText(tr("Todos salen bien.") if not bad else tr("Hay {} con un fallo: míralo en su fila.").format(bad))
        self._work(one, done, "Haciendo cada tamaño…")

    def save_all(self) -> None:
        import free_export as FE
        import free_export_ui as FEU
        from forms import out as O
        if FEU.deny(self.v, "forms", FE.PRINT, tr("Guardar para otros programas (STEP, IGES, STL, 3MF, OBJ, GLB)")):
            return                                             # versión gratuita (D-281)
        ext = self.v._format()
        if not ext or ext == ".dxf":
            return self.say.setText(tr("El desplegado se guarda de uno en uno, desde «Desplegar»") if ext else "")
        folder = QFileDialog.getExistingDirectory(self, tr("Dónde guardar los archivos"), self.v._start_dir())
        if not folder:
            return
        from forms_files import file_name
        v, paths, used = self.v, {}, set()
        for r in SZ.rows(self.p):
            base = file_name(f"{v.file_doc()['name']} - {r['name']}")
            path, n = os.path.join(folder, base + ext), 2
            while os.path.exists(path) or path.casefold() in used:             # nunca se pisa nada
                path, n = os.path.join(folder, f"{base} ({n}){ext}"), n + 1
            used.add(path.casefold())
            paths[r["id"]] = path
        files = v.STORE.project_dir(v.cfg, v.file_doc()["id"])

        def one(k, p):
            d = copy.deepcopy(v.s.doc)
            d["parts"][0] = p
            r = O.save(v.engine, O.tree(d, files), paths[k], cancel=v.cancel)
            return r["warnings"], tr("Guardado")

        def done(got):
            good = [paths[k] for k, r in got.items() if not isinstance(r, Exception)]
            for k, r in got.items():
                self.said[k] = (claro(r), True) if isinstance(r, Exception) else ("; ".join(r[0]), True) if r[0] else (r[1], False)
            if good:
                from export_visible import note_exports
                note_exports(good, v.path() if not v.fresh else "", "forms")
            self.say.setText(tr("Guardados {} de {} en {}").format(len(good), len(paths), folder))
        self._work(one, done, "Guardando cada tamaño…")

    # --- acabar
    def _commit(self, name: str) -> None:
        p = self.p

        def go(part):
            part.update({k: copy.deepcopy(p[k]) for k in ("params", "sizes", "features")})
        self.v.change(name, go)
        self.accept()

    def keep(self) -> None:
        self._commit("Tabla de tamaños")

    def use(self) -> None:
        sid = self.sid()
        SZ.use(self.p, sid)
        self._commit(tr("Tamaño «{}»").format(SZ.row(self.p, sid)["name"]))

    def reject(self) -> None:
        if self.busy:
            self.v.cancel.set()                                # acaba el que está haciendo y se queda con lo hecho
            return
        super().reject()


class SizesMixin:
    """Lo de los tamaños en `forms_view.FormsView`."""

    def use_size(self, sid: str) -> None:
        if sid == (self.part.get("sizes") or {}).get("now"):
            return
        self.change(tr("Tamaño «{}»").format(SZ.row(self.part, sid)["name"]), lambda p: SZ.use(p, sid))

    def sizes_dialog(self) -> SizesDialog | None:
        if not self.part["params"]:
            self.ui.say("Pon antes nombre a las medidas que cambian de un tamaño a otro, en «Parámetros»")
            return None
        if self.busy:
            self.ui.say(tr("Espera un momento: aún está calculando"))
            return None
        d = self.sizes = SizesDialog(self)
        d.open()
        return d
