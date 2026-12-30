"""VECTOR: interfaz de la simetría en vivo y de la unidad del grosor de trazo (enganches en vector.py y en el lienzo).

Aparte de vector.py para que esa ventana solo tenga enganches de una línea:
- `fill_menu(view, menu)`: el menú «Simetría» de la barra (sobre el grupo elegido o, si no, la capa activa).
- `paint_axes(canvas, p)`: los ejes de cada simetría sobre el lienzo, discontinuos (no se imprimen ni exportan).
- Unidad del grosor (`doc["view"]["stroke_unit"]`: px, mm o pt; solo presentación, el documento guarda px):
  `to_ui`/`to_px` para los campos de grosor, `apply_unit(view)` y `add_unit_menu(view, menu)`.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QInputDialog

import vector_geom as VG
import vector_model as VM
import vector_ops as VO
import vector_symmetry as VSY

UNITS = {"px": ("px", 1.0, 2), "mm": ("mm", 96 / 25.4, 2), "pt": ("pt", 96 / 72, 2)}
UNIT_NAMES = {"px": "Píxeles (px)", "mm": "Milímetros (mm)", "pt": "Puntos (pt)"}
AXIS_COLOR = QColor(0, 190, 255)


# ------------------------------------------------------------------ unidad del grosor

def unit(doc: dict | None) -> str:
    u = ((doc or {}).get("view") or {}).get("stroke_unit", "px")
    return u if u in UNITS else "px"


def to_ui(doc, px: float) -> float:
    return float(px) / UNITS[unit(doc)][1]


def to_px(doc, value: float) -> float:
    return float(value) * UNITS[unit(doc)][1]


def apply_unit(view) -> None:
    """Sufijo y decimales de los campos de grosor según la unidad del documento."""
    suffix, _f, dec = UNITS[unit(view.doc)]
    for sp in (getattr(view, "f_sw", None), getattr(view, "c_sw", None)):
        if sp is not None:
            sp.blockSignals(True)
            sp.setSuffix(" " + suffix)
            sp.setDecimals(dec)
            sp.setSingleStep(0.5 if suffix == "px" else 0.05 if suffix == "mm" else 0.25)
            sp.blockSignals(False)


def set_unit(view, u: str) -> None:
    if u not in UNITS or view.doc is None:
        return
    view.canvas.set_view_opt("stroke_unit", u)
    apply_unit(view)
    view._refresh_panels()
    view.st_msg.setText(f"Grosor del trazo en {UNIT_NAMES[u].lower()}")


def add_unit_menu(view, menu) -> None:
    sub = menu.addMenu("Unidad del grosor de trazo")
    cur = unit(view.doc)
    for u, name in UNIT_NAMES.items():
        a = sub.addAction(name, lambda u=u: set_unit(view, u))
        a.setCheckable(True)
        a.setChecked(u == cur)


# ------------------------------------------------------------------ simetría

def target(view) -> dict | None:
    """El grupo elegido (uno solo) o, si no, la capa activa."""
    doc, c = view.doc, view.canvas
    if doc is None:
        return None
    if len(c.sel) == 1:
        n, _, _ = VM.find(doc, next(iter(c.sel)))
        if n is not None and n.get("type") == "group":
            return n
    lay, _, _ = VM.find(doc, c.active_layer) if c.active_layer else (None, None, None)
    return lay if lay is not None else VM.layers(doc)[-1]


def _center(view, g: dict, on_selection: bool = False) -> tuple[float, float]:
    """Centro (coordenadas de dentro del grupo): la mesa actual, o la caja de lo elegido."""
    doc, c = view.doc, view.canvas
    box = VO.bbox_of(doc, c.sel) if (on_selection and c.sel) else None
    if box:
        wx, wy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    else:
        k = c.current_artboard()
        if k >= 0:
            a = doc["artboards"][k]
            wx, wy = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
        else:
            wx, wy = c.to_world(c.width() / 2, c.height() / 2)
    return VG.apply(VG.inv(VG.world_matrix(doc, g["id"])), wx, wy)


def set_mode(view, mode: str | None, n: int | None = None) -> None:
    g = target(view)
    if g is None:
        return
    if mode is None:
        view._do("Quitar simetría", lambda tx: VO.set_symmetry(tx, view.doc, g["id"], None))
        view.st_msg.setText("Sin simetría")
        return
    old = VSY.normalize(g.get("symmetry"))
    cx, cy = (old["cx"], old["cy"]) if old else _center(view, g)
    sym = VSY.make(mode, cx, cy, n=n or (old["n"] if old else 6), angle=old["angle"] if old else 0.0)
    view._do("Simetría", lambda tx: VO.set_symmetry(tx, view.doc, g["id"], sym))
    where = "la capa" if g.get("layer") else "el grupo"
    view.st_msg.setText(f"Simetría: {VSY.MODES[mode].lower()} en {where} «{g.get('name', '')}». Lo que dibujes "
                        "ahí se repite.")


def _ask_n(view) -> None:
    g = target(view)
    old = VSY.normalize(g.get("symmetry")) if g else None
    n, ok = QInputDialog.getInt(view, "Simetría radial", "Número de copias:", old["n"] if old else 6,
                                VSY.N_MIN, VSY.N_MAX)
    if ok:
        set_mode(view, old["mode"] if old and old["mode"] in ("radial", "kaleido") else "radial", n)


def _recenter(view, on_selection: bool) -> None:
    g = target(view)
    old = VSY.normalize(g.get("symmetry")) if g else None
    if not old:
        return
    cx, cy = _center(view, g, on_selection)
    sym = dict(old, cx=cx, cy=cy)
    view._do("Centro de la simetría", lambda tx: VO.set_symmetry(tx, view.doc, g["id"], sym))


def _angle(view) -> None:
    g = target(view)
    old = VSY.normalize(g.get("symmetry")) if g else None
    if not old:
        return
    a, ok = QInputDialog.getDouble(view, "Simetría", "Ángulo de los ejes (grados):", old["angle"], -360, 360, 1)
    if ok:
        view._do("Ángulo de la simetría", lambda tx: VO.set_symmetry(tx, view.doc, g["id"], dict(old, angle=a)))


def expand(view) -> None:
    g = target(view)
    if g is None or not VSY.has(g):
        return
    ids = view._do("Expandir simetría", lambda tx: VO.expand_symmetry(tx, view.doc, g["id"])) or []
    view.st_msg.setText(f"Simetría expandida: {len(ids)} objeto(s) nuevos")


def fill_menu(view, menu) -> None:
    menu.clear()
    g = target(view)
    if g is None:
        return
    cur = VSY.normalize(g.get("symmetry"))
    where = "Capa" if g.get("layer") else "Grupo"
    head = menu.addAction(f"{where}: {g.get('name', '')}")
    head.setEnabled(False)
    a = menu.addAction("Sin simetría", lambda: set_mode(view, None))
    a.setCheckable(True)
    a.setChecked(cur is None)
    for mode, name in VSY.MODES.items():
        label = name + (f" ({cur['n']})" if cur and cur["mode"] == mode and mode in ("radial", "kaleido") else "")
        a = menu.addAction(label, lambda mode=mode: set_mode(view, mode))
        a.setCheckable(True)
        a.setChecked(bool(cur) and cur["mode"] == mode)
    menu.addSeparator()
    menu.addAction("Número de copias radiales…", lambda: _ask_n(view))
    for act, fn in (("Centro en la mesa de trabajo", lambda: _recenter(view, False)),
                    ("Centro en lo elegido", lambda: _recenter(view, True)),
                    ("Ángulo de los ejes…", lambda: _angle(view)),
                    ("Expandir en objetos", lambda: expand(view))):
        menu.addAction(act, fn).setEnabled(cur is not None)
    menu.addSeparator()
    hint = menu.addAction("Va en el grupo elegido o en la capa activa: lo que dibujes en ella se repite en vivo.")
    hint.setEnabled(False)


def paint_axes(canvas, p) -> None:
    """Ejes de cada simetría del documento sobre el lienzo (guía en pantalla, fuera del dibujo)."""
    doc = canvas.doc
    if doc is None:
        return
    import vector_big as VBG
    groups = [n for n in VBG.once(canvas, "symmetry", lambda: [n for n in VM.flat(doc["root"]) if n.get("symmetry")]) if n.get("visible", True)]
    if not groups:
        return
    length = (canvas.width() + canvas.height()) / max(canvas.zoom, 1e-6)
    p.save()
    pen = QPen(AXIS_COLOR, 1, Qt.DashLine)
    pen.setCosmetic(True)
    p.setPen(pen)
    for g in groups:
        m = VG.world_matrix(doc, g["id"])
        sym = VSY.normalize(g["symmetry"])
        if sym is None:
            continue
        for a, b in VSY.axes(sym, length):
            sa = canvas.to_screen(*VG.apply(m, *a))
            sb = canvas.to_screen(*VG.apply(m, *b))
            p.drawLine(QPointF(*sa), QPointF(*sb))
        cx, cy = canvas.to_screen(*VG.apply(m, sym["cx"], sym["cy"]))
        p.drawEllipse(QPointF(cx, cy), 4, 4)
    p.restore()
