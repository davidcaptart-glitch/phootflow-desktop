"""«Convertir en vector»: el diálogo común de AI VECTORIZATION ENGINE para todos los entornos.

Cada entorno lo abre con `convert_to_vector(parent, origen, módulo, acciones)` y solo decide qué acciones propias
ofrece («Insertar aquí», «Sustituir la imagen», «Abrir en VECTOR»…) y qué hace con ellas. Lo común lo resuelve el
diálogo sin cerrarse: guardar en la biblioteca, guardar SVG y guardar PNG de vista previa. El original nunca se toca.

El motor trabaja en su hilo; los avisos llegan por una señal Qt. Cambiar de perfil o de ajuste vuelve a convertir al
momento (el proveedor clásico tarda menos de un segundo) y cancela el trabajo anterior si seguía.
"""
from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

import icons as I
import theme as T
from ai_core.vectorize import engine as VE
from ai_core.vectorize import profiles as P
from textos import claro, coma

RESOLUTIONS = (("Automática (la del perfil)", 0), ("Rápida · 1000 px", 1000), ("Media · 1400 px", 1400),
               ("Alta · 2048 px", 2048))
COLOR_MODES = ("color",)
# acciones comunes que el propio diálogo resuelve
SAVE_LIBRARY, SAVE_SVG, SAVE_PNG = "save_library", "save_svg", "save_png"
OPEN_VECTOR = "open_vector"           # «Abrir en VECTOR»: el resultado como dibujo nuevo, con vuelta al módulo


def save_as_vector_doc(eng, job_id: str, cfg_dir: str, name: str = "") -> str:
    """El resultado del trabajo como `.pfvector` nuevo en los dibujos de VECTOR (una mesa del tamaño del SVG con el
    grupo dentro; nunca pisa uno que exista). Devuelve la ruta."""
    import re
    import vector_model as VM
    svg = eng.import_as(job_id, "svg")
    m = re.search(r'viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', svg)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (1000.0, 1000.0)
    g, _rep = eng.import_as(job_id, "vector_nodes", module="vector")
    name = (name or "Vectorizado").strip() or "Vectorizado"
    doc = VM.new_document(w, h, name)
    g["name"] = name
    VM.layers(doc)[0]["children"].append(g)
    folder = VM.docs_dir(cfg_dir)
    os.makedirs(folder, exist_ok=True)
    safe = "".join(c for c in name if c not in '\\/:*?"<>|').strip() or "Vectorizado"
    path, n = os.path.join(folder, safe + VM.EXT), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{safe} ({n}){VM.EXT}"), n + 1
    VM.save(doc, path)
    return path


