"""Versiones dentro del mismo diseño, en la ventana de GRAPHICS (D-433, pieza 3; lámina «VersionesPlantillas»,
hojas 1–4).

- `VersionStrip`: la tira «VERSIONES» encima del lienzo (cada versión con su miniatura y «Al día» o «Se ha quedado
  atrás», «＋ Otra», «Exportar todas…») y, con una versión abierta, lo que es solo de ella (sitio, tamaño, si se ve y
  el texto «Solo en esta»).
- `CreateDialog`: «Otra versión de este diseño» (hoja 1, los formatos y cómo quedaría cada uno) y «en grande»
  (hoja 2: lo que he cambiado para que quepa, que nada más ha cambiado y probar otra colocación).
- `BehindDialog`: «Una se queda atrás» (hoja 4): qué ha pasado, qué pasará al ponerla al día, ahora y al día.
- `export_all`: todas las versiones a una carpeta.

La versión que se edita está en el propio diseño (`graphics_versions.activate`): un solo historial y un solo
deshacer; en el disco, siempre la principal (`graphics_versions.stored`). Estilo: theme.py por los nombres de
`workspaces.view_kit`.
"""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

import graphics_engine as G
import graphics_relayout as GR
import graphics_versions as GV
import workspaces.view_kit as VK

A3_PX = (3508, 4961)                                  # 29,7 × 42 cm a 300 ppp
FORMATS = (("Historia", 1080, 1920, True), ("Cuadrado", 1080, 1080, True), ("Vertical 4:5", 1080, 1350, True),
           ("A3", A3_PX[0], A3_PX[1], True), ("Pantalla 16:9", 1920, 1080, False))
PRINT = {"A3"}                                        # se imprime: se mira la resolución de las fotos
GOOD_PPI, MIN_PPI = 300, 150
THUMB = 150


def slot_label(e: dict) -> str:
    """Cómo se llama un hueco vacío en las miniaturas: «Logo» para logos y patrocinadores, si no su nombre o «Foto»."""
    n = (e.get("name") or "").lower()
    if e.get("slot") == "logo" or e.get("role") in ("logo", "sponsor") or \
            any(w in n for w in ("logo", "patrocin", "escudo", "sponsor")):
        return "Logo"
    return (e.get("name") or "Foto")[:1].upper() + (e.get("name") or "Foto")[1:]


def empty_slots(d: dict) -> list[dict]:
    """Los huecos de imagen sin foto ni logo que se ven (en lo exportado no salen)."""
    return [e for e in GV._elements(d) if e.get("type") == "image" and not e.get("hidden") and not e.get("guide")
            and not (e.get("path") and os.path.exists(e["path"]))]


def empty_notes(d: dict) -> list[str]:
    """El aviso al exportar: cada hueco vacío, una vez."""
    names = []
    for e in empty_slots(d):
        n = GV.label(e)
        if n not in names:
            names.append(n)
    return [f"Hueco vacío ({n}): no sale en lo exportado." for n in names]


def thumb(d: dict, side: int = THUMB) -> QPixmap:
    """Miniatura; los huecos vacíos se ven con su nombre («Logo», «La persona»…) para que se entienda qué hay."""
    page = G.page_views(copy.deepcopy(d))[0]
    img = G.thumbnail(page, G.ImageCache(), side)
    if img is None:
        return QPixmap()
    holes = empty_slots(page)
    if holes:
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QFont, QPainter, QPen
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        k = img.width() / page["w"]
        for e in holes:
            r = QRectF(e["x"] * k, e["y"] * k, e["w"] * k, e["h"] * k)
            at = r.center().toPoint()                     # se lee sobre el papel del diseño, sin mirar si es de noche o de día: se guarda en el disco
            paper = img.pixelColor(max(0, min(at.x(), img.width() - 1)), max(0, min(at.y(), img.height() - 1)))
            c = QColor(Qt.darkGray if paper.lightness() > 110 else Qt.lightGray)
            p.fillRect(r, QColor(c.red(), c.green(), c.blue(), 70))
            pen = QPen(c, 1, Qt.DashLine)
            p.setPen(pen)
            p.drawRect(r)
            f = QFont("Segoe UI")
            f.setPixelSize(max(7, int(min(r.width(), r.height()) * 0.22)))
            p.setFont(f)
            p.setPen(QColor(Qt.black if paper.lightness() > 110 else Qt.white))
            p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, slot_label(e))
        p.end()
    return QPixmap.fromImage(img)


