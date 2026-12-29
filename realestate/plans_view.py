"""REAL ESTATE STUDIO · página «Planos» (lámina aprobada RealEstateEntrega, D-339, pantallas 1 y 2). Qt.

Dos pasos sobre el mismo plano:
1. **Poner el plano a escala**: se traza una línea de pared a pared y se escribe cuánto mide de verdad
   (`plans.calibrate`, con quién midió y cuándo); luego otra medida que se conozca para comprobarlo
   (`plans.check_measure`: «Cuadra: 2 cm de diferencia»). De dónde sale: el archivo y quién midió.
2. **Estancias**: se arrastra de esquina a esquina para marcar cada cuarto y se ajusta arrastrando las esquinas; el
   nombre y el uso los pone el usuario (nada se adivina mirando el plano). La lista da ancho × fondo y m² de cada una,
   la suma de dentro sin paredes y la terraza aparte. Si la suma no cuadra con la del documento, se dice que en el
   folleto va la del documento (`plans.compare_document`). «Guardar el plano…» = `plans.save_render`.

La lógica es de `realestate.plans`; aquí solo se pinta y se traduce el ratón a puntos del plano.
"""
from __future__ import annotations

import os
import time

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

import realestate.model as RM
import realestate.plans as PL
import realestate.store as RS
import shell_inside_old as OLD
import theme as T
from textos import claro, coma
from workspaces import view_kit as VK

FILTER = "Planos (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.bmp *.pdf *.svg *.dxf)"
HANDLE = 6                   # radio de las esquinas, en píxeles de pantalla
STEPS = {"scale": ("Poner el plano a escala", "Imagen, PDF, SVG o DXF"),
         "rooms": ("Estancias", "Arrastra las esquinas para ajustarlas")}
CHIPS = (("measures", "Medidas"), ("names", "Nombres"), ("colors", "Colores"), ("furniture", "Muebles"))


def m_text(v: float) -> str:
    return f"{coma(round(v, 2)):.2f}".replace(".", ",") + " m"


