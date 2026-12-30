"""VECTOR · recortar, alargar, redondear esquina y partir en el lienzo (D-216, pieza 4).

El motor es `vector_technical_edit` (sin Qt). `RetouchTool` lo usa `vector_technical_tools.TechTools` cuando la
herramienta es una de `TOOLS`. Tres estados en cada una (textos aprobados en VTec2):
- antes: la barra dice qué tocar (`BEFORE`);
- durante: al pasar por encima se ve lo que pasará (en rojo lo que se va, en azul lo que llega, el punto de corte en
  amarillo) y la frase junto al cursor en azul;
- no se puede: la frase en rojo junto al cursor y en la barra, diciendo por qué; el clic no hace nada.
Redondear esquina: el radio se escribe (sin hacer clic) y se queda para la siguiente esquina; primero una línea y
luego la otra. Recortar algo que no se cruza con nada pregunta: el segundo clic en la misma línea la borra.
Cada cambio es un paso de deshacer.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

import theme as T
import vector_technical as VTE
import vector_technical_draw as TD
import vector_technical_edit as TE
from sketch2d import edit as ED

TOOLS = ("tec_trim", "tec_extend", "tec_fillet", "tec_split")
NAMES = {"tec_trim": "Recortar", "tec_extend": "Alargar", "tec_fillet": "Redondear esquina", "tec_split": "Partir"}
BEFORE = {
    "tec_trim": "Recortar: pasa por encima; el trozo que se iría se pinta en rojo.",
    "tec_extend": "Alargar: toca cerca del extremo que quieres alargar.",
    "tec_fillet": "Redondear esquina: toca la primera línea; escribe el radio (6 mm).",
    "tec_split": "Partir: toca la línea donde quieres partirla; el imán ayuda (punto medio, cruce).",
}
PICK_PX = 8


class RetouchTool:
    def __init__(self, host, tool: str):
        self.host = host                 # TechTools
        self.tool = tool
        self.pv: TE.Preview | None = None
        self.cursor_mm = None
        self.first = None                # redondear: (eid, punto) de la primera línea
        self.radius = ""                 # redondear: lo escrito (se queda para la siguiente esquina)
        self.confirm = None              # recortar entera: el id que se borra con el segundo clic
        self._model = None

    # ---- estado
    @property
    def canvas(self):
        return self.host.canvas

    def invalidate(self):
        self._model = None

    def model(self):
        lay = self.host.layer()
        if lay is None:
            return None
        if self._model is None or self._model.layer is not lay:
            self._model = TE.Model.read(self.canvas.doc, lay)
        return self._model

    def hint(self) -> str:
        if self.tool == "tec_fillet":
            r = TD.evaluate(self.radius)
            base = ("Toca la segunda línea: se ve el arco." if self.first else BEFORE[self.tool])
            return base + (f" · Radio: {TD.fmt(r)}" if r else " · Escribe el radio")
        return BEFORE[self.tool]

    def _radius_mm(self):
        return self.canvas.zoom * VTE.PX_PER_MM

    # ---- lo que pasaría aquí
    def _preview(self, p, ctrl=False):
        m = self.model()
        if m is None:
            return None
        r = PICK_PX / self._radius_mm()
        hit = TE.pick(m, p, r)
        t = self.tool
        if t == "tec_split":
            q = p
            if not ctrl:
                q = self.host._snap_mm(p)
            hit = TE.pick(m, q, r) or hit
            if hit is None:
                return None
            return TE.split_preview(m, hit[0], q)
        if hit is None:
            return None
        eid = hit[0]
        if t == "tec_trim":
            return TE.trim_preview(m, eid, p)
        if t == "tec_extend":
            return TE.extend_preview(m, eid, p)
        if t == "tec_fillet":
            if self.first is None:
                return TE.Preview(True, self.hint(), show=[("pick", eid)])
            return TE.fillet_preview(m, self.first[0], eid, TD.evaluate(self.radius), self.first[1], p)
        return None

    # ---- eventos
    def move(self, p, ctrl=False):
        self.cursor_mm = p
        try:
            self.pv = self._preview(p, ctrl)
        except ED.EditError as e:
            self.pv = TE.Preview(False, str(e))
        self.canvas.message.emit(self.pv.text if self.pv is not None else self.hint())
        self.canvas.update()

    def press(self, p, ctrl=False):
        self.move(p, ctrl)
        pv = self.pv
        if pv is None:
            return
        if not pv.ok:
            return                                   # el porqué ya está en la barra y junto al cursor
        if self.tool == "tec_fillet" and self.first is None:
            m = self.model()
            hit = TE.pick(m, p, PICK_PX / self._radius_mm())
            self.first = (hit[0], p)
            self.move(p)
            return
        if pv.extra.get("whole"):
            eid = pv.report["removed"][0] if pv.report and pv.report["removed"] else None
            if self.confirm != eid:
                self.confirm = eid
                return                               # primera vez: solo pregunta
        self._apply(pv)

    def _apply(self, pv):
        lay, m = self.host.layer(), self.model()
        try:
            self.canvas.do(NAMES[self.tool], lambda tx: TE.apply(tx, self.canvas.doc, lay, m, pv))
        except ED.EditError as e:
            self.canvas.message.emit(str(e))
            return
        self.first, self.confirm, self.pv = None, None, None
        self.invalidate()
        self.host.invalidate()
        done = {"tec_trim": "Recortado: lo que queda sigue unido.", "tec_extend": "Alargado.",
                "tec_fillet": "Esquina redondeada.", "tec_split": "Partido: las dos partes recuerdan de dónde "
                                                                 "vienen."}[self.tool]
        self.canvas.message.emit(done + " Ctrl+Z lo deshace.")
        self.canvas.update()

    def wants_key(self, e) -> bool:
        k, t = e.key(), e.text()
        if k == Qt.Key_Escape:
            return bool(self.first or self.confirm)
        if self.tool == "tec_fillet":
            return k in (Qt.Key_Backspace, Qt.Key_Return, Qt.Key_Enter) or (bool(t) and t in "0123456789.,+-*/()")
        return False

    def key(self, e) -> bool:
        k, t = e.key(), e.text()
        if k == Qt.Key_Escape and (self.first or self.confirm):
            self.first, self.confirm = None, None
            self.canvas.message.emit(self.hint())
            self.canvas.update()
            return True
        if self.tool != "tec_fillet":
            return False
        if k == Qt.Key_Backspace:
            self.radius = self.radius[:-1]
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            if self.pv is not None and self.pv.ok and self.first is not None:
                self._apply(self.pv)
            return True
        elif t and t in "0123456789.,+-*/()" and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            self.radius += t
        else:
            return False
        if self.cursor_mm is not None:
            self.move(self.cursor_mm)
        self.canvas.message.emit(self.hint() if TD.evaluate(self.radius) is not None or not self.radius
                                 else f"«{self.radius}» no es un número ni una cuenta (por ejemplo 12/2).")
        self.canvas.update()
        return True

    # ---- pintar
    def paint(self, p: QPainter) -> None:
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        m = self.model()
        if self.first is not None and m is not None and self.first[0] in m.nodes:
            self._stroke(p, TE._span(m.sk, self.first[0], *self._dom(m, self.first[0])), QColor(T.SNAP), 3.0)
        pv = self.pv
        if pv is not None:
            for kind, data in pv.show:
                if kind == "remove":
                    self._stroke(p, data, QColor(T.OPEN_ERR), 3.0)
                elif kind == "add":
                    self._stroke(p, data, QColor(VTE.paper_ink(self.canvas.doc)), 2.5, dash=True)
                elif kind == "pick" and m is not None and data in m.nodes:
                    self._stroke(p, TE._span(m.sk, data, *self._dom(m, data)), QColor(VTE.paper_ink(self.canvas.doc)), 3.0)
                elif kind == "mark":
                    s = self.host._scr(data)
                    p.setPen(QPen(QColor(T.BG), 1.5))
                    p.setBrush(QColor(T.SNAP))
                    p.drawEllipse(s, 5, 5)
            if self.cursor_mm is not None and pv.text:
                self._label(p, self.host._scr(self.cursor_mm), pv.text, pv.ok)
        p.restore()

    @staticmethod
    def _dom(m, eid):
        from sketch2d import geom as GE
        from sketch2d import model as SM
        cv = GE.curve(m.sk, SM.get(m.sk, eid))
        return cv.t0, cv.t1

    def _stroke(self, p, pts, color, width, dash=False):
        if not pts:
            return
        path = QPainterPath()
        path.moveTo(self.host._scr(pts[0]))
        for q in pts[1:]:
            path.lineTo(self.host._scr(q))
        pen = QPen(color, width)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        if dash:
            pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def _label(self, p, s: QPointF, text: str, ok: bool) -> None:
        f = QFont(p.font())
        f.setPointSizeF(8.5)
        p.setFont(f)
        fm = p.fontMetrics()
        w = min(fm.horizontalAdvance(text) + 18, 460)
        lines = max(1, -(-fm.horizontalAdvance(text) // (w - 18)))
        h = 8 + fm.height() * lines
        c = self.canvas
        x, y = min(s.x() + 16, c.width() - w - 8), min(s.y() + 18, c.height() - h - 8)
        r = QRectF(x, y, w, h)
        color = QColor(T.TECH if ok else T.OPEN_ERR)
        p.setPen(QPen(color, 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor(T.TEXT) if ok else color)
        p.drawText(r.adjusted(9, 4, -9, -4), Qt.TextWordWrap | Qt.AlignVCenter, text)