def preview(d: dict, w: float, h: float, layout: str = "auto") -> dict:
    """Cómo quedaría la versión (sin crearla)."""
    out = GV.view(d, GV.MAIN)
    places = GR.relayout(GV.stored(d), w, h, layout)
    for pg in out["pages"]:
        for e in pg["elements"]:
            if e.get("id") in places:
                e.update(places[e["id"]])
    out["w"], out["h"] = float(w), float(h)
    out["elements"] = out["pages"][out.get("page", 0)]["elements"]
    return out


def photo_ppi(d: dict) -> int | None:
    """La resolución impresa de la foto más pobre (A3 a 300 ppp), o None si no hay fotos legibles."""
    worst = None
    for e in d.get("elements") or []:
        p = e.get("path") or e.get("src")
        if e.get("type") != "image" or not p or not os.path.exists(str(p)) or e.get("hidden"):
            continue
        try:
            from PIL import Image
            with Image.open(p) as im:
                pw = im.size[0]
        except Exception:
            continue
        ppi = pw * GOOD_PPI / max(1.0, e["w"])
        worst = ppi if worst is None else min(worst, ppi)
    return None if worst is None else int(round(worst))


def format_note(d_main: dict, name: str, w: float, h: float, prev: dict) -> tuple[str, str]:
    """(nota, tono) bajo cada formato (hoja 1): «Cabe todo», «La persona pasa a la derecha», «La foto se queda justa»."""
    if name in PRINT:
        ppi = photo_ppi(prev)
        if ppi is not None and ppi < GOOD_PPI:
            return (f"La foto se queda justa · {ppi} ppp impresa; mejor {GOOD_PPI}", "warn" if ppi >= MIN_PPI
                    else "error")
    out = []
    for e in prev.get("elements") or []:
        x0, y0, x1, y1 = GR._ink(e)
        if x0 < -1 or y0 < -1 or x1 > w + 1 or y1 > h + 1:
            out.append(e)
    if out:
        return ("Algo se sale del borde: revísala en grande", "warn")
    if w / h >= 1.2 and "person" in GR.roles(GV.stored(d_main)).values():
        return ("Cabe todo · la persona pasa a la derecha", "ok")
    return ("Cabe todo", "ok")