def to_qimage(a: np.ndarray) -> QImage:
    a = np.ascontiguousarray(a)
    h, w = a.shape[:2]
    if a.ndim == 3 and a.shape[2] == 4:
        return QImage(a.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
    a = np.ascontiguousarray(a[..., :3])
    return QImage(a.data, w, h, w * 3, QImage.Format_RGB888).copy()


class _Bridge(QObject):
    """Del hilo del motor al de la interfaz."""
    update = Signal(str)


class CompareView(QWidget):
    """Antes/después sobre el mismo encuadre: arrastrar la línea compara, la rueda acerca (a los dos a la vez),
    arrastrar fuera de la línea desplaza y el doble clic vuelve a encajar. «Lado a lado» los pone juntos."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.a: QPixmap | None = None
        self.b: QPixmap | None = None
        self.split = 0.5
        self.side = False
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag = None
        self.busy = ""

    def set_images(self, a: QImage | None = None, b: QImage | None = None) -> None:
        if a is not None:
            self.a = QPixmap.fromImage(a)
        self.b = QPixmap.fromImage(b) if b is not None else None
        self.update()

    def set_side(self, on: bool) -> None:
        self.side = on
        self.update()

    def _base_rect(self, area: QRectF) -> QRectF:
        if self.a is None:
            return QRectF()
        w, h = self.a.width(), self.a.height()
        s = min(area.width() / w, area.height() / h) * self.zoom
        cx = area.center().x() + self.pan.x()
        cy = area.center().y() + self.pan.y()
        return QRectF(cx - w * s / 2, cy - h * s / 2, w * s, h * s)

    @staticmethod
    def _checker(p: QPainter, r: QRectF) -> None:
        p.fillRect(r, QColor("#ffffff"))
        p.save()
        p.setClipRect(r)
        k = 10
        c = QColor("#e4e6eb")
        x0, y0 = int(r.left()) - int(r.left()) % (2 * k), int(r.top()) - int(r.top()) % (2 * k)
        for y in range(y0, int(r.bottom()) + k, k):
            for x in range(x0 + ((y - y0) // k % 2) * k, int(r.right()) + k, 2 * k):
                p.fillRect(x, y, k, k, c)
        p.restore()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        full = QRectF(self.rect())
        p.fillRect(full, QColor(T.BG))
        if self.a is None:
            return
        if self.side:
            half = full.width() / 2
            for i, (pix, lab) in enumerate(((self.a, "Original"), (self.b, "Vector"))):
                area = QRectF(full.left() + i * half + 6, full.top() + 6, half - 12, full.height() - 12)
                r = self._base_rect(area)
                p.save()
                p.setClipRect(area)
                self._checker(p, r)
                if pix is not None:
                    p.drawPixmap(r, pix, QRectF(pix.rect()))
                p.restore()
                self._label(p, area.topLeft() + QPointF(8, 8), lab)
        else:
            r = self._base_rect(full.adjusted(10, 10, -10, -10))
            self._checker(p, r)
            sx = r.left() + r.width() * self.split
            p.save()
            p.setClipRect(QRectF(r.left(), r.top(), sx - r.left(), r.height()))
            p.drawPixmap(r, self.a, QRectF(self.a.rect()))
            p.restore()
            if self.b is not None:
                p.save()
                p.setClipRect(QRectF(sx, r.top(), r.right() - sx, r.height()))
                p.drawPixmap(r, self.b, QRectF(self.b.rect()))
                p.restore()
            import shell_inside_old as OLD
            tone = QColor(OLD.tone(self))
            p.setPen(QPen(tone, 2))
            p.drawLine(QPointF(sx, r.top()), QPointF(sx, r.bottom()))
            p.setBrush(tone)
            p.drawEllipse(QPointF(sx, r.center().y()), 7, 7)
            self._label(p, QPointF(full.left() + 16, full.top() + 16), "Original")
            self._label(p, QPointF(full.right() - 70, full.top() + 16), "Vector")
        if self.busy:
            self._label(p, QPointF(full.center().x() - 60, full.bottom() - 34), self.busy)

    @staticmethod
    def _label(p: QPainter, at: QPointF, text: str) -> None:
        fm = p.fontMetrics()
        r = QRectF(at.x(), at.y(), fm.horizontalAdvance(text) + 14, fm.height() + 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(5, 7, 15, 200))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(r, Qt.AlignCenter, text)

    def _split_x(self) -> float | None:
        if self.side or self.a is None:
            return None
        r = self._base_rect(QRectF(self.rect()).adjusted(10, 10, -10, -10))
        return r.left() + r.width() * self.split

    def mousePressEvent(self, e):
        sx = self._split_x()
        if sx is not None and abs(e.position().x() - sx) < 12:
            self._drag = ("split", None)
        else:
            self._drag = ("pan", e.position() - self.pan)

    def mouseMoveEvent(self, e):
        sx = self._split_x()
        self.setCursor(Qt.SizeHorCursor if sx is not None and abs(e.position().x() - sx) < 12
                       else Qt.OpenHandCursor)
        if not self._drag:
            return
        if self._drag[0] == "split":
            r = self._base_rect(QRectF(self.rect()).adjusted(10, 10, -10, -10))
            if r.width() > 0:
                self.split = min(1.0, max(0.0, (e.position().x() - r.left()) / r.width()))
        else:
            self.pan = e.position() - self._drag[1]
        self.update()

    def mouseReleaseEvent(self, _e):
        self._drag = None

    def mouseDoubleClickEvent(self, _e):
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.update()

    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        nz = min(16.0, max(1.0, self.zoom * f))
        c = QPointF(self.rect().center())
        # acercar hacia el cursor
        self.pan = (self.pan - (e.position() - c)) * (nz / self.zoom) + (e.position() - c)
        if nz == 1.0:
            self.pan = QPointF(0, 0)
        self.zoom = nz
        self.update()


class ConvertToVectorDialog(QDialog):
    """`source`: ruta o array RGB/RGBA. `actions`: [(id, texto), …] del entorno; la primera es la principal.
    Tras `exec()`: `self.action` (id elegido o None) y `self.job_id` (el resultado en el motor)."""

    def __init__(self, parent, source, module: str, actions=(), name: str = "", origin: dict | None = None,
                 profile: str | None = None, engine=None):
        super().__init__(parent)
        self.setWindowTitle("Convertir en vector")
        self.setObjectName("vectorizeDialog")
        self.resize(1180, 720)
        self.eng = engine or VE.get_engine()
        self.module = module
        self.name = name or (os.path.splitext(os.path.basename(source))[0] if isinstance(source, str) else "vector")
        self.origin = dict(origin or {})
        if isinstance(source, str):
            self.origin.setdefault("path", os.path.abspath(source))
        self.action: str | None = None
        self.job_id: str | None = None
        self._pending: str | None = None
        self._bridge = _Bridge()
        self._bridge.update.connect(self._on_update)
        self._timer = QTimer(self, singleShot=True, interval=250, timeout=self.convert)

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.img, info = VE.load_source(source)
        finally:
            QApplication.restoreOverrideCursor()
        for k, v in info.items():
            if v and k not in self.origin:
                self.origin[k] = v

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)
        root.addWidget(self._left_panel(profile or P.DEFAULT))
        right = QVBoxLayout()
        right.setSpacing(8)
        top = QHBoxLayout()
        t = QLabel("Convertir en vector")
        t.setObjectName("cardTitle")
        top.addWidget(t)
        top.addStretch(1)
        self.side = QCheckBox("Lado a lado")
        self.side.toggled.connect(lambda on: self.view.set_side(on))
        top.addWidget(self.side)
        right.addLayout(top)
        self.view = CompareView()
        self.view.set_images(to_qimage(self.img))
        right.addWidget(self.view, 1)
        st = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("muted")
        st.addWidget(self.status, 1)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFixedWidth(220)
        self.bar.setTextVisible(False)
        st.addWidget(self.bar)
        self.b_cancel = QPushButton("Cancelar")
        self.b_cancel.setObjectName("ghost")
        self.b_cancel.clicked.connect(self.cancel_job)
        st.addWidget(self.b_cancel)
        right.addLayout(st)
        self.stats = QLabel("")
        self.stats.setObjectName("muted")
        right.addWidget(self.stats)
        self.warns = QLabel("")
        self.warns.setWordWrap(True)
        self.warns.setStyleSheet(f"color: {T.WARN};")
        right.addWidget(self.warns)

        btns = QHBoxLayout()
        self.common = []
        common = [(SAVE_LIBRARY, "Guardar en la biblioteca"), (SAVE_SVG, "Guardar SVG…"),
                  (SAVE_PNG, "Guardar PNG de vista previa…")]
        if module != "vector" and self._shell() is not None:
            import settings_link as SL
            common.append((OPEN_VECTOR, SL.tr("Abrir en VECTOR")))
        for aid, txt in common:
            b = QPushButton(txt)
            b.setObjectName("ghost")
            b.clicked.connect(lambda _=False, a=aid: self._common(a))
            btns.addWidget(b)
            self.common.append(b)
        btns.addStretch(1)
        right.addLayout(btns)                                  # en dos filas: en una no caben en una pantalla de 1366
        btns = QHBoxLayout()
        btns.addStretch(1)
        close = QPushButton("Cerrar")
        close.setObjectName("ghost")
        close.clicked.connect(self.reject)
        btns.addWidget(close)
        self.own = []
        for i, (aid, txt) in enumerate(actions):
            b = QPushButton(txt)
            b.setObjectName("primary" if i == 0 else "ghost")
            b.clicked.connect(lambda _=False, a=aid: self._choose(a))
            btns.addWidget(b)
            self.own.append(b)
        right.addLayout(btns)
        foot = QLabel("Todo se procesa en este equipo. El original no se modifica.")
        foot.setObjectName("faint")
        right.addWidget(foot)
        root.addLayout(right, 1)
        self._set_ready(False)
        import shell_inside_old as OLD
        OLD.wear(self)
        self.convert()

    # ------------------------------------------------------------- panel izquierdo
    def _left_panel(self, profile: str) -> QWidget:
        w = self.left = QFrame()
        w.setFixedWidth(300)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        lab = QLabel("Perfil")
        lab.setObjectName("cardTitle")
        v.addWidget(lab)
        self.plist = QListWidget()
        self.plist.setObjectName("vecProfiles")
        self.plist.setWordWrap(True)
        self.plist.setSpacing(2)
        self.plist.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for pr in self.eng.profiles(self.module):
            it = QListWidgetItem(I.icon(pr["icon"], 20), f"{pr['name']}\n{pr['description']}")
            it.setData(Qt.UserRole, pr["id"])
            it.setToolTip(pr["description"])
            if not pr["available"]:
                it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
            self.plist.addItem(it)
            if pr["id"] == profile:
                self.plist.setCurrentItem(it)
        self.plist.currentItemChanged.connect(lambda *_: self._profile_changed())
        v.addWidget(self.plist, 1)

        lab = QLabel("Ajustes")
        lab.setObjectName("cardTitle")
        v.addWidget(lab)
        self.provider = QComboBox()
        for pinfo in self.eng.provider_info():
            self.provider.addItem(pinfo["name"], pinfo["id"])
        self.provider.setToolTip("Quién hace la conversión. Hoy solo el clásico, local.")
        self.provider.setEnabled(self.provider.count() > 1)
        v.addLayout(self._row("Método", self.provider))
        self.res = QComboBox()
        for txt, px in RESOLUTIONS:
            self.res.addItem(txt, px)
        self.res.currentIndexChanged.connect(self._changed)
        v.addLayout(self._row("Resolución de entrada", self.res))
        self.colors = QSpinBox()
        self.colors.setRange(2, 24)
        self.colors.valueChanged.connect(self._changed)
        v.addLayout(self._row("Colores", self.colors))
        self.detail = QSlider(Qt.Horizontal)
        self.detail.setRange(0, 100)
        self.detail.valueChanged.connect(self._changed)
        v.addLayout(self._row("Detalle", self.detail))
        self.drop_bg = QCheckBox("Quitar el fondo")
        self.drop_bg.toggled.connect(self._changed)
        v.addWidget(self.drop_bg)
        self.grads = QCheckBox("Degradados")
        self.grads.setToolTip("Rellena con un degradado las zonas de color que cambian poco a poco (cielos, "
                              "fondos de estudio) en lugar de partirlas en franjas")
        self.grads.toggled.connect(self._changed)
        v.addWidget(self.grads)
        self._profile_changed(start=False)
        return w

    def retone(self, _tone: str) -> None:
        import shell_inside_old as OLD
        self.left.setFixedWidth(OLD.wide(self, 300, 372, 400))

    @staticmethod
    def _row(text: str, wid: QWidget) -> QHBoxLayout:
        h = QHBoxLayout()
        lab = QLabel(text)
        lab.setObjectName("muted")
        h.addWidget(lab)
        h.addWidget(wid, 1)
        return h

    def profile_id(self) -> str:
        it = self.plist.currentItem()
        return it.data(Qt.UserRole) if it else P.DEFAULT

    def _profile_changed(self, start: bool = True) -> None:
        """Pone los ajustes del perfil elegido (lo que no aplica queda desactivado)."""
        prof = P.get(self.profile_id())
        cp = prof.params.get("classic", {})
        color = cp.get("mode", "color") in COLOR_MODES
        for wdg, val in ((self.colors, int(cp.get("colors", 8))), (self.detail, int(cp.get("detail", 60)))):
            wdg.blockSignals(True)
            wdg.setValue(val)
            wdg.blockSignals(False)
        for box, key in ((self.drop_bg, "drop_bg"), (self.grads, "gradients")):
            box.blockSignals(True)
            box.setChecked(bool(cp.get(key, False)))
            box.blockSignals(False)
        self.colors.setEnabled(color)
        self.drop_bg.setEnabled(color)
        self.grads.setEnabled(color and not cp.get("outline"))
        if start:
            self.convert()

    def params(self) -> dict:
        prof = P.get(self.profile_id())
        cp = prof.params.get("classic", {})
        out = {"detail": self.detail.value()}
        if cp.get("mode", "color") in COLOR_MODES:
            out.update(colors=self.colors.value(), drop_bg=self.drop_bg.isChecked())
            if not cp.get("outline"):
                out["gradients"] = self.grads.isChecked()
        px = self.res.currentData()
        if px:
            out["max_side"] = int(px)
        return out

    def _changed(self, *_):
        self._timer.start()

    # ------------------------------------------------------------- trabajo
    def convert(self) -> None:
        if self.job_id:
            self.eng.cancel(self.job_id)
        self._set_ready(False)
        self.view.set_images(b=None)
        self.view.busy = "Convirtiendo…"
        self.view.update()
        self.status.setText("Convirtiendo…")
        self.bar.setValue(0)
        self.warns.setText("")
        self.stats.setText("")
        try:
            job = self.eng.submit(self.img, self.profile_id(), module=self.module, params=self.params(),
                                  provider=self.provider.currentData() or "auto",
                                  on_update=lambda j: self._bridge.update.emit(j.id), origin=self.origin)
        except (VE.VectorizeError, ValueError) as e:
            self.status.setText(claro(e))
            self.view.busy = ""
            return
        self.job_id = job.id
        self.b_cancel.setEnabled(True)

    def cancel_job(self) -> None:
        if self.job_id:
            self.eng.cancel(self.job_id)

    def _on_update(self, job_id: str) -> None:
        if job_id != self.job_id:
            return  # aviso de un trabajo ya sustituido
        job = self.eng.get(job_id)
        if job is None:
            return
        self.bar.setValue(int(job.progress * 1000))
        self.status.setText(job.message)
        if not job.is_final:
            return
        self.b_cancel.setEnabled(False)
        self.view.busy = ""
        rec = self.eng.record(job_id) or {}
        if job.status == "done":
            prev = self.eng.store.path(job_id, "preview.png")
            self.view.set_images(b=QImage(prev))
            m = rec.get("metrics", {})
            kb = m.get("bytes", 0) / 1024
            self.stats.setText(
                f"{m.get('paths', 0)} trazados · {m.get('nodes', 0)} nodos · {m.get('colors', 0)} colores · "
                f"{kb:.0f} KB · parecido: color {m.get('fidelity', 0):.0f}/100"
                + (f", forma {m['ssim'] * 100:.0f}/100" if m.get("ssim") is not None else "")
                + f" · {coma(m.get('seconds', 0)):.1f} s"
                + (" · ya estaba hecho" if rec.get("cached_from") else "")
                + (f"\n{m['gradients']} degradados" if m.get("gradients") else ""))
            self.status.setText("Listo")
            self._set_ready(True)
        elif job.status == "cancelled":
            self.status.setText("Cancelado")
            self.view.update()
        else:
            self.status.setText("No se ha podido convertir")
            self.view.update()
        self.warns.setText("\n".join(rec.get("warnings") or ([rec["error"]] if rec.get("error") else [])))

    def _set_ready(self, ok: bool) -> None:
        for b in self.common + self.own:
            b.setEnabled(ok)

    # ------------------------------------------------------------- acciones
    def _common(self, aid: str) -> None:
        if not self.job_id:
            return
        try:
            if aid == SAVE_LIBRARY:
                lib = None
                try:
                    import flow_assets
                    lib = flow_assets.Library(os.path.dirname(os.path.dirname(self.eng.store.base)))
                except Exception:
                    lib = None
                a = self.eng.import_as(self.job_id, "library", name=self.name, library=lib)
                self.status.setText(f"Guardado en la biblioteca: {os.path.basename(a['path'])}")
            elif aid == OPEN_VECTOR:
                cfg = os.path.dirname(os.path.dirname(self.eng.store.base))
                p = save_as_vector_doc(self.eng, self.job_id, cfg, self.name)
                shell = self._shell()
                self.accept()                                   # sin acción propia: el módulo no inserta nada
                if shell is not None:
                    shell.open_in("vector", p, self.module, True)
            elif aid == SAVE_SVG:
                import free_export_ui as FEU
                if FEU.deny_path(self, self.module, "x.svg"):    # versión gratuita (D-274): en imagen, a 2048 px
                    return
                p, _ = QFileDialog.getSaveFileName(self, "Guardar SVG", self.name + ".svg", "SVG (*.svg)")
                if p:
                    self.eng.import_as(self.job_id, "file_svg", dest=p)
                    self.status.setText(f"Guardado: {p}")
            elif aid == SAVE_PNG:
                p, _ = QFileDialog.getSaveFileName(self, "Guardar PNG", self.name + ".png", "PNG (*.png)")
                if p:
                    w, h = self.img.shape[1], self.img.shape[0]
                    self.eng.import_as(self.job_id, "file_png", dest=p, size=max(w, h))
                    import free_export as FE
                    FE.finish(self.module, [p])                  # versión gratuita (D-274)
                    self.status.setText(f"Guardado: {p}")
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Convertir en vector", claro(e))

    def _shell(self):
        """El Shell que abre en otro módulo (`open_in`), si el diálogo está dentro de PhootFlow."""
        w = self.parent()
        w = w.window() if w is not None else None
        return w if w is not None and hasattr(w, "open_in") and hasattr(w, "switch") else None

    def _choose(self, aid: str) -> None:
        self.action = aid
        self.accept()

    def done(self, r: int) -> None:
        if r != QDialog.Accepted and self.job_id:
            self.eng.cancel(self.job_id)
        super().done(r)


def convert_to_vector(parent, source, module: str, actions=(("insert", "Insertar aquí"),), **kw):
    """Abre el diálogo. Devuelve (acción, job_id) o (None, None) si se cierra sin elegir acción propia."""
    try:
        dlg = ConvertToVectorDialog(parent, source, module, actions, **kw)
    except (VE.VectorizeError, OSError, ValueError) as e:
        QMessageBox.warning(parent, "Convertir en vector", claro(e))
        return None, None
    if dlg.exec() == QDialog.Accepted and dlg.action:
        return dlg.action, dlg.job_id
    return None, None
