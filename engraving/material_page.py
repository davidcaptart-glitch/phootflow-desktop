"""Páginas «Material» y «Operaciones» de ENGRAVING STUDIO (Qt). Lógica en engraving/materials, operations y
testgrid; estilo del kit (`workspaces.view_kit`), sin QSS ni colores propios (los cuadritos de color son los del
diseño).

- Material: tu biblioteca de materiales (tipo con su aviso de seguridad, grosor, color, máquina, notas y una receta
  por tipo de operación que solo escribes tú), «Usar en este trabajo» y la rejilla de prueba (crea un trabajo
  nuevo); en un trabajo de prueba, elegir la celda que ha quedado bien la guarda en la receta del material.
- Operaciones: el diseño repartido por colores, con tipo, potencia, velocidad, pasadas e intervalo; orden de
  trabajo, tomar los valores del material y la tabla en CSV.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import workspaces.view_kit as VK
from engraving import materials as MT
from engraving import model as EM
from engraving import operations as OP
from engraving import testgrid as TG
from textos import claro, coma, cuantos

TITLE = "ENGRAVING STUDIO"
LEVEL = {"error": "warn", "warn": "warn", "info": "muted"}


def _spin(lo: float, hi: float, decimals: int, suffix: str, step: float = 1.0, unset: bool = True):
    """Campo numérico; con `unset`, el mínimo se ve como «—» (sin valor: no hay valores por defecto)."""
    w = QDoubleSpinBox(decimals=decimals, minimum=lo, maximum=hi, suffix=suffix, singleStep=step)
    w.setLocale(QLocale())        # coma decimal también dentro de la tabla
    if unset:
        w.setSpecialValueText("—")
    w.setKeyboardTracking(False)
    return w


def _val(w) -> float | None:
    v = w.value()
    return None if v == w.minimum() and w.specialValueText() else v


def _set(w, v) -> None:
    w.blockSignals(True)
    w.setValue(w.minimum() if v is None else v)
    w.blockSignals(False)


def _swatch(color: str | None) -> QIcon:
    pm = QPixmap(14, 14)
    pm.fill(QColor(color) if color else Qt.transparent)
    return QIcon(pm)


# ====================================================================== Material
class MaterialPage(VK.Page):
    def __init__(self, view):
        super().__init__("Material", "Tu biblioteca de materiales. PhootFlow no trae potencias ni velocidades: "
                                     "cada máquina y cada lote son distintos. Escribe los tuyos o sácalos de una "
                                     "rejilla de prueba; el trabajo guarda una copia del material que uses.")
        self.view = view
        self.mat: dict | None = None
        self._loading = False

        self.b_use = self.primary("  Usar en este trabajo", "check",
                                  "Copia el material al trabajo y pone sus recetas en las operaciones")
        self.b_use.clicked.connect(self.use_in_job)
        self.job_note = VK.note("", "muted")
        self.add(self.job_note)
        self.job_warn = VK.note("", "warn")
        self.add(self.job_warn)

        # resultado de una prueba (solo en un trabajo de prueba)
        self.res_card = self.card("Resultado de la prueba")
        self.res_card.add(VK.note("Mira la pieza grabada y pulsa la celda que ha quedado como quieres: sus valores "
                                  "pasan a la receta del material, anotados como «de una prueba».", "muted"))
        self.res_grid = QGridLayout()
        self.res_grid.setSpacing(4)
        box = QWidget()
        box.setLayout(self.res_grid)
        self.res_card.add(box)
        self.res_info = VK.note("", "faint")
        self.res_card.add(self.res_info)

        lib_card, card = self.row("Tu biblioteca", "Ficha del material", stretches=(2, 3))
        lib_card.setMaximumWidth(420)
        self.list = QListWidget()
        self.list.setObjectName("list")
        self.list.setMinimumHeight(260)
        self.list.currentItemChanged.connect(lambda *_: self._pick())
        lib_card.add(self.list, 1)
        brow = QHBoxLayout()
        for text, icon, fn in (("Nuevo", "plus", self.new_material), ("Duplicar", "dupes", self.duplicate),
                               ("Apartar", "trash", self.delete)):
            b = VK.button(text, "ghost", icon)
            b.clicked.connect(fn)
            brow.addWidget(b)
            setattr(self, "b_" + {"Nuevo": "new", "Duplicar": "dup", "Apartar": "del"}[text], b)
        brow.addStretch(1)
        lib_card.add(self._wrap(brow))
        self.empty = VK.note("Todavía no tienes materiales. Crea uno con «Nuevo».", "empty")
        lib_card.add(self.empty)

        f = QFormLayout()
        self.f_name = QLineEdit()
        self.f_name.editingFinished.connect(lambda: self._edit("name"))
        f.addRow("Nombre", self.f_name)
        self.f_type = QComboBox()
        for fam in MT.catalog()["families"]:
            for t in [t for t in MT.types() if t["family"] == fam]:
                mark = {"ok": "", "caution": "  ⚠", "no": "  ⛔"}[t["laser"]]
                self.f_type.addItem(f"{fam} · {t['name']}{mark}", t["id"])
        self.f_type.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.f_type.setMinimumContentsLength(20)
        self.f_type.activated.connect(lambda _: self._edit("type"))
        f.addRow("Tipo", self.f_type)
        self.f_safety = VK.note("", "warn")
        f.addRow("", self.f_safety)
        self.f_thick = _spin(0, 200, 2, " mm", 0.5)
        self.f_thick.valueChanged.connect(lambda _: self._edit("thickness_mm"))
        f.addRow("Grosor", self.f_thick)
        self.f_color = QLineEdit()
        self.f_color.setPlaceholderText("p. ej. natural, negro, nogal…")
        self.f_color.editingFinished.connect(lambda: self._edit("color"))
        f.addRow("Color o acabado", self.f_color)
        self.f_machine = QLineEdit()
        self.f_machine.setPlaceholderText("La máquina con la que lo probaste")
        self.f_machine.editingFinished.connect(lambda: self._edit("machine"))
        f.addRow("Máquina", self.f_machine)
        self.f_notes = QLineEdit()
        self.f_notes.editingFinished.connect(lambda: self._edit("notes"))
        f.addRow("Notas", self.f_notes)
        self.form = QWidget()
        self.form.setLayout(f)
        card.add(self.form)
        card.add(VK.note("Recetas: lo que funciona en este material con tu máquina. «—» = sin ajustar.", "faint"))
        self.rec = {}
        g = QGridLayout()
        for c, h in enumerate(("", "Potencia", "Velocidad", "Pasadas", "Intervalo", "")):
            g.addWidget(VK.note(h, "faint"), 0, c)
        for r, (kind, name) in enumerate(MT.KINDS.items(), 1):
            lab = QLabel(name)
            lab.setToolTip(MT.KIND_HELP[kind])
            g.addWidget(lab, r, 0)
            w = {"power": _spin(0, 100, 1, " %"), "speed": _spin(0, MT.SPEED[1], 0, " mm/min", 100),
                 "passes": QSpinBox(minimum=1, maximum=MT.PASSES[1]),
                 "interval_mm": _spin(0, MT.INTERVAL[1], 3, " mm", 0.01)}
            w["passes"].setKeyboardTracking(False)
            for c, k in enumerate(("power", "speed", "passes", "interval_mm"), 1):
                g.addWidget(w[k], r, c)
                w[k].valueChanged.connect(lambda _v, kd=kind: self._edit_recipe(kd))
            if kind not in MT.NEEDS_INTERVAL:
                w["interval_mm"].setEnabled(False)
                w["interval_mm"].setToolTip("La imagen toma el intervalo de sus ppp; línea y corte no lo usan"
                                            if kind == "image" else "Línea y corte siguen el trazo: sin intervalo")
            w["src"] = VK.note("", "faint")
            g.addWidget(w["src"], r, 5)
            self.rec[kind] = w
        self.rec_box = QWidget()
        self.rec_box.setLayout(g)
        card.add(self.rec_box)

        test = self.card("Rejilla de prueba")
        test.add(VK.note("Crea un trabajo nuevo con una rejilla: cada fila una potencia y cada columna una "
                         "velocidad. Grábala en un recorte de este material, vuelve y elige la celda buena.", "muted"))
        tf = QFormLayout()
        self.t_kind = QComboBox()
        for k, n in TG.KINDS.items():
            self.t_kind.addItem(n, k)
        tf.addRow("Qué se prueba", self.t_kind)
        prow = QHBoxLayout()
        self.t_p0, self.t_p1 = _spin(0, 100, 0, " %"), _spin(0, 100, 0, " %")
        self.t_pn = QSpinBox(minimum=1, maximum=TG.MAX_STEPS, value=5)
        for w, t in ((self.t_p0, "de"), (self.t_p1, "a"), (self.t_pn, "filas")):
            prow.addWidget(QLabel(t))
            prow.addWidget(w)
        tf.addRow("Potencia", self._wrap(prow))
        srow = QHBoxLayout()
        self.t_s0, self.t_s1 = _spin(0, MT.SPEED[1], 0, " mm/min", 100), _spin(0, MT.SPEED[1], 0, " mm/min", 100)
        self.t_sn = QSpinBox(minimum=1, maximum=TG.MAX_STEPS, value=5)
        for w, t in ((self.t_s0, "de"), (self.t_s1, "a"), (self.t_sn, "columnas")):
            srow.addWidget(QLabel(t))
            srow.addWidget(w)
        tf.addRow("Velocidad", self._wrap(srow))
        self.t_passes = QSpinBox(minimum=1, maximum=MT.PASSES[1], value=1)
        tf.addRow("Pasadas", self.t_passes)
        self.t_interval = _spin(0, MT.INTERVAL[1], 3, " mm", 0.01)
        self.t_interval.setToolTip("Distancia entre líneas del relleno (y de las etiquetas). 0,1 mm = 254 ppp")
        tf.addRow("Intervalo", self.t_interval)
        self.t_cell = _spin(4, 40, 1, " mm", 1, unset=False)
        self.t_cell.setValue(10)
        tf.addRow("Celda", self.t_cell)
        self.t_labels = QCheckBox("Grabar las etiquetas con los valores")
        self.t_labels.setChecked(True)
        tf.addRow("", self.t_labels)
        box = QWidget()
        box.setLayout(tf)
        test.add(box)
        trow = QHBoxLayout()
        self.b_test = VK.button("  Crear la rejilla de prueba", "ghost", "plus")
        self.b_test.clicked.connect(self.create_test)
        trow.addWidget(self.b_test)
        self.t_size = VK.note("", "faint")
        trow.addWidget(self.t_size, 1)
        test.add(self._wrap(trow))
        self.t_err = VK.note("", "warn")
        test.add(self.t_err)
        for w in (self.t_p0, self.t_p1, self.t_s0, self.t_s1, self.t_interval, self.t_cell):
            w.valueChanged.connect(lambda _: self._test_info())
        for w in (self.t_pn, self.t_sn, self.t_passes):
            w.valueChanged.connect(lambda _: self._test_info())
        self.t_kind.currentIndexChanged.connect(lambda _: self._test_info())
        self.t_labels.toggled.connect(lambda _: self._test_info())

    @staticmethod
    def _wrap(lay) -> QWidget:
        w = QWidget()
        lay.setContentsMargins(0, 0, 0, 0)
        w.setLayout(lay)
        return w

    @property
    def doc(self):
        return self.view.doc

    @property
    def lib(self) -> MT.Library:
        return MT.Library(self.view.cfg)       # la carpeta de datos de la vista, aunque cambie

    # ------------------------------------------------------------------ refrescar
    def refresh(self, select: str | None = None) -> None:
        cur = select or (self.mat["id"] if self.mat else (self.doc or {}).get("material", {}) and
                         (self.doc.get("material") or {}).get("id"))
        self._loading = True
        self.list.clear()
        mats = self.lib.all()
        for m in mats:
            laser, _ = MT.safety(m)
            it = QListWidgetItem(("⛔ " if laser == "no" else "") + f"{m['name']}\n{MT.describe(m)}")
            it.setData(Qt.UserRole, m["id"])
            self.list.addItem(it)
            if m["id"] == cur:
                self.list.setCurrentItem(it)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self._loading = False
        self.empty.setVisible(not mats)
        self._pick()
        self._refresh_job()
        self._test_info()

    def _refresh_job(self) -> None:
        mat = (self.doc or {}).get("material")
        if self.doc is None:
            self.job_note.setText("Abre un trabajo para usar un material en él.")
            self.job_warn.setText("")
        elif not mat:
            self.job_note.setText("Este trabajo todavía no tiene material.")
            self.job_warn.setText("")
        else:
            when = time.strftime("%d/%m/%Y", time.localtime(mat.get("taken", 0)))
            self.job_note.setText(f"Este trabajo usa «{mat['name']}» (copiado el {when}).")
            stale = OP.material_stale(self.doc, self.lib)
            self.job_warn.setText("" if stale is False or TG.is_test(self.doc) else
                                  "Ese material ya no está en tu biblioteca: el trabajo conserva su copia."
                                  if stale is None else
                                  "Sus recetas han cambiado en la biblioteca: pulsa «Usar en este trabajo» para "
                                  "tomarlas de nuevo.")
        self.job_warn.setVisible(bool(self.job_warn.text()))
        self.b_use.setEnabled(self.doc is not None and self.mat is not None)
        self._refresh_result()

    def _refresh_result(self) -> None:
        is_test = self.doc is not None and TG.is_test(self.doc)
        self.res_card.setVisible(is_test)
        VK.clear_layout(self.res_grid)
        if not is_test:
            return
        t = self.doc["test"]
        for c, s in enumerate(t["speeds"]):
            self.res_grid.addWidget(VK.note(f"{coma(s):g}", "faint"), 0, c + 1, Qt.AlignCenter)
        for r, p in enumerate(t["powers"]):
            self.res_grid.addWidget(VK.note(f"{coma(p):g} %", "faint"), r + 1, 0)
            for c in range(len(t["speeds"])):
                b = QPushButton("✓" if t.get("chosen") == [r, c] else "")
                b.setObjectName("chip")
                b.setCheckable(True)
                b.setChecked(t.get("chosen") == [r, c])
                b.setFixedSize(34, 26)
                b.setToolTip(f"{coma(p):g} % · {coma(t['speeds'][c]):g} mm/min")
                b.clicked.connect(lambda _=False, rr=r, cc=c: self.choose(rr, cc))
                self.res_grid.addWidget(b, r + 1, c + 1)
        for i in range(self.res_grid.columnCount()):
            self.res_grid.setColumnStretch(i, 0)
        self.res_grid.setColumnStretch(len(t["speeds"]) + 1, 1)
        m = self.lib.get(t["material"])
        kind = MT.KINDS[t["kind"]].lower()
        if m is None:
            self.res_info.setText("El material de esta prueba ya no está en tu biblioteca.")
        elif t.get("chosen"):
            self.res_info.setText(f"Guardado en «{m['name']}» como receta de {kind}: "
                                  f"{MT.recipe_text(m['recipes'].get(t['kind']), t['kind'])}.")
        else:
            self.res_info.setText(f"Material: «{m['name']}». Filas = potencia, columnas = velocidad (mm/min).")

    def _pick(self) -> None:
        if self._loading:
            return
        it = self.list.currentItem()
        self.mat = self.lib.get(it.data(Qt.UserRole)) if it else None
        has = self.mat is not None
        for w in (self.form, self.rec_box, self.b_dup, self.b_del, self.b_test):
            w.setEnabled(has)
        self._loading = True
        m = self.mat or MT.clean({"name": ""})
        self.f_name.setText(m["name"] if has else "")
        i = self.f_type.findData(m["type"])
        self.f_type.setCurrentIndex(max(0, i))
        _set(self.f_thick, m.get("thickness_mm"))
        self.f_color.setText(m.get("color", ""))
        self.f_machine.setText(m.get("machine", ""))
        self.f_notes.setText(m.get("notes", ""))
        for kind, w in self.rec.items():
            r = m["recipes"].get(kind) or {}
            for k in ("power", "speed", "interval_mm"):
                _set(w[k], r.get(k) or None)
            w["passes"].blockSignals(True)
            w["passes"].setValue(int(r.get("passes") or 1))
            w["passes"].blockSignals(False)
            when = time.strftime("%d/%m/%Y", time.localtime(r["date"])) if r.get("date") else ""
            w["src"].setText(("de una prueba" if r.get("source") == "test" else "a mano") + (f" · {when}"
                                                                                         if when else "")
                             if MT.complete(r, kind) else "")
        self._loading = False
        self._safety()
        if self.doc is not None:
            self.b_use.setEnabled(has)

    def _safety(self) -> None:
        t = MT.type_of(self.f_type.currentData())
        self.f_safety.setText(("⛔ No grabar. " if t["laser"] == "no" else "⚠ " if t["laser"] == "caution" else "")
                              + t.get("warn", "") if (t.get("warn") or t["laser"] != "ok") else "")
        self.f_safety.setVisible(bool(self.f_safety.text()))

    # ------------------------------------------------------------------ biblioteca
    def _save(self) -> None:
        self.mat = self.lib.save(self.mat)
        it = self.list.currentItem()
        if it:
            it.setText(f"{self.mat['name']}\n{MT.describe(self.mat)}")
        self._refresh_job()

    def _edit(self, key: str) -> None:
        if self._loading or self.mat is None:
            return
        val = {"name": lambda: self.f_name.text().strip() or self.mat["name"],
               "type": self.f_type.currentData, "thickness_mm": lambda: _val(self.f_thick),
               "color": self.f_color.text, "machine": self.f_machine.text, "notes": self.f_notes.text}[key]()
        if self.mat.get(key) == val:
            return
        self.mat[key] = val
        self._save()
        if key == "type":
            self._safety()

    def _edit_recipe(self, kind: str) -> None:
        if self._loading or self.mat is None:
            return
        w = self.rec[kind]
        vals = {"power": _val(w["power"]), "speed": _val(w["speed"]), "passes": w["passes"].value(),
                "interval_mm": _val(w["interval_mm"]) if kind in MT.NEEDS_INTERVAL else None}
        if vals["power"] is None and vals["speed"] is None and vals["interval_mm"] is None:
            MT.set_recipe(self.mat, kind, None)
        else:
            MT.set_recipe(self.mat, kind, dict(vals, source="manual"))
        self._save()
        r = self.mat["recipes"].get(kind)
        w["src"].setText("a mano" if MT.complete(r, kind) else "")

    def new_material(self) -> None:
        name, ok = QInputDialog.getText(self, TITLE, "Nombre del material (p. ej. «Contrachapado de abedul 3 mm»):")
        if not ok or not name.strip():
            return
        m = self.lib.save(MT.new_material(name.strip()))
        self.refresh(select=m["id"])

    def duplicate(self) -> None:
        if self.mat:
            m = self.lib.duplicate(self.mat)
            self.refresh(select=m["id"])

    def delete(self) -> None:
        if not self.mat:
            return
        if QMessageBox.question(self, TITLE, f"¿Apartar «{self.mat['name']}» de la biblioteca?\nSe guarda en "
                                             "«materiales\\eliminados»; los trabajos que lo usan conservan su "
                                             "copia.") != QMessageBox.Yes:
            return
        self.lib.delete(self.mat["id"])
        self.mat = None
        self.refresh()

    # ------------------------------------------------------------------ trabajo
    def use_in_job(self) -> None:
        if self.doc is None or self.mat is None:
            return
        laser, why = MT.safety(self.mat)
        if laser == "no" and QMessageBox.warning(
                self, TITLE, f"{MT.type_of(self.mat['type'])['name']}: no se debe grabar con láser.\n\n{why}\n\n"
                             "¿Usarlo de todos modos en este trabajo?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.view.sync_operations()
        filled = OP.apply_material(self.doc, self.mat)
        self.view._changed(f"Material: {self.mat['name']}")
        self.view.saved_lbl.setText(f"Material en el trabajo · {cuantos(len(filled), 'operación', 'operaciones')} con sus valores" if filled else
                                    "Material en el trabajo. Aún no tiene recetas: escribe sus valores o haz una prueba")
        self._refresh_job()
        self.view._refresh_project()

    def choose(self, r: int, c: int) -> None:
        try:
            m = TG.choose(self.doc, r, c, self.lib)
        except ValueError as e:
            QMessageBox.information(self, TITLE, claro(e))
            self._refresh_result()
            return
        self.view._changed("Elegir celda de la prueba")
        self.refresh(select=m["id"])

    # ------------------------------------------------------------------ rejilla
    def spec(self) -> dict:
        kind = self.t_kind.currentData()
        p0, p1, s0, s1 = (_val(w) for w in (self.t_p0, self.t_p1, self.t_s0, self.t_s1))
        powers = TG.steps(p0, p1, self.t_pn.value(), True) if p0 is not None and p1 is not None else []
        speeds = TG.steps(s0, s1, self.t_sn.value(), True) if s0 is not None and s1 is not None else []
        return {"kind": kind, "powers": powers, "speeds": speeds, "passes": self.t_passes.value(),
                "interval_mm": _val(self.t_interval), "cell_mm": self.t_cell.value(),
                "labels": self.t_labels.isChecked()}

    def _test_info(self) -> None:
        s = self.spec()
        err = TG.validate(s)
        self.t_err.setText(" ".join(err))
        self.t_err.setVisible(bool(err) and any(_val(w) is not None for w in (self.t_p0, self.t_p1, self.t_s0,
                                                                                 self.t_s1)))
        if s["powers"] and s["speeds"]:
            L = TG.layout(s)
            self.t_size.setText(f"{len(s['powers'])} × {len(s['speeds'])} celdas · pieza de "
                                f"{L['w']:g} × {L['h']:g} mm".replace(".", ","))
        else:
            self.t_size.setText("")
        self.b_test.setEnabled(self.mat is not None and not err)

    def create_test(self) -> None:
        if self.mat is None:
            return
        try:
            job = TG.create_job(self.view.cfg, self.mat, self.spec())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo crear la prueba:\n{claro(e)}")
            return
        self.lib.save(self.mat)
        self.view.open_project(job["id"])
        self.view.show_section("operations")


# ====================================================================== Operaciones
COLS = ("", "Parte del diseño", "Tipo", "Potencia", "Velocidad", "Pasadas", "Intervalo", "Origen")
SOURCE = {None: "", "manual": "a mano", "material": "del material", "test": "de la prueba"}


class OperationsPage(VK.Page):
    def __init__(self, view):
        super().__init__("Operaciones", "El diseño, repartido por colores como en los programas de láser: cada "
                                        "color de relleno se barre, cada color de trazo se sigue y las fotos van "
                                        "aparte. El orden de la lista es el orden de trabajo.")
        self.view = view
        self._loading = False
        self.found: dict[str, dict] = {}
        self.b_take = self.primary("  Tomar los valores del material", "refresh",
                                   "Pone las recetas del material del trabajo en las operaciones que no has "
                                   "escrito a mano")
        self.b_take.clicked.connect(self.take_material)
        self.empty = VK.note("", "empty")
        self.add(self.empty)
        card = self.card("Operaciones", stretch=1)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)   # que no se corte la coma de los decimales
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        for c, w in ((0, 34), (2, 120), (3, 96), (4, 148), (5, 72), (6, 116)):
            self.table.setColumnWidth(c, w)
        self.table.setMinimumHeight(380)
        card.add(self.table, 1)
        row = QHBoxLayout()
        for text, icon, fn in (("Subir", "up", lambda: self.move(-1)), ("Bajar", "down", lambda: self.move(1)),
                               ("Orden habitual", "refresh", self.sort_default),
                               ("Guardar tabla CSV…", "save", self.save_csv)):
            b = VK.button(text, "ghost", icon)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        w = QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        w.setLayout(row)
        card.add(w)
        self.notes = QVBoxLayout()
        box = QWidget()
        self.notes.setContentsMargins(0, 0, 0, 0)
        box.setLayout(self.notes)
        self.add(box)
        self.fill()

    @property
    def doc(self):
        return self.view.doc

    def refresh(self) -> None:
        self.found = {}
        vd = None
        if self.doc is not None and EM.design_status(self.doc) in ("ok", "modified"):
            vd = self.view.sync_operations()
            if vd is not None:
                self.found = {e["key"]: e for e in OP.collect(vd)}
        ops = self.doc["operations"] if self.doc else []
        self.empty.setText("" if ops else "Abre un trabajo con diseño: sus colores aparecerán aquí."
                           if self.doc is None or vd is None else "El diseño todavía está vacío.")
        self.empty.setVisible(not ops)
        self.b_take.setEnabled(bool(ops) and bool((self.doc or {}).get("material")))
        self._fill(ops)
        self._issues(vd)

    def _fill(self, ops: list[dict]) -> None:
        sel = self._selected()
        self._loading = True
        for r in range(self.table.rowCount()):        # los de antes se borran tarde: que no se vean debajo
            for c in range(self.table.columnCount()):
                w = self.table.cellWidget(r, c)
                if w is not None:
                    w.hide()
        self.table.setRowCount(0)
        self.table.setRowCount(len(ops))
        for r, o in enumerate(ops):
            on = QCheckBox()
            on.setChecked(o["enabled"])
            on.setEnabled(not o["missing"])
            on.setToolTip("Grabar esta operación")
            on.toggled.connect(lambda v, i=o["id"]: self._set(i, "enabled", v, "Activar operación"))
            self.table.setCellWidget(r, 0, on)
            e = self.found.get(o["key"])
            n = f"{o['name']}" + (f"  ·  {cuantos(e['count'], 'elemento', 'elementos')}" if e else "  ·  ya no está en el diseño")
            it = QTableWidgetItem(_swatch(e["color"] if e else None), n)
            it.setData(Qt.UserRole, o["id"])
            self.table.setItem(r, 1, it)
            kind = QComboBox()
            src = o["key"].split(":", 1)[0]
            for k in OP.ALLOWED[src]:
                kind.addItem(OP.KINDS[k], k)
                kind.setItemData(kind.count() - 1, MT.KIND_HELP[k], Qt.ToolTipRole)
            kind.setCurrentIndex(kind.findData(o["kind"]))
            kind.activated.connect(lambda _i, i=o["id"], w=kind: self._set(i, "kind", w.currentData(),
                                                                           "Tipo de operación"))
            self.table.setCellWidget(r, 2, kind)
            for c, k, w in ((3, "power", _spin(0, 100, 1, " %")),
                            (4, "speed", _spin(0, MT.SPEED[1], 0, " mm/min", 100)),
                            (6, "interval_mm", _spin(0, MT.INTERVAL[1], 3, " mm", 0.01))):
                _set(w, o.get(k))
                if k == "interval_mm" and o["kind"] not in MT.NEEDS_INTERVAL:
                    w.setEnabled(False)
                    w.setToolTip("Sale de los ppp de cada foto" if o["kind"] == "image" else "No se usa")
                w.valueChanged.connect(lambda _v, i=o["id"], kk=k, ww=w: self._set(i, kk, _val(ww), "Valores"))
                self.table.setCellWidget(r, c, w)
            ps = QSpinBox(minimum=1, maximum=MT.PASSES[1], value=int(o.get("passes") or 1))
            ps.setKeyboardTracking(False)
            ps.valueChanged.connect(lambda v, i=o["id"]: self._set(i, "passes", v, "Pasadas"))
            self.table.setCellWidget(r, 5, ps)
            self.table.setItem(r, 7, QTableWidgetItem(SOURCE.get(o.get("source"), "")))
            for c in range(2, 7):
                self.table.cellWidget(r, c).setEnabled(not o["missing"] and self.table.cellWidget(r, c).isEnabled())
        self._loading = False
        if sel is not None:
            self._select(sel)

    def _issues(self, vd) -> None:
        VK.clear_layout(self.notes)
        if self.doc is None:
            return
        for i in OP.issues(self.doc, vd):
            self.notes.addWidget(VK.note(("⛔ " if i["level"] == "error" else "") + i["text"], LEVEL[i["level"]]))

    def _selected(self) -> str | None:
        r = self.table.currentRow()
        it = self.table.item(r, 1) if r >= 0 else None
        return it.data(Qt.UserRole) if it else None

    def _select(self, op_id: str) -> None:
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 1)
            if it and it.data(Qt.UserRole) == op_id:
                self.table.selectRow(r)
                return

    def _set(self, op_id: str, key: str, value, label: str) -> None:
        if self._loading or self.doc is None:
            return
        OP.update(self.doc, op_id, **{key: value})
        self.view._changed(label, key=f"op:{op_id}:{key}")
        if key == "kind":
            self._fill(self.doc["operations"])
        else:
            r = next((r for r in range(self.table.rowCount())
                      if self.table.item(r, 1).data(Qt.UserRole) == op_id), -1)
            if r >= 0:
                o = next(o for o in self.doc["operations"] if o["id"] == op_id)
                self.table.item(r, 7).setText(SOURCE.get(o.get("source"), ""))
        self._issues(self._design())
        self.view._refresh_project()

    def _design(self):
        try:
            return EM.load_design(self.doc)
        except (OSError, ValueError):
            return None

    def move(self, delta: int) -> None:
        op_id = self._selected()
        if op_id and OP.move(self.doc, op_id, delta):
            self.view._changed("Orden de las operaciones")
            self._fill(self.doc["operations"])
            self._select(op_id)

    def sort_default(self) -> None:
        if self.doc and self.doc["operations"]:
            OP.sort_default(self.doc)
            self.view._changed("Orden habitual")
            self._fill(self.doc["operations"])

    def take_material(self) -> None:
        if not self.doc or not self.doc.get("material"):
            return
        lib = MT.Library(self.view.cfg)
        m = lib.get(self.doc["material"]["id"]) or self.doc["material"]
        filled = OP.apply_material(self.doc, m, overwrite=False)
        self.view._changed("Valores del material")
        self.view.saved_lbl.setText(f"{cuantos(len(filled), 'operación', 'operaciones')} con los valores del material" if filled else
                                    "Este material no tiene recetas para estas operaciones: escríbelas en «Material»")
        self.refresh()
        self.view._refresh_project()

    def save_csv(self) -> None:
        if not self.doc or not self.doc["operations"]:
            return
        import os
        last = self.view.qs.value("engraving/export_dir", os.path.expanduser("~"))
        p, _ = QFileDialog.getSaveFileName(self, "Guardar la tabla de operaciones",
                                           os.path.join(last, EM._safe_name(self.doc["name"]) + "_operaciones.csv"),
                                           "CSV (*.csv)")
        if p:
            OP.export_csv(self.doc, p)
            self.view.saved_lbl.setText("Tabla de operaciones guardada")
