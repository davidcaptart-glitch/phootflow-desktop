"""VECTOR · panel «Contornos» de la capa técnica (D-216, pieza 5; maqueta aprobada VTec3).

`ContoursPanel(view)`: el motor es `vector_technical_contours.check`; se rehace solo al cambiar el dibujo o la capa
activa (un momento después, para no hacerlo a cada paso de un arrastre). Una tarjeta por aviso —«Abierto aquí» en
rojo, «Se cruza aquí» y los demás en ámbar— con dónde está, qué pasa, qué hacer e «Ir al punto» (`go_to`: centra el
lienzo ahí, acerca si hace falta y marca el punto un momento con un anillo del color del aviso, `paint_flash`). Sin
avisos: «✓ Cerrado · listo para FORMS» con cada contorno; «Llevar a FORMS» se ve como Próximamente. Lo pone en el
DockHost `vector_hooks.add_panels` («contours»); `show(view)` lo abre (al crear o hacer técnica una capa).
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import theme as T
import vector_technical as VTE
import vector_technical_contours as VCO
from settings_link import tr

COLORS = {"error": T.OPEN_ERR, "warn": T.CROSS_WARN, "ok": T.OK}
FLASH_S = 2.5
NO_LAYER = "Elige una capa técnica para ver sus contornos."
FORMS_SOON = "Llevar a FORMS · Próximamente"
READY = "✓ Cerrado · listo para FORMS"


def _qss() -> str:
    return (f"QWidget#vxContours {{ background: {T.SURFACE}; }}"
            f"QLabel#vcTitle {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 700; }}"
            f"QLabel#vcMuted {{ color: {T.MUTED}; font-size: 11.5px; }}"
            f"QLabel#vcText {{ color: {T.TEXT_SOFT}; font-size: 12px; }}"
            f"QFrame#vcCard {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 10px; }}"
            f"QPushButton#vcGo {{ height: 26px; padding: 0 12px; border-radius: 7px; border: 1px solid {T.EDGE};"
            f" background: {T.SURFACE}; color: {T.TEXT_STRONG}; font-size: 12px; }}"
            f"QPushButton#vcGo:hover {{ border-color: {T.EDGE_HOVER}; }}"
            f"QPushButton#vcSoon {{ height: 30px; padding: 0 12px; border-radius: 8px; border: 1px dashed {T.EDGE};"
            f" background: transparent; color: {T.MUTED}; font-size: 12px; }}")


def _pill(text: str, color: str) -> QLabel:
    lb = QLabel(text)
    c = QColor(color)
    lb.setStyleSheet(f"color: {color}; background: rgba({c.red()},{c.green()},{c.blue()},38); border-radius: 10px;"
                     " padding: 2px 9px; font-size: 11px; font-weight: 600;")
    return lb


def _label(text: str, name: str = "vcText") -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(True)
    return lb


class ContoursPanel(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setObjectName("vxContours")
        self.setStyleSheet(_qss())
        self.setProperty("assistantAvoid", True)      # = assistant_ui.AVOID: la mascota no tapa los avisos
        self.report: VCO.Report | None = None
        self.layer = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self.title = _label(tr("Contornos"), "vcTitle")
        head.addWidget(self.title)
        head.addStretch(1)
        self.count = _pill("", T.MUTED)
        head.addWidget(self.count)
        lay.addLayout(head)
        lay.addWidget(_label(tr(VCO.SUBTITLE), "vcMuted"))
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        lay.addLayout(self.body)
        lay.addStretch(1)
        self.soon = QPushButton(tr(FORMS_SOON))
        self.soon.setObjectName("vcSoon")
        self.soon.setEnabled(False)
        self.soon.setToolTip(tr("FORMS aún no está: este contorno se podrá extruir o girar allí."))
        lay.addWidget(self.soon)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.refresh)
        c = view.canvas
        c._contours_panel = self
        c.docChanged.connect(self.timer.start)
        c.selectionChanged.connect(self.timer.start)
        self.cards: list[QFrame] = []
        self.refresh()

    # ---- contenido
    def _clear(self) -> None:
        while self.body.count():
            it = self.body.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def refresh(self) -> None:
        v = self.view
        self.layer = VCO.active_layer(getattr(v, "doc", None), v.canvas.active_layer)
        self._clear()
        self.cards = []
        if self.layer is None:
            self.report = None
            self._set_count("", T.MUTED)
            self.body.addWidget(_label(tr(NO_LAYER), "vcMuted"))
            return
        self.report = r = VCO.check(v.doc, self.layer)
        sev = "error" if any(i.severity == "error" for i in r.items) else "warn" if r.items else \
            "ok" if r.closed else ""
        self._set_count(tr(r.count_text()), COLORS.get(sev, T.MUTED))
        self.cards = []
        for it in r.items:
            card = self._card(it)
            self.cards.append(card)
            self.body.addWidget(card)
        v.canvas.update()                               # las marcas del lienzo siguen al informe
        if r.closed:
            self.body.addWidget(self._closed(r))
        if r.empty_text():
            self.body.addWidget(_label(tr(r.empty_text()), "vcMuted"))

    def _set_count(self, text: str, color: str) -> None:
        c = QColor(color)
        self.count.setText(text)
        self.count.setVisible(bool(text))
        self.count.setStyleSheet(f"color: {color}; background: rgba({c.red()},{c.green()},{c.blue()},38);"
                                 " border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600;")

    def _card(self, it: VCO.Item) -> QFrame:
        color = COLORS[it.severity]
        f = QFrame()
        f.setObjectName("vcCard")
        f.setStyleSheet(f"QFrame#vcCard {{ border-left: 3px solid {color}; }}")
        g = QVBoxLayout(f)
        g.setContentsMargins(12, 10, 10, 10)
        g.setSpacing(4)
        top = QHBoxLayout()
        t = QLabel(tr(it.title))
        t.setStyleSheet(f"color: {color}; font-size: 12.5px; font-weight: 700;")
        top.addWidget(t)
        top.addStretch(1)
        go = QPushButton(tr("Ir al punto"))
        go.setObjectName("vcGo")
        go.setCursor(Qt.PointingHandCursor)
        go.clicked.connect(lambda _=False, p=it.p, c=color: self.go_to(p, c))
        top.addWidget(go)
        g.addLayout(top)
        g.addWidget(_label(tr(it.where), "vcText"))
        g.addWidget(_label(tr(it.detail), "vcText"))
        g.addWidget(_label(tr(it.hint), "vcMuted"))
        f.go = go
        f.item = it
        return f

    def _closed(self, r: VCO.Report) -> QFrame:
        f = QFrame()
        f.setObjectName("vcCard")
        color = T.OK if r.ok else T.MUTED
        f.setStyleSheet(f"QFrame#vcCard {{ border-left: 3px solid {color}; }}")
        g = QVBoxLayout(f)
        g.setContentsMargins(12, 10, 10, 10)
        g.setSpacing(4)
        if not r.ok:                                       # con avisos, lo cerrado en una línea
            n = len(r.closed)
            g.addWidget(_label(tr(f"{n} contorno{'' if n == 1 else 's'} ya cerrado{'' if n == 1 else 's'}; "
                                  "FORMS los tendrá cuando no quede ningún aviso."), "vcMuted"))
            return f
        t = QLabel(tr(READY))
        t.setStyleSheet(f"color: {color}; font-size: 12.5px; font-weight: 700;")
        g.addWidget(t)
        for c in r.closed:
            row = QHBoxLayout()
            row.addWidget(_label(tr(c.text)), 1)
            go = QPushButton(tr("Ver"))
            go.setObjectName("vcGo")
            go.setToolTip(tr("Centrar el lienzo en este contorno"))
            go.clicked.connect(lambda _=False, p=c.p, col=color: self.go_to(p, col, zoom=False))
            row.addWidget(go)
            g.addLayout(row)
        return f

    def highlight(self, i: int) -> None:
        """Resalta el aviso n.º i (clic en su marca del lienzo): borde grueso de su color y a la vista."""
        if not 0 <= i < len(self.cards):
            return
        for k, card in enumerate(self.cards):
            color = COLORS[card.item.severity]
            wide = 2 if k == i else 0
            card.setStyleSheet(f"QFrame#vcCard {{ border-left: 3px solid {color};"
                               + (f" border: {wide}px solid {color}; border-left-width: 3px;" if wide else "") + " }")
        self.highlighted = i
        w = self
        while w is not None and not hasattr(w, "ensureWidgetVisible"):
            w = w.parentWidget()
        if w is not None:
            w.ensureWidgetVisible(self.cards[i])

    # ---- ir al punto
    def go_to(self, p_mm, color: str = T.TECH, zoom: bool = True) -> None:
        go_to(self.view.canvas, self.layer, p_mm, color, zoom)


def go_to(canvas, layer, p_mm, color: str = T.TECH, zoom: bool = True) -> None:
    """Centra el lienzo en un punto de la capa (mm), acerca para verlo y lo marca un momento."""
    if layer is None:
        return
    wx, wy = VCO.world_point(layer, p_mm)
    z = canvas.zoom
    if zoom:
        # que 12 mm ocupen como poco un tercio del ancho: un hueco de décimas se ve
        need = max(1, canvas.width()) / 3 / (12 * VTE.PX_PER_MM)
        z = min(64.0, max(z, need))
    canvas.zoom = z
    sx, sy = canvas.width() / 2, canvas.height() / 2
    if getattr(canvas, "rotation", 0):
        fx, fy = canvas.to_flat(sx, sy)
        sx, sy = fx, fy
    canvas.pan = [sx - wx * z, sy - wy * z]
    canvas._tech_flash = (layer["id"], tuple(p_mm), color, time.monotonic() + FLASH_S)
    canvas.update()
    if hasattr(canvas, "_view_moved"):
        canvas._view_moved()
    QTimer.singleShot(int(FLASH_S * 1000) + 60, canvas.update)


MARK_PX = 5          # radio de la marca de un aviso, en píxeles de pantalla (igual a cualquier zoom)
HIT_PX = 9


def _markers(canvas):
    """[(punto de pantalla, aviso, índice)] de los avisos del panel; solo con la capa técnica activa o el panel a la
    vista, y solo de la capa que mira el panel."""
    panel = getattr(canvas, "_contours_panel", None)
    if panel is None or panel.report is None or panel.layer is None:
        return []
    active = VTE.active_technical(canvas.doc, canvas.active_layer) is not None
    if not (active or panel.isVisible()):
        return []
    out = []
    for i, it in enumerate(panel.report.items):
        for pt in it.points:                             # una marca en cada sitio (un cruce «en 2 sitios»: dos)
            wx, wy = VCO.world_point(panel.layer, pt)
            out.append((QPointF(*canvas.to_screen(wx, wy)), it, i))
    return out


def paint_markers(canvas, p: QPainter) -> None:
    """Una marca pequeña y fija en cada aviso (rojo abierto, ámbar lo demás): solo en el lienzo, nunca al exportar
    (la pinta `paint_points`, que es de pantalla)."""
    ms = _markers(canvas)
    if not ms:
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    for s, it, _i in ms:
        c = QColor(COLORS[it.severity])
        p.setPen(QPen(QColor(T.BG), 1.5))
        p.setBrush(c)
        if it.kind == "open":
            p.drawEllipse(s, MARK_PX, MARK_PX)
        else:                                            # rombo: se distingue sin color
            from PySide6.QtGui import QPolygonF
            r = MARK_PX + 1
            p.drawPolygon(QPolygonF([QPointF(s.x(), s.y() - r), QPointF(s.x() + r, s.y()),
                                     QPointF(s.x(), s.y() + r), QPointF(s.x() - r, s.y())]))
    p.restore()


def marker_click(canvas, sx: float, sy: float) -> bool:
    """Clic sobre una marca: se abre el panel y se resalta su aviso. True si era una marca."""
    best = None
    for s, it, i in _markers(canvas):
        d = ((s.x() - sx) ** 2 + (s.y() - sy) ** 2) ** 0.5
        if d <= HIT_PX and (best is None or d < best[0]):
            best = (d, i)
    if best is None:
        return False
    panel = canvas._contours_panel
    show(panel.view)
    panel.highlight(best[1])
    return True


def paint_flash(canvas, p: QPainter) -> None:
    """El anillo de «Ir al punto» (lo llama `vector_technical_tools.paint_points`)."""
    fl = getattr(canvas, "_tech_flash", None)
    if not fl:
        return
    lid, pm, color, until = fl
    if time.monotonic() > until:
        canvas._tech_flash = None
        return
    import vector_model as VM
    lay = VM.find(canvas.doc, lid)[0] if canvas.doc is not None else None
    if lay is None:
        return
    wx, wy = VCO.world_point(lay, pm)
    s = QPointF(*canvas.to_screen(wx, wy))
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(Qt.NoBrush)
    for r, w, a in ((16, 2.5, 255), (24, 1.5, 120)):
        c = QColor(color)
        c.setAlpha(a)
        p.setPen(QPen(c, w))
        p.drawEllipse(s, r, r)
    p.restore()


def show(view) -> None:
    """Abre el panel si está cerrado (al crear o hacer técnica una capa)."""
    host = getattr(view, "host", None)
    d = host.docks.get("contours") if host is not None else None
    if d is None or d.isVisible():
        return
    try:
        import vector_layout as VXL
        VXL.toggle_dock(view, "contours")
    except Exception:                                     # noqa: BLE001  (sin la distribución: a la derecha)
        from PySide6.QtCore import Qt as _Qt
        host.addDockWidget(_Qt.RightDockWidgetArea, d)
        d.show()


def toggle(view) -> None:
    host = getattr(view, "host", None)
    if host is None or "contours" not in host.docks:
        return
    try:
        import vector_layout as VXL
        VXL.toggle_dock(view, "contours")
    except Exception:                                     # noqa: BLE001
        d = host.docks["contours"]
        d.setVisible(not d.isVisible())
