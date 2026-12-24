"""SIGNAGE STUDIO · Página «Medir el vehículo» (lámina aprobada SignageProduccion, 4).

Una lista numerada con lo que hay que medir y dónde, el dibujo de la cara con esas líneas y qué se puede hacer con lo que salga. Las primeras
bastan para estirar la plantilla; «Para poder fabricar» son las que pide `signage.survey` para dar por buena cada parte, y lo firma alguien."""
from __future__ import annotations

import datetime
import os
import re

from PySide6.QtCore import QDate, QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QComboBox, QDateEdit, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget)

import theme as T
import workspaces.view_kit as VK
from signage import catalog as C
from signage import measuring as ME
from signage import model as SM
from signage import page_kit as PK
from signage import placing as PL
from signage import sheet as SH
from signage import stage3d as S3
from signage import store as SS
from signage import survey as SV
from textos import claro

SOURCES = (("illustrative", "Modelo genérico", "Las medidas de su ficha.", "Solo pruebas", ""),
           ("measured", "Medido por ti", "Con las medidas del vehículo de verdad.", "Se puede fabricar lo medido", ""),
           ("verified_template", "Plantilla comprobada", "Un dibujo 1:1 de confianza que traes tú.", "Se puede fabricar",
            "Se pone en la carpeta de vehículos propios (Vehículo › Carpeta de vehículos propios)"),
           ("oem", "Del fabricante", "Con su permiso.", "Se puede fabricar",
            "Se pone en la carpeta de vehículos propios, con su licencia (Vehículo › Carpeta de vehículos propios)"))
BASIC_FACE = {"left": "Lado izquierdo", "right": "Lado derecho", "front": "Frontal", "rear": "Trasera", "top": "Techo"}


def number(t: str) -> float | None:
    """«4 963», «4963,5» o «4.963» → mm; None si no es una medida."""
    t = re.sub(r"[\s\u202f\u00a0]|mm", "", t)
    if re.fullmatch(r"\d{1,2}\.\d{3}", t):
        t = t.replace(".", "")
    try:
        x = float(t.replace(",", "."))
    except ValueError:
        return None
    return x if 0 < x <= SV.MAX_MM else None


def shown(mm: float) -> str:
    t = f"{mm:.1f}".removesuffix(".0").replace(".", ",")
    return f"{t[:-3]} {t[-3:]}" if mm >= 1000 and "," not in t else t


def lines(v: dict, face: str, rs: list[dict]) -> dict[str, tuple]:
    """{clave: ((u, w), (u, w), dónde va el número 0…1)} en mm de la cara: por dónde se pasa la cinta."""
    pts = v["survey"]["points"][face]
    out_ = [q for q in v["faces"][face]["outline_mm"]]
    u0, u1 = min(q[0] for q in out_), max(q[0] for q in out_)
    w0, w1 = min(q[1] for q in out_), max(q[1] for q in out_)
    h, got = w1 - min(0.0, w0), {}
    low = min(0.0, w0)
    for r in rs:
        a = pts[r["a"]]
        b = pts[r["b"]] if r["b"] else None
        k = r["key"]
        if r["kind"] == "height":
            got[k] = ((u1 + 0.035 * (u1 - u0), 0.0), (u1 + 0.035 * (u1 - u0), a[1]), 0.5)
        elif k == "len":
            got[k] = ((a[0], low - 0.07 * h), (b[0], low - 0.07 * h), 0.5)
        elif k == "wheels":
            got[k] = ((a[0], a[1] - 0.08 * h), (b[0], a[1] - 0.08 * h), 0.5)
        elif r["main"]:
            y = low + h * (0.43 if k == "door_end" else 0.35)
            got[k] = ((a[0], y), (b[0], y), 0.5)
        else:
            got[k] = (tuple(a), tuple(b), 0.5)
    return got


