"""VECTOR · panel «Contornos» de la capa técnica (D-216, pieza 5; maqueta aprobada VTec3).

`ContoursPanel(view)`: el motor es `vector_technical_contours.check`; se rehace solo al cambiar el dibujo o la capa
activa (un momento después, para no hacerlo a cada paso de un arrastre). Una tarjeta por aviso —«Abierto aquí» en
rojo, «Se cruza aquí» y los demás en ámbar— con dónde está, qué pasa, qué hacer e «Ir al punto» (`go_to`: centra el
lienzo ahí, acerca si hace falta y marca el punto un momento con un anillo del color del aviso, `paint_flash`). Sin
avisos: «✓ Cerrado · listo para FORMS» con cada contorno, y «Llevar a FORMS» (`to_forms`): la capa entera, como croquis
exacto y enlazado, por la puerta del Shell y con vuelta aquí; mientras no se pueda, apagado y diciendo por qué. Lo pone en el
DockHost `vector_hooks.add_panels` («contours»); `show(view)` lo abre (al crear o hacer técnica una capa).
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import theme as T
import vector_technical as VTE
import vector_technical_contours as VCO
from settings_link import tr

COLORS = {"error": T.OPEN_ERR, "warn": T.CROSS_WARN, "ok": T.OK}
FLASH_S = 2.5
NO_LAYER = "Elige una capa técnica para ver sus contornos."
TO_FORMS = "Llevar a FORMS"
READY = "✓ Cerrado · listo para FORMS"


MAX_CARDS = 40                    # avisos que se enseñan de una vez


class _Check(QThread):
    """La comprobación de una capa con miles de objetos, fuera de la ventana."""
    ready = Signal(object, object)                 # clave, informe (None = no se pudo: el dibujo cambiaba)

    def __init__(self, key, doc, layer):
        super().__init__()
        self.key, self.doc, self.layer = key, doc, layer

    def run(self):
        import vector_big as VBG
        try:
            with VBG.fair():
                r = VCO.check(self.doc, self.layer)
        except Exception:                              # noqa: BLE001  (se estaba editando a la vez: se mira otra vez)
            r = None
        self.ready.emit(self.key, r)


def _qss() -> str:
    return (f"QWidget#vxContours {{ background: {T.SURFACE}; }}"
            f"QLabel#vcTitle {{ color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 700; }}"
            f"QLabel#vcMuted {{ color: {T.MUTED}; font-size: 13px; }}"
            f"QLabel#vcText {{ color: {T.TEXT_SOFT}; font-size: 13px; }}"
            f"QFrame#vcCard {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 10px; }}"
            f"QPushButton#vcGo {{ height: 26px; padding: 0 12px; border-radius: 7px; border: 1px solid {T.EDGE};"
            f" background: {T.SURFACE}; color: {T.TEXT_STRONG}; font-size: 13px; }}"
            f"QPushButton#vcGo:hover {{ border-color: {T.EDGE_HOVER}; }}"
            f"QPushButton#vcForms {{ height: 30px; padding: 0 12px; border-radius: 8px; border: 1px solid {T.OK};"
            f" background: {T.SURFACE}; color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 600; }}"
            f"QPushButton#vcForms:hover {{ background: {T.CHROME}; }}"
            f"QPushButton#vcForms:disabled {{ border: 1px dashed {T.EDGE}; background: transparent; color: {T.MUTED}; font-weight: 400; }}")


def _pill(text: str, color: str) -> QLabel:
    lb = QLabel(text)
    c = QColor(color)
    lb.setStyleSheet(f"color: {color}; background: rgba({c.red()},{c.green()},{c.blue()},38); border-radius: 10px;"
                     " padding: 2px 9px; font-size: 12px; font-weight: 600;")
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
        self.forms = QPushButton(tr(TO_FORMS))
        self.forms.setObjectName("vcForms")
        self.forms.setToolTip(tr("Abre una pieza nueva con este croquis, en mm y enlazado, para empujarlo o girarlo"))
        self.forms.clicked.connect(lambda: to_forms(view))
        lay.addWidget(self.forms)
        self.why = _label("", "vcMuted")                  # por qué está apagado
        lay.addWidget(self.why)
        lay.addStretch(1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.refresh)
        c = view.canvas
        c._contours_panel = self
        c.docChanged.connect(self.timer.start)
        c.selectionChanged.connect(self.timer.start)
        self.cards: list[QFrame] = []
        self.limit = MAX_CARDS
        self._work: _Check | None = None               # la comprobación en marcha y la última acabada: (clave, informe)
        self._last = (None, None)
        self.refresh()

    # ---- contenido
    def _clear(self) -> None:
        while self.body.count():
            it = self.body.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.deleteLater()

    def refresh(self) -> None:
        self._refresh()
        why = why_not(self.layer, self.report)
        self.forms.setEnabled(not why)
        self.why.setText(tr(why))
        self.why.setVisible(bool(why))

    def _refresh(self) -> None:
        v = self.view
        self.layer = VCO.active_layer(getattr(v, "doc", None), v.canvas.active_layer)
        self._clear()
        self.cards = []
        if self.layer is None:
            self.report = None
            self._set_count("", T.MUTED)
            self.body.addWidget(_label(tr(NO_LAYER), "vcMuted"))
            return
        if v.canvas.is_big():
            r = self._later()
            if r is None:
                self.report = None
                self._set_count("", T.MUTED)
                self.body.addWidget(_label(tr("Mirando los contornos…"), "vcMuted"))
                return
        else:
            r = VCO.check(v.doc, self.layer)
        self.report = r
        sev = "error" if any(i.severity == "error" for i in r.items) else "warn" if r.items else \
            "ok" if r.closed else ""
        self._set_count(tr(r.count_text()), COLORS.get(sev, T.MUTED))
        self.cards = []
        for it in r.items[:self.limit]:
            card = self._card(it)
            self.cards.append(card)
            self.body.addWidget(card)
        left = len(r.items) - len(self.cards)
        if left:
            more = QPushButton(tr(f"Ver {min(left, MAX_CARDS)} más · faltan {left}"))
            more.setObjectName("vcGo")
            more.clicked.connect(self._more)
            self.body.addWidget(more)
        v.canvas.update()                               # las marcas del lienzo siguen al informe
        if r.closed:
            self.body.addWidget(self._closed(r))
        if r.empty_text():
            self.body.addWidget(_label(tr(r.empty_text()), "vcMuted"))

    def _more(self) -> None:
        self.limit += MAX_CARDS
        self.refresh()

    def _later(self) -> VCO.Report | None:
        """El informe de un dibujo enorme: el que ya hay, o None y se pide en un hilo (al llegar se rehace el panel)."""
        c = self.view.canvas
        key = (id(self.view.doc), c._doc_rev, self.layer["id"])
        if self._last[0] == key:
            return self._last[1]
        if self._work is None:
            self.limit = MAX_CARDS
            self._work = w = _Check(key, self.view.doc, self.layer)
            w.ready.connect(self._ready)
            w.finished.connect(w.deleteLater)
            w.start(QThread.LowPriority)
        return None

    def _ready(self, key, r) -> None:
        self._work = None
        if r is not None:
            self._last = (key, r)
        self.timer.start()                             # si mientras tanto ha cambiado, pide otra

    def _set_count(self, text: str, color: str) -> None:
        c = QColor(color)
        self.count.setText(text)
        self.count.setVisible(bool(text))
        self.count.setStyleSheet(f"color: {color}; background: rgba({c.red()},{c.green()},{c.blue()},38);"
                                 " border-radius: 10px; padding: 2px 9px; font-size: 12px; font-weight: 600;")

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
        t.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 700;")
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
        t.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 700;")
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
        if self.report is not None and len(self.cards) <= i < len(self.report.items):
            self.limit = i + 1
            self.refresh()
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


def why_not(layer, report) -> str:
    """Por qué una capa no puede ir a FORMS todavía, o «»."""
    if layer is None:
        return "Hace falta una capa técnica con un contorno cerrado."
    if report is None or report.ok:
        return "" if report else NO_LAYER
    if report.items:
        n, first = len(report.items), report.items[0]
        return f"No se puede llevar aún: {first.title[0].lower()}{first.title[1:]}, {first.where[0].lower()}{first.where[1:].rstrip('.')}" \
            + (f", y {n - 1} aviso{'' if n == 2 else 's'} más." if n > 1 else ".")
    return "No se puede llevar aún: no hay ningún contorno cerrado."


def to_forms(view) -> bool:
    """La capa técnica activa, a FORMS: guarda el dibujo (FORMS lo lee y se queda enlazado a él) y lo abre allí, con vuelta aquí."""
    import os

    import shell_open as SO
    import vector_hooks as VHK
    layer = VCO.active_layer(getattr(view, "doc", None), view.canvas.active_layer)
    why = why_not(layer, VCO.check(view.doc, layer) if layer is not None else None)
    shell = view.window()
    if not why and not hasattr(shell, "switch"):
        why = "Esto solo funciona dentro de PhootFlow."
    if not why:
        view.save()
        if not view.path or not os.path.isfile(view.path):
            why = "Guarda antes el dibujo con «Guardar como…»."
    if why:
        VHK._info(view, tr(TO_FORMS), tr(why))
        return False
    name = view.doc.get("name") or tr("Sin título")

    def back(_use: bool) -> None:
        shell.switch("vector")
    back.band = {"env": "vector", "title": name, "note": "Viene de VECTOR y sigue enlazado: si cambias allí el dibujo, vuelve a llevarlo", "back": "Volver a VECTOR", "one": True}
    ok = SO.open_in(shell, "forms", view.path, "vector", back, init={"layer": layer["id"], "name": view.doc.get("name") or ""})
    if ok:
        shell.forms.ui.trip.look()                        # el viaje se apunta después de abrir: puede haberse mirado antes
    return ok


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
    """Lo de `_all_markers`, guardado mientras no cambien el informe ni la vista."""
    panel = getattr(canvas, "_contours_panel", None)
    if panel is None or panel.report is None or panel.layer is None:
        return []
    active = VTE.active_technical(canvas.doc, canvas.active_layer) is not None
    if not (active or panel.isVisible()):
        return []
    key = (id(panel.report), panel.layer["id"], canvas._doc_rev, tuple(canvas.view()), canvas.width(), canvas.height())
    if getattr(canvas, "_marks", (None,))[0] != key:
        canvas._marks = (key, _all_markers(canvas))
    return canvas._marks[1]


def _all_markers(canvas):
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
    w, h = canvas.width() + 20, canvas.height() + 20
    ms = [m for m in _markers(canvas) if -20 < m[0].x() < w and -20 < m[0].y() < h]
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
