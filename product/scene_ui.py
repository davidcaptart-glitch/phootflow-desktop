"""PRODUCT STUDIO · página «Escena» (Qt). La lógica está en product/scene.py.

Eliges un recorte (de la página «Recorte»), el fondo, la proporción, dónde apoya el producto, la luz de la escena
y las sombras y el reflejo; la vista previa se calcula con el recorte reducido y «Guardar escena» la hace a su
tamaño (el producto, sin remuestrear) en «Escenas» como imagen nueva derivada del recorte. «Abrir en Edits» lleva la
escena guardada a Edits para retocarla. Sin estilos propios: kit de los workspaces y tokens de `theme`.
"""
from __future__ import annotations

import copy
import os

import cv2
import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QMessageBox, QSlider, QWidget

import product.model as PM
import product.scene as SC
import theme
import workspaces.view_kit as VK
from product.work import WorkBar
from textos import claro

PREVIEW = 720
# (clave, texto, mínimo, máximo, factor a la escala del regulador, ayuda)
SLIDERS = (("scale", "Tamaño del producto", 15, 98, 100, "Alto del producto en el encuadre"),
           ("x", "Posición", 0, 100, 100, "De izquierda a derecha"),
           ("floor", "Suelo", 30, 100, 100, "Altura del suelo donde apoya el producto"),
           ("azimuth", "Luz: dirección", -180, 180, 1, "−90 izquierda · 0 de frente · 90 derecha · ±180 contraluz"),
           ("elevation", "Luz: altura", 10, 90, 1, "Baja = sombra larga · 90 = cenital"),
           ("softness", "Luz: suavidad", 0, 100, 1, "Sombras más difusas"),
           ("intensity", "Luz en el fondo", 0, 100, 1, "Cuánto se aclara el fondo del lado de la luz"),
           ("contact", "Sombra de contacto", 0, 100, 1, "Asienta el producto donde toca el suelo"),
           ("cast", "Sombra proyectada", 0, 100, 1, "La sombra que la luz echa en el suelo"),
           ("reflect", "Reflejo", 0, 100, 1, "Suelo brillante"),
           ("reflect_fade", "Largo del reflejo", 0, 100, 1, ""))


def _qimage(rgb: np.ndarray) -> QImage:
    a = np.ascontiguousarray(rgb)
    return QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format_RGB888).copy()


class _Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 320)
        self.img: QImage | None = None

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        if self.img is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Elige un recorte")
            return
        w, h = self.img.width(), self.img.height()
        f = min((self.width() - 16) / w, (self.height() - 16) / h)
        p.drawImage(QRectF((self.width() - w * f) / 2, (self.height() - h * f) / 2, w * f, h * f), self.img)


