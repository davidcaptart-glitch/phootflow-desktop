"""PRODUCT STUDIO · página «Recorte» (Qt). La lógica está en product/cutout.py.

Eliges un producto y una de sus fotos, el método (IS-Net o clásico), refinas el borde y retocas con el pincel
(añadir / quitar) sobre la vista previa; «Guardar recorte» lo hace a resolución completa en `Recortes/<producto>/`
como imágenes nuevas, derivadas de la foto. Antes/después = la foto tal cual. El cálculo va en un hilo con un
contador de generación: lo que llega tarde de una petición anterior se tira. `sync = True` lo hace en el acto
(pruebas). Sin estilos propios: kit de los workspaces y tokens de `theme`.
"""
from __future__ import annotations

import copy
import os
import threading

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout, QMessageBox, QProgressDialog,
                               QSlider, QWidget)

import product.cutout as C
import product.model as PM
import theme
import ui as UI
import workspaces.view_kit as VK
from product.work import WorkBar
from textos import claro

SLIDERS = (("shift", "Crecer / encoger", -20, 20, "Mueve el borde hacia fuera (+) o hacia dentro (−)"),
           ("feather", "Difuminar", 0, 20, "Borde más suave"),
           ("smooth", "Suavizar contorno", 0, 100, "Quita dientes y picos del contorno"))
TOGGLES = (("edge", "Ajustar el borde a la foto", "Afina el borde con la propia foto (pelo, tela, bordes suaves)"),
           ("largest", "Solo el producto principal", "Quita trocitos sueltos que no tocan el producto"),
           ("fill", "Tapar motas", "Rellena agujeros diminutos dentro del producto"))
BRUSH = {"": "Sin pincel", "add": "Añadir", "remove": "Quitar"}
UNDO_STEPS = 40                       # trazos que se deshacen al momento (cada uno guarda el alfa de antes)


def _qimage(rgb: np.ndarray) -> QImage:
    a = np.ascontiguousarray(rgb)
    fmt = QImage.Format_RGBA8888 if a.shape[2] == 4 else QImage.Format_RGB888
    return QImage(a.data, a.shape[1], a.shape[0], a.strides[0], fmt).copy()


class _Bridge(QObject):
    done = Signal(int, object, object)      # generación, (rgb, alfa) o None, error
    progress = Signal(int, int)
    downloaded = Signal(object)


