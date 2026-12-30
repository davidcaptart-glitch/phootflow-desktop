"""DTF PRODUCTION · Planchas (Qt). Lógica en dtf/sheet.py.

Lienzo propio y ligero (QGraphicsScene en mm: 1 unidad = 1 mm) con miniaturas de los diseños preparados (≤ 512 px,
calculadas en un hilo); nunca la plancha a resolución de impresión. Se mueve arrastrando (con imán a la rejilla de
1 mm si se quiere) o con las flechas; R gira 90°, Ctrl+D duplica, L pone o quita el candado, Supr quita. Lo que se
solapa (o queda a menos de la separación) y lo que se sale de la zona imprimible se ve en rojo. «Colocar
automáticamente» es una propuesta, con su aprovechamiento y su largo, nunca «la óptima».
"""
from __future__ import annotations

import copy
import hashlib
import json
import threading

import numpy as np
from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut, QTransform
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGraphicsItem,
                               QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
                               QInputDialog, QLabel, QListWidget, QListWidgetItem, QMenu, QVBoxLayout,
                               QWidget)

import dtf.model as DM
import dtf.prep as DP
import dtf.profile as DPF
import dtf.sheet as DSH
import production_core as PC
import shell_inside_old as OLD
import theme
import ui as UI
import workspaces.view_kit as VK
from textos import coma

THUMB = 512
FILM = QColor(236, 236, 236)          # el film en el lienzo (contenido, no interfaz)


class _Bridge(QObject):
    thumb = Signal(str, object, float)      # clave, QImage, fracción opaca


