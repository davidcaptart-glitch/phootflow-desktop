"""SIGNAGE STUDIO · Página «Paños» (lámina aprobada SignageProduccion, 5): cómo se parte cada cara para imprimirla.

El ancho del rollo, el solape y lo que se deja de más son del taller: empiezan vacíos y, sin el ancho, no se parte nada. El sentido se elige cara a cara."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

import production as PR
import theme as T
import workspaces.view_kit as VK
from signage import model as SM
from signage import page_kit as PK
from signage import panels as PN
from signage import sheet as SH
from signage import stage3d as S3
from signage.measure_page import BASIC_FACE, number, shown

FIELDS = (("roll_mm", "Ancho útil del rollo", "Lo que tu máquina imprime de ancho en ese vinilo"),
          ("overlap_mm", "Solape entre paños", "Lo que un paño monta sobre el otro"),
          ("excess_mm", "De más por cada lado", "Vinilo que se deja alrededor para colocarlo y recortar"))
WAYS = (("auto", "Menos paños"), ("h", "Tumbados"), ("v", "De pie"))
ODD = "#FFB057"                   # el otro color de los paños, para que se distingan los que se tocan


CHIP = (f"QPushButton {{ background: {T.SURFACE_2}; color: {T.TEXT}; border: 1px solid {T.LINE}; border-radius: 15px; padding: 6px 10px; }}"
        f"QPushButton:hover {{ border-color: {PK.color()}; }}"
        f"QPushButton:checked {{ background: {PK.color()}; color: {T.INK}; border-color: {PK.color()}; }}"
        f"QPushButton:disabled {{ color: {T.MUTED}; }}")


class Drawing(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setMinimumHeight(250)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        p.fillPath(path, QColor(T.SURFACE_3))
        g = self.page
        if g.face not in g.got:
            return
        r = g.got[g.face]
        d, pl = r["sheet"], r["plan"]
        v = g.v._project_vehicle()
        x0 = min([0.0] + [q["x"] for q in pl["panels"]])
        y0 = min([0.0] + [q["y"] for q in pl["panels"]])
        x1 = max([d["w"]] + [q["x"] + q["w"] for q in pl["panels"]])
        y1 = max([d["h"]] + [q["y"] + q["h"] for q in pl["panels"]])
        k = min((self.width() - 44) / (x1 - x0), (self.height() - 36) / (y1 - y0))
        ox, oy = (self.width() - (x1 + x0) * k) / 2, (self.height() - (y1 + y0) * k) / 2
        img = SH.render_face(d, v, g.face, k * self.devicePixelRatioF(), guides=True, cache=g.v.gcache)
        p.drawImage(QRectF(ox, oy, d["w"] * k, d["h"] * k), img)
        f = QFont("Segoe UI")
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        flat = pl["direction"] == "h"
        for q in pl["panels"]:
            c = QColor(PK.color() if q["n"] % 2 else ODD)
            b = QRectF(ox + q["x"] * k, oy + q["y"] * k, q["w"] * k, q["h"] * k)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(c, 2, Qt.DashLine if q["n"] % 2 else Qt.SolidLine))
            p.drawRect(b)
            t = f"Paño {q['n']} de {pl['count']}"
            w = QFontMetricsF(f).horizontalAdvance(t) + 18
            if not flat and w > b.width() - 8:
                t = str(q["n"])
                w = 24
            tag = QRectF(b.right() - w - 14, b.center().y() - 12, w, 24) if flat else QRectF(b.center().x() - w / 2, b.top() + 12, w, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(tag, 6, 6)
            p.setPen(QColor(T.INK))
            p.drawText(tag, Qt.AlignCenter, t)


class _Row(QFrame):
    def __init__(self, page, face: str, last: bool):
        super().__init__()
        self.page, self.face = page, face
        on = face == page.face
        self.setObjectName("sgPan")
        self.setStyleSheet(f"QFrame#sgPan {{ border: none; {'' if last else f'border-bottom: 1px solid {T.LINE};'} }}")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Ver este lado")
        g = QGridLayout(self)
        g.setContentsMargins(0, 8, 0, 8)
        for i, w in enumerate((3, 3, 7, 3)):
            g.setColumnStretch(i, w)
        pl = page.got[face]["plan"]
        g.addWidget(PK.text(BASIC_FACE[face], PK.color() if on else T.TEXT_STRONG, 13, True), 0, 0)
        if not pl["ok"]:
            g.addWidget(PK.text("Sin repartir", T.MUTED), 0, 1)
            return
        g.addWidget(PK.text(PN.count_text(pl), T.TEXT), 0, 1)
        q = pl["panels"][0]
        g.addWidget(PK.text(f"{q['w']:.0f} × {q['h']:.0f} mm" + (" cada uno" if pl["count"] > 1 else ""), T.TEXT), 0, 2)
        m = PK.text(f"{PN.meters(pl)} m de rollo", PK.color(), wrap=False)
        m.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        g.addWidget(m, 0, 3)

    def mousePressEvent(self, e) -> None:
        self.page.set_face(self.face)


class PanelsPage(PK.WorkPage):
    def __init__(self, view):
        super().__init__(view, "Paños", "Cómo se parte el rótulo para imprimirlo", need="sheet")
        self.b_next = self.primary("Revisar ›")
        self.b_next.clicked.connect(lambda: self.v.show_section("review"))
        self.face = "left"
        self.got: dict[str, dict] = {}
        self.said: list[PK.Notice] = []
        b = QVBoxLayout(self.body)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(12)
        two = QHBoxLayout()
        two.setSpacing(22)
        self.draw = Drawing(self)
        two.addWidget(self.draw, 1)
        side = QWidget()
        side.setFixedWidth(364)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(9)
        s.addWidget(PK.cap("Tu taller"))
        self.shop = QComboBox()
        self.shop.setToolTip("Los talleres con sus medidas se crean en FLOW, al preparar algo para imprenta")
        self.shop.activated.connect(lambda _i: (self.v._set_profile(self.shop.currentData()), self.fill_page()))
        s.addWidget(self.shop)
        self.fields: dict[str, QLineEdit] = {}
        for key, label, tip in FIELDS:
            h = QHBoxLayout()
            h.addWidget(PK.text(label, T.TEXT), 1)
            e = self.fields[key] = QLineEdit()
            e.setPlaceholderText("mm")
            e.setFixedWidth(96)
            e.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            e.setToolTip(tip)
            e.editingFinished.connect(lambda k=key: self._typed(k))
            h.addWidget(e)
            s.addLayout(h)
        s.addWidget(PK.cap("Sentido"))
        h = QHBoxLayout()
        h.setSpacing(8)
        self.ways: dict[str, QPushButton] = {}
        for key, label in WAYS:
            w = self.ways[key] = QPushButton(label)
            w.setCheckable(True)
            w.setToolTip({"auto": "El sentido que gasta menos paños", "h": "Cada paño, a lo largo", "v": "Cada paño, de arriba abajo"}[key])
            w.setCursor(Qt.PointingHandCursor)
            w.setStyleSheet(CHIP)
            w.clicked.connect(lambda _=False, k=key: self.set_way(k))
            h.addWidget(w)
        h.addStretch(1)
        s.addLayout(h)
        s.addStretch(1)
        two.addWidget(side)
        b.addLayout(two, 1)
        self.table = VK.Card()
        self.table.lay.setContentsMargins(16, 4, 16, 4)
        self.table.lay.setSpacing(0)
        b.addWidget(self.table)
        self.notes = QHBoxLayout()
        self.notes.setSpacing(12)
        b.addLayout(self.notes)
        b.addWidget(VK.note("PhootFlow no pone medidas de fábrica: sin el ancho del rollo de tu taller no parte nada.", "muted"))

    def fill_page(self) -> None:
        v, pr = self.v._project_vehicle(), self.doc["production"]
        self.shop.clear()
        for p in self.v.profiles.all():
            self.shop.addItem("Sin taller elegido" if p["id"] == PR.GENERIC_ID else p["name"], p["id"])
        if self.shop.findData(pr["profile"]) < 0:
            self.shop.addItem("Un taller que no está en este equipo", pr["profile"])
        self.shop.setCurrentIndex(self.shop.findData(pr["profile"]))
        profile = self.v.profiles.get(pr["profile"])
        got = PN.rows(self.v.cfg, self.doc, self.var, v, profile)
        self.got = {f: got[f] for f in S3.SIDES if f in got}
        if self.face not in self.got and self.got:
            self.face = next(iter(self.got))
        from signage import produce as PD
        st = self.got[self.face]["st"] if self.got else PD.settings(self.doc, profile)
        for k, e in self.fields.items():
            x = st.get(k)
            e.setText("" if x is None or (k == "excess_mm" and not x and pr["tiling"][k] is None) else shown(x).replace(" ", "") + " mm")
        for k, w in self.ways.items():
            w.setChecked(k == (st.get("direction") or "auto"))
            w.setEnabled(bool(self.got))
        self.b_next.setEnabled(bool(self.got))
        VK.clear_layout(self.table.lay)
        for i, f in enumerate(self.got):
            self.table.add(_Row(self, f, i == len(self.got) - 1))
        self.table.setVisible(bool(self.got))
        self._notes(v, st)
        self.draw.update()

    def _notes(self, v: dict, st: dict) -> None:
        VK.clear_layout(self.notes)
        self.said = []
        if not self.got:
            return self._say("info", "Ninguna cara tiene nada que imprimir", "Pon el rótulo en la lámina y aquí verás cómo se parte.")
        r = self.got[self.face]
        d, pl = r["sheet"], r["plan"]
        if not pl["ok"]:
            if not st.get("roll_mm"):
                return self._say("warn", "Falta el ancho útil del rollo", "Lo sabe tu taller: es lo que su máquina imprime de ancho.")
            return self._say("bad", "Con esas medidas no se puede repartir", pl["reason"])
        if pl["count"] > 1 and st.get("overlap_mm") is None:
            self._say("warn", "Falta el solape entre paños", "Con más de un paño hace falta: lo decide el taller.")
        elif j := PN.join_says(d, v, self.face, pl, st):
            self._say(*j)
        else:
            self._say("ok", "Sale en un solo paño", "No hay uniones.")
        if o := PN.other_says(d, pl, st):
            self._say("warn" if o[1].startswith("Más") else "info", *o)

    def _say(self, *a) -> None:
        n = PK.Notice(*a)
        self.said.append(n)
        self.notes.addWidget(n, 1)

    # --- lo que se cambia
    def set_face(self, face: str) -> None:
        self.face = face
        self.fill_page()

    def set_way(self, key: str) -> None:
        SM.set_tiling(self.doc, face=self.face, direction=key)
        self.v._changed("Sentido de los paños")
        self.fill_page()

    def _typed(self, key: str) -> None:
        e = self.fields[key]
        t = e.text().replace("mm", "").strip()
        x = None if not t else 0.0 if t.replace(",", ".").strip("0.") == "" and key != "roll_mm" else number(t)
        if t and x is None:
            self.v.saved_lbl.setText("Escribe la medida en milímetros, por ejemplo 1350")
        elif x != self.doc["production"]["tiling"][key] and (x is None or x != self.got.get(self.face, {}).get("st", {}).get(key)):
            SM.set_tiling(self.doc, **{key: x})
            self.v._changed("Medidas del taller", "tiling_" + key)
        self.fill_page()
