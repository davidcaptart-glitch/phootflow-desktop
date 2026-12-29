"""DTF PRODUCTION · Preparar (Qt): la pila de pasos de un diseño con su vista previa. Lógica en dtf/prep.py.

El original nunca se toca: los pasos se guardan en el diseño (`design["steps"]`) y se aplican al vuelo. La vista
previa (≤ 1024 px) se calcula en un hilo con un contador de generación: un resultado viejo nunca pisa uno nuevo.
«Guardar PNG preparado…» calcula la imagen a resolución completa (con la IA de ampliar, si está) y la escribe en
otro archivo con los ppp de su tamaño de impresión.
"""
from __future__ import annotations

import copy
import os
import threading

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

import dtf.model as DM
import dtf.prep as DP
import dtf.profile as DPF
import dtf.store as DS
import production_core as PC
import theme
import ui as UI
import workspaces.view_kit as VK
from textos import claro, coma

# parámetro: (texto, mínimo, máximo, paso, sufijo); los de lista van en CHOICES
PARAMS = {
    "tolerance": ("Tolerancia", 1, 120, 1, ""), "feather": ("Suavizado del borde", 0, 10, 0.1, ""),
    "margin_px": ("Margen", 0, 2000, 1, " px"), "angle": ("Ángulo", -360, 360, 0.5, "°"),
    "brightness": ("Brillo", -100, 100, 1, ""), "contrast": ("Contraste", -100, 100, 1, ""),
    "saturation": ("Saturación", -100, 100, 1, ""), "strength": ("Intensidad", 1, 100, 1, ""),
    "factor": ("Ampliar", 1, 4, 0.5, " ×"), "threshold": ("Umbral del alfa", 1, 254, 1, ""),
    "despeckle_px": ("Quitar motas menores de", 0, 100000, 10, " px²"),
    "fill_px": ("Rellenar huecos menores de", 0, 100000, 10, " px²"), "shrink_px": ("Encoger el borde", 0, 50, 1, " px"),
}
CHOICES = {"method": ("Método", DP.METHODS), "axis": ("Eje", {"h": "Izquierda-derecha", "v": "Arriba-abajo"})}
BOOLS = {"ai": "Con IA (si su modelo está descargado)", "decontaminate": "Quitar el color del fondo antiguo"}
# fondos de la vista previa (contenido, no interfaz): cuadros o el color de la prenda, como RGB
GARMENTS = {"white": (255, 255, 255), "black": (17, 17, 17)}
BACKGROUNDS = (("checker", "Cuadros (transparente)"), ("white", "Prenda blanca"), ("black", "Prenda negra"),
               ("custom", "Color de la prenda…"))


ISSUE_COLORS = {PC.ERROR: theme.DANGER, PC.WARNING: theme.WARN, PC.INFO: theme.MUTED}


class _Bridge(QObject):
    done = Signal(int, object, object)      # generación, (antes, después) o None, error


