"""Ventana de Edits: texto con formato y texto en arco en la capa `text` (D4; el pintor es `edits_text`).

El cuadro de texto es el `RichTextBox` de Graphics (mismos tramos, mismos botones N K S T, color y A+/A−); al
escribir guarda `text` y `runs` (solo si hay formato propio, `G.clean_runs`). «Curvar» = `on_path.bend`.
`EditsView` solo llama a `build` y `show`.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox

import graphics_engine as G
import graphics_richtext_ui as GRT
import settings_link as SL
from studio import Section, SliderRow

ALIGN = {"left": SL.tr("Alinear a la izquierda"), "center": SL.tr("Centrado"),
         "right": SL.tr("Alinear a la derecha")}


def _el(lay: dict) -> dict:
    return {"text": lay.get("text", ""), "runs": lay.get("runs"), "font": lay.get("font", "Arial"),
            "color": lay.get("color", "#ffffff"), "bold": bool(lay.get("bold")), "italic": bool(lay.get("italic"))}


def build(view, box) -> None:
    """Sustituye el cuadro de texto simple por el de formato y añade alineación y curvar."""
    view.txt.hide()
    view.txt_rich = GRT.RichTextBox({"text": ""})
    view.txt_rich.setFixedHeight(72)
    view.txt_rich.edited.connect(lambda: _edited(view))
    view.txt_bar = GRT.selection_bar(view.txt_rich, lambda: [])
    view.txt_align = QComboBox()
    for k, label in ALIGN.items():
        view.txt_align.addItem(label, k)
    view.txt_align.currentIndexChanged.connect(
        lambda i: view._set_prop("align", view.txt_align.itemData(i), True))
    view.txt_bend = SliderRow("bend", SL.tr("Curvar"), -100, 100, 1, 0)
    view.txt_bend.setToolTip("El texto sigue un arco: a la derecha, hacia arriba; a la izquierda, hacia abajo; "
                             "en los extremos, un círculo entero")
    view.txt_bend.changed.connect(lambda k, val, f: _set_path(view, "bend", float(val), f))
    view.txt_flip = QCheckBox(SL.tr("Por dentro del arco"))
    view.txt_flip.toggled.connect(lambda on: _set_path(view, "flip", bool(on), True))
    i = box.indexOf(view.txt)
    box.insertWidget(i + 1, view.txt_rich)
    box.insertLayout(i + 2, view.txt_bar)
    box.addWidget(view.txt_align)                               # tras fuente, tamaño, color y posición
    view.txt_arc = Section(SL.tr("Curvar"), open_=False)       # plegado: no está en la maqueta EditsMezcla
    view.txt_arc.lay.addWidget(view.txt_bend)
    view.txt_arc.lay.addWidget(view.txt_flip)
    box.addWidget(view.txt_arc)
    _style(view.txt_rich, "#ffffff")


def _style(box, color: str) -> None:
    """Fondo del cuadro con los tonos del estilo común: oscuro con texto claro, claro con texto oscuro."""
    import theme as T
    col = G.qcolor(color)
    bg = T.either(T.SURFACE_2, "INK") if col.lightness() >= 140 else T.either(T.TEXT_STRONG, "WHITE")
    box.setStyleSheet(f"QTextEdit {{ background: {bg}; color: {col.name()}; border: 1px solid {T.EDGE}; "
                      "border-radius: 6px; padding: 2px; }")
    box.theme_changed = lambda: _style(box, color)


def _edited(view) -> None:
    lay = view._layer()
    if not lay or lay.get("kind") != "text":
        return
    runs = G.clean_runs(view.txt_rich.runs())
    text = "".join(r.get("t", "") for r in view.txt_rich.runs())
    if runs:
        lay["runs"] = runs
    else:
        lay.pop("runs", None)
    lay["text"] = None      # que _set_prop vea el cambio aunque solo cambie el formato
    view._set_prop("text", text, False, delay=True)


def _set_path(view, key, value, final) -> None:
    lay = view._layer()
    if not lay or lay.get("kind") != "text":
        return
    op = dict(lay.get("on_path") or {"bend": 0.0, "flip": False})
    op[key] = value
    view._set_prop("on_path", op if float(op.get("bend", 0)) else None, final)


def show(view, lay: dict) -> None:
    box = view.txt_rich
    if box.el.get("text") != lay.get("text", "") or box.el.get("runs") != lay.get("runs") or \
            box.el.get("font") != lay.get("font"):
        box.el = _el(lay)
        box.load()
    _style(box, lay.get("color", "#ffffff"))
    view.txt_align.blockSignals(True)
    view.txt_align.setCurrentIndex(max(0, list(ALIGN).index(lay.get("align", "left"))
                                       if lay.get("align", "left") in ALIGN else 0))
    view.txt_align.blockSignals(False)
    op = lay.get("on_path") or {}
    view.txt_bend.set_value(float(op.get("bend", 0)))
    view.txt_flip.blockSignals(True)
    view.txt_flip.setChecked(bool(op.get("flip")))
    view.txt_flip.blockSignals(False)
