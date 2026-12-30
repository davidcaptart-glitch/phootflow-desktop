"""VECTOR · herramientas de la capa técnica en el lienzo (D-216, pieza 3): línea, círculo, arco, elipse, curva libre
y punto, con imán que dice a qué se pega y medida escrita.

El motor (sin Qt) es `vector_technical_draw`; aquí solo el lienzo:
- `TechTools(canvas)`: el lienzo le pasa pulsar, mover, doble clic y teclas cuando la herramienta es técnica
  (`is_tech_tool`), y le pide pintar lo suyo encima de todo (`paint`).
- Imán: junto al cursor, la marca (`icons.pixmap("snap_<tipo>")` en `theme.SNAP`) y su nombre en una píldora
  amarilla; Ctrl al mover = sin imán. Solo se pega a lo de la capa técnica activa.
- Medida: cuadro flotante junto al cursor con las casillas de la herramienta (Largo / Ángulo…); se escribe sin
  hacer clic, Tab pasa a la siguiente, Intro acepta, Esc suelta. Admite cuentas («120/4»). Lo que no es una cuenta
  se dice en rojo y no se acepta. Con el dedo, el cuadro va abajo con un teclado de números (`Keypad`).
- Q = construcción (líneas de apoyo, discontinuas, que no cuentan para FORMS).
- Cada entidad terminada es un paso de deshacer; la línea encadena (cada tramo, un paso).
"""
from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

import icons as I
import theme as T
import vector_technical as VTE
import vector_technical_draw as TD

SNAP_PX = 10                  # radio del imán, en píxeles de pantalla
NOT_TECH = ("Las herramientas técnicas dibujan en una capa técnica: elige una en Capas o crea «＋ Capa técnica».")


def is_tech_tool(tool: str) -> bool:
    import vector_technical_retouch as VTR
    return tool in TD.TOOLS or tool in VTR.TOOLS


def _is_touch(e) -> bool:
    try:
        from PySide6.QtGui import QInputDevice
        return e.device().type() == QInputDevice.DeviceType.TouchScreen
    except Exception:
        return False