def paint_lines(p, put, rs, at, color: str, focus: str = "", every: bool = True, size: float = 22, faint: str = "") -> None:
    """Las líneas numeradas. `put(u, w)` → punto del dibujo; las de más, solo la que se está mirando salvo `every`."""
    f = QFont("Segoe UI")
    f.setPixelSize(max(1, round(size * 0.55)))
    f.setBold(True)
    p.setFont(f)
    order = sorted(enumerate(rs), key=lambda x: x[1]["key"] == focus)
    for i, r in order:
        on = r["key"] == focus
        if not (r["main"] or on or every):
            continue
        a, b, t = at[r["key"]]
        a, b = put(*a), put(*b)
        c = QColor(color if r["main"] or on or not faint else faint)
        p.setPen(QPen(c, size * (0.17 if on else 0.1)))
        p.drawLine(QLineF(a, b))
        if not (r["main"] or on) and faint:
            continue
        m = QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(m, size / 2, size / 2)
        p.setPen(QColor("#07131A"))
        p.drawText(QRectF(m.x() - size, m.y() - size, 2 * size, 2 * size), Qt.AlignCenter, str(i + 1))


class Drawing(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setMinimumHeight(330)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        p.fillPath(path, QColor(T.SURFACE_3))
        g = self.page
        if not g.rs:
            return
        v, f = g.first, g.face
        out = v["faces"][f]["outline_mm"]
        u0, u1 = min(q[0] for q in out), max(q[0] for q in out)
        w0, w1 = min(0.0, *(q[1] for q in out)), max(q[1] for q in out)
        W, H = (u1 - u0) * 1.07, (w1 - w0) * 1.14
        k = min((self.width() - 56) / W, (self.height() - 44) / H)
        x0, y0 = (self.width() - W * k) / 2, (self.height() - H * k) / 2

        def put(u, w):
            return QPointF(x0 + (u - u0) * k, y0 + (w1 - w) * k)
        r = self.devicePixelRatioF()
        d = g.art
        b0, b1 = SH._box(v, f)[0], SH._box(v, f)[3]
        img = SH.render_face(d, v, f, k * r, guides=True, cache=g.v.gcache)
        o = (d.get("signage") or {}).get("origin") or (b0, b1)
        q = put(o[0], o[1])
        p.drawImage(QRectF(q.x(), q.y(), d["w"] * k, d["h"] * k), img)
        paint_lines(p, put, g.rs, g.at, PK.color(), g.focus, g.more, 24, "#5B8C95")


class Row(QWidget):
    def __init__(self, page, i: int, r: dict, mm: float | None):
        super().__init__()
        self.page, self.r = page, r
        self.setObjectName("sgRow")
        self.setStyleSheet(f"QWidget#sgRow {{ border-bottom: 1px solid {T.LINE}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 8 if r["main"] else 4, 0, 8 if r["main"] else 4)
        h.setSpacing(11)
        n = PK.text(str(i + 1), "#07131A", 12, True, wrap=False)
        n.setAlignment(Qt.AlignCenter)
        n.setFixedSize(24, 24)
        n.setStyleSheet(f"background: {PK.color()}; color: #07131A; border-radius: 12px; font-size: 12px; font-weight: 700;")
        h.addWidget(n)
        t = PK.text(r["name"], T.TEXT, 13 if r["main"] else 12)
        t.setMinimumWidth(60)
        h.addWidget(t, 1)
        h.addWidget(PK.text(f"{r['mm']:.0f}", T.MUTED, 13, wrap=False))
        self.edit = QLineEdit(shown(mm) if mm else "")
        self.edit.setFixedWidth(78)
        self.edit.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.edit.setToolTip("Lo que mide de verdad, en milímetros")
        self.edit.editingFinished.connect(self.done)
        self.edit.installEventFilter(self)
        h.addWidget(self.edit)

    def eventFilter(self, _o, e) -> bool:
        if e.type() == e.Type.FocusIn:
            self.page.look(self.r["key"])
        return False

    def done(self) -> None:
        t = self.edit.text().strip()
        x = number(t) if t else None
        if t and x is None:
            self.edit.setText("")
            self.page.v.saved_lbl.setText("Escribe la medida en milímetros, por ejemplo 4963")
        elif x:
            self.edit.setText(shown(x))
        self.page.put(self.r["key"], x)


class MeasurePage(PK.WorkPage):
    def __init__(self, view):
        super().__init__(view, "Medir el vehículo", " ", need="vehicle", picker=False)
        self.pick_face = QComboBox()
        self.pick_face.setMinimumWidth(140)
        self.pick_face.setToolTip("El lado que se mide")
        self.pick_face.activated.connect(lambda _i: self.set_face(self.pick_face.currentData()))
        self.head_row.addWidget(self.pick_face, 0, Qt.AlignTop)
        self.b_print = self.ghost("Imprimir la hoja para medir", tip="Un PDF con todos los lados, sus números y el hueco para apuntar")
        self.b_print.clicked.connect(lambda: self.print_sheet())
        self.b_use = self.primary("Usar estas medidas")
        self.b_use.clicked.connect(lambda: self.use())
        self.face, self.focus, self.more = "left", "", False
        self.first: dict | None = None
        self.first_key = None
        self.rs: list[dict] = []
        self.at: dict = {}
        self.art: dict = {}
        self.left_over: list[dict] = []
        self.warned: list[PK.Notice] = []
        b = QVBoxLayout(self.body)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(12)
        two = QHBoxLayout()
        two.setSpacing(22)
        self.draw = Drawing(self)
        two.addWidget(self.draw, 1)
        side = QWidget()
        side.setFixedWidth(400)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(4)
        head = QHBoxLayout()
        cap = PK.cap("Lo que mides")
        cap.setText(cap.text() + " (mm)")
        head.addWidget(cap, 1)
        head.addWidget(PK.text("ficha", T.MUTED, 12, wrap=False))
        head.addSpacing(44)
        head.addWidget(PK.text("real", T.MUTED, 12, wrap=False))
        head.addSpacing(14)
        s.addLayout(head)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box = QWidget()
        self.list = QVBoxLayout(box)
        self.list.setContentsMargins(0, 0, 10, 0)
        self.list.setSpacing(0)
        sc.setWidget(box)
        s.addWidget(sc, 1)
        who = QHBoxLayout()
        who.setSpacing(8)
        who.addWidget(PK.text("Quién y cuándo", T.MUTED, wrap=False))
        self.by = QLineEdit()
        self.by.setPlaceholderText("Quién mide")
        self.by.editingFinished.connect(self._signed)
        who.addWidget(self.by, 1)
        self.when = QDateEdit(QDate.currentDate())
        self.when.setDisplayFormat("dd/MM/yyyy")
        self.when.setMaximumDate(QDate.currentDate())
        self.when.setCalendarPopup(True)
        self.when.setMinimumWidth(122)
        self.when.dateChanged.connect(lambda _d: self._signed())
        who.addWidget(self.when)
        s.addLayout(who)
        two.addWidget(side)
        b.addLayout(two, 1)
        b.addWidget(PK.cap("De dónde salen las medidas, y qué se puede hacer con ellas"))
        self.cards = QGridLayout()
        self.cards.setHorizontalSpacing(12)
        b.addLayout(self.cards)
        self.notes = QVBoxLayout()
        self.notes.setSpacing(10)
        b.addLayout(self.notes)
        b.addWidget(VK.note("Las curvas de la chapa no se miden aquí: un vinilo grande necesita además la prueba en el vehículo.", "muted"))

    # --- al día
    def base(self) -> dict | None:
        """El modelo de partida del vehículo del proyecto."""
        v = self.v._project_vehicle()
        s = (v or {}).get("survey")
        return self.v.catalog.get((s.get("base") or {}).get("id") or "") if s else v

    def lacking(self) -> tuple[str, str, str]:
        got = super().lacking()
        if got[0]:
            return got
        if self.base() is None:
            return "Este vehículo se midió partiendo de un modelo que ya no está en el catálogo.", "Elegir el vehículo", "vehicle"
        if not SH.faces_of(self.v._project_vehicle()):
            return "Este vehículo no trae sus caras dibujadas: no hay de qué partir para medir.", "Elegir otro", "vehicle"
        return "", "", ""

    def fill_page(self) -> None:
        base = self.base()
        key = (base["id"], base["sha256"])
        if key != self.first_key:
            self.first, self.first_key, self.known = ME.start(base, base["name"]), key, {}
        faces = [f for f in S3.SIDES if f in SH.faces_of(self.first)]
        if self.face not in faces:
            self.face = faces[0]
        self.pick_face.clear()
        for f in faces:
            self.pick_face.addItem(BASIC_FACE[f], f)
        self.pick_face.setCurrentIndex(self.pick_face.findData(self.face))
        if self.face not in self.known:
            self.known[self.face] = ME.rows(self.first, self.face)
        self.rs = self.known[self.face]
        self.at = lines(self.first, self.face, self.rs)
        self.art = SH.load_face(self.v.cfg, self.doc["id"], self.var["id"], self.face)
        if self.art is None:
            self.art = SH.new_face_design(self.first, self.face, self.var)
        self.n = ME.noted(self.doc, self.v._project_vehicle(), self.face)
        self.by.setText(self.n["by"] or str(self.v.qs.value("signage/measured_by", "") or ""))
        self.when.blockSignals(True)
        self.when.setDate(QDate.fromString(self.n["when"], "yyyy-MM-dd") if self.n["when"] else QDate.currentDate())
        self.when.blockSignals(False)
        VK.clear_layout(self.list)
        self.rows: dict[str, Row] = {}
        for i, r in enumerate(self.rs):
            if not r["main"] and i and self.rs[i - 1]["main"]:
                self.b_more = VK.button("", "ghost")
                self.b_more.clicked.connect(lambda: self.show_more(not self.more))
                self.list.addSpacing(8)
                self.list.addWidget(self.b_more)
                self.list.addWidget(self._tol_row())
            w = self.rows[r["key"]] = Row(self, i, r, self.n["mm"].get(r["key"]))
            w.setVisible(r["main"] or self.more)
            self.list.addWidget(w)
        self.list.addStretch(1)
        self._facts()

    def _tol_row(self) -> QWidget:
        self.tol_box = QWidget()
        h = QHBoxLayout(self.tol_box)
        h.setContentsMargins(0, 8, 0, 6)
        h.addWidget(PK.text("Diferencia que acepta tu taller", T.TEXT, 12), 1)
        t = self.doc["production"]["tol_mm"]
        self.tol = QLineEdit(shown(t) if t else "")
        self.tol.setPlaceholderText("mm")
        self.tol.setFixedWidth(78)
        self.tol.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tol.setToolTip("Cuántos milímetros puede desviarse una medida del dibujo para darlo por bueno. Lo decide el taller.")
        self.tol.editingFinished.connect(self._set_tol)
        h.addWidget(self.tol)
        self.tol_box.setVisible(self.more)
        return self.tol_box

    def _set_tol(self) -> None:
        x = number(self.tol.text())
        x = x if x and x <= 100 else None
        self.tol.setText(shown(x) if x else "")
        if self.doc["production"]["tol_mm"] != x:
            self.doc["production"]["tol_mm"] = x
            self.v._changed("Diferencia que acepta el taller", "tol")

    def _facts(self) -> None:
        mm, v = self.n["mm"], self.v._project_vehicle()
        main = [r for r in self.rs if r["main"]]
        rest = [r for r in self.rs if not r["main"]]
        ok = bool(v.get("survey")) and SV.complete(v, self.face)
        self.sub.setText(f"{BASIC_FACE[self.face]} · {sum(r['key'] in mm for r in main)} de {len(main)} medidas" + (" · se puede fabricar" if ok else ""))
        left = sum(r["key"] not in mm for r in rest)
        self.b_more.setText(("Esconder lo que hace falta para fabricar" if self.more else
                             f"Para poder fabricar faltan {left} más ›" if left else "Las medidas para fabricar ›"))
        self.b_use.setEnabled(bool(mm))
        VK.clear_layout(self.cards)
        cur = C.face_precision(v, self.face) if not v.get("survey") else "measured"
        for i, (key, name, more, may, tip) in enumerate(SOURCES):
            on = key == cur
            none = on and bool(v.get("survey")) and not SV.ready(v, self.face)
            if none:
                may = "De este lado, aún nada comprobado"
            c = VK.Card()
            c.setObjectName("sgSrc")
            tint = T.WARN if key == "illustrative" or none else T.OK
            c.setStyleSheet(f"QFrame#sgSrc {{ background: {T.SURFACE_2}; border-radius: 12px; border: {2 if on else 1}px solid {tint if on else T.LINE}; }}")
            c.lay.setContentsMargins(14, 11, 14, 11)
            c.lay.setSpacing(5)
            c.add(PK.text(name, T.TEXT_STRONG, 13, True))
            c.add(PK.text("Como está ahora." if on else more, T.MUTED, 12))
            c.add(PK.text(may, tint, 12, True))
            c.setToolTip(tip)
            self.cards.addWidget(c, 0, i)
            self.cards.setColumnStretch(i, 1)
        self._notes(v)
        self.draw.update()

    def _notes(self, v: dict) -> None:
        VK.clear_layout(self.notes)
        self.warned = []
        s = v.get("survey")
        pending = not s or {m["note"]: m["mm"] for m in s["measures"] if m["face"] == self.face} != self.n["mm"]
        far = ME.far(self.rs, self.n["mm"])
        if far and pending:
            t = far[0] if len(far) == 1 else ", ".join(far[:-1]) + " y " + far[-1]
            self._say("warn", f"{t[0].upper()}{t[1:]} no {'cuadra' if len(far) == 1 else 'cuadran'} con el modelo",
                      "Al usarlas, la plantilla se estira a tus medidas y el rótulo se queda donde está respecto a las puertas. Revísalo antes de producir.")
        if s and not pending:
            bad = [m["message"] for p in SV.panels_of(v, self.face) for m in SV.missing(v, self.face, p) if m["code"] == "off"]
            for m in list(dict.fromkeys(bad))[:3]:
                self._say("bad", "Una medida no cuadra con las demás", m)
            ps = SV.panels_of(v, self.face)
            good = SV.ready(v, self.face)
            if good and not SV.complete(v, self.face):
                self._say("ok", "Ya se puede fabricar sobre " + ", ".join(v["panels"][p]["name"].lower() for p in ps if p in good))
        for x in self.left_over[:4]:
            self._say("warn", x["message"])

    def _say(self, *a) -> None:
        n = PK.Notice(*a)
        self.warned.append(n)
        self.notes.addWidget(n)

    # --- apuntar
    def set_face(self, face: str) -> None:
        self.face, self.focus = face, ""
        self.fill_page()

    def show_more(self, on: bool) -> None:
        self.more = on
        self.focus = ""
        for w in self.rows.values():
            w.setVisible(w.r["main"] or on)
        self.tol_box.setVisible(on)
        self._facts()

    def look(self, key: str) -> None:
        self.focus = key
        self.draw.update()

    def put(self, key: str, mm: float | None) -> None:
        if self.n["mm"].get(key) == mm:
            return
        if mm is None:
            self.n["mm"].pop(key, None)
        else:
            self.n["mm"][key] = mm
        self._store()

    def _signed(self) -> None:
        by = self.by.text().strip()
        when = self.when.date().toString("yyyy-MM-dd")
        if by:
            self.v.qs.setValue("signage/measured_by", by)
        if self.n["mm"] and (by, when) != (self.n["by"], self.n["when"]):
            self._store()

    def _store(self) -> None:
        self.n.update(by=self.by.text().strip(), when=self.when.date().toString("yyyy-MM-dd"))
        self.doc["measurements"][self.face] = {"mm": dict(self.n["mm"]), "by": self.n["by"], "when": self.n["when"]}
        self.v._changed("Medidas del vehículo", "measurements")
        self._facts()

    # --- usarlas
    def use(self) -> bool:
        doc = self.doc
        for f in self.known:
            n = ME.noted(doc, None, f)
            if n["mm"] and not n["by"]:
                self.v._warn("Falta quién ha tomado las medidas: escríbelo en «Quién y cuándo».")
                self.by.setFocus()
                return False
        cur, base = self.v._project_vehicle(), self.base()
        old = cur if cur.get("survey") else None
        name = old["name"] if old else f"{base['name']} de {doc['client']['name'] or doc['name']}"
        try:
            v, done = ME.build(base, name, doc, old, doc["production"]["tol_mm"], set(self.v.catalog.vehicles))
            if not done:
                self.v._warn("Las de comprobación solas no estiran nada: apunta también el largo o el alto.")
                return False
            for f, ps in ME.signable(v).items():
                names = ", ".join(v["panels"][p]["name"].lower() for p in ps)
                if self.v._confirm(f"{BASIC_FACE[f]}: cuadran todas las medidas de {names}.\n\n¿Confirmas que las has tomado en este vehículo? "
                                   "Queda apuntado con tu nombre y esas partes se podrán fabricar."):
                    n = ME.noted(doc, old, f)
                    SV.confirm(v, f, ps, n["by"], n["when"] or datetime.date.today().isoformat())
            SS.STORE.snapshot(self.v.cfg, doc, "Antes de usar las medidas")
            SV.save(self.v.cfg, v)
            self.v.catalog.reload()
            self.left_over = [x for x in SH.adopt(self.v.cfg, doc, self.v.catalog.get(v["id"])) if self._reads(x)]
        except (ValueError, OSError) as e:
            self.v._warn(claro(e))
            return False
        self.v._changed("Usar las medidas")
        if doc["production"]["tol_mm"] is None and any(not r["main"] and r["key"] in self.n["mm"] for r in self.rs):
            self.v._warn("La plantilla ya tiene tus medidas. Para darla por buena falta decir cuánta diferencia acepta tu taller (en «Para poder fabricar»).")
        self.v.save_now()
        self.v._refresh_all()
        self.v.saved_lbl.setText("Medidas puestas en el vehículo del proyecto")
        return True

    def _reads(self, x: dict) -> bool:
        """De lo que ha quedado fuera, lo que hay que leer; una franja o un fondo se cortan en el borde y ya está."""
        d = SH.load_face(self.v.cfg, self.doc["id"], x["variant"], x["face"]) if x["element"] else None
        e = next((e for e in d["elements"] if e["id"] == x["element"]), None) if d else None
        return e is None or PL.matters(e, d)

    # --- la hoja
    def print_sheet(self, path: str | None = None) -> str | None:
        if path is None:
            if not self.v.ask:
                return None
            path, _ = QFileDialog.getSaveFileName(self, "Guardar la hoja para medir", f"{self.doc['name']} - para medir.pdf", "PDF (*.pdf)")
            if not path:
                return None
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            for f in self.first["faces"]:
                if f not in self.known:
                    self.known[f] = ME.rows(self.first, f)
            write_sheet(self.first, {f: self.known[f] for f in S3.SIDES if self.known.get(f)}, path, self.doc["name"])
        except OSError as e:
            self.v._warn(f"No se ha podido guardar la hoja: {claro(e)}")
            return None
        self.v.saved_lbl.setText(f"Guardada: {os.path.basename(path)}")
        if self.v.ask:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        return path


def write_sheet(v: dict, known: dict, path: str, title: str) -> str:
    """El PDF para llevarse al vehículo: un lado por hoja (A4 apaisado), con sus números y el hueco para apuntar."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter
    tmp = path + ".part"
    w = QPdfWriter(tmp)
    w.setResolution(200)
    w.setTitle(f"Para medir · {title}")
    w.setCreator("PhootFlow · SIGNAGE STUDIO")
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
    p = QPainter(w)
    if not p.isActive():
        raise OSError("no se puede escribir ahí")
    p.setRenderHint(QPainter.Antialiasing)
    d, ink = 200 / 25.4, QColor("#1B2133")

    def say(x, y, ww, t, mm=3.4, bold=False, align=Qt.AlignLeft):
        f = QFont("Segoe UI")
        f.setPixelSize(round(mm * d))
        f.setBold(bold)
        p.setFont(f)
        p.setPen(ink)
        p.drawText(QRectF(x * d, y * d, ww * d, mm * 1.7 * d), int(align | Qt.AlignVCenter), t)
    for n, (face, rs) in enumerate(known.items()):
        if n:
            w.newPage()
        say(12, 9, 150, f"{BASIC_FACE[face]} · {v['name']}", 5, True)
        say(150, 9, 135, "Quién: ____________________   Fecha: ____ / ____ / ______", 3.4, align=Qt.AlignRight)
        say(12, 17, 270, f"En milímetros, con la cinta recta y sin seguir la chapa. De la 1 a la {sum(r['main'] for r in rs)}, siempre; las demás, para poder fabricar.", 3)
        out = v["faces"][face]["outline_mm"]
        u0, u1 = min(q[0] for q in out), max(q[0] for q in out)
        w0, w1 = min(0.0, *(q[1] for q in out)), max(q[1] for q in out)
        k = min(265 / ((u1 - u0) * 1.07), 88 / ((w1 - w0) * 1.14))
        x0 = 12 + (270 - (u1 - u0) * k) / 2

        def put(u, ww):
            return QPointF((x0 + (u - u0) * k) * d, (26 + (w1 - ww) * k) * d)  # noqa: B023
        p.setBrush(Qt.NoBrush)
        for pan in v["panels"].values():
            if pan["face"] == face:
                p.setPen(QPen(QColor("#8A93A6"), 0.25 * d))
                p.drawPolygon([put(*q) for q in pan["poly_mm"]])
        for z in v["zones"]:
            if z["face"] == face and z["kind"] != "no_print":
                p.setPen(QPen(QColor("#B9C0CE"), 0.2 * d))
                p.drawPolygon([put(*q) for q in z["poly_mm"]])
        paint_lines(p, put, rs, lines(v, face, rs), "#28A5B5", size=4.4 * d)
        per = max(1, -(-len(rs) // 3)) if len(rs) > 24 else max(1, -(-len(rs) // 2))
        cols = -(-len(rs) // per)
        cw, rh = 270 / cols, min(6.4, 84 / per)
        for i, r in enumerate(rs):
            x, y = 12 + (i // per) * cw, 120 + (i % per) * rh
            size = min(3.0, rh * 0.52)
            say(x, y, 7, str(i + 1), size, True)
            say(x + 7, y, cw - 32, r["name"], size * (0.86 if len(r["name"]) > 52 else 1))
            p.setPen(QPen(ink, 0.2 * d))
            p.drawLine(QLineF((x + cw - 24) * d, (y + rh * 0.82) * d, (x + cw - 5) * d, (y + rh * 0.82) * d))
    p.end()
    os.replace(tmp, path)
    return path