class ScenePage(VK.Page):
    def __init__(self, view):
        super().__init__("Escena", "Pon el producto recortado sobre un fondo de estudio, con suelo, sombras y una "
                                   "sola luz que siguen fondo y sombra. El producto sale tal cual: ni se "
                                   "agranda, ni se encoge, ni se retoca; la escena se guarda aparte, en «Escenas».")
        self.view = view
        self.s = dict(SC.DEFAULTS)
        self.small = None          # recorte reducido para la vista previa
        self.full = (1, 1)
        self.b_save = self.primary("  Guardar escena", "save", "Hace la escena a su tamaño y la guarda en «Escenas»")
        self.b_save.clicked.connect(self.save)
        self.work_bar = WorkBar()
        self.add(self.work_bar)
        self.timer = QTimer(self, singleShot=True, interval=80, timeout=self.render)
        self.sync = False

        cw, sw = self.row("Vista previa", "Ajustes", stretches=(3, 2))
        # la fila ocupa el alto de la página (el kit deja un hueco elástico al final): la vista previa crece
        self.lay.setStretch(self.lay.count() - 1, 0)
        self.lay.setStretchFactor(self._cards, 1)
        self._cards.setStretch(self._cards.count() - 1, 1)
        top = QHBoxLayout()
        self.c_prod = QComboBox()
        self.c_prod.activated.connect(lambda _: self._fill_cutouts())
        self.c_cut = QComboBox()
        self.c_cut.activated.connect(lambda _: self._load())
        self.c_prod.hide()              # el producto se elige en la tira
        top.addWidget(self.c_prod)
        top.addWidget(self.c_cut, 2)
        cw.add(top)
        self.preview = _Preview()
        cw.add(self.preview, 1)
        br = QHBoxLayout()
        self.status = VK.note("", "muted")
        self.b_edits = VK.button("Abrir en Edits", "ghost", "edits", "Retocar la escena guardada en Edits")
        self.b_edits.clicked.connect(self.open_in_edits)
        self.b_all = VK.button("Usar en todos", "ghost", None, "La misma escena en el recorte principal de cada "
                               "producto; los que no tienen recorte se dicen")
        self.b_all.clicked.connect(self.use_on_all)
        br.addWidget(self.status, 1)
        br.addWidget(self.b_all)
        br.addWidget(self.b_edits)
        cw.add(br)

        form = QWidget()
        f = QFormLayout(form)
        f.setContentsMargins(0, 0, 0, 0)
        self.c_prep = QComboBox()
        self.c_prep.addItem("—", "")
        for k, (n, _v) in SC.PREPARED.items():
            self.c_prep.addItem(n, k)
        self.c_prep.setToolTip("Fondo, luz, sombras y reflejo de una vez; el producto no se mueve")
        self.c_prep.activated.connect(lambda _: self.use_prepared(self.c_prep.currentData()))
        f.addRow("Escena preparada", self.c_prep)
        self.c_bg = QComboBox()
        for k, n in SC.BACKGROUNDS.items():
            self.c_bg.addItem(n, k)
        self.c_bg.activated.connect(lambda _: self._set(background=self.c_bg.currentData()))
        f.addRow("Fondo", self.c_bg)
        self.c_aspect = QComboBox()
        for k in SC.ASPECTS:
            self.c_aspect.addItem(k, k)
        self.c_aspect.activated.connect(lambda _: self._set(aspect=self.c_aspect.currentData()))
        f.addRow("Proporción", self.c_aspect)
        self.sliders = {}
        for key, text, lo, hi, k, tip in SLIDERS:
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setToolTip(tip)
            sl.valueChanged.connect(lambda v, key=key, k=k: self._set(**{key: v / k}))
            self.sliders[key] = (sl, k)
            f.addRow(text, sl)
        sw.add(form)
        sw.add(VK.note("Fondos dibujados por PhootFlow, sin IA. La luz del propio producto no cambia: todavía no está en "
                       "esta versión.", "faint"))
        sw.lay.addStretch(1)
        self._sync_controls()

    # ------------------------------------------------------------------ selección
    def refresh(self) -> None:
        doc = self.view.doc
        cur = self.view.current_pid() or self.c_prod.currentData()
        self.c_prod.clear()
        for p in (doc["products"] if doc else []):
            self.c_prod.addItem(p["name"], p["id"])
        if cur:
            self.c_prod.setCurrentIndex(max(0, self.c_prod.findData(cur)))
        self._fill_cutouts()

    def select(self, pid: str, iid: str) -> None:
        self.c_prod.setCurrentIndex(max(0, self.c_prod.findData(pid)))
        self._fill_cutouts(iid)

    def _cutouts(self) -> list[dict]:
        doc, pid = self.view.doc, self.c_prod.currentData()
        p = PM.product(doc, pid) if doc and pid else None
        return [im for im in p["images"] if im["process"] == "cutout"
                and PM.image_path(doc, im).lower().endswith(".png")] if p else []

    def _fill_cutouts(self, select: str | None = None) -> None:
        cur = select or self.c_cut.currentData()
        self.c_cut.clear()
        for im in self._cutouts():
            self.c_cut.addItem(os.path.basename(PM.image_path(self.view.doc, im)), im["id"])
        if cur:
            self.c_cut.setCurrentIndex(max(0, self.c_cut.findData(cur)))
        self._load()

    def _image(self) -> dict | None:
        iid = self.c_cut.currentData()
        return PM.image(self.view.doc, self.c_prod.currentData(), iid) if iid else None

    def _load(self) -> None:
        im = self._image()
        self.s = dict(im["scene"]) if im and im.get("scene") else dict(SC.DEFAULTS)
        self.small = None
        self._sync_controls()
        self.b_save.setEnabled(im is not None and not self.work_bar.isVisibleTo(self))
        self._refresh_edits()
        if im is None:
            self.preview.img = None
            self.preview.update()
            self.status.setText("Este producto no tiene recortes: hazlos en «Recorte»." if self.c_prod.count()
                                else "Abre un proyecto con productos.")
            return
        path = PM.image_path(self.view.doc, im)
        cut = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED) if os.path.isfile(path) else None
        if cut is None or cut.ndim != 3 or cut.shape[2] != 4:
            self.status.setText("No se puede abrir el recorte.")
            self.preview.img = None
            self.preview.update()
            return
        try:
            prod = SC.crop_to_alpha(cut)
            self.full = prod.shape[:2]          # tamaño real del producto: el de la escena guardada
            self.small = SC.preview_cutout(cv2.cvtColor(cut, cv2.COLOR_BGRA2RGBA), int(PREVIEW * 0.7))
        except ValueError as e:
            self.status.setText(claro(e))
            return
        self.render()

    def _sync_controls(self) -> None:
        ws = [self.c_bg, self.c_aspect] + [sl for sl, _ in self.sliders.values()]
        for w in ws:
            w.blockSignals(True)
        self.c_bg.setCurrentIndex(max(0, self.c_bg.findData(self.s["background"])))
        self.c_aspect.setCurrentIndex(max(0, self.c_aspect.findData(self.s["aspect"])))
        for key, (sl, k) in self.sliders.items():
            sl.setValue(int(round(self.s[key] * k)))
        for w in ws:
            w.blockSignals(False)

    def use_on_all(self) -> int:
        import product.catalog as CT
        doc = self.view.doc
        if doc is None or not self.view.free() or not self.view.folder_ok():
            return 0
        new, have = CT.scene_plan(doc)
        cur = self.c_prod.currentData()
        others = [p for p in have if p != cur]
        if others:
            t = ("Otro producto ya tiene su escena. ¿Se la cambio" if len(others) == 1 else
                 f"Otros {len(others)} productos ya tienen su escena. ¿Se la cambio")
            r = QMessageBox.question(self, "Escena", t + " también?\n\nCon «No», solo se pone en los que no tienen.",
                                     QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return 0
            others = others if r == QMessageBox.Yes else []
        todo = set(new) | set(others) | {p for p in have if p == cur}
        s = dict(self.s)
        snap = copy.deepcopy(doc)                       # tú puedes seguir cambiando cosas mientras
        names = {p["id"]: p["name"] for p in doc["products"]}
        skipped, made = [], [0]

        def one(pid):
            made, bad = CT.apply_scene(snap, s, {pid})
            return [(im["derived_from"], PM.image_path(snap, im), im["made_from"]) for im in made], bad

        def step(pid, res):
            for iid, path, look in res[0]:
                PM.put_derived(self.view.doc, pid, iid, path, "scene", look, s)
            skipped.extend(res[1])
            made[0] += len(res[0])
            self.view._changed("Escena en todos", key="scene-all")     # si el programa se corta, se sabe qué está hecho
        no_cut = len(doc["products"]) - len(new) - len(have)
        if no_cut:
            skipped.append("un producto no tiene recorte" if no_cut == 1 else f"{no_cut} productos no tienen recorte")
        jobs = [p["id"] for p in doc["products"] if p["id"] in todo]

        def done(n, errors, stopped):
            n = made[0]
            bad = skipped + [f"{names[j]}: {e}" for j, e in errors]
            self.b_save.setEnabled(self._image() is not None)
            self.view._refresh_images()
            self.view._refresh_dashboard()
            self._refresh_edits()
            t = f"Escena puesta en {PM.n_of(n, 'producto')}"
            self.view.saved_lbl.setText(t)
            self.status.setText(t + (" · parado: puedes seguir luego" if stopped else "")
                                + (" · " + "; ".join(bad[:4]) + (f" y {len(bad) - 4} más" if len(bad) > 4 else "") if bad else ".")
                                )
        self.b_save.setEnabled(False)
        if not self.view.background(self.work_bar, "Poniendo la escena…", jobs, one, step, done):
            self.b_save.setEnabled(self._image() is not None)
        return len(jobs)

    def use_prepared(self, key: str) -> None:
        if not key:
            return
        self.s = SC.prepared(key, self.s)
        self._sync_controls()
        self._set()

    def _refresh_edits(self) -> None:
        im = self._image()
        self.b_edits.setEnabled(bool(im and PM.derived(self.view.doc, self.c_prod.currentData(), im["id"], "scene")))

    # ------------------------------------------------------------------ cálculo
    def _set(self, **kw) -> None:
        self.s = SC.clean(dict(self.s, **kw)) or dict(SC.DEFAULTS)
        if self.sync:
            self.render()
        else:
            self.timer.start()

    def render(self) -> None:
        if self.small is None:
            return
        try:
            out, lay = SC.render(self.small, self.s)
        except ValueError as e:
            self.status.setText(claro(e))
            return
        self.preview.img = _qimage(out)
        self.preview.update()
        try:
            full = SC.layout(*self.full, self.s)
            import product.cutout as C
            im = self._image()
            self.status.setText("Este recorte es de antes de tu último cambio en la foto: rehazlo en «Recorte»." if im and
                                C.stale(self.view.doc, self.c_prod.currentData(), im) else f"Vista previa · la escena guardada medirá {full['w']} × {full['h']} px")
        except ValueError as e:
            self.status.setText(claro(e))

    # ------------------------------------------------------------------ guardar y abrir
    def save(self) -> None:
        im = self._image()
        if im is None or not self.view.folder_ok():
            return
        pid, s = self.c_prod.currentData(), dict(self.s)
        res = self.view.work("Guardando la escena…", [im["id"]], lambda i: SC.save(self.view.doc, pid, i, s))
        if not res or res[0][2]:
            self.view.say_errors("No se pudo guardar la escena:", [r[2] for r in res])
            return
        new = res[0][1]
        self.view._changed("Guardar escena")
        self.view._refresh_images()
        self.view._refresh_dashboard()
        self._refresh_edits()
        self.status.setText("Guardada en «Escenas»: " + os.path.basename(PM.image_path(self.view.doc, new)))

    def open_in_edits(self) -> None:
        im = self._image()
        out = PM.derived(self.view.doc, self.c_prod.currentData(), im["id"], "scene") if im else []
        if not out:
            return
        path = PM.image_path(self.view.doc, out[0])
        if self.view.open_in is None:
            QMessageBox.information(self, "Escena", path)
            return
        self.view.save_now()
        self.view.open_in("edits", path)
