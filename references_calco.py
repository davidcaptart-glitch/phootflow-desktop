"""Calco bajo el lienzo (Vector y Graphics) y la puerta al colocar una referencia en el diseño (R-2, R-5).

El calco = una referencia semitransparente detrás de la página para dibujar encima. **No es un elemento del
diseño**: vive en las opciones de vista del documento (Vector: `doc["view"]["calco"]`, Graphics: `d["calco"]`), así
que nunca se elige, no se exporta, no sale en el PDF ni al compartir (los exportadores no la conocen). Forma:
`{path, ref, opacity, rect: [x, y, w, h], page}` (rect en coordenadas del lienzo; `page` = página de Graphics).

- `make(ruta, id, rect_de_la_página, opacidad)` = encajada (sin deformar) en la página; `fit` la vuelve a encajar.
- `paint(painter, calco)` = la pinta (imagen en caché por archivo y fecha); un archivo que falta no pinta nada.
- `CalcoRow` = la fila especial al final de Capas (ámbar, candado): «Calco · ref.», opacidad, «Ajustar a la
  página» y «Quitar calco».
- `guard_drop(parent, ruta, cfg, doc)` = al soltar o pegar una imagen en el diseño: si es una referencia «Solo
  referencia» de algún tablero, pregunta (calco / es mía / no) con `references_ui.ask_place`.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout

import icons as I
import theme as T
from references import model as RM

DEFAULT_OPACITY = 0.35
FREE = "free"                 # guard_drop: no es una referencia, se coloca como siempre
_IMG: dict = {}


def fit_rect(iw: float, ih: float, page) -> list[float]:
    """La imagen encajada en la página (x, y, w, h), centrada y sin deformar."""
    x, y, w, h = page
    if iw <= 0 or ih <= 0:
        return [x, y, w, h]
    s = min(w / iw, h / ih)
    return [x + (w - iw * s) / 2, y + (h - ih * s) / 2, iw * s, ih * s]


def image(path: str) -> QImage:
    try:
        st = os.stat(path)
    except OSError:
        return QImage()
    key = (path, st.st_mtime, st.st_size)
    img = _IMG.get(key)
    if img is None:
        r = QImageReader(path)
        r.setAutoTransform(True)
        s = r.size()
        if s.isValid() and max(s.width(), s.height()) > 3000:
            k = 3000 / max(s.width(), s.height())
            r.setScaledSize(s * k)
        img = r.read()
        if len(_IMG) > 8:
            _IMG.clear()
        _IMG[key] = img
    return img


def make(path: str, ref: str, page, opacity: float = DEFAULT_OPACITY, page_index: int = 0) -> dict:
    img = image(path)
    return {"path": os.path.abspath(path), "ref": ref, "opacity": float(opacity),
            "rect": fit_rect(img.width(), img.height(), page), "page": int(page_index)}


def fit(calco: dict, page) -> dict:
    img = image(calco["path"])
    c = dict(calco)
    c["rect"] = fit_rect(img.width(), img.height(), page)
    return c


def valid(calco) -> bool:
    return isinstance(calco, dict) and bool(calco.get("path")) and len(calco.get("rect") or []) == 4


def key(calco) -> tuple:
    if not valid(calco):
        return ()
    return (calco["path"], round(float(calco.get("opacity", DEFAULT_OPACITY)), 3), tuple(calco["rect"]))


def paint(p, calco) -> None:
    if not valid(calco):
        return
    img = image(calco["path"])
    if img.isNull():
        return
    p.save()
    p.setOpacity(max(0.05, min(1.0, float(calco.get("opacity", DEFAULT_OPACITY)))))
    p.drawImage(QRectF(*[float(v) for v in calco["rect"]]), img)
    p.restore()


# ---------------------------------------------------------------------- fila en Capas
class CalcoRow(QFrame):
    """Fila especial al final de Capas: no es una capa del diseño. Señales: `opacityChanged(0..1)`, `fitRequested`,
    `removeRequested`."""
    opacityChanged = Signal(float)
    fitRequested = Signal()
    removeRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("calcoRow")
        self.setStyleSheet(f"QFrame#calcoRow {{ background: {T.SURFACE_2}; border: 1px solid {T.WARN}; "
                           f"border-radius: 4px; }} QFrame#calcoRow QLabel {{ border: none; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(4)
        top = QHBoxLayout()
        lock = QLabel()
        lock.setPixmap(I.icon("lock", 14, T.WARN).pixmap(14, 14))
        top.addWidget(lock)
        self.title = QLabel("Calco")
        self.title.setStyleSheet(f"color: {T.WARN};")
        top.addWidget(self.title, 1)
        self.op_label = QLabel()
        self.op_label.setObjectName("muted")
        top.addWidget(self.op_label)
        v.addLayout(top)
        note = QLabel("Siempre debajo de todo, bloqueado y fuera del diseño: no se elige, no se exporta, no sale en "
                      "el PDF ni al compartir.")
        note.setObjectName("faint")
        note.setWordWrap(True)
        v.addWidget(note)
        row = QHBoxLayout()
        row.addWidget(QLabel("Opacidad del calco"))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(5, 100)
        self.slider.valueChanged.connect(self._op)
        row.addWidget(self.slider, 1)
        v.addLayout(row)
        btns = QHBoxLayout()
        for text, sig in (("Ajustar a la página", self.fitRequested), ("Quitar calco", self.removeRequested)):
            b = QPushButton(text)
            b.setObjectName("ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, s=sig: s.emit())
            btns.addWidget(b)
        v.addLayout(btns)
        self.hide()

    def show_for(self, calco) -> None:
        if not valid(calco):
            self.hide()
            return
        name = os.path.basename(calco["path"])
        self.title.setText(f"Calco · {name}")
        self.title.setToolTip(calco["path"])
        op = round(float(calco.get("opacity", DEFAULT_OPACITY)) * 100)
        self.slider.blockSignals(True)
        self.slider.setValue(op)
        self.slider.blockSignals(False)
        self.op_label.setText(f"{op} % · no se exporta")
        self.show()

    def _op(self, v: int) -> None:
        self.op_label.setText(f"{v} % · no se exporta")
        self.opacityChanged.emit(v / 100)


# ---------------------------------------------------------------------- colocar en el diseño (R-5)
def find_reference(path: str, cfg_dir: str):
    """(tablero, ficha) de una imagen que es referencia «Solo referencia» de algún tablero, o (None, None)."""
    target = os.path.normcase(os.path.abspath(path))
    for b in RM.boards(cfg_dir):
        for it in b.items:
            if it["kind"] == "image" and it["ref_only"] and \
                    os.path.normcase(os.path.abspath(b.path_of(it))) == target:
                return b, it
    return None, None


def guard_drop(parent, path: str, cfg_dir: str, doc: str = "") -> str | None:
    """`FREE` si no es una referencia (se coloca como siempre); si lo es, pregunta: RM.CALCO (ponerla como calco),
    RM.OWN (es mía: colocarla, ya sin la marca) o None (no ponerla)."""
    b, it = find_reference(path, cfg_dir)
    if b is None:
        return FREE
    import references_ui as RU
    return RU.ask_place(parent, b, it["id"], doc)


# ---------------------------------------------------------------------- Graphics: el calco fuera del diseño
SIDE = "calcos.json"


def load_side(folder: str, doc_id: str):
    """El calco de un diseño de Graphics, guardado aparte (`<diseños>/calcos.json`): ni el historial ni el JSON del
    diseño lo llevan, así que no viaja al exportar, compartir ni copiar el diseño."""
    import json
    try:
        with open(os.path.join(folder, SIDE), encoding="utf-8") as f:
            c = (json.load(f) or {}).get(doc_id)
    except (OSError, ValueError):
        return None
    return c if valid(c) else None


def save_side(folder: str, doc_id: str, calco) -> None:
    import json
    p = os.path.join(folder, SIDE)
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f) or {}
    except (OSError, ValueError):
        data = {}
    if valid(calco):
        data[doc_id] = calco
    else:
        data.pop(doc_id, None)
    os.makedirs(folder, exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