class ItemGfx(QGraphicsPixmapItem):
    """Un elemento de la plancha: su miniatura ocupando su caja en mm."""

    def __init__(self, iid: str, rect: tuple, pix: QPixmap | None, locked: bool):
        super().__init__()
        self.iid = iid
        self.w, self.h = rect[2], rect[3]
        self.locked = locked
        self.bad = False
        if pix is not None and not pix.isNull():
            self.setPixmap(pix)
            self.setTransform(QTransform.fromScale(self.w / pix.width(), self.h / pix.height()))
        self.setPos(rect[0], rect[1])
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemIsMovable, not locked)
        self.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
        self.has_pix = pix is not None and not pix.isNull()

    def boundingRect(self):
        if self.has_pix:
            return super().boundingRect()
        return QRectF(0, 0, self.w, self.h)

    def paint(self, p, opt, widget=None):
        box = QRectF(0, 0, self.w, self.h)
        if self.has_pix:
            super().paint(p, opt, widget)
        else:
            p.fillRect(box, QColor(200, 200, 210))
        # marcos en unidades de la escena (mm): se dibujan sin la escala de la miniatura
        inv = self.transform().inverted()[0] if self.has_pix else QTransform()
        p.save()
        p.setTransform(inv, True)
        pen = QPen(QColor(theme.DANGER) if self.bad else QColor(OLD.tone(widget)) if self.isSelected()
                   else QColor(120, 120, 130), 0)
        pen.setCosmetic(True)
        pen.setWidthF(2.0 if (self.bad or self.isSelected()) else 1.0)
        if not (self.bad or self.isSelected()):
            pen.setStyle(Qt.DotLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRect(box)
        if self.locked:
            p.setPen(QPen(QColor(theme.MUTED), 0))
            p.drawText(box.adjusted(1, 1, -1, -1), Qt.AlignTop | Qt.AlignRight, "🔒")
        p.restore()


class SheetView(QGraphicsView):
    moved = Signal()             # se soltó un arrastre que movió algo
    zoomed = Signal()

    def __init__(self, scene: QGraphicsScene):
        super().__init__(scene)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.theme_changed()
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self._press = None

    def theme_changed(self) -> None:
        self.setBackgroundBrush(QColor(theme.BG))

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
            self.zoomed.emit()
        else:
            super().wheelEvent(e)

    def mousePressEvent(self, e):
        self._press = {it.iid: it.pos() for it in self.scene().selectedItems() if isinstance(it, ItemGfx)}
        super().mousePressEvent(e)
        self._press = {it.iid: it.pos() for it in self.scene().selectedItems() if isinstance(it, ItemGfx)}

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._press and any(it.pos() != self._press.get(it.iid) for it in self.scene().selectedItems()
                               if isinstance(it, ItemGfx)):
            self.moved.emit()
        self._press = None


class SheetPage(VK.Page):
    def __init__(self, view):
        super().__init__("Planchas", "Los diseños colocados en el film, a tamaño real. La colocación automática es "
                         "una propuesta: se puede mover todo a mano.")
        self.view = view
        self.sid: str | None = None
        self._loading = False
        self._fit_next = True
        self.thumbs: dict[str, QImage] = {}
        self.opaque: dict[str, float] = {}
        self._pending: set[str] = set()
        self.bridge = _Bridge()
        self.bridge.thumb.connect(self._thumb_ready)
        self.timer = QTimer(self, singleShot=True, interval=80, timeout=self.draw)
        self._keep: list[str] | None = None        # elementos que siguen elegidos tras redibujar
        self.last_metrics: dict | None = None

        self.b_auto = self.primary("  Colocar automáticamente", "auto",
                                   "Quita lo que no tiene candado y coloca todas las copias de cada diseño")
        self.b_auto.clicked.connect(lambda: self.auto(False))
        self.b_fill = self.ghost("Añadir los que faltan", "plus", "Coloca solo las copias que faltan, sin mover nada")
        self.b_fill.clicked.connect(lambda: self.auto(True))

        top = self.card("Plancha")
        row = QHBoxLayout()
        self.sheet_box = QComboBox()
        self.sheet_box.setMinimumWidth(200)
        self.sheet_box.activated.connect(lambda _: self._pick(self.sheet_box.currentData()))
        row.addWidget(self.sheet_box)
        self.b_new = VK.button("Nueva", "ghost", "plus", "Plancha nueva con los mismos ajustes")
        self.b_new.clicked.connect(self.new_sheet)
        self.b_rename = VK.button("Renombrar", "ghost")
        self.b_rename.clicked.connect(self.rename_sheet)
        self.b_del = VK.button("Borrar", "ghost", "trash", "Borra la plancha (los diseños siguen en el trabajo)")
        self.b_del.clicked.connect(self.delete_sheet)
        for b in (self.b_new, self.b_rename, self.b_del):
            row.addWidget(b)
        row.addStretch(1)
        top.add(row)
        holder = QWidget()
        form = UI.FlowLayout(holder)
        self.w_mm = self._spin(20, 3000, 10, "Ancho del film (el del rollo)")
        self.fixed = QCheckBox("Largo fijo")
        self.fixed.setToolTip("Sin marcar, la plancha crece con lo colocado (rollo)")
        self.l_mm = self._spin(20, 100000, 10, "Largo de la plancha")
        self.max_mm = self._spin(20, 100000, 100, "Largo máximo cuando crece")
        self.m_mm = self._spin(0, 100, 0.5, "Margen sin imprimir en cada borde")
        self.g_mm = self._spin(0, 100, 0.5, "Separación mínima entre diseños (para cortar o pelar)")
        self.rot = QCheckBox("Girar 90° si cabe mejor")
        for text, w in (("Ancho", self.w_mm), ("", self.fixed), ("Largo", self.l_mm), ("Máximo", self.max_mm),
                        ("Margen", self.m_mm), ("Separación", self.g_mm), ("", self.rot)):
            pair = QWidget()                             # el nombre va siempre con su casilla, también al bajar de línea
            pl = QHBoxLayout(pair)
            pl.setContentsMargins(0, 0, 0, 0)
            if text:
                pl.addWidget(QLabel(text))
            pl.addWidget(w)
            pair.setFixedHeight(self.w_mm.sizeHint().height())
            form.addWidget(pair)
        self.form = holder
        plate = QWidget()                    # sus medidas van a Propiedades: aquí queda sitio para el film
        pv = QVBoxLayout(plate)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.addWidget(holder)
        self.form_note = VK.note("Ancho, márgenes y separación son un punto de partida: dependen de la impresora, el film y "
                        "el corte.", "faint")
        pv.addWidget(self.form_note)
        self.w_mm.valueChanged.connect(lambda v: self._set(width_mm=v))
        self.l_mm.valueChanged.connect(lambda v: self._set(length_mm=v if self.fixed.isChecked() else None))
        self.max_mm.valueChanged.connect(lambda v: self._set(max_length_mm=v))
        self.m_mm.valueChanged.connect(lambda v: self._set(margin_mm=v))
        self.g_mm.valueChanged.connect(lambda v: self._set(gap_mm=v))
        self.fixed.toggled.connect(lambda on: self._set(length_mm=self.l_mm.value() if on else None))
        self.rot.toggled.connect(lambda on: self._set(rotate=bool(on)))

        body = self.card(stretch=1)
        lv = body.lay
        tools = UI.FlowLayout()
        self.b_dup = VK.button("Duplicar", "ghost", None, "Ctrl+D")
        self.b_dup.clicked.connect(self.duplicate)
        self.b_rot = VK.button("Girar 90°", "ghost", None, "R")
        self.b_rot.clicked.connect(self.rotate)
        self.b_lock = VK.button("Candado", "ghost", "lock", "L: lo bloqueado no se mueve ni lo recoloca el automático")
        self.b_lock.clicked.connect(self.toggle_lock)
        self.b_align = VK.button("Alinear", "ghost")
        am = QMenu(self.b_align)
        for key, text in (("left", "A la izquierda"), ("hcenter", "Al centro (horizontal)"), ("right", "A la derecha"),
                          ("top", "Arriba"), ("vcenter", "Al centro (vertical)"), ("bottom", "Abajo")):
            am.addAction(text, lambda k=key: self.align(k))
        am.addSeparator()
        am.addAction("Repartir en horizontal", lambda: self.distribute("h"))
        am.addAction("Repartir en vertical", lambda: self.distribute("v"))
        self.b_align.setMenu(am)
        self.b_remove = VK.button("Quitar", "ghost", "trash", "Supr")
        self.b_remove.clicked.connect(self.remove)
        self.c_snap = QCheckBox("Imán 1 mm")
        self.c_snap.setChecked(True)
        self.b_fit = VK.button("Ajustar vista", "ghost")
        self.b_fit.clicked.connect(self.fit)
        for w in (self.b_dup, self.b_rot, self.b_lock, self.b_align, self.b_remove, self.c_snap):
            tools.addWidget(w)
        tools.addWidget(self.b_fit)
        lv.addLayout(tools)
        self.scene = QGraphicsScene()
        self.canvas = SheetView(self.scene)
        self.canvas.moved.connect(self._dragged)
        self.canvas.zoomed.connect(lambda: setattr(self, "_fit_next", False))
        self.scene.selectionChanged.connect(self._selection)
        lv.addWidget(self.canvas, 1)
        self.canvas.setMinimumHeight(220)
        side = self.side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.addWidget(plate)
        sv.addWidget(self._title("CIFRAS"))
        self.info = QLabel("")
        self.info.setWordWrap(True)
        sv.addWidget(self.info)
        self.problems = VK.note("", "warn")
        sv.addWidget(self.problems)
        sv.addWidget(self._title("POR COLOCAR"))
        self.missing = QListWidget()
        self.missing.setObjectName("list")
        self.missing.setWordWrap(True)
        self.missing.setToolTip("Doble clic: añade una copia debajo de lo colocado")
        self.missing.itemDoubleClicked.connect(lambda it: self.add_copy(it.data(Qt.UserRole)))
        sv.addWidget(self.missing, 1)
        for seq, fn in ((QKeySequence.Copy, self.copy), (QKeySequence.Cut, self.cut), (QKeySequence.Paste, self.paste),
                        (QKeySequence("Ctrl+D"), self.duplicate), (QKeySequence("R"), self.rotate),
                        (QKeySequence("L"), self.toggle_lock), (QKeySequence.Delete, self.remove),
                        (QKeySequence("Left"), lambda: self.nudge(-1, 0)), (QKeySequence("Right"), lambda: self.nudge(1, 0)),
                        (QKeySequence("Up"), lambda: self.nudge(0, -1)), (QKeySequence("Down"), lambda: self.nudge(0, 1)),
                        (QKeySequence("Shift+Left"), lambda: self.nudge(-10, 0)),
                        (QKeySequence("Shift+Right"), lambda: self.nudge(10, 0)),
                        (QKeySequence("Shift+Up"), lambda: self.nudge(0, -10)),
                        (QKeySequence("Shift+Down"), lambda: self.nudge(0, 10))):
            QShortcut(seq, self.canvas, fn, context=Qt.WidgetWithChildrenShortcut)

    # ------------------------------------------------------------------ piezas
    @staticmethod
    def _title(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("blockTitle")
        return lab

    @staticmethod
    def _spin(lo, hi, step, tip):
        w = QDoubleSpinBox(decimals=1, minimum=lo, maximum=hi, singleStep=step, suffix=" mm")
        w.setKeyboardTracking(False)
        w.setToolTip(tip)
        return w

    def _later(self) -> None:
        if getattr(self.view, "sync_render", False):
            self.draw()
        else:
            self.timer.start()

    # ------------------------------------------------------------------ datos
    def sheet(self) -> dict | None:
        doc = self.view.doc
        return DM.sheet(doc, self.sid) if (doc and self.sid) else None

    def designs(self) -> dict:
        return DM.designs_by_id(self.view.doc) if self.view.doc else {}

    def selected(self) -> list[str]:
        return [it.iid for it in self.scene.selectedItems() if isinstance(it, ItemGfx)]

    def _pick(self, sid) -> None:
        if sid != self.sid:
            self.sid = sid
            self._fit_next = True
            self.refresh()

    def refresh(self) -> None:
        doc = self.view.doc
        self._loading = True
        try:
            self.sheet_box.clear()
            for s in (doc or {}).get("sheets", []):
                self.sheet_box.addItem(s["name"], s["id"])
            if doc is not None and self.sheet() is None:
                self.sid = doc["sheets"][0]["id"] if doc["sheets"] else None
            self.sheet_box.setCurrentIndex(max(0, self.sheet_box.findData(self.sid)))
            s = self.sheet()
            if s:
                self.w_mm.setValue(s["width_mm"])
                self.fixed.setChecked(bool(s["length_mm"]))
                self.l_mm.setValue(s["length_mm"] or DSH.used_length(s, self.designs()))
                self.l_mm.setEnabled(bool(s["length_mm"]))
                self.max_mm.setValue(s["max_length_mm"])
                self.max_mm.setEnabled(not s["length_mm"])
                self.m_mm.setValue(s["margin_mm"])
                self.g_mm.setValue(s["gap_mm"])
                self.rot.setChecked(s["rotate"])
        finally:
            self._loading = False
        has_doc, has = doc is not None, self.sheet() is not None
        for w in (self.b_auto, self.b_fill, self.b_new):
            w.setEnabled(has_doc and bool(doc["designs"]))
        for w in (self.b_rename, self.b_del, self.w_mm, self.fixed, self.l_mm, self.max_mm, self.m_mm, self.g_mm,
                  self.rot, self.b_fit, self.c_snap):
            w.setEnabled(has)
        self.l_mm.setEnabled(has and self.fixed.isChecked())
        self.form.setVisible(has)                        # sin plancha, sus medidas no dirían nada
        self.form_note.setVisible(has)
        self._selection()
        self._later()

    def _commit(self, label: str, key: str | None = None) -> None:
        self.view._changed(label, key)
        self._later()

    def _set(self, **fields) -> None:
        s = self.sheet()
        if self._loading or s is None:
            return
        s.update(DSH.clean(dict(s, **fields)))
        self._commit("Ajustes de la plancha", key=f"sheet-{s['id']}-" + ",".join(fields))
        self._loading = True
        self.l_mm.setEnabled(bool(s["length_mm"]))
        self.max_mm.setEnabled(not s["length_mm"])
        self._loading = False

    # ------------------------------------------------------------------ planchas
    def new_sheet(self) -> dict | None:
        doc = self.view.doc
        if doc is None:
            return None
        s = DM.add_sheet(doc, like=self.sheet(), profile=self.view.prep.profile())
        self.sid = s["id"]
        self._fit_next = True
        self.view._changed("Plancha nueva")
        self.refresh()
        return s

    def rename_sheet(self) -> None:
        s = self.sheet()
        if s is None:
            return
        name, ok = QInputDialog.getText(self, "Renombrar plancha", "Nombre:", text=s["name"])
        if ok and name.strip():
            s["name"] = name.strip()[:80]
            self.view._changed("Renombrar plancha")
            self.refresh()

    def delete_sheet(self) -> None:
        s = self.sheet()
        if s is None or not self.view._ask(f"¿Borrar «{s['name']}»? Los diseños siguen en el trabajo; se puede "
                                           "deshacer."):
            return
        DM.remove_sheet(self.view.doc, s["id"])
        self.sid = None
        self.view._changed("Borrar plancha")
        self.refresh()

    def auto(self, only_missing: bool) -> dict | None:
        doc = self.view.doc
        if doc is None:
            return None
        s = self.sheet() or self.new_sheet()
        cuts = [DM.cut_settings(doc, d, self.view.prep.profile()) for d in doc["designs"]]
        cut = max([c["offset_mm"] for c in cuts if c["on"]], default=0.0)
        res = DSH.auto_layout(doc, s, only_missing=only_missing, cut_mm=cut)
        self._fit_next = True
        self.view._changed("Colocar automáticamente" if not only_missing else "Añadir los que faltan")
        self.refresh()
        never = [k for k in res["left"] if not DSH.fits(s, self.designs()[k])]
        left = sum(n for k, n in res["left"].items() if k not in never)
        if left:
            what = PC.n_of(left, "copia", "copias")
            if s["length_mm"] and self.view._ask(f"No caben {what} en esta plancha de largo fijo. ¿Crear las planchas iguales "
                                                 "que hagan falta y colocarlas allí?"):
                while True:
                    n = DM.add_sheet(doc, like=s)
                    r = DSH.auto_layout(doc, n, only_missing=True, cut_mm=cut)
                    if not r["placed"]:
                        DM.remove_sheet(doc, n["id"])
                        break
                    self.sid = n["id"]
                    if not any(k not in never for k in r["left"]):
                        break
                self.view._changed("Planchas para lo que no cabía")
                self.refresh()
            elif not s["length_mm"]:
                self.view._info(f"No caben {what} en el largo máximo ({coma(s['max_length_mm']):g} mm). Súbelo o crea otra "
                                "plancha.")
        if never:
            self.view._info("Más grandes que la plancha, no se han colocado: " + ", ".join(
                f"«{self.designs()[k]['name']}»" for k in never) + ". Hazlos más pequeños en Diseños o usa un film mayor.")
        return res

    # ------------------------------------------------------------------ elementos
    def add_copy(self, did: str) -> None:
        s = self.sheet() or self.new_sheet()
        if s is None:
            return
        DSH.add_item(s, did, designs=self.designs())
        self._commit("Añadir copia")

    def duplicate(self) -> None:
        s, ids = self.sheet(), self.selected()
        if s and ids:
            new = DSH.duplicate_items(s, ids, self.designs())
            self._keep = [n["id"] for n in new]
            self._commit("Duplicar")

    def copy(self) -> bool:
        s, ids = self.sheet(), self.selected()
        if not s or not ids:
            return False
        self._copied = (self.view.doc["id"], DSH.copy_items(s, ids))
        return True

    def cut(self) -> None:
        if self.copy():
            self.remove()

    def paste(self) -> None:
        """Pega en la plancha a la vista (también lo copiado en otra plancha de este trabajo)."""
        s, (did, items) = self.sheet(), getattr(self, "_copied", ("", []))
        if s and items and self.view.doc["id"] == did:
            new = DSH.paste_items(s, items, self.designs())
            if new:
                self._keep = [n["id"] for n in new]
                self._commit("Pegar")

    def rotate(self) -> None:
        s, ids = self.sheet(), self.selected()
        if s and ids:
            DSH.rotate_items(s, ids, self.designs())
            self._keep = ids
            self._commit("Girar 90°")

    def toggle_lock(self) -> None:
        s, ids = self.sheet(), self.selected()
        if s and ids:
            on = not all(DSH.item(s, i)["locked"] for i in ids)
            DSH.set_locked(s, ids, on)
            self._keep = ids
            self._commit("Candado" if on else "Quitar candado")

    def remove(self) -> None:
        s, ids = self.sheet(), self.selected()
        if s and ids and DSH.remove_items(s, ids):
            self._commit("Quitar de la plancha")

    def align(self, how: str) -> None:
        s, ids = self.sheet(), self.selected()
        if s and ids:
            DSH.align(s, ids, self.designs(), how)
            self._keep = ids
            self._commit("Alinear")

    def distribute(self, axis: str) -> None:
        s, ids = self.sheet(), self.selected()
        if s and len(ids) >= 3:
            DSH.distribute(s, ids, self.designs(), axis)
            self._keep = ids
            self._commit("Repartir")

    def nudge(self, dx: float, dy: float) -> None:
        s, ids = self.sheet(), self.selected()
        if s and ids:
            DSH.move_items(s, ids, dx, dy)
            self._keep = ids
            self._commit("Mover", key=f"nudge-{s['id']}-{','.join(sorted(ids))}")

    def _dragged(self) -> None:
        s = self.sheet()
        if s is None:
            return
        grid = 1.0 if self.c_snap.isChecked() else 0.0
        ids = []
        for g in self.scene.selectedItems():
            if not isinstance(g, ItemGfx):
                continue
            it = DSH.item(s, g.iid)
            if it and not it["locked"]:
                it["x"], it["y"] = DSH.snap(g.pos().x(), grid), DSH.snap(g.pos().y(), grid)
                ids.append(g.iid)
        if ids:
            self._keep = ids
            self._commit("Mover")

    # ------------------------------------------------------------------ miniaturas
    def _thumb_key(self, d: dict) -> str:
        rec = DM.design_asset(self.view.doc, d)
        sig = json.dumps([rec.get("path"), rec.get("mtime"), d.get("size_mm"), d.get("steps")], sort_keys=True)
        return d["id"] + ":" + hashlib.sha1(sig.encode()).hexdigest()[:12]

    def _request(self, d: dict) -> None:
        key = self._thumb_key(d)
        if key in self.thumbs or key in self._pending:
            return
        self._pending.add(key)
        rec, design, dpi, cache = DM.design_asset(self.view.doc, d), copy.deepcopy(d), self.view.prep.dpi(), \
            self.view.prep.cache

        def work():
            try:
                res = DP.prepare(rec, design, dpi, max_side=THUMB, cache=cache)
                a = np.ascontiguousarray(res.img)
                img = QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format_RGBA8888).copy()
                frac = float((a[..., 3] > 8).mean())
            except Exception:  # noqa: BLE001 — sin miniatura se ve la caja
                img, frac = QImage(), 1.0
            self.bridge.thumb.emit(key, img, frac)
        if getattr(self.view, "sync_render", False):
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _thumb_ready(self, key: str, img: QImage, frac: float) -> None:
        self._pending.discard(key)
        self.thumbs[key] = img
        self.opaque[key.split(":", 1)[0]] = frac
        self._later()

    def _pixmap(self, d: dict, rot: int) -> QPixmap | None:
        img = self.thumbs.get(self._thumb_key(d))
        if img is None or img.isNull():
            return None
        if d.get("mirror"):
            img = img.mirrored(True, False)
        turn = (d.get("rotation", 0) + rot) % 360
        if turn:
            img = img.transformed(QTransform().rotate(turn))
        return QPixmap.fromImage(img)

    # ------------------------------------------------------------------ dibujo
    def draw(self) -> None:
        keep = set(getattr(self, "_keep", None) or self.selected())
        self._keep = None
        self.scene.blockSignals(True)
        self.scene.clear()
        self.scene.blockSignals(False)
        s, doc = self.sheet(), self.view.doc
        self._fill_missing()
        if s is None:
            self.info.setText("Crea una plancha con «Colocar automáticamente» o «Nueva»." if doc else "")
            self.problems.setText("")
            self.scene.setSceneRect(QRectF(0, 0, 100, 100))
            return
        designs = self.designs()
        for d in designs.values():
            if d.get("size_mm"):
                self._request(d)
        L = DSH.used_length(s, designs)
        film = QGraphicsRectItem(0, 0, s["width_mm"], L)
        film.setBrush(QBrush(FILM))
        film.setPen(QPen(Qt.NoPen))
        film.setZValue(-2)
        self.scene.addItem(film)
        x0, y0, x1, y1 = DSH.printable(s, L)
        area = QGraphicsRectItem(x0, y0, x1 - x0, y1 - y0)
        pen = QPen(QColor(150, 150, 160), 0, Qt.DashLine)
        pen.setCosmetic(True)
        area.setPen(pen)
        area.setZValue(-1)
        self.scene.addItem(area)
        bad = DSH.conflicts(s, designs)
        bad_ids = set(bad["outside"]) | {a for pair in bad["overlap"] for a in pair}
        rects = DSH.rects(s, designs)
        for it in s["items"]:
            if it["id"] not in rects:
                continue
            g = ItemGfx(it["id"], rects[it["id"]], self._pixmap(designs[it["design"]], it["rot"]), it["locked"])
            g.bad = it["id"] in bad_ids
            g.setToolTip(f"{designs[it['design']]['name']} · {coma(rects[it['id']][2]):g} × {coma(rects[it['id']][3]):g} mm"
                         + (" · con candado" if it["locked"] else ""))
            self.scene.addItem(g)
            if it["id"] in keep:
                g.setSelected(True)
        pad = 20
        self.scene.setSceneRect(QRectF(-pad, -pad, s["width_mm"] + 2 * pad, L + 2 * pad))
        if self._fit_next:
            self.fit()
        m = DSH.metrics(s, designs, {k: v for k, v in self.opaque.items()} if self.opaque else None,
                        price_per_m=self._price())
        txt = (f"{coma(m['width_mm']):g} × {m['length_mm']:.0f} mm · {coma(m['film_m']):.2f} m de film · {PC.n_of(m['items'], 'copia', 'copias')}\n"
               f"Aprovechamiento: {m['efficiency'] * 100:.0f} % con tinta"
               f" ({m['box_efficiency'] * 100:.0f} % por cajas)" if m["opaque_known"] else
               f"{coma(m['width_mm']):g} × {m['length_mm']:.0f} mm · {coma(m['film_m']):.2f} m de film · {PC.n_of(m['items'], 'copia', 'copias')}\n"
               f"Aprovechamiento por cajas: {m['box_efficiency'] * 100:.0f} %")
        txt += f"\nSin tinta: {coma(m['waste_mm2'] / 1e4):.2f} dm²"
        if m["cost"] is not None:
            txt += f" · coste del film ≈ {coma(m['cost']):.2f}"
        self.info.setText(txt)
        probs = []
        if bad["overlap"]:
            probs.append(f"{PC.n_of(len(bad['overlap']), 'pareja se solapa o está', 'parejas se solapan o están')} a menos de {coma(s['gap_mm']):g} mm.")
        if bad["outside"]:
            probs.append(f"{PC.n_of(len(bad['outside']), 'copia se sale', 'copias se salen')} de la zona imprimible.")
        if bad["no_size"]:
            probs.append(f"{PC.n_of(len(bad['no_size']), 'copia es de un diseño sin tamaño y no se ve', 'copias son de diseños sin tamaño y no se ven')}.")
        self.problems.setText("\n".join(probs))
        self.last_metrics = m

    def _price(self) -> float | None:
        return DPF.get(self.view.prep.profile(), "price_per_m") or None

    def _fill_missing(self) -> None:
        self.missing.clear()
        doc = self.view.doc
        if doc is None:
            return
        miss = DSH.missing(doc)
        for d in doc["designs"]:
            n = miss.get(d["id"], 0)
            if not d.get("size_mm"):
                it = QListWidgetItem(f"{d['name']} · sin tamaño (dáselo en Diseños)")
            elif n:
                it = QListWidgetItem(f"{d['name']} · faltan {n} de {d['qty']}")
            else:
                continue
            it.setData(Qt.UserRole, d["id"])
            self.missing.addItem(it)
        if not self.missing.count() and doc["designs"]:
            self.missing.addItem("✓  Todas las copias están colocadas.")

    def fit(self) -> None:
        s = self.sheet()
        if s is None:
            return
        L = DSH.used_length(s, self.designs())
        self.canvas.fitInView(QRectF(-10, -10, s["width_mm"] + 20, min(L, s["width_mm"] * 2.5) + 20),
                              Qt.KeepAspectRatio)
        self._fit_next = False

    def _selection(self) -> None:
        on = bool(self.selected())
        for w in (self.b_dup, self.b_rot, self.b_lock, self.b_align, self.b_remove):
            w.setEnabled(on)
