"""Impresión 3D con el marco nuevo: el visor llega a los bordes de la ventana y lo demás flota encima (Qt).

`Air(vista).set(m)`: `m` = lo que ocupa el marco por cada lado (izquierda, arriba, derecha, abajo); None = apagado, cada cosa en su sitio de siempre.
Flotan la tira de piezas, los ajustes, las herramientas y las cifras de la página, y lo que se está calculando. En una página sin visor (posturas, cortes,
propuestas) esos mismos grupos dejan el centro libre para sus tarjetas."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

import theme as T

GAP = 14


class Air(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.v, self.m = view, None
        self.groups: dict[str, QWidget] = {}
        self.free = (0, 0, 0, 0)                               # lo que tapan entre todos por cada lado
        self.soon = QTimer(self, singleShot=True, interval=0, timeout=self.lay)
        for s in (view.sides.left, view.sides.right):
            s.fold.changed.connect(lambda _on: self.soon.start())
        view.installEventFilter(self)

    @property
    def on(self) -> bool:
        return self.m is not None

    def eventFilter(self, w, e) -> bool:
        if self.on and (e.type() == QEvent.Resize and w is self.v or e.type() == QEvent.LayoutRequest and w is not self.v):
            self.soon.start()
        return False

    # ------------------------------------------------------------ encender y apagar
    def set(self, m) -> None:
        m = None if m is None else tuple(m)
        if m == self.m:
            return
        was, self.m = self.m, m
        if m is None:
            self._down()
        elif was is None:
            self._up()
        self.lay()

    def _group(self, key: str, name: str, margins=(0, 0, 0, 0)) -> QWidget:
        from shell_frame import Group
        g = self.groups[key] = Group(self.v, name)
        if key in ("strip", "props"):
            g.cut = 18
        else:
            g.square = True
        g.setProperty("assistantAvoid", True)
        g.setStyleSheet(self.v.frame.qss)                      # el color del espacio
        QVBoxLayout(g).setContentsMargins(*margins)
        g.layout().setSpacing(0)
        g.installEventFilter(self)
        return g

    def _up(self) -> None:
        v = self.v
        self._group("strip", "Piezas", (5, 5, 5, 6)).layout().addWidget(v.sides.left.holder)
        self._group("props", "Ajustes", (5, 5, 5, 6)).layout().addWidget(v.sides.right.holder)
        tools, low = self._group("tools", "Herramientas"), self._group("low", "Las cifras")
        for p in v.works:
            p.lay.setContentsMargins(0, 0, 0, 0)
            for w, g, side in ((p.tools, tools, 8), (p.low, low, 14)):
                if w is not None:
                    w.layout().setContentsMargins(side, 7, side, 7)
                    g.layout().addWidget(w)
        busy = self._group("busy", "Lo que se está calculando")
        v.layout().removeWidget(v.foot)
        busy.layout().addWidget(v.foot)
        self._bare(True)

    def _down(self) -> None:
        v = self.v
        fr = v.frame
        fr.body.insertWidget(fr.body.indexOf(fr.pages), v.sides.left.holder)
        fr.body.addWidget(v.sides.right.holder)
        for p in v.works:
            p.lay.setContentsMargins(12, 10, 12, 10)
            p.lay.insertWidget(0, p.tools)
            p.tools.layout().setContentsMargins(0, 0, 0, 0)
            p.tools.show()
            if p.low is not None:
                p.low.layout().setContentsMargins(0, 0, 0, 0)
                p.lay.addWidget(p.low)
                p.low.show()
            p.back()
        v.layout().addWidget(v.foot)
        self._bare(False)
        for g in self.groups.values():
            g.removeEventFilter(self)
            g.shade.deleteLater()
            g.deleteLater()
        self.groups = {}
        fr.pages.setContentsMargins(0, 0, 0, 0)
        v.stage.free = None

    def _bare(self, on: bool) -> None:
        """La tira y los ajustes, sin fondo ni recuadros propios: los pone el grupo que flota."""
        p, s = self.v.props, self.v.strip
        p.setStyleSheet("QFrame#wsProps { background: transparent; border: 0; } QFrame#wsCard { background: transparent; border: 0; }" if on else
                        f"QFrame#wsProps {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}")
        s.setStyleSheet("QFrame#wsNavPane { background: transparent; border: 0; }" if on else
                        f"QFrame#wsNavPane {{ background: {T.SURFACE}; border-right: 1px solid {T.LINE}; }}")
        for c in p.pages.values():
            c.lay.setContentsMargins(*((2, 0, 2, 4) if on else (12, 10, 12, 10)))

    # ------------------------------------------------------------ colocar
    def page(self):
        """La página de trabajo que se ve; None en el inicio y en las fichas."""
        w = self.v.frame.pages.currentWidget()
        return w if w in self.v.works else None

    def _tall_strip(self) -> int:
        s = self.v.strip
        n = s.list.count()
        return 60 + (sum(s.list.sizeHintForRow(i) for i in range(n)) + 14 if n else 90)

    def _tall_props(self) -> int:
        p = self.v.props
        p.lay.activate()
        body = p.lay.totalHeightForWidth(p.width() - 20) if p.lay.hasHeightForWidth() else p.lay.totalSizeHint().height()
        return body + p.head.sizeHint().height() + 44

    def lay(self) -> None:
        if not self.on or not self.groups:
            return
        v, page, (l, t, r, b) = self.v, self.page(), self.m
        W, H, g = v.width(), v.height(), self.groups
        left, right, top, low = l, r + 16, t, b
        for key, s, tall in (("strip", v.sides.left, self._tall_strip), ("props", v.sides.right, self._tall_props)):
            on = not s.holder.isHidden() and page is not None
            g[key].setVisible(on)
            if not on:
                continue
            g[key].layout().invalidate()
            w, room = g[key].layout().sizeHint().width(), max(120, H - t - b)
            h = min(room, tall() if s.fold.is_open() else 260)
            g[key].setGeometry(l if key == "strip" else W - r - 16 - w, t, w, h)
            if key == "strip":
                left += w + GAP
            else:
                right += w + GAP
        room = max(200, W - left - right)
        for p in v.works:
            p.tools.setVisible(p is page and p.has_tools())
            if p.low is not None:
                p.low.setVisible(p is page and p.has_low())
        if page is not None:
            page.fit_tools(room)
            page.wrap(room)
            if page.has_low():
                page.fit_low(room - 30)
        for key, on in (("tools", page is not None and page.has_tools()), ("low", page is not None and page.has_low()), ("busy", not v.foot.isHidden())):
            q = g[key]
            q.setVisible(on)
            if not on:
                continue
            q.layout().invalidate()
            q.layout().activate()
            z = q.layout().sizeHint()
            w = min(room, max(z.width(), page.low_wide() if key == "low" else 0))
            h = q.layout().heightForWidth(w) if q.layout().hasHeightForWidth() else z.height()
            x = left + (room - w) // 2
            if key == "tools":
                q.setGeometry(x, t, w, h)
                top += h + 10
            else:
                q.setGeometry(x, H - low - h, w, h)
                low += h + 10
        self.free = (left, top, right, low)
        shown = page is not None and page.on_stage()
        v.frame.pages.setContentsMargins(*((0, 0, 0, 0) if shown else self.free if page is not None else (l, t, r, b)))
        if shown:
            page.float_over(self.free)
            page.fit_stage()
        self.lift()

    def lift(self) -> None:
        for q in self.groups.values():
            if not q.isHidden():
                q.raise_()
        page = self.page()
        if self.on and page is not None:
            page.raise_own()
