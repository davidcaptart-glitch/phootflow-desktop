"""NIGHTLIFE STUDIO N4 — propiedades y menús de las capas «Atmósfera» y «Movimiento» de Edits (Qt).

El motor está en `night_atmos` (sin Qt). Aquí solo: las dos páginas de propiedades (se enseñan los reguladores que
usa cada efecto, `ATMOS_CTRLS`/`MOTION_CTRLS`), los menús «Atmósfera nocturna» y «Movimiento nocturno» (con los
looks de `PRESETS`) y la lista de fotos de la ráfaga. `edits.py` solo llama a `build`, `load` y `fill_menu`.
Sin colores ni QSS propios: el botón de color lleva una muestra del color elegido como icono.
"""
from __future__ import annotations

import os

from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QLabel

import edits_engine as EE
import night_atmos as NA

PCT = ("x", "y")     # se guardan 0..1 y se enseñan en %


def _label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("meta")
    lab.setWordWrap(True)
    return lab


def _swatch(color: str):
    from PySide6.QtGui import QColor, QIcon, QPixmap
    pm = QPixmap(14, 14)
    pm.fill(QColor(color))
    return QIcon(pm)


def _slider(view, key: str):
    from studio import SliderRow
    label, lo, hi = NA.CTRL_RANGES[key]
    neutral = (NA.ATMOS_DEFAULTS.get(key) if key in NA.ATMOS_DEFAULTS else NA.MOTION_DEFAULTS.get(key, lo))
    neutral = float(neutral) * (100 if key in PCT else 1)
    sr = SliderRow(key, label, lo, hi, 1, neutral)
    sr.changed.connect(lambda k, val, f: view._set_prop(k, float(val) / 100 if k in PCT else
                                                         (int(val) if k == "count" else float(val)),
                                                         f, delay=not f))
    return sr


def build(view, page) -> None:
    """Las dos páginas de propiedades (`page` es el `page(name)` de `EditsView._build_prop_pages`)."""
    # ---------------------------------------------------------------- atmósfera
    lay = page("atmosphere")
    view.na_atmo = QComboBox()
    for k, name in NA.ATMOS.items():
        view.na_atmo.addItem(name, k)
    view.na_atmo.activated.connect(lambda i: (view._set_prop("atmo", view.na_atmo.itemData(i), True),
                                              _sync(view, view._layer())))
    lay.addWidget(view.na_atmo)
    view.na_look = QComboBox()
    view.na_look.addItem("Aplicar un look de atmósfera…", "")
    for name in NA.PRESETS:
        view.na_look.addItem(name, name)
    view.na_look.activated.connect(lambda i: apply_preset(view, view.na_look.itemData(i)))
    lay.addWidget(view.na_look)
    from studio import _btn
    view.na_color = _btn("Color de la luz…", "ghost")
    view.na_color.clicked.connect(lambda: view._pick_color("color"))
    lay.addWidget(view.na_color)
    view.na_aw = {}
    for key in ("amount", "count", "spread", "angle", "size", "density", "x", "y", "protect"):
        sr = _slider(view, key)
        lay.addWidget(sr)
        view.na_aw[key] = sr
    view.na_afaces = QCheckBox("Nunca sobre las caras")
    view.na_afaces.toggled.connect(lambda on: view._set_prop("faces", bool(on), True))
    lay.addWidget(view.na_afaces)
    lay.addWidget(_label("Láser y focos se ven más donde hay humo («Humo»). «Proteger a las personas» deja la "
                         "atmósfera detrás de la gente; las caras quedan siempre limpias. Pinta su máscara (Mayús+B) "
                         "para afinar."))

    # ---------------------------------------------------------------- movimiento
    lay = page("motion")
    view.na_motion = QComboBox()
    for k, name in NA.MOTIONS.items():
        view.na_motion.addItem(name, k)
    view.na_motion.activated.connect(lambda i: (view._set_prop("motion", view.na_motion.itemData(i), True),
                                                _sync(view, view._layer())))
    lay.addWidget(view.na_motion)
    view.na_mw = {}
    for key in ("amount", "angle", "count", "threshold", "x", "y", "protect"):
        sr = _slider(view, key)
        lay.addWidget(sr)
        view.na_mw[key] = sr
    view.na_mfaces = QCheckBox("Caras nítidas")
    view.na_mfaces.toggled.connect(lambda on: view._set_prop("faces", bool(on), True))
    lay.addWidget(view.na_mfaces)
    view.na_blend = QComboBox()
    for k, name in NA.BURST_BLENDS.items():
        view.na_blend.addItem(name, k)
    view.na_blend.activated.connect(lambda i: view._set_prop("burst_blend", view.na_blend.itemData(i), True))
    lay.addWidget(view.na_blend)
    view.na_paths = _btn("Fotos de la ráfaga…", "ghost")
    view.na_paths.clicked.connect(lambda: pick_burst(view))
    lay.addWidget(view.na_paths)
    view.na_paths_lbl = _label("")
    lay.addWidget(view.na_paths_lbl)
    view.na_mhelp = _label("")
    lay.addWidget(view.na_mhelp)