def _qimage(path: str) -> QImage | None:
    a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR) if os.path.isfile(path) else None
    if a is None:
        return None
    a = np.ascontiguousarray(a[..., ::-1])
    h, w = a.shape[:2]
    return QImage(a.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class PlanCanvas(QWidget):
    """El plano ajustado a su sitio. Modo «scale»/«check»: arrastrar traza una medida; «rooms»: arrastrar en vacío
    marca una estancia, arrastrar una esquina la ajusta y un clic la elige. Todo en píxeles del plano."""
    lineDrawn = Signal(list, list)
    roomDrawn = Signal(list, list)
    cornerMoved = Signal(str, int, list)
    roomPicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.img: QImage | None = None
        self.plan: dict | None = None
        self.mode = "scale"
        self.sel = ""
        self._press: QPointF | None = None
        self._cur: QPointF | None = None
        self._corner: tuple[str, int] | None = None
        self.setMinimumSize(360, 260)
        self.setMouseTracking(True)

    def set_plan(self, plan: dict | None, img: QImage | None) -> None:
        self.plan, self.img = plan, img
        self.update()

    # -------------------------------------------------- coordenadas
    def _fit(self):
        if self.img is None:
            return None
        s = min((self.width() - 8) / self.img.width(), (self.height() - 8) / self.img.height())
        w, h = self.img.width() * s, self.img.height() * s
        return (self.width() - w) / 2, (self.height() - h) / 2, s

    def to_plan(self, p: QPointF) -> list[float] | None:
        f = self._fit()
        if f is None:
            return None
        x0, y0, s = f
        return [min(self.img.width(), max(0.0, (p.x() - x0) / s)), min(self.img.height(), max(0.0, (p.y() - y0) / s))]

    def to_screen(self, q) -> QPointF:
        x0, y0, s = self._fit()
        return QPointF(x0 + q[0] * s, y0 + q[1] * s)

    def _corner_at(self, p: QPointF):
        if not self.plan:
            return None
        order = sorted(self.plan["rooms"], key=lambda r: r["id"] != self.sel)   # la elegida, primero
        for r in order:
            for i, q in enumerate(r["poly"]):
                if (self.to_screen(q) - p).manhattanLength() <= HANDLE * 2:
                    return r["id"], i
        return None

    def _room_at(self, q):
        if not self.plan or q is None:
            return ""
        for r in reversed(self.plan["rooms"]):
            poly = np.array(r["poly"], np.float32)
            if cv2.pointPolygonTest(poly, (float(q[0]), float(q[1])), False) >= 0:
                return r["id"]
        return ""

    # -------------------------------------------------- ratón
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or self.img is None:
            return
        self._press = self._cur = e.position()
        self._corner = self._corner_at(e.position()) if self.mode == "rooms" else None

    def mouseMoveEvent(self, e):
        if self._press is not None:
            self._cur = e.position()
            self.update()
        elif self.mode == "rooms":
            self.setCursor(Qt.SizeAllCursor if self._corner_at(e.position()) else Qt.CrossCursor)
        else:
            self.setCursor(Qt.CrossCursor)

    def mouseReleaseEvent(self, e):
        if self._press is None:
            return
        a, b = self.to_plan(self._press), self.to_plan(e.position())
        moved = (e.position() - self._press).manhattanLength() > 6
        corner, self._press, self._cur, self._corner = self._corner, None, None, None
        if a is None or b is None:
            return
        if self.mode == "rooms":
            if corner is not None and moved:
                self.cornerMoved.emit(corner[0], corner[1], b)
            elif moved:
                self.roomDrawn.emit(a, b)
            else:
                self.sel = self._room_at(a)
                self.roomPicked.emit(self.sel)
        elif moved:
            self.lineDrawn.emit(a, b)
        self.update()

    # -------------------------------------------------- pintar
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.BG))
        f = self._fit()
        if f is None:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap,
                       "Abre el plano: una imagen, un PDF, un SVG o un DXF.\nNo se copia ni se cambia.")
            return
        x0, y0, s = f
        p.drawImage(QRectF(x0, y0, self.img.width() * s, self.img.height() * s), self.img)
        pl = self.plan or {}
        show = pl.get("show") or {}
        rooms_on = self.mode == "rooms"
        font = QFont(self.font())
        for r in pl.get("rooms", []):
            path = QPainterPath()
            pts = [self.to_screen(q) for q in r["poly"]]
            path.moveTo(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            path.closeSubpath()
            if show.get("colors", True):
                c = QColor(PL.room_color(pl, r))
                c.setAlpha(170)
                p.fillPath(path, c)
            chosen = rooms_on and r["id"] == self.sel
            p.setPen(QPen(QColor(T.OK if chosen else T.TEXT_STRONG), 2.5 if chosen else 1))
            p.drawPath(path)
            box = path.boundingRect()
            lines = []
            if show.get("names", True):
                lines.append(r["name"])
            if show.get("measures", True):
                lines.append(PL.fmt_m2(r["area_m2"]) if r["area_m2"] is not None else "sin medir")
            if lines and box.width() > 30:
                font.setPointSizeF(max(7.0, min(11.0, box.width() / 11)))
                p.setFont(font)
                p.setPen(QColor("#1D2433"))                       # sobre el color claro del plano
                p.drawText(box, Qt.AlignCenter | Qt.TextWordWrap, "\n".join(lines))
            if chosen:
                for q in pts:
                    p.setBrush(QColor(T.OK))
                    p.drawEllipse(q, HANDLE, HANDLE)
                p.setBrush(Qt.NoBrush)
        sc = pl.get("scale") or {}
        if not rooms_on and sc.get("a") and sc.get("b"):
            self._measure(p, sc["a"], sc["b"], m_text(sc["m"]), QColor(OLD.tone(self)))
        ck = pl.get("check")
        if not rooms_on and ck:
            self._measure(p, ck["a"], ck["b"], m_text(ck["m"]), QColor(T.WARN), dashed=True)
        if self._press is not None and self._cur is not None and self._corner is None:
            p.setPen(QPen(QColor(OLD.tone(self)), 2, Qt.DashLine))
            if rooms_on:
                p.drawRect(QRectF(self._press, self._cur).normalized())
            else:
                p.drawLine(self._press, self._cur)
        elif self._corner is not None and self._cur is not None:
            p.setPen(QPen(QColor(T.OK), 2, Qt.DashLine))
            p.drawEllipse(self._cur, HANDLE, HANDLE)

    def _measure(self, p, a, b, text, col, dashed=False):
        A, B = self.to_screen(a), self.to_screen(b)
        p.setPen(QPen(col, 3, Qt.DashLine if dashed else Qt.SolidLine))
        p.drawLine(A, B)
        p.setBrush(col)
        for q in (A, B):
            p.drawEllipse(q, 5, 5)
        mid = (A + B) / 2
        w = p.fontMetrics().horizontalAdvance(text) + 16
        pill = QRectF(mid.x() - w / 2, mid.y() - 22, w, 18)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(pill, 9, 9)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(pill, Qt.AlignCenter, text)
        p.setBrush(Qt.NoBrush)


class PlansPage:
    """La página y sus controles del panel del espacio. `view` = RealEstateView (doc, historial, avisos)."""

    def __init__(self, view):
        self.view = view
        self.step = "scale"
        self.plan_id = ""
        self._img_src = ""
        self._dismissed = ""
        page = self.page = VK.Page(*STEPS["scale"])
        self.b_file = page.ghost("Otro archivo…", "open", "Otro plano de esta propiedad (o el primero)")
        self.b_file.clicked.connect(self.open_file)
        self.b_undo = page.ghost("← Deshacer", None, "Deshacer lo último (Ctrl+Z)")
        self.b_undo.clicked.connect(view.undo)
        self.b_main = page.primary("Marcar las estancias ›")
        self.b_main.clicked.connect(self._primary)
        card = page.card("", 1)
        page.fill()
        self.canvas = PlanCanvas()
        self.canvas.lineDrawn.connect(self._line)
        self.canvas.roomDrawn.connect(self._room_drawn)
        self.canvas.cornerMoved.connect(self._corner)
        self.canvas.roomPicked.connect(lambda rid: self._fill_rooms())
        card.add(self.canvas, 1)
        self.compare = QWidget()                               # «Tus medidas suman… y la nota simple dice…»
        ch = QHBoxLayout(self.compare)
        ch.setContentsMargins(0, 0, 0, 0)
        self.compare_lbl = VK.note("", "warn")
        b_ok = VK.button("Entendido", "ghost")
        b_ok.clicked.connect(self._ack)
        ch.addWidget(self.compare_lbl, 1)
        ch.addWidget(b_ok, 0, Qt.AlignVCenter)
        page.add(self.compare)
        self.foot = page.add(VK.note("", "faint"))

        # ---------------------------------------------- panel del espacio
        c = self.ctl = view._controls("plans")
        self.sc_box = QWidget()
        lay = QVBoxLayout(self.sc_box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self._caption("1 · Pon una medida que conozcas"))
        lay.addWidget(VK.note("Traza una línea de pared a pared y escribe cuánto mide de verdad.", "muted"))
        row = QHBoxLayout()
        self.meters = QLineEdit()
        self.meters.setPlaceholderText("0,00")
        self.meters.setMaximumWidth(90)
        self.meters.editingFinished.connect(self._set_scale)
        row.addWidget(self.meters)
        row.addWidget(QLabel("metros"))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self._caption("2 · Compruébala con otra"))
        self.ck_hint = VK.note("Traza otra medida que conozcas (el fondo de la cocina, una puerta) y escribe lo "
                               "que mide.", "muted")
        lay.addWidget(self.ck_hint)
        self.ck_plan = self._pair(lay, "En el plano")
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("La que has medido"))
        self.ck_real = QLineEdit()
        self.ck_real.setPlaceholderText("0,00")
        self.ck_real.setMaximumWidth(90)
        self.ck_real.editingFinished.connect(self._set_check)
        row2.addStretch(1)
        row2.addWidget(self.ck_real)
        lay.addLayout(row2)
        self.ck_state = VK.note("", "muted")
        lay.addWidget(self.ck_state)
        lay.addWidget(self._caption("De dónde sale"))
        self.src_file = self._pair(lay, "Archivo")
        self.src_who = self._pair(lay, "Quién midió")
        c.add(self.sc_box)

        self.rm_box = QWidget()
        lay = QVBoxLayout(self.rm_box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self._caption("Estancias · medidas por ti"))
        self.rooms = QListWidget()
        self.rooms.setObjectName("list")
        self.rooms.setMinimumHeight(200)
        self.rooms.itemClicked.connect(self._pick_row)
        self.rooms.itemDoubleClicked.connect(lambda it: self.edit_room(it.data(Qt.UserRole)))
        lay.addWidget(self.rooms, 1)
        self.sum_in = self._pair(lay, "Suma de dentro, sin paredes")
        self.sum_out = self._pair(lay, "Terraza, aparte")
        import ui as UI
        crow = UI.FlowLayout()                                 # a 1366 px no caben los cuatro en una fila
        self.chips: dict[str, QPushButton] = {}
        for key, name in CHIPS:
            b = QPushButton(name)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.toggled.connect(lambda on, k=key: self._show(k, on))
            self.chips[key] = b
            crow.addWidget(b)
        lay.addLayout(crow)
        row3 = QHBoxLayout()
        self.b_edit = VK.button("Nombre y medida…", "ghost", "", "Toca antes una estancia del plano")
        self.b_edit.clicked.connect(lambda: self.edit_room(self.canvas.sel))
        self.b_del = VK.button("Quitar", "ghost", "trash", "Quita la estancia elegida en el plano; el plano no cambia")
        self.b_del.clicked.connect(self.remove_room)
        row3.addWidget(self.b_edit)
        row3.addWidget(self.b_del)
        row3.addStretch(1)
        lay.addLayout(row3)
        c.add(self.rm_box)

    # -------------------------------------------------- piezas
    @staticmethod
    def _caption(text: str) -> QLabel:
        lb = QLabel(text.upper())
        lb.setObjectName("cardTitle")
        return lb

    @staticmethod
    def _pair(lay, label: str) -> QLabel:
        row = QHBoxLayout()
        row.addWidget(VK.note(label, "muted"), 1)
        v = QLabel("")
        v.setObjectName("value")
        v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(v)
        lay.addLayout(row)
        return v

    # -------------------------------------------------- datos
    @property
    def doc(self):
        return self.view.doc

    def plan(self) -> dict | None:
        if self.doc is None:
            return None
        ps = PL.plans(self.doc)
        return next((p for p in ps if p["id"] == self.plan_id), ps[-1] if ps else None)

    def _who(self) -> str:
        from PySide6.QtCore import QSettings
        return str(QSettings("PhootFlow", "PhootFlow").value("user_name", "") or "").strip()

    def _commit(self, label: str, key: str | None = None) -> None:
        self.view._changed(label, key)
        self.refresh()

    # -------------------------------------------------- acciones
    def open_file(self, path: str | None = None, units: str | None = None) -> None:
        if self.doc is None:
            return self.view._info("Abre o crea antes una propiedad.")
        if not path:
            path, _ = QFileDialog.getOpenFileName(self.page, "Plano de la propiedad", "", FILTER)
            if not path:
                return
        try:
            p = PL.import_plan(self.doc, path, RS.results_dir(self.view.cfg, self.doc["id"]), units=units)
        except ValueError as e:
            if "needs_units" in str(e):
                u, ok = QInputDialog.getItem(self.page, "Unidades del DXF", "El DXF no dice en qué unidades está. "
                                             "¿En cuáles está dibujado?", ["mm", "cm", "m", "in", "ft"], 0, False)
                if ok:
                    return self.open_file(path, u)
                return None
            return self.view._info(claro(e))
        self.plan_id = p["id"]
        self.step = "scale"
        self._commit("Añadir un plano")

    def _primary(self) -> None:
        if self.step == "scale":
            p = self.plan()
            if p is None:
                return self.open_file()
            if not PL.calibrated(p):
                return self.view._info("Antes pon el plano a escala: traza una medida que conozcas y escribe lo "
                                       "que mide.")
            self.step = "rooms"
            self.refresh()
        else:
            self.save_plan()

    def _line(self, a, b) -> None:
        p = self.plan()
        if p is None:
            return
        if not PL.calibrated(p) or self.canvas.mode == "scale":
            self._pending = ("scale", a, b)
            self.meters.setFocus()
            m = self.meters.text().strip()
            if m:
                self._set_scale()
        else:
            self._pending = ("check", a, b)
            self.ck_plan.setText(m_text(PL.distance_m(p, a, b)))
            self.ck_real.setFocus()
            if self.ck_real.text().strip():
                self._set_check()

    def _set_scale(self) -> None:
        p, pend = self.plan(), getattr(self, "_pending", None)
        txt = self.meters.text().strip().replace(",", ".")
        if p is None or not txt:
            return
        a, b = (pend[1], pend[2]) if pend and pend[0] == "scale" else \
            ((p["scale"] or {}).get("a"), (p["scale"] or {}).get("b"))
        if not a or not b:
            return self.view._info("Traza la medida en el plano, de un extremo al otro.")
        try:
            PL.calibrate(p, a, b, float(txt), self._who())
        except ValueError as e:
            return self.view._info(claro(e))
        self._pending = None
        self.canvas.mode = "check"
        self._commit("Poner el plano a escala")

    def _set_check(self) -> None:
        p, pend = self.plan(), getattr(self, "_pending", None)
        txt = self.ck_real.text().strip()
        if p is None or not txt or not PL.calibrated(p):
            return
        ck = p.get("check") or {}
        a, b = (pend[1], pend[2]) if pend and pend[0] == "check" else (ck.get("a"), ck.get("b"))
        if not a or not b:
            return self.view._info("Traza en el plano la segunda medida, de un extremo al otro.")
        try:
            PL.check_measure(p, a, b, txt)
        except ValueError as e:
            return self.view._info(claro(e))
        self._pending = None
        self._commit("Comprobar la escala")

    def _room_drawn(self, a, b) -> None:
        p = self.plan()
        if p is None:
            return
        name, room = self._ask_room("")
        if name is None:
            return self.canvas.update()
        try:
            r = PL.add_rect_room(p, a, b, name, room)
        except ValueError as e:
            return self.view._info(claro(e))
        self.canvas.sel = r["id"]
        self._commit("Marcar una estancia")

    def _ask_room(self, current: str):
        """(nombre, tipo) que pone el usuario; (None, None) si cancela. El tipo da el color y si va «aparte»."""
        names = [n for k, n in RM.ROOMS.items() if k]
        n, ok = QInputDialog.getItem(self.page, "Estancia", "¿Qué cuarto es? (puedes escribir otro nombre, "
                                     "como «Dormitorio 2»)", names, max(0, names.index(current))
                                     if current in names else 0, True)
        if not ok or not n.strip():
            return None, None
        n = n.strip()
        low = n.lower()
        room = next((k for k, v in RM.ROOMS.items() if k and low.startswith(v.lower())), "")
        if not room:
            room = next((k for k, v in RM.ROOMS.items() if k and v.lower().split()[0] in low), "otro")
        return n, room

    def _corner(self, rid, i, pt) -> None:
        p = self.plan()
        if p is None:
            return
        try:
            PL.move_corner(p, rid, i, pt)
        except ValueError as e:
            return self.view._info(claro(e))
        self._commit("Ajustar una estancia", f"corner:{rid}:{i}")

    def edit_room(self, rid: str) -> None:
        p = self.plan()
        r = PL.room(p, rid) if p and rid else None
        if r is None:
            return self.view._info("Elige antes una estancia (clic en el plano o en la lista).")
        name, room = self._ask_room(r["name"])
        p = self.plan()                                         # con la ventana abierta el plano se ha podido rehacer
        r = PL.room(p, rid) if p else None
        if name is None or r is None:
            return
        r["name"], r["room"] = name, room
        cur = "" if r["area_source"] == PL.SCALE_SRC or r["area_m2"] is None else coma(r["area_m2"])
        v, ok = QInputDialog.getText(self.page, "Medida", "Si la has medido tú (con láser, de la escritura…), "
                                     "escribe los m². Vacío = la del plano a escala.", text=str(cur))
        if ok:
            try:
                if v.strip():
                    src, ok2 = QInputDialog.getText(self.page, "De dónde sale", "¿De dónde sale esa medida?",
                                                    text="medida con láser")
                    p = self.plan()
                    if ok2:
                        PL.set_area(p, rid, v.strip().replace(",", "."), src)
                else:
                    r["area_source"] = PL.SCALE_SRC
                    PL.sync_areas(p)
            except ValueError as e:
                self.view._info(claro(e))
        self._commit("Cambiar una estancia")

    def remove_room(self) -> None:
        p = self.plan()
        if p and self.canvas.sel and PL.remove_room(p, self.canvas.sel):
            self.canvas.sel = ""
            self._commit("Quitar una estancia")

    def _show(self, key: str, on: bool) -> None:
        p = self.plan()
        if p is None or self.view._loading or p["show"].get(key) == on:
            return
        try:
            PL.set_show(self.doc, p, key, on)
        except ValueError as e:
            self.chips[key].blockSignals(True)
            self.chips[key].setChecked(not on)
            self.chips[key].blockSignals(False)
            return self.view._info(claro(e))
        self._img_src = ""                                     # con los muebles, la imagen cambia
        self._commit("Qué se ve en el plano")

    def _ack(self) -> None:
        cmp = PL.compare_document(self.doc) if self.doc else None
        p = self.plan()
        if cmp and p is not None:
            p["ack"] = f"{cmp['sum']}|{cmp['value']}"
            self._commit("Entendido: la superficie del documento")

    def _pick_row(self, it: QListWidgetItem) -> None:
        self.canvas.sel = it.data(Qt.UserRole)
        self.b_edit.setEnabled(True)
        self.b_del.setEnabled(True)
        self.canvas.update()

    def save_plan(self) -> None:
        p = self.plan()
        if p is None:
            return
        if not p["rooms"]:
            return self.view._info("Marca antes alguna estancia: arrastra de una esquina a la opuesta.")
        try:
            x = PL.save_render(self.doc, p, RS.results_dir(self.view.cfg, self.doc["id"]))
        except (OSError, ValueError) as e:
            return self.view._info(claro(e))
        self._commit("Guardar el plano")
        self.view._info(f"Plano guardado con sus estancias: «{x['name']}». Va a la ficha, el folleto y la "
                        "entrega; el plano de partida no se ha tocado.")

    # -------------------------------------------------- refrescar
    def refresh(self) -> None:
        p = self.plan()
        has = p is not None
        title, sub = STEPS[self.step]
        self.page.set_title(title, sub)
        self.b_undo.setVisible(self.step == "rooms")
        self.b_file.setVisible(self.step == "scale")
        self.b_main.setText("Marcar las estancias ›" if self.step == "scale" else "Guardar el plano…")
        if not has:
            self.b_main.setText("Abrir el plano…")
        self.sc_box.setVisible(self.step == "scale")
        self.rm_box.setVisible(self.step == "rooms")
        img = None
        if has:
            src = PL.image_path(self.doc, p)
            if src != self._img_src or self.canvas.img is None:
                self._qimg = _qimage(src)
                self._img_src = src
            img = self._qimg
        self.canvas.mode = "rooms" if self.step == "rooms" else (
            "check" if has and PL.calibrated(p) and p["scale"].get("a") else "scale")
        self.canvas.set_plan(p, img)
        self.view._loading, old = True, self.view._loading
        try:
            sc = (p or {}).get("scale") or {}
            self.meters.setText(f"{coma(sc['m']):.2f}" if sc.get("m") else "")
            st = PL.check_state(p) if has else None
            ck = (p or {}).get("check") or {}
            self.ck_plan.setText(m_text(st["plan_m"]) if st else "")
            self.ck_real.setText(f"{coma(ck['m']):.2f}" if ck.get("m") else "")
            if st:
                cm = round(st["diff_m"] * 100)
                self.ck_state.setText(("✓ Cuadra: " if st["ok"] else "⚠ No cuadra: ") + f"{cm} cm de diferencia. "
                                      + ("El plano está bien proporcionado." if st["ok"] else
                                         "Revisa la primera medida o el plano (¿está torcido o estirado?)."))
                self.ck_state.setObjectName("muted" if st["ok"] else "warn")
                self.ck_state.setStyleSheet(f"color: {T.OK};" if st["ok"] else "")
            else:
                self.ck_state.setText("Sin comprobar todavía." if has and PL.calibrated(p) else "")
                self.ck_state.setObjectName("muted")
                self.ck_state.setStyleSheet("")
            self.ck_state.style().unpolish(self.ck_state)
            self.ck_state.style().polish(self.ck_state)
            self.src_file.setText(os.path.basename(RM.item_path(self.doc, RM.item(self.doc, p["item"]))) if has
                                  else "")
            if sc.get("from") == "dxf":
                self.src_who.setText(f"El DXF, en {p.get('units') or 'sus unidades'}")
            elif sc.get("when"):
                self.src_who.setText(" · ".join(x for x in (sc.get("who") or "",
                                                            time.strftime("%d/%m/%Y", time.localtime(sc["when"])))
                                                if x))
            else:
                self.src_who.setText("")
            for k, b in self.chips.items():
                b.setChecked(bool(has and p["show"].get(k, True)))
                b.setEnabled(has and (k != "furniture" or PL.can_hide_furniture(p)))
            self.chips["furniture"].setToolTip("" if has and PL.can_hide_furniture(p) else
                                               "Solo en un DXF que tenga los muebles en su capa: en una imagen o "
                                               "un PDF son parte del dibujo.")
        finally:
            self.view._loading = old
        self._fill_rooms()
        t = PL.totals(self.doc) if self.doc else None
        self.sum_in.setText(PL.fmt_m2(t["inside_m2"]) if t else "")
        self.sum_out.setText(PL.fmt_m2(t["outside_m2"]) if t and t["outside_m2"] else "—")
        cmp = PL.compare_document(self.doc) if self.doc else None
        acked = bool(cmp and p and p.get("ack") == f"{cmp['sum']}|{cmp['value']}")
        self.compare.setVisible(bool(cmp and self.step == "rooms" and not acked))
        if cmp:
            src = f"«{cmp['source']}»" if cmp["source"] else "el documento"
            self.compare_lbl.setText(f"<b>Tus medidas suman {PL.fmt_m2(cmp['sum'])} y {src} dice "
                                     f"{coma(cmp['value']):g}</b><br>En el folleto va la del documento. Esta suma no "
                                     "la cambia: se enseña solo como «superficie aproximada».")
        self.foot.setText("Una foto torcida se endereza antes, con las cuatro esquinas. Un DXF ya trae sus medidas."
                          if self.step == "scale" else
                          "Las estancias que faltan, los metros o el uso de cada cuarto no se adivinan mirando el "
                          "plano.")
        self.b_edit.setEnabled(bool(self.canvas.sel))
        self.b_del.setEnabled(bool(self.canvas.sel))

    def _fill_rooms(self) -> None:
        p = self.plan()
        self.rooms.clear()
        for r in (p or {}).get("rooms", []):
            d = PL.dims_m(p, r)
            dims = f"{coma(round(d[0], 2)):.2f} × {coma(round(d[1], 2)):.2f}".replace(".", ",") if d else ""
            area = PL.fmt_m2(r["area_m2"]) if r["area_m2"] is not None else "sin medir"
            it = QListWidgetItem(f"{r['name']}    {dims}    {area}")
            sw = QPixmap(12, 12)
            sw.fill(QColor(PL.room_color(p, r)))
            it.setIcon(QIcon(sw))
            it.setData(Qt.UserRole, r["id"])
            it.setToolTip(f"{area} · {r['area_source'] or 'sin medir'}")
            self.rooms.addItem(it)
            if r["id"] == self.canvas.sel:
                self.rooms.setCurrentItem(it)
        self.b_edit.setEnabled(bool(self.canvas.sel))
        self.b_del.setEnabled(bool(self.canvas.sel))
        self.canvas.update()