# ---------------------------------------------------------------------------------------------- la tira
class VersionStrip(QFrame):
    """«VERSIONES»: la principal y cada versión, al día o atrás; «＋ Otra» y «Exportar todas…»."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setObjectName("wsBand")
        self._timer = QTimer(self, singleShot=True, interval=300, timeout=self.refresh)
        self._thumbs: dict = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 6, 12, 6)
        v.setSpacing(4)
        row = QHBoxLayout()
        lab = QLabel("VERSIONES")
        lab.setObjectName("sectionTitle")
        row.addWidget(lab)
        bar = QFrame()
        bar.setObjectName("segBar")
        self.chips = QHBoxLayout(bar)
        self.chips.setContentsMargins(2, 2, 2, 2)
        self.chips.setSpacing(2)
        row.addWidget(bar)
        self.b_new = VK.button("＋ Otra", "ghost", tip="Otra versión de este diseño, de otra medida")
        self.b_new.clicked.connect(lambda: open_create(self.view))
        row.addWidget(self.b_new)
        row.addStretch(1)
        self.b_export = VK.button("Exportar todas…", "ghost", tip="Cada versión a su archivo, en una carpeta")
        self.b_export.clicked.connect(lambda: export_all(self.view))
        row.addWidget(self.b_export)
        v.addLayout(row)
        # lo que es solo de la versión abierta (hoja 3)
        self.own = QFrame()
        oh = QHBoxLayout(self.own)
        oh.setContentsMargins(0, 0, 0, 0)
        self.own_note = VK.note("", "muted")
        oh.addWidget(self.own_note, 1)
        self.c_own = QCheckBox("Solo en esta")
        self.c_own.setToolTip("El texto de este elemento cambia solo en esta versión (queda marcado). Sin marcar, "
                              "el texto es de todas: si lo cambias aquí, cambia en todas las versiones")
        self.c_own.toggled.connect(self._own_toggled)
        self.c_shown = QCheckBox("Enseñarlo en esta versión")
        self.c_shown.toggled.connect(self._shown_toggled)
        oh.addWidget(self.c_own)
        oh.addWidget(self.c_shown)
        v.addWidget(self.own)
        self.hide()

    # ------------------------------------------------------------------ estado
    def schedule(self) -> None:
        self._timer.start()

    def _sel(self):
        try:
            items = self.view.canvas.sc.selectedItems()
        except (AttributeError, RuntimeError):
            return None
        return items[0].el if len(items) == 1 and hasattr(items[0], "el") else None

    def refresh(self) -> None:
        d = getattr(self.view, "d", None)
        vs = (d or {}).get("versions") or []
        self.setVisible(bool(vs))
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        if not vs:
            return
        cur = GV.active(d)
        main = GV.stored(d)
        self.chips.addWidget(self._chip(main, GV.MAIN, main.get("name") or "Principal",
                                        G.size_label(main), cur is GV.MAIN, "ok"))
        for v in vs:
            st = GV.status(d, v["id"])
            own = len(v.get("own") or {})
            text = st["text"] + (f" · {own} texto propio" if own == 1 else f" · {own} textos propios" if own else "")
            self.chips.addWidget(self._chip(main, v["id"], v["name"], text, cur == v["id"],
                                            "ok" if st["state"] == "ok" else "warn"))
        self._sync_own()

    def _chip(self, main, vid, name, sub, on, kind) -> QPushButton:
        b = QPushButton(f"{name}\n{sub}" if kind == "ok" else f"{name}\n⚠ {sub}")
        b.setObjectName("seg")                    # el segmentado de theme.py: oscuro, el elegido resaltado
        b.setCheckable(True)
        b.setChecked(on)
        key = (vid, repr((main.get("versions"), main.get("pages"))) if vid is not GV.MAIN else repr(main.get("pages")))
        pm = self._thumbs.get(key)
        if pm is None:
            try:
                pm = thumb(GV.view(main, vid), 44)
            except Exception:
                pm = QPixmap()
            self._thumbs = {key: pm}  | {k: x for k, x in list(self._thumbs.items())[-40:]}
        b.setIcon(QIcon(pm))
        b.setIconSize(QSize(24, 36))
        b.setToolTip("Abrir esta versión" if vid is not GV.MAIN else "El diseño de siempre")
        b.clicked.connect(lambda _=False, vid=vid: self.pick(vid))
        return b

    def pick(self, vid) -> None:
        d = self.view.d
        if vid is not GV.MAIN and GV.status(d, vid)["state"] == "behind":
            BehindDialog(self.view, vid).exec()
            return
        switch(self.view, vid)

    def _sync_own(self) -> None:
        d = self.view.d
        vid = GV.active(d)
        e = self._sel()
        if vid is GV.MAIN:
            self.own.setVisible(True)
            self.own_note.setText("Estás en el diseño de siempre: lo que cambies de contenido vale en todas las "
                                  "versiones; el sitio y el tamaño, solo aquí")
            self.c_own.hide()
            self.c_shown.hide()
            return
        v = GV.get(d, vid)
        self.own.setVisible(True)
        n = len(d.get("versions") or []) + 1
        if e is None:
            self.own_note.setText("En esta versión: sitio, tamaño y si se ve son suyos; textos, colores y fotos, "
                                  f"de las {n}")
            self.c_own.hide()
            self.c_shown.hide()
            return
        mine = e.get("id") in ((v or {}).get("own") or {})
        self.c_own.setVisible(e.get("type") == "text")
        self.c_shown.show()
        for c, val in ((self.c_own, mine), (self.c_shown, not e.get("hidden"))):
            c.blockSignals(True)
            c.setChecked(val)
            c.blockSignals(False)
        self.own_note.setText("Texto propio de esta versión" if mine else
                              (f"El texto es de todas: si lo cambias aquí, cambia en las {n} versiones"
                               if e.get("type") == "text" else "Sitio, tamaño y si se ve: solo en esta versión"))

    def _own_toggled(self, on: bool) -> None:
        e = self._sel()
        if e is None:
            return
        GV.set_own_text_active(self.view.d, e["id"], on)
        self.view.commit()
        self.view._restore(self.view._last)
        self.refresh()

    def _shown_toggled(self, on: bool) -> None:
        e = self._sel()
        if e is None:
            return
        e["hidden"] = not on
        self.view.commit()
        self.view._restore(self.view._last)
        self.refresh()


def install(view, layout, at: int = 2) -> VersionStrip:
    strip = VersionStrip(view)
    layout.insertWidget(at, strip)
    try:
        view.canvas.sc.selectionChanged.connect(strip._sync_own)
    except (AttributeError, RuntimeError):
        pass
    QTimer.singleShot(0, strip.refresh)
    return strip


def switch(view, vid) -> None:
    """Abrir otra versión en el lienzo. Es un paso del historial: Ctrl+Z vuelve a la de antes."""
    G.sync_page(view.d)
    if GV.active(view.d) == vid:
        return
    GV.activate(view.d, vid)
    view.commit()
    view._restore(view._last)
    QTimer.singleShot(0, view.canvas.fit)
    strip = getattr(view, "version_strip", None)
    if strip is not None:
        strip.refresh()


# ---------------------------------------------------------------------------------------------- crear (hojas 1 y 2)
class _Format(QFrame):
    """Una tarjeta de formato: miniatura, nombre y su nota."""

    def __init__(self, dlg, key):
        super().__init__()
        self.dlg, self.key = dlg, key
        self.setObjectName("wsCard")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        self.img = QPushButton()
        self.img.setFlat(True)
        self.img.setIconSize(QSize(THUMB, int(THUMB * 1.6)))
        self.img.setToolTip("Verla en grande o recolocarla antes de crearla")
        self.img.clicked.connect(lambda: dlg.big(key))
        v.addWidget(self.img, 0, Qt.AlignHCenter)
        self.name = QLabel("")
        self.name.setObjectName("cardTitle")
        v.addWidget(self.name)
        self.note = VK.note("", "muted")
        self.note.setWordWrap(True)
        v.addWidget(self.note)

    def fill(self, name, pm, note, tone):
        self.name.setText(name)
        self.img.setIcon(QIcon(pm))
        self.note.setText(note)
        self.setProperty("kind", "warn" if tone != "ok" else "")
        self.note.setObjectName("warn" if tone != "ok" else "ok")
        self.style().unpolish(self)
        self.style().polish(self)


class CreateDialog(QDialog):
    """«Otra versión de este diseño»: los formatos y cómo quedaría cada uno; nada se crea hasta «Crear»."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setWindowTitle("Otra versión de este diseño")
        self.resize(1240, 660)
        self.d = copy.deepcopy(GV.stored(view.d))
        G.ensure_pages(self.d)
        self.roles: dict = {}                        # papeles que la persona ha cambiado en «en grande»
        self.chosen: dict = {}                       # nombre → {"w", "h", "layout", "on"}
        have = {(v["w"], v["h"]) for v in self.d.get("versions") or []} | {(self.d["w"], self.d["h"])}
        for name, w, h, on in FORMATS:
            if (float(w), float(h)) not in have:
                self.chosen[name] = {"w": w, "h": h, "layout": "auto", "on": on}
        self.stack = QStackedWidget()
        lay = QVBoxLayout(self)
        lay.addWidget(self.stack, 1)
        self._build_all()
        self._build_big()
        self.stack.setCurrentIndex(0)
        self.refresh()

    # hoja 1
    def _build_all(self):
        page = QWidget()
        v = QVBoxLayout(page)
        t = QLabel("Otra versión de este diseño")
        t.setObjectName("h1")
        v.addWidget(t)
        v.addWidget(VK.note("Así quedaría cada una. Todavía no se ha creado nada.", "muted"))
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self._section("FORMATOS"))
        self.checks = {}
        for name, s in self.chosen.items():
            c = QCheckBox(f"{name} · {s['w']} × {s['h']}" if name not in PRINT else f"{name} · 29,7 × 42 cm")
            c.setChecked(s["on"])
            c.toggled.connect(lambda on, n=name: (self.chosen[n].update(on=on), self.refresh()))
            self.checks[name] = c
            left.addWidget(c)
        other = QHBoxLayout()
        self.ow, self.oh = QSpinBox(), QSpinBox()
        for sp, val in ((self.ow, 1200), (self.oh, 628)):
            sp.setRange(100, 12000)
            sp.setValue(val)
            sp.setSuffix(" px")
            other.addWidget(sp)
        b_other = VK.button("Añadir", "ghost", tip="Otro tamaño: añadir esta medida a la lista")
        b_other.clicked.connect(self._other)
        other.addWidget(b_other)
        left.addLayout(other)
        left.addWidget(self._section("SE QUEDA IGUAL"))
        left.addWidget(VK.note("Colores, letras, efectos, logo y lo que dicen los textos.", "muted"))
        left.addWidget(self._section("CAMBIA"))
        left.addWidget(VK.note("Solo el sitio y el tamaño de cada cosa.", "muted"))
        left.addStretch(1)
        ok = VK.note("✓ Tu diseño no se toca. Las versiones se añaden al mismo diseño.", "muted")
        ok.setWordWrap(True)
        left.addWidget(ok)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(250)
        body.addWidget(lw)
        self.grid = QGridLayout()
        gw = QWidget()
        gw.setLayout(self.grid)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(gw)
        body.addWidget(sc, 1)
        v.addLayout(body, 1)
        foot = QHBoxLayout()
        foot.addWidget(VK.note("Pulsa una para verla en grande o recolocarla antes de crearla.", "muted"), 1)
        cancel = VK.button("Cancelar", "ghost")
        cancel.clicked.connect(self.reject)
        self.b_create = VK.button("Crear", "primary")
        self.b_create.clicked.connect(self.create)
        import graphics_series_versions_ui as GSVU
        self.b_series = None
        if GSVU.series_of(self.view) is not None:        # el cartel es de una serie: también para todos
            self.b_series = VK.button("Para toda la serie…", "ghost",
                                      tip="Los mismos formatos en todos los carteles de la serie, cada uno colocado")
            self.b_series.clicked.connect(lambda: (self.reject(), GSVU.open_series(self.view)))
            foot.addWidget(self.b_series)
        foot.addWidget(cancel)
        foot.addWidget(self.b_create)
        v.addLayout(foot)
        self.cards: dict = {}
        self.stack.addWidget(page)

    @staticmethod
    def _section(t):
        lab = QLabel(t)
        lab.setObjectName("sectionTitle")
        return lab

    def _other(self):
        w, h = self.ow.value(), self.oh.value()
        name = f"{w} × {h}"
        if name in self.chosen:
            return
        self.chosen[name] = {"w": w, "h": h, "layout": "auto", "on": True}
        self.refresh()

    def refresh(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        on = [n for n, s in self.chosen.items() if s["on"]]
        for i, n in enumerate(on):
            s = self.chosen[n]
            card = self.cards.get(n) or _Format(self, n)
            self.cards[n] = card
            prev = preview(self.d, s["w"], s["h"], s["layout"])
            note, tone = format_note(self.d, n, s["w"], s["h"], prev)
            card.fill(n, thumb(prev, THUMB), note, tone)
            self.grid.addWidget(card, i // 4, i % 4, Qt.AlignTop)
        self.b_create.setText(f"Crear {len(on)} versión" if len(on) == 1 else f"Crear {len(on)} versiones")
        self.b_create.setEnabled(bool(on))

    # hoja 2
    def _build_big(self):
        page = QWidget()
        v = QVBoxLayout(page)
        self.big_title = QLabel("")
        self.big_title.setObjectName("h1")
        v.addWidget(self.big_title)
        v.addWidget(VK.note("Míralo al lado del original y ajústalo antes de crearlo.", "muted"))
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self._section("LO QUE HE CAMBIADO PARA QUE QUEPA"))
        self.changes = QVBoxLayout()
        left.addLayout(self.changes)
        self.same = VK.note("", "muted")
        self.same.setWordWrap(True)
        left.addWidget(self.same)
        self.doubt_box = QVBoxLayout()
        left.addLayout(self.doubt_box)
        left.addWidget(self._section("PROBAR OTRA COLOCACIÓN"))
        seg = QHBoxLayout()
        self.lay_group = QButtonGroup(self)
        for key, text in (("right", "Persona a la derecha"), ("center", "Centrada")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setObjectName("seg")
            b.setProperty("layout", key)
            self.lay_group.addButton(b)
            seg.addWidget(b)
        self.lay_group.buttonClicked.connect(self._layout)
        left.addLayout(seg)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(260)
        body.addWidget(lw)
        self.orig = QLabel()
        self.orig.setAlignment(Qt.AlignCenter)
        self.new = QLabel()
        self.new.setAlignment(Qt.AlignCenter)
        for w, t in ((self.orig, "Tu diseño"), (self.new, "")):
            col = QVBoxLayout()
            col.addWidget(w, 1)
            cap = VK.note(t, "muted")
            cap.setAlignment(Qt.AlignCenter)
            if w is self.new:
                self.new_cap = cap
            col.addWidget(cap)
            body.addLayout(col, 1)
        v.addLayout(body, 1)
        foot = QHBoxLayout()
        back = VK.button("‹ Todas", "ghost")
        back.clicked.connect(lambda: (self.refresh(), self.stack.setCurrentIndex(0)))
        foot.addWidget(back)
        foot.addStretch(1)
        drop = VK.button("Quitar este formato", "ghost")
        drop.clicked.connect(self._drop)
        ok = VK.button("Está bien", "primary")
        ok.clicked.connect(lambda: (self.refresh(), self.stack.setCurrentIndex(0)))
        foot.addWidget(drop)
        foot.addWidget(ok)
        v.addLayout(foot)
        self._cur = None
        self.stack.addWidget(page)

    def big(self, key):
        self._cur = key
        s = self.chosen[key]
        self.big_title.setText(f"{key}, en grande")
        lay = s["layout"]
        if lay == "auto":
            lay = "right" if s["w"] / s["h"] >= 1.2 else "center"
        for b in self.lay_group.buttons():
            b.setChecked(b.property("layout") == lay)
        self._paint_big()
        self.stack.setCurrentIndex(1)

    def _paint_big(self):
        s = self.chosen[self._cur]
        while self.changes.count():
            w = self.changes.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        for what, how in GR.describe(self.d, s["w"], s["h"], s["layout"]):
            card = QFrame()
            card.setObjectName("wsCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(8, 6, 8, 6)
            t = QLabel(what)
            t.setObjectName("cardTitle")
            cv.addWidget(t)
            cv.addWidget(VK.note(how[:1].upper() + how[1:], "muted"))
            self.changes.addWidget(card)
        bad = GR.check(self.d, s["w"], s["h"], s["layout"])
        if bad:
            self.same.setObjectName("warn")
            self.same.setText("Ojo: cambiaría algo más que el sitio y el tamaño (" +
                              ", ".join(x["label"] for x in bad) + "). No se creará así.")
        else:
            self.same.setObjectName("ok")
            self.same.setText("Nada más ha cambiado: lo he comparado con tu diseño.")
        self.same.style().unpolish(self.same)
        self.same.style().polish(self.same)
        while self.doubt_box.count():
            w = self.doubt_box.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        for x in GR.doubts(self.d):
            card = QFrame()
            card.setObjectName("wsCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(8, 6, 8, 6)
            t = QLabel(f"¿{x['label'][:1].upper() + x['label'][1:]}?")
            t.setObjectName("cardTitle")
            cv.addWidget(t)
            cv.addWidget(VK.note(x["why"], "warn"))
            box = QComboBox()
            for r in GR.ROLES:
                box.addItem(GR.ROLE_WORDS[r], r)
            box.setCurrentIndex(GR.ROLES.index(x["role"]))
            box.currentIndexChanged.connect(lambda _i, eid=x["id"], b=box: self.set_role(eid, b.currentData()))
            cv.addWidget(box)
            self.doubt_box.addWidget(card)
        side = 380
        self.orig.setPixmap(thumb(GV.view(self.d, GV.MAIN), side))
        self.new.setPixmap(thumb(preview(self.d, s["w"], s["h"], s["layout"]), side))
        self.new_cap.setText(self._cur)

    def set_role(self, eid: str, role: str):
        """Cambiar un papel dudoso: se ve al momento; se guarda al crear las versiones (en el mismo paso)."""
        self.roles[eid] = role
        GR.set_role(self.d, eid, role)
        self._paint_big()

    def _layout(self, b):
        self.chosen[self._cur]["layout"] = b.property("layout")
        self._paint_big()

    def _drop(self):
        self.chosen[self._cur]["on"] = False
        if self._cur in self.checks:
            self.checks[self._cur].setChecked(False)
        self.refresh()
        self.stack.setCurrentIndex(0)

    def create(self):
        made = create_versions(self.view, [(n, s["w"], s["h"], s["layout"]) for n, s in self.chosen.items()
                                           if s["on"]], self.roles)
        if made:
            self.accept()


def create_versions(view, formats, roles: dict | None = None) -> list:
    """Las versiones en el diseño abierto, en un solo paso del historial. Las que cambiarían algo más que el sitio y
    el tamaño (D-426) no se crean. `roles` = los papeles que la persona cambió (van en el mismo paso)."""
    d = view.d
    was = GV.active(d)
    G.sync_page(d)
    GV.deactivate(d)
    for eid, r in (roles or {}).items():
        GR.set_role(d, eid, r)
    made = []
    for name, w, h, layout in formats:
        if GR.check(d, w, h, layout):
            continue
        made.append(GV.add(d, name, w, h, placer=GR.placer(layout)))
    if was is not GV.MAIN:
        GV.activate(d, was)
    view.commit()
    view._restore(view._last)
    strip = getattr(view, "version_strip", None)
    if strip is not None:
        strip.refresh()
    return made


def open_create(view) -> None:
    CreateDialog(view).exec()


# ---------------------------------------------------------------------------------------------- atrás (hoja 4)
class BehindDialog(QDialog):
    """«Se ha quedado atrás»: qué falta y por qué, qué pasará al ponerla al día; «Ponerla al día» / «Dejarla así»."""

    def __init__(self, view, vid):
        super().__init__(view)
        self.view, self.vid = view, vid
        d = GV.stored(view.d)
        v = GV.get(d, vid)
        st = GV.status(d, vid)
        self.setWindowTitle(f"{v['name']} · se ha quedado atrás")
        self.resize(900, 600)
        h = QHBoxLayout(self)
        now = GV.view(d, vid)
        after = copy.deepcopy(d)
        GV.update(after, vid, placer=GR.placer())
        for title, doc in (("Ahora", now), ("Al día", GV.view(after, vid))):
            col = QVBoxLayout()
            img = QLabel()
            img.setPixmap(thumb(doc, 360))
            img.setAlignment(Qt.AlignCenter)
            col.addWidget(img, 1)
            cap = VK.note(title, "muted")
            cap.setAlignment(Qt.AlignCenter)
            col.addWidget(cap)
            h.addLayout(col, 1)
        right = QVBoxLayout()
        lab = QLabel("QUÉ HA PASADO")
        lab.setObjectName("sectionTitle")
        right.addWidget(lab)
        for m in st["missing"]:
            card = QFrame()
            card.setObjectName("wsNotice")
            card.setProperty("kind", "warn")
            cv = QVBoxLayout(card)
            t = QLabel(f"Falta {m['label']}")
            t.setObjectName("noticeTitle")
            cv.addWidget(t)
            why = GV.reason(m).split(": ", 1)[-1]
            r = VK.note(why[:1].upper() + why[1:], "muted")
            r.setWordWrap(True)
            cv.addWidget(r)
            right.addWidget(card)
        lab = QLabel("AL PONERLA AL DÍA")
        lab.setObjectName("sectionTitle")
        right.addWidget(lab)
        where = dict(GR.describe(d, v["w"], v["h"]))
        rl = GR.roles(GV.view(d, GV.MAIN))
        names = {"sponsor": "El patrocinador", "logo": "El escudo", "badge": "La etiqueta", "info": "Fecha y lugar",
                 "title": "El título", "person": "La persona", "bg": "El fondo"}
        for m in st["missing"]:
            how = where.get(names.get(rl.get(m["id"]), ""), "en su sitio")
            right.addWidget(VK.note(f"＋ Entra {m['label']}, {how}", "muted"))
        right.addWidget(VK.note("＝ Lo que moviste se queda donde lo pusiste", "muted"))
        right.addWidget(VK.note("＝ Colores, letras y textos, iguales", "muted"))
        right.addStretch(1)
        ok = VK.button("Ponerla al día", "primary")
        ok.clicked.connect(self.update_it)
        keep = VK.button("Dejarla así", "ghost", tip="Abrirla como está; lo que falta no se ve en ella")
        keep.clicked.connect(self.keep)
        right.addWidget(ok)
        right.addWidget(keep)
        right.addWidget(VK.note("Se deshace con Ctrl+Z.", "faint"))
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(280)
        h.addWidget(rw)

    def update_it(self):
        update_version(self.view, self.vid)
        switch(self.view, self.vid)
        self.accept()

    def keep(self):
        switch(self.view, self.vid)
        self.accept()


def update_version(view, vid) -> list:
    """«Ponerla al día» en un paso del historial."""
    G.sync_page(view.d)
    done = GV.update(view.d, vid, placer=GR.placer())
    view.commit()
    view._restore(view._last)
    strip = getattr(view, "version_strip", None)
    if strip is not None:
        strip.refresh()
    return done


# ---------------------------------------------------------------------------------------------- exportar todas
EXPORTS = (("PNG", ".png", {}), ("JPG", ".jpg", {}), ("PDF", ".pdf", {}), ("PDF para imprenta (CMYK)", ".pdf",
                                                                           {"cmyk": True}))


def export_all(view, folder: str | None = None, kind: str | None = None, ask: bool = True) -> list[str]:
    """Cada versión (y la principal) a su archivo «<diseño> - <versión>», sin pisar nada. Se ve igual que en el
    lienzo: el mismo pintor que «Exportar…»."""
    d = GV.stored(view.d)
    if not d.get("versions"):
        return []
    if ask:
        dlg = QDialog(view)
        dlg.setWindowTitle("Exportar todas las versiones")
        v = QVBoxLayout(dlg)
        v.addWidget(VK.note(f"La principal y sus {len(d['versions'])} versiones, cada una a su archivo.", "muted"))
        combo = QComboBox()
        for n, _ext, _o in EXPORTS:
            combo.addItem(n)
        v.addWidget(combo)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = VK.button("Cancelar", "ghost")
        go = VK.button("Elegir carpeta y exportar…", "primary")
        cancel.clicked.connect(dlg.reject)
        go.clicked.connect(dlg.accept)
        row.addWidget(cancel)
        row.addWidget(go)
        v.addLayout(row)
        if dlg.exec() != QDialog.Accepted:
            return []
        kind = combo.currentText()
        folder = QFileDialog.getExistingDirectory(view, "Carpeta para las versiones")
        if not folder:
            return []
    kind = kind or "PNG"
    _n, ext, opts = next(x for x in EXPORTS if x[0] == kind)
    cache = G.ImageCache()
    out = []
    base = G.safe_filename(d.get("name") or "Diseño") if hasattr(G, "safe_filename") else \
        "".join(c for c in (d.get("name") or "Diseño") if c not in '<>:"/\\|?*').strip() or "Diseño"
    for vid, name in [(GV.MAIN, "Principal")] + [(x["id"], x["name"]) for x in d["versions"]]:
        doc = GV.view(d, vid)
        clean = "".join(c for c in name if c not in '<>:"/\\|?*').strip() or "versión"
        path = os.path.join(folder, f"{base} - {clean}{ext}")
        k = 2
        while os.path.exists(path):
            path = os.path.join(folder, f"{base} - {clean} ({k}){ext}")
            k += 1
        if ext == ".pdf":
            G.export_image_pdf(doc, path, cache, cmyk=bool(opts.get("cmyk")))
        else:
            G.export_raster(doc, path, cache)
        out.append(path)
    try:
        import export_visible
        export_visible.note_exports(out, None, "graphics")
    except Exception:
        pass
    if out and view.d.get("from_template") and not view.d.get("delivered"):
        import graphics_mytemplates as GT
        GT.mark_delivered(view.d)                        # entregado: la plantilla ya no lo pone al día
        view.commit()
    if ask:
        msg = f"{len(out)} archivos en {folder}"
        for n in empty_notes(view.d) if out else []:
            msg += "\n\n⚠ " + n
        QMessageBox.information(view, "Exportar todas", msg)
    return out
