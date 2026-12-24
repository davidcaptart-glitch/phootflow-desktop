"""PRODUCT STUDIO · página «Recorte» (Qt). La lógica está en product/cutout.py.

Eliges un producto y una de sus fotos, el método (IS-Net o clásico), refinas el borde y retocas con el pincel
(añadir / quitar) sobre la vista previa; «Guardar recorte» lo hace a resolución completa en `Recortes/<producto>/`
como imágenes nuevas, derivadas de la foto. Antes/después = la foto tal cual. El cálculo va en un hilo con un
contador de generación: lo que llega tarde de una petición anterior se tira. `sync = True` lo hace en el acto
(pruebas). Sin estilos propios: kit de los workspaces y tokens de `theme`.
"""
from __future__ import annotations

import os
import threading

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QComboBox, QFormLayout, QHBoxLayout, QMessageBox, QProgressDialog,
                               QSlider, QWidget)

import product.cutout as C
import product.model as PM
import theme
import ui as UI
import workspaces.view_kit as VK
from textos import claro

SLIDERS = (("shift", "Crecer / encoger", -20, 20, "Mueve el borde hacia fuera (+) o hacia dentro (−)"),
           ("feather", "Difuminar", 0, 20, "Borde más suave"),
           ("smooth", "Suavizar contorno", 0, 100, "Quita dientes y picos del contorno"))
TOGGLES = (("edge", "Ajustar el borde a la foto", "Afina el borde con la propia foto (pelo, tela, bordes suaves)"),
           ("largest", "Solo el producto principal", "Quita trocitos sueltos que no tocan el producto"),
           ("fill", "Tapar motas", "Rellena agujeros diminutos dentro del producto"))
BRUSH = {"": "Sin pincel", "add": "Añadir", "remove": "Quitar"}


def _qimage(rgb: np.ndarray) -> QImage:
    a = np.ascontiguousarray(rgb)
    fmt = QImage.Format_RGBA8888 if a.shape[2] == 4 else QImage.Format_RGB888
    return QImage(a.data, a.shape[1], a.shape[0], a.strides[0], fmt).copy()


class _Bridge(QObject):
    done = Signal(int, object, object)      # generación, (rgb, alfa) o None, error
    progress = Signal(int, int)
    downloaded = Signal(object)


class CutoutCanvas(QWidget):
    """Vista previa (cuadros o blanco detrás) y pincel. Emite el trazo en coordenadas 0..1 de la foto."""
    stroked = Signal(dict)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(300, 320)
        self.setMouseTracking(True)
        self.img: QImage | None = None
        self.orig: QImage | None = None
        self.bg = "checker"
        self.before = False
        self.mode = ""
        self.size_px = 30
        self._pts: list[QPointF] = []
        self._hover: QPointF | None = None

    def set_images(self, orig: QImage | None, result: QImage | None) -> None:
        self.orig, self.img = orig, result
        self.update()

    def _rect(self) -> QRectF:
        src = self.img or self.orig
        if src is None:
            return QRectF()
        w, h = src.width(), src.height()
        f = min((self.width() - 16) / w, (self.height() - 16) / h)
        return QRectF((self.width() - w * f) / 2, (self.height() - h * f) / 2, w * f, h * f)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        r = self._rect()
        if r.isEmpty():
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Elige una foto")
            return
        if self.before or self.img is None:
            p.drawImage(r, self.orig or self.img)
        else:
            if self.bg == "white":
                p.fillRect(r, Qt.white)
            else:
                p.save()
                p.setClipRect(r)
                s = 12
                for j in range(int(r.height() // s) + 1):
                    for i in range(int(r.width() // s) + 1):
                        c = theme.LINE if (i + j) % 2 else theme.SURFACE
                        p.fillRect(QRectF(r.left() + i * s, r.top() + j * s, s, s), QColor(c))
                p.restore()
            p.drawImage(r, self.img)
        if self.mode and len(self._pts) > 0:
            col = QColor(theme.OK if self.mode == "add" else theme.DANGER)
            col.setAlpha(140)
            pen = QPen(col, self.size_px * 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            if len(self._pts) == 1:
                p.drawPoint(self._pts[0])
            else:
                for a, b in zip(self._pts, self._pts[1:]):
                    p.drawLine(a, b)
        if self.mode and self._hover is not None:
            p.setPen(QPen(QColor(theme.TEXT), 1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(self._hover, self.size_px, self.size_px)

    def mousePressEvent(self, e) -> None:
        if self.mode and e.button() == Qt.LeftButton and self._rect().contains(e.position()):
            self._pts = [e.position()]
            self.update()

    def mouseMoveEvent(self, e) -> None:
        self._hover = e.position()
        if self._pts:
            self._pts.append(e.position())
        self.update()

    def leaveEvent(self, _e) -> None:
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if not self._pts:
            return
        r = self._rect()
        pts = [[(q.x() - r.left()) / r.width(), (q.y() - r.top()) / r.height()] for q in self._pts[::2] + self._pts[-1:]]
        self._pts = []
        self.update()
        self.stroked.emit({"op": self.mode, "r": self.size_px / max(r.width(), r.height()), "pts": pts})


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
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        self.timer = QTimer(self, singleShot=True, interval=150, timeout=self.render)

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
        self.b_undo_st = VK.button("Deshacer trazo", "ghost", "undo")
        self.b_undo_st.clicked.connect(self._undo_stroke)
        self.b_clear_st = VK.button("Borrar trazos", "ghost", "trash")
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
        self.b_save.setEnabled(im is not None)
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
        self.s.update(kw)
        self.s = PM.clean_cutout(self.s) or dict(PM.CUTOUT_DEFAULTS)
        self.b_undo_st.setEnabled(bool(self.s["strokes"]))
        self.b_clear_st.setEnabled(bool(self.s["strokes"]))
        if self.sync:
            self.render()
        else:
            self.timer.start()

    def _stroke(self, st: dict) -> None:
        if st["op"] in ("add", "remove"):
            self._set(strokes=self.s["strokes"] + [st])

    def _undo_stroke(self) -> None:
        if self.s["strokes"]:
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
        rgb, bases = self.cache.get(photo, (None, {}))
        if rgb is None:
            rgb = C.load(photo, C.WORK_PX)
            self.cache = {photo: (rgb, bases)}      # una foto en memoria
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
                self.bridge.done.emit(gen, self._compute(photo, s), None)
            except Exception as e:
                self.bridge.done.emit(gen, None, str(e))
        threading.Thread(target=run, daemon=True).start()

    def _done(self, gen: int, res, err) -> None:
        if gen != self.gen:
            return
        if err:
            self.result = None
            self.status.setText(f"No se pudo recortar: {err}")
            self.canvas.set_images(None, None)
            return
        self.result = res
        self.status.setText(f"El producto ocupa el {C.coverage(res[1]) * 100:.0f} % de la foto")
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
        if im is None or not outs or self._need_model():
            if not outs:
                self.status.setText("Elige al menos un formato para guardar.")
            return
        pid = self.c_prod.currentData()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            new = C.save(self.view.doc, pid, im["id"], self.s, outs)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Recorte", f"No se pudo guardar el recorte:\n{claro(e)}")
            return
        QApplication.restoreOverrideCursor()
        self.view._changed("Guardar recorte")
        self.view._refresh_images()
        self.view._refresh_dashboard()
        self.status.setText("Guardado en «Recortes»: " + ", ".join(
            os.path.basename(PM.image_path(self.view.doc, n)) for n in new))