class Preview(QWidget):
    """Lienzo: fondo de la prenda (o cuadros) y la imagen encajada; semitransparencias marcadas si se pide."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 260)
        self.img: QImage | None = None
        self.overlay: QImage | None = None
        self.bg = "checker"
        self.note = ""
        self.img_rect = QRectF()

    def to_image(self, pos) -> tuple[float, float] | None:
        """Punto del lienzo → (x, y) 0..1 de la imagen mostrada (None si no hay imagen)."""
        r = self.img_rect
        if self.img is None or r.width() <= 0:
            return None
        return (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()

    def set_image(self, rgba: np.ndarray | None, mark_semi: bool = False, limits: tuple = (8, 247)) -> None:
        if rgba is None:
            self.img = self.overlay = None
        else:
            a = np.ascontiguousarray(rgba)
            self.img = QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format_RGBA8888).copy()
            self.overlay = None
            if mark_semi:
                semi = (a[..., 3] > limits[0]) & (a[..., 3] < limits[1])
                if semi.any():
                    o = np.zeros_like(a)
                    o[semi] = (245, 13, 138, 230)
                    self.overlay = QImage(o.data, o.shape[1], o.shape[0], o.shape[1] * 4,
                                          QImage.Format_RGBA8888).copy()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        if self.img is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.note or "Sin vista previa")
            return
        iw, ih = self.img.width(), self.img.height()
        s = min((self.width() - 24) / iw, (self.height() - 24) / ih)
        w, h = iw * s, ih * s
        r = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        self.img_rect = r
        if self.bg == "checker":
            tile = QPixmap(16, 16)
            tile.fill(QColor(200, 200, 200))
            tp = QPainter(tile)
            tp.fillRect(0, 0, 8, 8, QColor(240, 240, 240))
            tp.fillRect(8, 8, 8, 8, QColor(240, 240, 240))
            tp.end()
            p.fillRect(r, QBrush(tile))
        else:
            p.fillRect(r, QColor(*GARMENTS[self.bg]) if self.bg in GARMENTS else QColor(self.bg))
        p.setRenderHint(QPainter.SmoothPixmapTransform, s < 1)
        p.drawImage(r, self.img)
        if self.overlay is not None:
            p.drawImage(r, self.overlay)
        edge = QColor(theme.TEXT_STRONG)
        edge.setAlpha(60)
        p.setPen(edge)
        p.drawRect(r)
        if self.note:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QPointF(12, self.height() - 10), self.note)


class PrepPage(VK.Page):
    """Página «Preparar» de DtfView. `view` da el trabajo (`doc`), `_changed`, `cfg`, avisos y perfiles."""

    def __init__(self, view):
        super().__init__("Preparar", "Pasos que se aplican al vuelo sobre el diseño: el archivo original no se toca.")
        self.view = view
        self.cache = DP.PrepCache()
        self.bridge = _Bridge()
        self.bridge.done.connect(self._rendered)
        self.gen = 0
        self.result: DP.Result | None = None
        self.before: np.ndarray | None = None
        self._loading = False
        self._busy = False
        self.timer = QTimer(self, singleShot=True, interval=180, timeout=self.render)

        tools = UI.FlowLayout()
        self.quick: list[QPushButton] = []
        top = QHBoxLayout()
        self.design_box = QComboBox(self)
        self.design_box.setMinimumWidth(260)
        self.design_box.activated.connect(lambda _: self._pick(self.design_box.currentData()))
        self.design_box.hide()               # se elige en la tira de diseños
        for kind in ("remove_bg", "trim", "adjust", "edges"):      # los pasos de casi siempre, a un clic
            b = QPushButton(DP.STEPS[kind][0])
            b.setObjectName("chip")
            b.setToolTip(DP.STEPS[kind][2])
            b.clicked.connect(lambda _=False, k=kind: self.add_step(k))
            self.quick.append(b)
            tools.addWidget(b)
        self.bg_box = QComboBox()
        for k, text in BACKGROUNDS:
            self.bg_box.addItem(text, k)
        self.bg_box.activated.connect(self._bg)
        top.addWidget(self.bg_box)
        self.c_before = QCheckBox("Ver el original")
        self.c_before.toggled.connect(lambda _: self._show())
        self.c_semi = QCheckBox("Marcar semitransparencias")
        self.c_semi.setToolTip("En magenta, los píxeles a medias: en DTF salen con halo o sin blanco.")
        self.c_semi.toggled.connect(lambda _: self._show())
        top.addWidget(self.c_before)
        top.addWidget(self.c_semi)
        card = self.card(stretch=1)
        top.addStretch(1)
        card.add(tools)
        card.add(top)
        self.preview = Preview()
        side = self.side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.addWidget(self._title("PASOS (EL ORIGINAL NO SE TOCA)"))
        self.steps = QListWidget()
        self.steps.setObjectName("list")
        self.steps.setFixedHeight(132)
        self.steps.currentRowChanged.connect(lambda _: self._load_params())
        self.steps.itemChanged.connect(self._toggled)
        sv.addWidget(self.steps)
        row = QHBoxLayout()
        self.b_add = QPushButton("＋ Paso")
        menu = QMenu(self.b_add)
        for kind, (name, _, tip) in DP.STEPS.items():
            a = menu.addAction(name, lambda k=kind: self.add_step(k))
            a.setToolTip(tip)
        menu.setToolTipsVisible(True)
        self.b_add.setMenu(menu)
        self.b_up, self.b_down, self.b_del = QPushButton("↑"), QPushButton("↓"), QPushButton("Quitar")
        self.b_up.clicked.connect(lambda: self.move_step(-1))
        self.b_down.clicked.connect(lambda: self.move_step(1))
        self.b_del.clicked.connect(self.remove_step)
        for b in (self.b_add, self.b_up, self.b_down, self.b_del):
            b.setObjectName("ghost")
            row.addWidget(b)
        row.addStretch(1)
        sv.addLayout(row)
        self.p_help = QLabel("")
        self.p_help.setObjectName("muted")
        self.p_help.setWordWrap(True)
        sv.addWidget(self.p_help)
        self.p_box = QWidget()
        self.p_form = QFormLayout(self.p_box)
        self.p_form.setContentsMargins(0, 0, 0, 0)
        self.p_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        sv.addWidget(self.p_box)
        sv.addWidget(self._title("RESULTADO"))
        self.info = QLabel("")
        self.info.setWordWrap(True)
        sv.addWidget(self.info)
        fit = UI.FlowLayout()
        self.b_fit = QPushButton("Ajustar el alto a la imagen")
        self.b_fit.setToolTip("Conserva el ancho en mm y adapta el alto a la proporción del resultado")
        self.b_fit.clicked.connect(self.fit_size)
        self.b_png = QPushButton("Guardar PNG preparado…")
        self.b_png.setToolTip("A resolución completa, en un archivo nuevo, con los ppp de su tamaño de impresión")
        self.b_png.clicked.connect(lambda: self.export_png())
        for b in (self.b_fit, self.b_png):
            b.setObjectName("ghost")
            fit.addWidget(b)
        sv.addLayout(fit)
        self.issues = QListWidget()
        self.issues.setObjectName("list")
        self.issues.setWordWrap(True)
        sv.addWidget(self.issues, 1)
        sv.addWidget(self._title("RECETAS"))
        rr = UI.FlowLayout()
        self.b_recipe = QPushButton("Aplicar receta")
        self.recipe_menu = QMenu(self.b_recipe)
        self.recipe_menu.aboutToShow.connect(self._fill_recipes)
        self.b_recipe.setMenu(self.recipe_menu)
        self.b_save_recipe = QPushButton("Guardar como receta…")
        self.b_save_recipe.clicked.connect(self.save_recipe)
        self.b_all = QPushButton("Copiar a todos los diseños")
        self.b_all.setToolTip("Sustituye los pasos de los demás diseños de este trabajo por estos")
        self.b_all.clicked.connect(self.copy_to_all)
        for b in (self.b_recipe, self.b_save_recipe, self.b_all):
            b.setObjectName("ghost")
            rr.addWidget(b)
        sv.addLayout(rr)
        card.add(self.preview, 1)
        self.did: str | None = None

    @staticmethod
    def _title(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("blockTitle")
        return lab

    def _later(self) -> None:
        """Recalcula la vista previa en un momento (en las pruebas, `sync_render`, al instante)."""
        if getattr(self.view, "sync_render", False):
            self.render()
        else:
            self.timer.start()

    # ------------------------------------------------------------------ datos
    def design(self) -> dict | None:
        doc = self.view.doc
        return DM.design(doc, self.did) if (doc and self.did) else None

    def profile(self) -> dict:
        doc = self.view.doc or {}
        return next((p for p in self.view._profiles() if p.get("id") == doc.get("profile")), {})

    def dpi(self) -> float:
        return DPF.dpi(self.profile())

    def _commit(self, label: str, key: str | None = None, render: bool = True) -> None:
        self.view._changed(label, key)
        self._fill_steps()
        if render:
            self._later()

    def _pick(self, did) -> None:
        if did != self.did:
            self.did = did
            self.result = self.before = None
            self.refresh()

    def refresh(self) -> None:
        """Rehace la página desde el trabajo (al entrar, al deshacer, al cambiar de diseño)."""
        doc = self.view.doc
        self._loading = True
        try:
            self.design_box.clear()
            for d in (doc or {}).get("designs", []):
                self.design_box.addItem(d["name"], d["id"])
            if doc is None or not doc["designs"]:
                self.did = None
            elif self.design() is None:
                self.did = doc["designs"][0]["id"]
            self.design_box.setCurrentIndex(max(0, self.design_box.findData(self.did)))
        finally:
            self._loading = False
        on = self.design() is not None
        for w in (self.b_add, self.b_up, self.b_down, self.b_del, self.b_fit, self.b_png, self.b_recipe,
                  self.b_save_recipe, self.b_all, self.steps, self.p_box, *self.quick):
            w.setEnabled(on)
        self._fill_steps()
        if not on:
            self.preview.note = "Abre un trabajo y añade diseños para prepararlos." if doc is None else \
                "Este trabajo todavía no tiene diseños."
            self.preview.set_image(None)
            self.info.setText("")
            self.issues.clear()
            return
        self._later()

    def _fill_steps(self) -> None:
        d = self.design()
        row = self.steps.currentRow()
        self._loading = True
        try:
            self.steps.clear()
            for s in (d or {}).get("steps", []):
                it = QListWidgetItem(DP.describe(s))
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if s["on"] else Qt.Unchecked)
                it.setData(Qt.UserRole, s["id"])
                it.setToolTip(DP.STEPS[s["type"]][2])
                self.steps.addItem(it)
            if self.steps.count():
                self.steps.setCurrentRow(min(max(row, 0), self.steps.count() - 1))
        finally:
            self._loading = False
        self._load_params()

    def _step(self) -> dict | None:
        d, it = self.design(), self.steps.currentItem()
        if d is None or it is None:
            return None
        return next((s for s in d["steps"] if s["id"] == it.data(Qt.UserRole)), None)

    # ------------------------------------------------------------------ pasos
    def add_step(self, kind: str) -> dict | None:
        d = self.design()
        if d is None:
            return None
        s = DP.new_step(kind)
        d["steps"].append(s)
        self._commit("Paso: " + DP.STEPS[kind][0])
        self.steps.setCurrentRow(self.steps.count() - 1)
        return s

    def move_step(self, delta: int) -> None:
        d, s = self.design(), self._step()
        if s is None:
            return
        i = d["steps"].index(s)
        j = i + delta
        if 0 <= j < len(d["steps"]):
            d["steps"][i], d["steps"][j] = d["steps"][j], d["steps"][i]
            self._commit("Mover paso")
            self.steps.setCurrentRow(j)

    def remove_step(self) -> None:
        d, s = self.design(), self._step()
        if s is not None:
            d["steps"].remove(s)
            self._commit("Quitar paso")

    def _toggled(self, it: QListWidgetItem) -> None:
        if self._loading:
            return
        d = self.design()
        s = next((x for x in (d or {}).get("steps", []) if x["id"] == it.data(Qt.UserRole)), None)
        on = it.checkState() == Qt.Checked
        if s is not None and s["on"] != on:
            s["on"] = on
            self._commit("Activar paso" if on else "Desactivar paso")

    def _set_param(self, key: str, value) -> None:
        if self._loading:
            return
        s = self._step()
        if s is None or s["p"].get(key) == value:
            return
        s["p"][key] = value
        s.update(DP.clean_step(s))
        self.view._changed("Ajustar paso", key=f"prep-{self.did}-{s['id']}-{key}")
        it = self.steps.currentItem()
        if it is not None:
            self._loading = True
            it.setText(DP.describe(s))
            self._loading = False
        self._later()

    def _load_params(self) -> None:
        VK.clear_layout(self.p_form)
        s = self._step()
        self.p_help.setText(DP.STEPS[s["type"]][2] if s else "Añade pasos con «＋ Paso». Se aplican en orden.")
        if s is None:
            return
        self._loading = True
        try:
            for key, val in s["p"].items():
                if key in CHOICES:
                    text, opts = CHOICES[key]
                    w = QComboBox()
                    for k, t in opts.items():
                        w.addItem(t, k)
                    w.setCurrentIndex(max(0, w.findData(val)))
                    w.activated.connect(lambda _, k=key, w=w: self._set_param(k, w.currentData()))
                    self.p_form.addRow(text, w)
                elif key in BOOLS:
                    w = QCheckBox(BOOLS[key])
                    w.setChecked(bool(val))
                    w.toggled.connect(lambda on, k=key: self._set_param(k, bool(on)))
                    self.p_form.addRow("", w)
                elif key == "box":
                    for i, name in enumerate(("Izquierda", "Arriba", "Derecha", "Abajo")):
                        w = QDoubleSpinBox(decimals=1, minimum=0, maximum=100, singleStep=1, suffix=" %")
                        w.setValue(val[i] * 100)
                        w.editingFinished.connect(lambda i=i, w=w: self._set_box(i, w.value() / 100))
                        self.p_form.addRow(name, w)
                elif key in PARAMS:
                    text, lo, hi, step, suf = PARAMS[key]
                    if isinstance(val, int):
                        w = QSpinBox(minimum=int(lo), maximum=int(hi), singleStep=int(step), suffix=suf)
                    else:
                        w = QDoubleSpinBox(decimals=1, minimum=lo, maximum=hi, singleStep=step, suffix=suf)
                    w.setValue(val)
                    w.setKeyboardTracking(False)
                    w.valueChanged.connect(lambda x, k=key: self._set_param(k, x))
                    self.p_form.addRow(text, w)
        finally:
            self._loading = False

    def _set_box(self, i: int, value: float) -> None:
        s = self._step()
        if s is not None:
            box = list(s["p"]["box"])
            box[i] = value
            self._set_param("box", box)

    # ------------------------------------------------------------------ vista previa
    def render(self) -> None:
        d = self.design()
        if d is None:
            return
        rec = DM.design_asset(self.view.doc, d)
        self.gen += 1
        gen, design, dpi = self.gen, copy.deepcopy(d), self.dpi()
        self.preview.note = "Calculando…"
        self.preview.update()

        def work():
            try:
                before = DP.prepare(rec, dict(design, steps=[]), dpi, cache=self.cache).img
                after = DP.prepare(rec, design, dpi, cache=self.cache)
                self.bridge.done.emit(gen, (before, after), None)
            except Exception as e:  # noqa: BLE001 — se enseña como incidencia
                self.bridge.done.emit(gen, None, e)
        if getattr(self.view, "sync_render", False):       # pruebas: sin hilos
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _rendered(self, gen: int, res, err) -> None:
        if gen != self.gen:
            return
        d = self.design()
        if d is None:
            return
        rec = DM.design_asset(self.view.doc, d)
        self.before, self.result = (res if res else (None, None))
        if self.result is not None and d.get("prep_px") != list(self.result.full_px):
            d["prep_px"] = list(self.result.full_px)    # dato derivado: no entra en el historial
        self.preview.note = "" if res else f"No se pudo preparar: {err}"
        link = DM.links(self.view.doc).get(d["id"], "ok")
        self._show()
        self._fill_issues(DP.issues(d, rec, self.result, link, DPF.for_issues(self.profile())))

    def _show(self) -> None:
        img = self.before if self.c_before.isChecked() else (self.result.img if self.result else None)
        self.preview.set_image(img, self.c_semi.isChecked() and not self.c_before.isChecked(),
                               DPF.semi(self.profile()))
        d, r = self.design(), self.result
        if d is None or r is None:
            self.info.setText("")
            return
        w, h = r.full_px
        txt = f"{w} × {h} px"
        if d["size_mm"]:
            txt += f" · {coma(d['size_mm'][0]):g} × {coma(d['size_mm'][1]):g} mm"
            dpi = PC.effective_dpi(w, h, *d["size_mm"])
            rec = DM.design_asset(self.view.doc, d)
            if dpi and rec["kind"] in DP.RASTER_KINDS:
                txt += f" · {dpi:.0f} ppp"
        self.info.setText(txt)
        if self.preview.note == "Calculando…":
            self.preview.note = ""

    def _fill_issues(self, issues: list[dict]) -> None:
        self.issues.clear()
        mark = {PC.ERROR: "✖", PC.WARNING: "⚠", PC.INFO: "ℹ"}
        color = ISSUE_COLORS
        for i in issues:
            it = QListWidgetItem(f"{mark[i['level']]}  {i['message']}" + (f"\n    {i['fix']}" if i["fix"] else ""))
            it.setForeground(QColor(color[i["level"]]))
            it.setToolTip(i["why"])
            it.setData(Qt.UserRole, i)
            self.issues.addItem(it)
        if not issues:
            self.issues.addItem("✓  Nada que revisar en este diseño.")

    def _bg(self, _=None) -> None:
        k = self.bg_box.currentData()
        if k == "custom":
            c = QColorDialog.getColor(QColor(42, 77, 143), self, "Color de la prenda")
            if not c.isValid():
                return
            k = c.name()
        self.preview.bg = k
        self.preview.update()

    # ------------------------------------------------------------------ acciones
    def fit_size(self) -> None:
        d = self.design()
        if d is None or self.result is None:
            return
        DM.fit_size(self.view.doc, d["id"], self.result.full_px)
        self._commit("Ajustar tamaño a la imagen")

    def copy_to_all(self) -> None:
        d = self.design()
        if d is None or len(self.view.doc["designs"]) < 2:
            return
        if not self.view._ask("¿Sustituir los pasos de los demás diseños de este trabajo por los de "
                              f"«{d['name']}»? Se puede deshacer."):
            return
        for o in self.view.doc["designs"]:
            if o is not d:
                DM.set_steps(self.view.doc, o["id"], DP.recipe_steps({"steps": d["steps"]}))
        self._commit("Copiar pasos a todos", render=False)

    def save_recipe(self) -> None:
        d = self.design()
        if d is None or not d["steps"]:
            return
        name, ok = QInputDialog.getText(self, "Guardar como receta", "Nombre de la receta:", text=d["name"])
        if ok and name.strip():
            DP.save_recipe(self.view.cfg, name, d["steps"])

    def _fill_recipes(self) -> None:
        self.recipe_menu.clear()
        items = DP.recipes(self.view.cfg)
        if not items:
            a = self.recipe_menu.addAction("Aún no hay recetas: guarda una con «Guardar como receta…»")
            a.setEnabled(False)
        for r in items:
            self.recipe_menu.addAction(r["name"], lambda r=r: self.apply_recipe(r))

    def apply_recipe(self, recipe: dict) -> None:
        d = self.design()
        if d is not None:
            d["steps"].extend(DP.recipe_steps(recipe))
            d["steps"] = DP.clean_steps(d["steps"])
            self._commit("Receta: " + recipe["name"])

    def export_png(self, path: str | None = None) -> str | None:
        """La imagen preparada a resolución completa en un PNG nuevo (nunca encima del original)."""
        d = self.design()
        if d is None:
            return None
        rec = DM.design_asset(self.view.doc, d)
        if path is None:
            out = DS.output_dir(self.view.cfg, self.view.doc["id"])
            os.makedirs(out, exist_ok=True)
            path, _ = QFileDialog.getSaveFileName(self, "Guardar PNG preparado",
                                                  os.path.join(out, d["name"] + "_dtf.png"), "PNG (*.png)")
            if not path:
                return None
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(rec["path"])):
            self.view._warn("No se guarda encima del original: elige otro nombre.")
            return None
        try:
            job, want = copy.deepcopy(d), self.dpi()

            def work(cancelled):
                from PIL import Image
                res = DP.prepare(rec, job, want, full=True, cache=self.cache, cancel=cancelled)
                dpi = PC.effective_dpi(*res.full_px, *job["size_mm"]) if job["size_mm"] else None
                return DS.save_whole(path, lambda p: Image.fromarray(res.img, "RGBA").save(
                    p, "PNG", dpi=(dpi, dpi) if dpi else (300, 300)), cancelled)
            return self.view.run_long(f"Preparando «{d['name']}» a tamaño real…", work)
        except Exception as e:  # noqa: BLE001
            self.view._warn(f"No se pudo guardar: {claro(e)}")
            return None