class Keypad(QWidget):
    """Teclado de números para escribir la medida con el dedo (abajo del lienzo)."""

    KEYS = ["7", "8", "9", "/", "4", "5", "6", "*", "1", "2", "3", "-", "0", ",", "⌫", "+", "Tab", "Esc", "OK"]

    def __init__(self, tools: "TechTools"):
        super().__init__(tools.canvas)
        self.tools = tools
        self.setObjectName("techKeypad")
        self.setStyleSheet(f"QWidget#techKeypad {{ background: {T.SURFACE}; border: 1px solid {T.TECH};"
                           f" border-radius: 10px; }} QPushButton {{ min-width: 44px; min-height: 44px;"
                           f" font-size: 16px; }}")
        g = QGridLayout(self)
        g.setContentsMargins(8, 8, 8, 8)
        g.setSpacing(6)
        for i, k in enumerate(self.KEYS):
            b = QPushButton(k, self)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, k=k: self.tools.keypad(k))
            g.addWidget(b, i // 4, i % 4, 1, 2 if k == "OK" else 1)
        self.hide()

    def place(self) -> None:
        self.adjustSize()
        c = self.tools.canvas
        self.move((c.width() - self.width()) // 2, c.height() - self.height() - 56)
        self.raise_()


class TechTools:
    def __init__(self, canvas):
        self.canvas = canvas
        self.draft: TD.Draft | None = None
        self.edit = None              # recortar, alargar, redondear o partir (vector_technical_retouch)
        self.construction = False
        self.snap_name = ""
        self.snap_kind = ""
        self.snap_mm = None
        self.no_snap = False
        self.touch = False
        self._sk = None               # croquis de la capa (caché hasta que cambie el documento)
        self.keypad_w: Keypad | None = None
        canvas.docChanged.connect(self.invalidate)

    # ------------------------------------------------------------------ estado
    def invalidate(self, *_):
        self._sk = None
        if getattr(self, "edit", None) is not None:
            self.edit.invalidate()

    def layer(self):
        return self.canvas.tech_layer()

    def sketch(self):
        lay = self.layer()
        if lay is None:
            return None
        if self._sk is None or self._sk[0] != lay["id"]:
            self._sk = (lay["id"], TD.layer_sketch(self.canvas.doc, lay))
        return self._sk[1]

    def set_tool(self, tool: str) -> None:
        """Al cambiar de herramienta: lo que estaba a medias se suelta."""
        import vector_technical_retouch as VTR
        self.draft = TD.Draft(tool, self.construction) if tool in TD.TOOLS else None
        self.edit = VTR.RetouchTool(self, tool) if tool in VTR.TOOLS else None
        self.snap_name = ""
        self._show_keypad(False)
        if self.draft is not None or self.edit is not None:
            self.canvas.message.emit(self.hint())

    def hint(self) -> str:
        if getattr(self, "edit", None) is not None:
            return self.edit.hint()
        d = self.draft
        if d is None:
            return ""
        extra = " · Q: construcción" + (" (activada)" if self.construction else "")
        return d.prompt() + extra

    def toggle_construction(self) -> bool:
        self.construction = not self.construction
        if self.draft is not None:
            self.draft.construction = self.construction
        self.canvas.message.emit("Construcción " + ("activada: líneas de apoyo, discontinuas, que no cuentan "
                                                    "para FORMS." if self.construction else "desactivada."))
        self.canvas.update()
        return self.construction

    # ------------------------------------------------------------------ mm ↔ pantalla
    def _mm(self, wx, wy):
        return TD.world_to_mm(self.layer(), wx, wy)

    def _scr(self, p_mm):
        wx, wy = TD.mm_to_world(self.layer(), *p_mm)
        return QPointF(*self.canvas.to_screen(wx, wy))

    def _snap_mm(self, p):
        """Imán para un punto ya en mm (partir: punto medio, cruce…)."""
        sk = self.sketch()
        if not sk or not sk["entities"]:
            return p
        q, name, s = TD.snap_at(sk, p, SNAP_PX / (self.canvas.zoom * VTE.PX_PER_MM))
        self.snap_name, self.snap_kind, self.snap_mm = (name, s.kind, tuple(q)) if s else ("", "", None)
        return tuple(q)

    def _snap(self, wx, wy, ctrl: bool):
        p = self._mm(wx, wy)
        self.snap_name, self.snap_kind, self.snap_mm = "", "", None
        if ctrl:
            return p
        sk = self.sketch()
        if not sk or not sk["entities"]:
            return p
        r = SNAP_PX / (self.canvas.zoom * VTE.PX_PER_MM)
        q, name, s = TD.snap_at(sk, p, r, self.draft.ref() if self.draft else None)
        if s is not None:
            self.snap_name, self.snap_kind, self.snap_mm = name, s.kind, tuple(q)
        return tuple(q)

    # ------------------------------------------------------------------ eventos del lienzo
    def press(self, e, wx, wy) -> None:
        if self.layer() is None:
            self.canvas.message.emit(NOT_TECH)
            return
        if self.draft is None and getattr(self, "edit", None) is None:
            self.set_tool(self.canvas.tool)
        if self.edit is not None:
            self.edit.press(self._mm(wx, wy), bool(e.modifiers() & Qt.ControlModifier))
            return
        self.touch = _is_touch(e)
        p = self._snap(wx, wy, bool(e.modifiers() & Qt.ControlModifier))
        self.draft.move(p)
        if not self._fields_ok():
            return
        self._add(self.draft.click(p))
        self._show_keypad(self.touch and self.draft.busy)

    def move(self, e, wx, wy) -> None:
        if self.layer() is None:
            return
        if getattr(self, "edit", None) is not None:
            self.snap_name, self.snap_mm = "", None
            self.edit.move(self._mm(wx, wy), bool(e.modifiers() & Qt.ControlModifier))
            return
        if self.draft is None:
            return
        self.draft.move(self._snap(wx, wy, bool(e.modifiers() & Qt.ControlModifier)))
        self.canvas.update()

    def double(self) -> None:
        if self.draft is not None and self.draft.tool == "tec_spline":
            self._add(self.draft.finish())

    def wants_key(self, e) -> bool:
        """La tecla es de la medida (para ganar a los atajos de la ventana)."""
        if getattr(self, "edit", None) is not None:
            return self.layer() is not None and self.edit.wants_key(e)
        if self.draft is None or self.layer() is None or e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            return False
        k = e.key()
        if k in (Qt.Key_Tab, Qt.Key_Return, Qt.Key_Enter):
            return True
        if k in (Qt.Key_Escape, Qt.Key_Backspace):
            return self.draft.busy
        t = e.text()
        return bool(t) and t in "0123456789.,+-*/()" and bool(self.draft.field_specs())

    def key(self, e) -> bool:
        """True si la tecla es suya (el lienzo no sigue con ella)."""
        if getattr(self, "edit", None) is not None:
            return self.layer() is not None and self.edit.key(e)
        d = self.draft
        if d is None or self.layer() is None:
            return False
        k, txt = e.key(), e.text()
        if k == Qt.Key_Q and not e.modifiers():
            self.toggle_construction()
            return True
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.accept()
            return True
        if k == Qt.Key_Escape:
            if d.busy:
                d.cancel()
                self.snap_name = ""
                self._show_keypad(False)
                self.canvas.message.emit(self.hint())
                self.canvas.update()
                return True
            return False
        if k == Qt.Key_Tab:
            d.next_field()
            self.canvas.update()
            return True
        if k == Qt.Key_Backspace and any(d.fields):
            d.backspace()
            self.canvas.update()
            return True
        if txt and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)) and d.type_char(txt):
            self.canvas.update()
            return True
        return False

    def keypad(self, k: str) -> None:
        d = self.draft
        if d is None:
            return
        if k == "OK":
            self.accept()
        elif k == "Esc":
            d.cancel()
            self._show_keypad(False)
        elif k == "Tab":
            d.next_field()
        elif k == "⌫":
            d.backspace()
        else:
            d.type_char(k)
        self.canvas.update()

    def accept(self) -> None:
        """Intro: lo escrito; en la curva libre (sin nada escrito), acabarla."""
        d = self.draft
        if d is None:
            return
        if d.tool == "tec_spline" or (not any(d.fields) and d.tool == "tec_line"):
            self._add(d.finish())
            return
        if not self._fields_ok():
            return
        if any(d.fields) or d.tool == "tec_point":
            self._add(d.click())

    def _fields_ok(self) -> bool:
        d = self.draft
        bad = [name for (name, _u), txt in zip(d.field_specs(), d.fields) if txt and TD.evaluate(txt) is None]
        if bad:
            self.canvas.message.emit(f"«{bad[0]}» no es un número ni una cuenta (por ejemplo 120/4).")
            return False
        return True

    def _add(self, ents: list[dict]) -> None:
        if ents:
            lay = self.layer()
            label = TD.describe(ents[-1])
            self.canvas.do(TD.NAMES[self.draft.tool], lambda tx: TD.add_entities(tx, self.canvas.doc, lay, ents))
            self.invalidate()
            self.canvas.message.emit(label + ". Ctrl+Z lo deshace.")
        elif self.draft is not None:
            self.canvas.message.emit(self.hint())
        self.canvas.update()

    def _show_keypad(self, on: bool) -> None:
        if on and self.keypad_w is None:
            self.keypad_w = Keypad(self)
        if self.keypad_w is not None:
            self.keypad_w.setVisible(on and bool(self.draft and self.draft.field_specs()))
            if on:
                self.keypad_w.place()

    # ------------------------------------------------------------------ pintar
    def paint(self, p: QPainter) -> None:
        if getattr(self, "edit", None) is not None and self.layer() is not None:
            self.edit.paint(p)
            if self.snap_mm is not None:
                self._paint_snap(p, self._scr(self.snap_mm))
            return
        d = self.draft
        if d is None or self.layer() is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        blue = QColor(VTE.paper_ink(self.canvas.doc))
        for e in d.preview():
            pen = QPen(blue, 1.5)
            pen.setCosmetic(True)
            if e.get("construction") or self.construction:
                pen.setDashPattern([5, 4])
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(self._screen_path(e))
        for q in d.pts:
            s = self._scr(q)
            p.setPen(QPen(blue, 1.5))
            p.setBrush(QColor(T.SURFACE))
            p.drawEllipse(s, 3.5, 3.5)
        if self.snap_mm is not None:
            self._paint_snap(p, self._scr(self.snap_mm))
        self._paint_measure(p)
        p.restore()

    def _screen_path(self, e) -> QPainterPath:
        path = QPainterPath()
        t = e["type"]
        if t == "line":
            path.moveTo(self._scr(e["a"]))
            path.lineTo(self._scr(e["b"]))
            return path
        if t == "circle":
            pts = [(e["c"][0] + e["r"] * math.cos(a), e["c"][1] + e["r"] * math.sin(a))
                   for a in [i * math.tau / 96 for i in range(97)]]
        elif t == "arc":
            n = max(8, int(abs(e["sweep"]) / math.tau * 96))
            pts = [(e["c"][0] + e["r"] * math.cos(e["a0"] + e["sweep"] * i / n),
                    e["c"][1] + e["r"] * math.sin(e["a0"] + e["sweep"] * i / n)) for i in range(n + 1)]
        elif t == "ellipse":
            A = e["A"]
            pts = [(e["c"][0] + A[0] * math.cos(a) + A[2] * math.sin(a), e["c"][1] + A[1] * math.cos(a)
                    + A[3] * math.sin(a)) for a in [i * math.tau / 96 for i in range(97)]]
        elif t == "bspline":
            pts = _sample_bspline(e, 120)
        else:
            return path
        path.moveTo(self._scr(pts[0]))
        for q in pts[1:]:
            path.lineTo(self._scr(q))
        return path

    def _paint_snap(self, p: QPainter, s: QPointF) -> None:
        pm = I.pixmap("snap_" + self.snap_kind, 18, T.SNAP)
        if not pm.isNull():
            p.drawPixmap(QPointF(s.x() - 9, s.y() - 9), pm)
        else:
            p.setPen(QPen(QColor(T.SNAP), 1.5))
            p.drawRect(QRectF(s.x() - 5, s.y() - 5, 10, 10))
        f = QFont(p.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(self.snap_name) + 16
        r = QRectF(s.x() + 12, s.y() - 30, w, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SNAP))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(QColor(T.BG))
        p.drawText(r, Qt.AlignCenter, self.snap_name)

    def measure_rows(self) -> list[tuple[str, str, bool, bool]]:
        """(nombre, texto, activa, válida) de cada casilla; vacía = lo que da el ratón, en gris."""
        d = self.draft
        rows = []
        live = d.measure()
        for i, (name, unit) in enumerate(d.field_specs()):
            txt = d.fields[i]
            ok = not txt or TD.evaluate(txt) is not None
            rows.append((name, (txt + " " + unit) if txt else "", i == d.active, ok))
        if live:
            rows.append(("", live, False, True))
        return rows

    def _paint_measure(self, p: QPainter) -> None:
        d = self.draft
        if not d.busy and d.tool != "tec_point":
            return
        rows = self.measure_rows()
        if not rows:
            return
        f = QFont(p.font())
        f.setPointSizeF(9)
        p.setFont(f)
        fm = p.fontMetrics()
        w = max(fm.horizontalAdvance(f"{n}  {t or '—'}") for n, t, _a, _o in rows) + 28
        h = 22 * len(rows) + 8
        c = self.canvas
        if self.touch:
            x, y = (c.width() - w) / 2, c.height() - h - 280
        else:
            cur = d.cursor
            s = self._scr(cur) if cur is not None else QPointF(c.width() / 2, c.height() / 2)
            x, y = min(s.x() + 18, c.width() - w - 8), min(s.y() + 18, c.height() - h - 8)
        box = QRectF(x, y, w, h)
        p.setPen(QPen(QColor(T.TECH), 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(box, 8, 8)
        for i, (name, txt, active, ok) in enumerate(rows):
            r = QRectF(x + 10, y + 4 + 22 * i, w - 20, 22)
            if active:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.LINE))
                p.drawRoundedRect(r.adjusted(-6, 1, 6, -1), 5, 5)
            p.setPen(QColor(T.MUTED) if not txt or not name else QColor(T.TEXT))
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, name)
            p.setPen(QColor(T.DANGER) if not ok else (QColor(T.TEXT) if name else QColor(T.TECH)))
            p.drawText(r, Qt.AlignVCenter | Qt.AlignRight, txt or ("escribe…" if active else ""))