MOTION_HELP = {
    "zoom": "Explosión de zoom desde el origen; el sujeto y las caras quedan nítidos.",
    "drag": "Flash con obturación lenta: la escena se arrastra y las luces dejan rastro, también por encima del "
            "sujeto; el sujeto queda congelado por el flash.",
    "trails": "Solo las luces se alargan (focos, neones, pantallas). «Qué luces» elige a partir de qué brillo.",
    "ghosts": "Copias tenues del sujeto detrás de él, en la dirección del movimiento.",
    "burst": "Elige otras fotos de la misma ráfaga: se alinean con esta (las que no encajan se saltan) y se funden. "
             "Esta foto manda en el sujeto y las caras.",
}


def _sync(view, lay) -> None:
    """Enseña solo los reguladores del efecto elegido."""
    if not lay:
        return
    if lay["kind"] == "atmosphere":
        used = set(NA.ATMOS_CTRLS.get(lay.get("atmo", "laser"), ())) | {"protect"}
        for key, sr in view.na_aw.items():
            sr.setVisible(key in used)
        view.na_color.setVisible(lay.get("atmo") != "neon")
    elif lay["kind"] == "motion":
        m = lay.get("motion", "zoom")
        used = set(NA.MOTION_CTRLS.get(m, ())) | ({"protect"} if m != "ghosts" else set())
        for key, sr in view.na_mw.items():
            sr.setVisible(key in used)
        for w in (view.na_blend, view.na_paths, view.na_paths_lbl):
            w.setVisible(m == "burst")
        view.na_mhelp.setText(MOTION_HELP.get(m, ""))


def load(view, lay) -> None:
    """Pinta los controles con la capa elegida (desde `_show_props`)."""
    if lay["kind"] == "atmosphere":
        view.na_atmo.setCurrentIndex(max(0, view.na_atmo.findData(lay.get("atmo", "laser"))))
        view.na_look.setCurrentIndex(0)
        for key, sr in view.na_aw.items():
            v = lay.get(key, NA.ATMOS_DEFAULTS.get(key, 0))
            sr.set_value(float(v) * (100 if key in PCT else 1))
        view.na_color.setIcon(_swatch(lay.get("color", "#ffffff")))
        view.na_afaces.blockSignals(True)
        view.na_afaces.setChecked(bool(lay.get("faces", True)))
        view.na_afaces.blockSignals(False)
    else:
        view.na_motion.setCurrentIndex(max(0, view.na_motion.findData(lay.get("motion", "zoom"))))
        for key, sr in view.na_mw.items():
            v = lay.get(key, NA.MOTION_DEFAULTS.get(key, 0))
            sr.set_value(float(v) * (100 if key in PCT else 1))
        view.na_mfaces.blockSignals(True)
        view.na_mfaces.setChecked(bool(lay.get("faces", True)))
        view.na_mfaces.blockSignals(False)
        view.na_blend.setCurrentIndex(max(0, view.na_blend.findData(lay.get("burst_blend", "mean"))))
        paths = lay.get("paths") or []
        missing = sum(1 for p in paths if not os.path.isfile(p))
        view.na_paths_lbl.setText((f"{len(paths)} foto(s) más en la ráfaga" if paths else
                                   "Sin otras fotos: elige las de la misma ráfaga.") +
                                  (f" · ⚠ {missing} no se encuentran" if missing else ""))
    _sync(view, lay)


def apply_preset(view, name: str) -> None:
    lay = view._layer()
    if not name or not lay or lay["kind"] != "atmosphere":
        return
    lay.update(NA.PRESETS[name])
    lay["name"] = name
    view._commit("Look de atmósfera: " + name.lower())
    view.request()
    view._show_props()


def pick_burst(view) -> None:
    lay = view._layer()
    if not lay or lay["kind"] != "motion":
        return
    start = os.path.dirname(getattr(view, "path", "") or "") if getattr(view, "path", None) else ""
    import engine as E
    exts = " ".join(f"*{e}" for e in sorted(set(E.RAW_EXT) | set(EE.IMAGE_EXT)))
    files, _ = QFileDialog.getOpenFileNames(view, "Otras fotos de la ráfaga", start, f"Fotos ({exts})")
    if files:
        lay["paths"] = files
        view._commit("Fotos de la ráfaga")
        view.request()
        view._show_props()


def add(view, kind: str, **params) -> None:
    """Nueva capa de atmósfera o movimiento (con un look si se da)."""
    if getattr(view, "doc", None) is None:
        return
    name = params.pop("_name", None)
    lay = EE.add_layer(view.doc, kind, **params)
    if name:
        lay["name"] = name
    view.layer_id = lay["id"]
    view._commit("Nueva capa: " + lay["name"].lower())


def fill_menu(view, menu) -> None:
    """Submenús «Atmósfera nocturna» y «Movimiento nocturno» en un menú de capas de Edits."""
    am = menu.addMenu("Atmósfera nocturna (láser, neón, humo, focos)")
    for k, name in NA.ATMOS.items():
        am.addAction(name, lambda k=k: add(view, "atmosphere", atmo=k, **({"color": "#b9a8ff"} if k == "haze" else
                                                                           {"color": "#fff4e0"} if k == "spot" else {})))
    am.addSeparator()
    for name, p in NA.PRESETS.items():
        am.addAction(name, lambda p=p, name=name: add(view, "atmosphere", _name=name, **p))
    mm = menu.addMenu("Movimiento nocturno (zoom, arrastre, estelas…)")
    for k, name in NA.MOTIONS.items():
        mm.addAction(name, lambda k=k: add(view, "motion", motion=k))