class CutoutCanvas(QWidget):
    """Vista previa (cuadros o blanco detrás) y pincel. Emite el trazo en coordenadas 0..1 de la foto.

    Rueda = acercar o alejar hacia el puntero, hasta ver los píxeles (`MAX_ZOOM` veces el encaje); arrastrar con
    el botón del medio o el derecho, con espacio, o sin pincel = mover; doble clic o 0 = encajar."""
    stroked = Signal(dict)
    MAX_ZOOM = 40.0

    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.img: QImage | None = None
        self.orig: QImage | None = None
        self.bg = "checker"
        self.before = False
        self.mode = ""
        self.size_px = 30
        self.zoom = 1.0                       # sobre el encaje
        self.center: QPointF | None = None    # punto de la foto (px) en el centro; None = encajada
        self._pts: list[QPointF] = []
        self._prs: list[float] = []           # parte del radio de cada punto (lápiz); vacío con el ratón
        self._op = ""                          # lo que hace el trazo en curso (la goma quita)
        self._hover: QPointF | None = None
        self.setAttribute(Qt.WA_TabletTracking, True)
        try:                                   # la presión con la curva de cada lápiz, como el pincel del equipo
            from draw.qt_input import TabletInput
            self._input = TabletInput()
        except Exception:                      # noqa: BLE001 - sin el motor de dibujo, la presión tal cual
            self._input = None
        self._pan: QPointF | None = None
        self._space = False

    def set_images(self, orig: QImage | None, result: QImage | None) -> None:
        src = result or orig
        old = self.img or self.orig
        if src is None or old is None or (src.width(), src.height()) != (old.width(), old.height()):
            self.zoom, self.center = 1.0, None        # otra foto: encajada
        self.orig, self.img = orig, result
        self.update()

    # ------------------------------------------------------------------ vista
    def _fit(self) -> float:
        src = self.img or self.orig
        return min((self.width() - 16) / src.width(), (self.height() - 16) / src.height())

    def _rect(self) -> QRectF:
        src = self.img or self.orig
        if src is None:
            return QRectF()
        w, h = src.width(), src.height()
        f = self._fit() * self.zoom
        c = self.center or QPointF(w / 2, h / 2)
        return QRectF(self.width() / 2 - c.x() * f, self.height() / 2 - c.y() * f, w * f, h * f)

    def to_image(self, q: QPointF) -> QPointF:
        r = self._rect()
        src = self.img or self.orig
        return QPointF((q.x() - r.left()) / r.width() * src.width(), (q.y() - r.top()) / r.height() * src.height())

    def zoom_at(self, q: QPointF, factor: float) -> None:
        """Acerca (factor > 1) o aleja hacia el punto `q` de la pantalla: ese punto de la foto no se mueve."""
        src = self.img or self.orig
        if src is None:
            return
        at = self.to_image(q)
        z = min(self.MAX_ZOOM, max(1.0, self.zoom * factor))
        if z <= 1.0001:
            self.zoom, self.center = 1.0, None
        else:
            f = self._fit() * z
            self.zoom = z
            self.center = QPointF(at.x() - (q.x() - self.width() / 2) / f, at.y() - (q.y() - self.height() / 2) / f)
        self.update()

    def fit(self) -> None:
        self.zoom, self.center = 1.0, None
        self.update()

    def _checker(self, p: QPainter, r: QRectF) -> None:
        vis = r.intersected(QRectF(self.rect()))
        if vis.isEmpty():
            return
        s = 12
        i0, j0 = int((vis.left() - r.left()) // s), int((vis.top() - r.top()) // s)
        i1, j1 = int((vis.right() - r.left()) // s) + 1, int((vis.bottom() - r.top()) // s) + 1
        a, b = QColor(theme.LINE), QColor(theme.SURFACE)
        p.save()
        p.setClipRect(vis)
        for j in range(j0, j1):
            for i in range(i0, i1):
                p.fillRect(QRectF(r.left() + i * s, r.top() + j * s, s, s), a if (i + j) % 2 else b)
        p.restore()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        r = self._rect()
        if r.isEmpty():
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Elige una foto")
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 3)   # de cerca, los píxeles tal cual
        if self.before or self.img is None:
            p.drawImage(r, self.orig or self.img)
        else:
            if self.bg == "white":
                p.fillRect(r.intersected(QRectF(self.rect())), Qt.white)
            else:
                self._checker(p, r)
            p.drawImage(r, self.img)
        if self._op and len(self._pts) > 0:
            col = QColor(theme.OK if self._op == "add" else theme.DANGER)
            col.setAlpha(140)
            ks = self._prs or [1.0] * len(self._pts)
            pen = QPen(col, self.size_px * 2 * ks[0], Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            if len(self._pts) == 1:
                p.drawPoint(self._pts[0])
            else:
                for a, b, ka, kb in zip(self._pts, self._pts[1:], ks, ks[1:]):
                    pen.setWidthF(self.size_px * (ka + kb))
                    p.setPen(pen)
                    p.drawLine(a, b)
        if self.mode and self._hover is not None and self._pan is None:
            p.setPen(QPen(QColor(theme.TEXT), 1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(self._hover, self.size_px, self.size_px)
        if self.zoom > 1.0001:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(self.rect()).adjusted(8, 6, -8, -6), Qt.AlignRight | Qt.AlignTop,
                       f"{self._fit() * self.zoom * 100:.0f} %  ·  doble clic: encajar")

    # ------------------------------------------------------------------ ratón y teclas
    def wheelEvent(self, e) -> None:
        d = e.angleDelta().y()
        if d:
            self.zoom_at(e.position(), 1.25 ** (d / 120))

    def mouseDoubleClickEvent(self, e) -> None:
        self.fit()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.setCursor(Qt.OpenHandCursor)
        elif e.key() == Qt.Key_0:
            self.fit()
        elif e.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_at(QPointF(self.width() / 2, self.height() / 2), 1.5)
        elif e.key() == Qt.Key_Minus:
            self.zoom_at(QPointF(self.width() / 2, self.height() / 2), 1 / 1.5)
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e) -> None:
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.unsetCursor()
        else:
            super().keyReleaseEvent(e)

    def mousePressEvent(self, e) -> None:
        pan = e.button() in (Qt.MiddleButton, Qt.RightButton) or \
            (e.button() == Qt.LeftButton and (self._space or not self.mode))
        if pan and self.zoom > 1.0001:
            self._pan = e.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.mode and e.button() == Qt.LeftButton and self._rect().contains(e.position()):
            self._pts, self._prs, self._op = [e.position()], [], self.mode
            self.update()

    def mouseMoveEvent(self, e) -> None:
        self._hover = e.position()
        if self._pan is not None:
            f = self._fit() * self.zoom
            d = e.position() - self._pan
            self._pan = e.position()
            src = self.img or self.orig
            c = self.center or QPointF(src.width() / 2, src.height() / 2)
            self.center = QPointF(c.x() - d.x() / f, c.y() - d.y() / f)
        elif self._pts:
            self._pts.append(e.position())
        self.update()

    def leaveEvent(self, _e) -> None:
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self._pan is not None:
            self._pan = None
            self.setCursor(Qt.OpenHandCursor) if self._space else self.unsetCursor()
            return
        self._finish()

    def _finish(self) -> None:
        if not self._pts:
            return
        r = self._rect()
        idx = list(range(0, len(self._pts), 2)) + [len(self._pts) - 1]
        pts = [[(self._pts[i].x() - r.left()) / r.width(), (self._pts[i].y() - r.top()) / r.height()]
               + ([round(self._prs[i], 3)] if self._prs else []) for i in idx]
        op = self._op
        self._pts, self._prs, self._op = [], [], ""
        self.update()
        self.stroked.emit({"op": op, "r": self.size_px / max(r.width(), r.height()), "pts": pts})

    # ------------------------------------------------------------------ lápiz
    def tabletEvent(self, e) -> None:
        """Lápiz: la presión hace el trazo más fino o más grueso y la goma (o un botón del lápiz) quita, aunque el
        pincel esté en «Añadir» o en «Sin pincel». Lo mismo que el pincel del equipo (`cutout_brush_ui`)."""
        from cutout_brush_ui import pressure_factor
        from draw.qt_input import buttons_mask, is_eraser
        from PySide6.QtCore import QEvent
        t, pos = e.type(), e.position()
        pr = float(e.pressure())
        if self._input is not None:
            try:
                pr = self._input.pressure(e)
            except Exception:                  # noqa: BLE001
                pass
        eraser = is_eraser(e) or bool(buttons_mask(e))
        self._hover = pos
        if t == QEvent.TabletPress:
            op = "remove" if eraser else self.mode
            if self._space and self.zoom > 1.0001:
                self._pan = pos
            elif op and self._rect().contains(pos):
                self._pts, self._prs, self._op = [pos], [pressure_factor(pr)], op
        elif t == QEvent.TabletMove:
            if self._pan is not None:
                self.mouseMoveEvent(e)
            elif self._pts:
                self._pts.append(pos)
                self._prs.append(pressure_factor(pr))
        elif t == QEvent.TabletRelease:
            self._pan = None
            self._finish()
        self.update()
        e.accept()


class CutoutPage(VK.Page):
    def __init__(self, view):
        super().__init__("Recorte", "Separa el producto del fondo. El recorte solo decide la transparencia: el color "
                                    "del producto sale tal cual de la foto. El resultado se guarda aparte, en "
                                    "«Recortes», y la foto de partida no se toca.")
        self.view = view
        self.sync = False
        self.gen = 0
        self.s = dict(PM.CUTOUT_DEFAULTS)
        self.cache: dict = {}          # foto → (rgb de trabajo, {método: alfa base})
        self.result = None             # (rgb, alfa) de la vista previa
        self.b_save = self.primary("  Guardar recorte", "save", "Recorta a resolución completa y lo guarda en "
                                                                 "«Recortes» como imagen nueva")
        self.b_save.clicked.connect(self.save)
        self.b_rest = self.ghost("Recortar las que faltan")
        self.b_rest.setToolTip("Con estos ajustes, sin tus trazos de pincel. Luego las miras una a una")
        self.b_rest.clicked.connect(lambda: self.cut_rest())
        self.work_bar = WorkBar()
        self.add(self.work_bar)
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        self.timer = QTimer(self, singleShot=True, interval=150, timeout=self.render)

        self.fill()
        cw, sw = self.row("Vista previa", "Ajustes", stretches=(3, 2))
        top = QHBoxLayout()
        self.c_prod = QComboBox()
        self.c_prod.activated.connect(lambda _: self._fill_photos())
        self.c_photo = QComboBox()
        self.c_photo.activated.connect(lambda _: self._load())
        self.c_prod.hide()              # el producto se elige en la tira
        top.addWidget(self.c_prod)
        top.addWidget(self.c_photo, 2)
        cw.add(top)
        self.canvas = CutoutCanvas()
        self.canvas.stroked.connect(self._stroke)
        cw.add(self.canvas, 1)
        vr = QHBoxLayout()
        self.ch_before = UI.chip("Antes", "eye", "Ver la foto de partida")
        self.ch_before.toggled.connect(self._before)
        self.ch_white = UI.chip("Fondo blanco", None, "Ver el recorte sobre blanco en vez de los cuadros")
        self.ch_white.toggled.connect(self._white)
        self.status = VK.note("", "muted")
        vr.addWidget(self.ch_before)
        vr.addWidget(self.ch_white)
        vr.addWidget(self.status, 1)
        self.b_dl = VK.button(f"Descargar el modelo ({C.MODEL_MB} MB)…", "ghost", "export",
                              f"IS-Net, {C.MODEL_LICENSE}. Solo una vez")
        self.b_dl.clicked.connect(lambda: self._need_model() or self.render())
        self.b_dl.hide()
        vr.addWidget(self.b_dl)
        cw.add(vr)

        form = QWidget()
        f = QFormLayout(form)
        f.setContentsMargins(0, 0, 0, 0)
        self.c_method = QComboBox()
        for k, n in PM.CUTOUT_METHODS.items():
            self.c_method.addItem(n, k)
        self.c_method.setToolTip(f"IA: IS-Net ({C.MODEL_LICENSE}, {C.MODEL_MB} MB, se descarga la primera vez). "
                                 "Clásico: fondo liso de estudio o GrabCut, sin descargar nada")
        self.c_method.activated.connect(lambda _: self._set(method=self.c_method.currentData()))
        f.addRow("Método", self.c_method)
        self.toggles = {}
        for key, text, tip in TOGGLES:
            ch = UI.chip(text, None, tip)
            ch.toggled.connect(lambda on, k=key: self._set(**{k: on}))
            self.toggles[key] = ch
            f.addRow("", ch)
        self.sliders = {}
        for key, text, lo, hi, tip in SLIDERS:
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setToolTip(tip)
            sl.valueChanged.connect(lambda v, k=key: self._set(**{k: float(v)}))
            self.sliders[key] = sl
            f.addRow(text, sl)
        self.c_brush = QComboBox()
        for k, n in BRUSH.items():
            self.c_brush.addItem(n, k)
        self.c_brush.setToolTip("Pinta sobre la vista previa lo que es producto (añadir) o fondo (quitar)")
        self.c_brush.activated.connect(lambda _: setattr(self.canvas, "mode", self.c_brush.currentData()))
        f.addRow("Pincel", self.c_brush)
        self.sl_size = QSlider(Qt.Horizontal)
        self.sl_size.setRange(3, 120)
        self.sl_size.setValue(self.canvas.size_px)
        self.sl_size.valueChanged.connect(lambda v: setattr(self.canvas, "size_px", v))
        f.addRow("Tamaño", self.sl_size)
        br = QHBoxLayout()
        self.b_undo_st = VK.button("Deshacer trazo", "ghost", "undo", "Quita la última pincelada")
        self.b_undo_st.clicked.connect(self._undo_stroke)
        self.b_clear_st = VK.button("Borrar trazos", "ghost", "trash", "Quita todas las pinceladas y deja el recorte como salió")
        self.b_clear_st.clicked.connect(lambda: self._set(strokes=[]))
        br.addWidget(self.b_undo_st)
        br.addWidget(self.b_clear_st)
        br.addStretch(1)
        f.addRow("", br)
        self.ch_png = UI.chip("PNG transparente", None, "<foto>-recorte.png")
        self.ch_png.setChecked(True)
        self.ch_jpg = UI.chip("JPG sobre blanco", None, "<foto>-fondo-blanco.jpg")
        out = QHBoxLayout()
        out.addWidget(self.ch_png)
        out.addWidget(self.ch_jpg)
        out.addStretch(1)
        f.addRow("Guardar", out)
        sw.add(form)
        sw.add(VK.note("Cristal, líquidos y transparencias reales: el modelo no las sabe. Repásalas con el pincel o "
                       "en Edits.", "faint"))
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
        self._fill_photos()

    def select(self, pid: str, iid: str) -> None:
        self.c_prod.setCurrentIndex(max(0, self.c_prod.findData(pid)))
        self._fill_photos(iid)

    def _photos(self) -> list[dict]:
        p = PM.product(self.view.doc, self.c_prod.currentData()) if self.view.doc and self.c_prod.currentData() else None
        return [im for im in p["images"] if not im["process"]] if p else []

    def _fill_photos(self, select: str | None = None) -> None:
        cur = select or self.c_photo.currentData()
        self.c_photo.clear()
        for im in self._photos():
            name = os.path.basename(PM.image_path(self.view.doc, im))
            self.c_photo.addItem(f"{PM.ROLES[im['role']]} · {name}", im["id"])
        if cur:
            self.c_photo.setCurrentIndex(max(0, self.c_photo.findData(cur)))
        self._load()

    def _image(self) -> dict | None:
        iid = self.c_photo.currentData()
        return PM.image(self.view.doc, self.c_prod.currentData(), iid) if iid else None

    def _load(self) -> None:
        im = self._image()
        self.s = dict(im["cutout"]) if im and im.get("cutout") else dict(PM.CUTOUT_DEFAULTS)
        self.result = None
        self._sync_controls()
        self.b_save.setEnabled(im is not None and not self.work_bar.isVisibleTo(self))
        self.b_rest.setVisible(bool(self.view.doc and any(self._rest())))
        if im is None:
            self.canvas.set_images(None, None)
            self.status.setText("Este producto no tiene fotos: impórtalas en «Productos»." if self.c_prod.count()
                                else "Abre un proyecto con productos.")
            return
        self.render()

    def _sync_controls(self) -> None:
        widgets = [self.c_method, *self.toggles.values(), *self.sliders.values()]
        for w in widgets:
            w.blockSignals(True)
        self.c_method.setCurrentIndex(max(0, self.c_method.findData(self.s["method"])))
        for k, ch in self.toggles.items():
            ch.setChecked(bool(self.s[k]))
        for k, sl in self.sliders.items():
            sl.setValue(int(round(self.s[k])))
        for w in widgets:
            w.blockSignals(False)
        self.b_undo_st.setEnabled(bool(self.s["strokes"]))
        self.b_clear_st.setEnabled(bool(self.s["strokes"]))

    # ------------------------------------------------------------------ ajustes
    def _set(self, **kw) -> None:
        self._alphas = []                                     # otros ajustes: deshacer trazo vuelve a recalcular
        self.s.update(kw)
        self.s = PM.clean_cutout(self.s) or dict(PM.CUTOUT_DEFAULTS)
        self.b_undo_st.setEnabled(bool(self.s["strokes"]))
        self.b_clear_st.setEnabled(bool(self.s["strokes"]))
        if self.sync:
            self.render()
        else:
            self.timer.start()

    def _stroke(self, st: dict) -> None:
        """Un trazo se ve al momento: el pincel es lo último de `refine`, así que basta aplicarlo sobre la vista
        previa que ya hay (da lo mismo que recalcularlo todo). Sin vista previa, se recalcula."""
        if st["op"] not in ("add", "remove"):
            return
        if self.result is not None:
            rgb, a = self.result
            self._alphas = (getattr(self, "_alphas", []) + [a])[-UNDO_STEPS:]
            self.s["strokes"] = self.s["strokes"] + [st]
            self.s = PM.clean_cutout(self.s) or dict(PM.CUTOUT_DEFAULTS)
            self.result = (rgb, C.apply_strokes(a.copy(), [self.s["strokes"][-1]]))
            self.gen += 1                                     # lo que estuviera calculándose ya no vale
            self.b_undo_st.setEnabled(True)
            self.b_clear_st.setEnabled(True)
            self._show()
            return
        self._set(strokes=self.s["strokes"] + [st])

    def _undo_stroke(self) -> None:
        if not self.s["strokes"]:
            return
        if self.result is not None and getattr(self, "_alphas", None):
            self.s["strokes"] = self.s["strokes"][:-1]
            self.result = (self.result[0], self._alphas.pop())
            self.gen += 1
            self.b_undo_st.setEnabled(bool(self.s["strokes"]))
            self.b_clear_st.setEnabled(bool(self.s["strokes"]))
            self._show()
            return
        self._set(strokes=self.s["strokes"][:-1])

    def _before(self, on: bool) -> None:
        self.canvas.before = on
        self.canvas.update()

    def _white(self, on: bool) -> None:
        self.canvas.bg = "white" if on else "checker"
        self._show()

    # ------------------------------------------------------------------ cálculo
    def _need_model(self) -> bool:
        """True si hay que esperar a la descarga (o se pasó a «Clásico»)."""
        if self.s["method"] != "ai" or C.model_ready():
            return False
        ask = QMessageBox.question(
            self, "Recorte con IA",
            f"El recorte con IA usa IS-Net ({C.MODEL_LICENSE}). Hay que descargar el modelo una vez: "
            f"{C.MODEL_MB} MB a la carpeta de modelos de PhootFlow.\n\n¿Descargarlo ahora? Si no, se usa el método "
            "clásico (sin IA).")
        if ask != QMessageBox.Yes:
            self.s["method"] = "classic"
            self._sync_controls()
            return False
        self.download()
        return True

    def download(self) -> None:
        dlg = QProgressDialog("Descargando el modelo de recorte…", "", 0, 100, self)
        dlg.setCancelButton(None)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        self.bridge.progress.connect(lambda d, t: dlg.setValue(int(100 * d / max(t, 1))))

        def finish(err):
            dlg.close()
            if err:
                QMessageBox.warning(self, "Recorte con IA", f"No se pudo descargar el modelo:\n{err}\n\nSe usa el "
                                                            "método clásico.")
                self.s["method"] = "classic"
                self._sync_controls()
            self.render()
        self.bridge.downloaded.connect(finish, Qt.SingleShotConnection)

        def run():
            try:
                C.ensure_model(lambda d, t: self.bridge.progress.emit(d, t))
                self.bridge.downloaded.emit(None)
            except Exception as e:      # red, disco, verificación
                self.bridge.downloaded.emit(str(e))
        threading.Thread(target=run, daemon=True).start()

    def _compute(self, photo: str, s: dict):
        k = photo, C.look(photo)                    # si la retocas en Studio o Edits, es otra
        rgb, bases = self.cache.get(k, (None, {}))
        if rgb is None:
            rgb, bases = C.load(photo, C.WORK_PX), {}
            self.cache = {k: (rgb, bases)}          # una foto en memoria
        if s["method"] not in bases:
            bases[s["method"]] = C.base_alpha(photo, s["method"], rgb)
        return rgb, C.refine(rgb, bases[s["method"]], s)

    def render(self) -> None:
        """Vista previa. Nunca pregunta: sin el modelo de IA enseña la foto y el botón de descargarlo."""
        im = self._image()
        self.b_dl.hide()
        if im is None:
            return
        photo = PM.image_path(self.view.doc, im)
        if not os.path.isfile(photo):
            self.status.setText("No se encuentra la foto.")
            return
        if self.s["method"] == "ai" and not C.model_ready():
            self.gen += 1
            self.result = None
            try:
                rgb = C.load(photo, C.WORK_PX)
                self.canvas.set_images(_qimage(rgb), None)
            except Exception:
                self.canvas.set_images(None, None)
            self.status.setText("El recorte con IA necesita su modelo. También puedes usar «Clásico».")
            self.b_dl.show()
            return
        self.gen += 1
        gen, s = self.gen, dict(self.s)
        self.status.setText("Calculando…")
        if self.sync:
            try:
                self._done(gen, self._compute(photo, s), None)
            except Exception as e:
                self._done(gen, None, str(e))
            return

        def run():
            try:
                res, err = self._compute(photo, s), None
            except Exception as e:
                res, err = None, str(e)
            try:
                self.bridge.done.emit(gen, res, err)
            except RuntimeError:                      # la página ya se cerró
                pass
        threading.Thread(target=run, daemon=True).start()

    def _done(self, gen: int, res, err) -> None:
        if gen != self.gen:
            return
        if err:
            self.result = None
            self.status.setText(f"No se pudo recortar: {claro(err)}")
            self.canvas.set_images(None, None)
            return
        self.result = res
        im = self._image()
        old = im and any(C.stale(self.view.doc, self.c_prod.currentData(), d)
                         for d in PM.derived(self.view.doc, self.c_prod.currentData(), im["id"], "cutout"))
        self.status.setText("El recorte guardado es de antes de tu último cambio en la foto: guárdalo otra vez." if old else
                            f"El producto ocupa el {C.coverage(res[1]) * 100:.0f} % de la foto")
        self._show()

    def _show(self) -> None:
        if not self.result:
            self.canvas.update()
            return
        rgb, a = self.result
        bg = "white" if self.canvas.bg == "white" else "transparent"
        self.canvas.set_images(_qimage(rgb), _qimage(C.compose(rgb, a, bg)))

    # ------------------------------------------------------------------ guardar
    def save(self) -> None:
        im = self._image()
        outs = tuple(k for k, ch in (("transparent", self.ch_png), ("white", self.ch_jpg)) if ch.isChecked())
        if im is None or not outs or not self.view.folder_ok() or self._need_model():
            if not outs:
                self.status.setText("Elige al menos un formato para guardar.")
            return
        pid = self.c_prod.currentData()
        s = dict(self.s)
        res = self.view.work("Guardando el recorte…", [im["id"]], lambda i: C.save(self.view.doc, pid, i, s, outs))
        if not res or res[0][2]:
            self.view.say_errors("No se pudo guardar el recorte:", [r[2] for r in res])
            return
        new = res[0][1]
        self.view._changed("Guardar recorte")
        self.view._refresh_images()
        self.view._refresh_dashboard()
        self.b_rest.setVisible(any(self._rest()))
        self.status.setText("Guardado en «Recortes»: " + ", ".join(
            os.path.basename(PM.image_path(self.view.doc, n)) for n in new))

    def _rest(self) -> list[tuple[str, str]]:
        """Las que faltan, sin contar la que se está viendo."""
        cur = self.c_photo.currentData()
        return [x for x in C.pending(self.view.doc) if x[1] != cur] if self.view.doc else []

    def cut_rest(self) -> int:
        """«Recortar las que faltan»: todas las fotos del proyecto sin recorte (o con uno viejo, con sus ajustes), en segundo
        plano. Devuelve cuántas se van a hacer."""
        jobs = self._rest()
        if not jobs or not self.view.free() or not self.view.folder_ok() or self._need_model():
            return 0
        base = dict(self.s, strokes=[])
        doc = copy.deepcopy(self.view.doc)              # tú puedes seguir cambiando cosas mientras
        names = {j: os.path.basename(PM.image_path(doc, PM.image(doc, *j))) for j in jobs}

        def one(job):
            im = PM.image(doc, *job)
            return [(PM.image_path(doc, d), d["made_from"], im["cutout"])
                    for d in C.save(doc, *job, im.get("cutout") or base, ("transparent",))]

        def step(job, made):
            for path, look, s in made:
                PM.put_derived(self.view.doc, *job, path, "cutout", look, s)
            self.view._changed("Recortar las que faltan", key="cut-rest")      # si se corta, se sabe qué está hecho

        def done(n, errors, stopped):
            self._saving(False)
            if n:
                self.view._refresh_images()
                self.view._refresh_dashboard()
            self.b_rest.setVisible(any(self._rest()))
            t = PM.n_of(n, "foto recortada", "fotos recortadas") if n else "No se ha recortado ninguna"
            self.view.saved_lbl.setText(t)
            self.status.setText(t + (". Parado: puedes seguir luego." if stopped else ".") + (" Míralas una a una: el fondo "
                                "parecido al producto confunde." if n else ""))
            self.view.say_errors("Estas no se han podido recortar:", [f"{names[j]}: {e}" for j, e in errors])
        self._saving(True)
        self.view.background(self.work_bar, "Recortando…", jobs, one, step, done)
        return len(jobs)

    def _saving(self, on: bool) -> None:
        self.b_save.setEnabled(not on and self._image() is not None)
        self.b_rest.setEnabled(not on)