def paint_points(canvas, p: QPainter) -> None:
    """Los puntos sueltos de las capas técnicas visibles (son datos de la capa, no nodos): una cruz azul. Solo
    en pantalla, como la tinta."""
    doc = canvas.doc
    if doc is None:
        return
    import vector_technical_contours_ui as VCU
    VCU.paint_markers(canvas, p)                        # avisos de los contornos, fijos en su sitio
    VCU.paint_flash(canvas, p)                          # «Ir al punto» del panel Contornos
    import sketch2d.vector_bridge as VB
    pen = QPen(QColor(VTE.paper_ink(doc)), 1.5)
    pen.setCosmetic(True)
    p.save()
    p.setPen(pen)
    for lay in VTE.technical_layers(doc):
        if not lay.get("visible", True):
            continue
        pts = (lay.get("sketch_meta") or {}).get("points") or []
        if not pts:
            continue
        m = VB.mul(canvas.view(), VTE.layer_matrix(doc, lay))
        w, h, crosses = canvas.width() + 5, canvas.height() + 5, []
        for q in pts:
            sx, sy = VB.ap(m, q["p"])
            if -5 < sx < w and -5 < sy < h:
                crosses += (QLineF(sx - 4, sy, sx + 4, sy), QLineF(sx, sy - 4, sx, sy + 4))
        p.drawLines(crosses)                             # de una vez: un plano trae miles
    p.restore()


def _sample_bspline(e, n):
    from sketch2d import geom as GE
    from sketch2d import model as SM
    sk = SM.new_sketch()
    ent = SM.get(sk, SM.add_bspline(sk, e["poles"], e["degree"], e["knots"], e.get("weights")))
    cv = GE.curve(sk, ent)
    t0, t1 = cv.t0, cv.t1
    return [tuple(cv.point(t0 + (t1 - t0) * i / n)) for i in range(n + 1)]
