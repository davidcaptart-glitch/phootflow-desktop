"""La ficha del pincel «Textura» de SCULPT: qué dibujo, a qué tamaño, cuánto sale y si se llena o se estampa.

Es una sola pieza: en el marco nuevo va en la página «Pincel»; en el de siempre, en una hoja que abre su botón de la barra. No sabe de
mallas: escribe en `viewer.relief` y pregunta si cabe el dibujo con `viewer.coarse`.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget

import settings_link as SL
import theme as T
from sculpt import texture as TX

tr = SL.tr
SIDE = 44


def thumb(key: str, cfg: str, side: int = SIDE) -> QIcon:
    a = TX.picture(key, cfg, side * 2)
    pm = QPixmap.fromImage(QImage(a.tobytes(), a.shape[1], a.shape[0], a.shape[1], QImage.Format_Grayscale8))
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


class TextureCard(QWidget):
    def __init__(self, ui):
        super().__init__()
        from sculpt_panels import Amount, button, label
        self.ui, self.v, self.viewer = ui, ui.v, ui.viewer
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(label("Dibujo", "fmLbl"))
        box = QWidget()
        self.grid = QGridLayout(box)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        lay.addWidget(box)
        self.group, self.items = QButtonGroup(self), {}
        self.photo = button("Una foto tuya…", self.bring, "Lo claro sale y lo oscuro se hunde. Se guarda solo el relieve, en este equipo")
        lay.addWidget(self.photo)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.way = {}
        both = QButtonGroup(self)
        for k, t, tip in ((False, "Al pasar", "Llena por donde pasas. Insistir no lo engorda y dos trazos seguidos casan"),
                          (True, "Estampa", "Una vez, tan grande como el pincel. Sin soltar, arrastra para girarla")):
            b = self.way[k] = button(t, lambda k=k: self.set(stamp=k), tip)
            b.setCheckable(True)
            both.addButton(b)
            row.addWidget(b, 1)
        lay.addLayout(row)
        self.note = label("", "fmHint")
        self.more = button("Subdividir esta parte", self.finer, "Más detalle: cada triángulo de la parte, en cuatro")
        lay.addWidget(self.note)
        lay.addWidget(self.more)
        self.size = Amount("Mide", 0.5, 60, "mm", "Lo que mide una escama, un poro… o la foto entera")
        self.deep = Amount("Sale", 0.05, 20, "mm", "Lo que asoma con toda la fuerza. Con Ctrl, se hunde", 2)
        self.turn = Amount("Giro", -180, 180, "°", "Hacia dónde mira el dibujo", 0)
        for w, k in ((self.size, "size"), (self.deep, "deep"), (self.turn, "turn")):
            w.moved.connect(lambda x, k=k: self.set(**{k: x}))
            lay.addWidget(w)
        self.fill()

    # ------------------------------------------------------------ los dibujos
    def fill(self) -> None:
        for b in self.items.values():
            self.group.removeButton(b)
            self.grid.removeWidget(b)
            b.hide()
            b.deleteLater()
        self.items = {}
        cfg = self.v.cfg
        for k, name in [(k, tr(n)) for k, (n, _m) in TX.BUILTIN.items()] + TX.own(cfg):
            try:
                icon = thumb(k, cfg)
            except KeyError:                                          # su relieve ya no está
                continue
            b = QToolButton()
            b.setObjectName("scTex")
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIcon(icon)
            b.setIconSize(QSize(SIDE, SIDE))
            b.setText(b.fontMetrics().elidedText(name, Qt.ElideRight, 78))
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.setCheckable(True)
            b.setFixedSize(84, 70)
            b.clicked.connect(lambda _=0, k=k: self.choose(k))
            if k.startswith(TX.OWN):
                b.setContextMenuPolicy(Qt.CustomContextMenu)
                b.customContextMenuRequested.connect(lambda at, b=b, k=k: self.menu(k).exec(b.mapToGlobal(at)))
            self.group.addButton(b)
            self.grid.addWidget(b, len(self.items) // 3, len(self.items) % 3)
            self.items[k] = b
        if self.viewer.relief["id"] not in self.items:
            self.viewer.relief["id"] = next(iter(TX.BUILTIN))
        self.sync()

    def menu(self, key: str) -> QMenu:
        m = QMenu(self)
        m.addAction(tr("Quitar de la lista"), lambda: self.drop(key))
        return m

    def drop(self, key: str) -> None:
        TX.remove(self.v.cfg, key)
        self.fill()
        self.ui.brush()
        self.ui.say("Quitada de la lista. Lo que ya has esculpido con ella no cambia")

    def bring(self) -> None:
        """Una imagen del disco pasa a ser un dibujo más."""
        path = self.v._open_path(tr("Una foto o un dibujo"), tr("Imágenes") + " (" + " ".join("*." + e for e in TX.EXTS) + ")")
        if path:
            self.add(path)

    def add(self, path: str) -> None:
        def end(key, err):
            if err is not None:
                return self.ui.say(str(err) if isinstance(err, ValueError) else "No se ha podido guardar el relieve")
            self.fill()
            self.choose(key)
            self.ui.say("Relieve hecho de tu imagen, guardado en este equipo")
        self.v.work(lambda: TX.add(self.v.cfg, path), end, "Preparando el relieve…")          # no cambia la figura: sin paso en el historial

    def finer(self) -> None:
        if self.v.sel:
            self.v.press("subdivide")

    # ------------------------------------------------------------ ajustes
    def choose(self, key: str) -> None:
        self.viewer.relief["id"] = key
        self.ui.brush()

    def set(self, **kw) -> None:
        r = self.viewer.relief
        if "stamp" in kw:
            r["stamp"] = kw.pop("stamp")
        r["own"].setdefault(r["id"], {}).update(kw)
        self.ui.brush()

    def sync(self) -> None:
        vw = self.viewer
        now = vw.texture()
        for k, b in self.items.items():
            b.setChecked(k == now["id"])
        for k, b in self.way.items():
            b.setChecked(k == now["stamp"])
        self.size.setVisible(not now["stamp"])
        for w, k, top in ((self.size, "size", vw.figure() / 3), (self.deep, "deep", vw.figure() / 12), (self.turn, "turn", None)):
            if top:
                w.range(0.5 if k == "size" else 0.05, max(top, now[k], 1.0))
            w.put(now[k])
        bad = vw.kind == "texture" and vw.coarse()
        self.note.setVisible(bad)
        self.more.setVisible(bad)
        if bad:
            self.note.setText(tr("La malla de esta parte es gruesa para un dibujo tan pequeño: saldrá borroso. Hazlo más grande, o subdivídela."))


class Sheet(QFrame):
    """En el marco de siempre la ficha se abre desde la barra."""
    def __init__(self, ui, card: TextureCard):
        super().__init__(ui.v, Qt.Popup)
        self.setObjectName("fmSheet")
        self.setStyleSheet(f"QFrame#fmSheet {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; }}")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 14)
        self.lay.addWidget(card)
        self.setFixedWidth(300)

    def open_at(self, b: QPushButton) -> None:
        self.adjustSize()
        self.move(b.mapToGlobal(b.rect().bottomLeft()))
        self.show()
