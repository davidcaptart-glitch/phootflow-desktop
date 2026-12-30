"""Engastar gemas en FORMS: la tarjeta de la derecha, con las que ya hay y las que se van a poner, y cómo se ven en el lienzo.

Con la herramienta en la mano: se toca la cara donde va la primera, se prueba (sin cambiar nada) y «Engastar» la deja en la receta. Un cambio en la tarjeta de una
ya puesta = un paso de Ctrl+Z. La cuenta de qué cabe la hace el motor (`forms.occt_gems`); la talla y el color de cada gema, `jewelry.stones`.
"""
from __future__ import annotations

import copy
import functools

import numpy as np
from PySide6.QtWidgets import QCheckBox, QFrame, QVBoxLayout

import settings_link as SL
import theme as T
from forms import doc as D
from forms import gems as GM
from forms import params as PA
from jewelry import stones as ST

tr = SL.tr
PUT = ("gem_one", "gem_many")                 # ponen gemas
TOOLS = (*PUT, "gem_size", "gem_off")
HINT = {"gem_one": "Toca la cara donde va la gema", "gem_many": "Toca la cara donde va la primera", "gem_size": "Toca la gema que quieres cambiar",
        "gem_off": "Toca la gema que quieres quitar"}
OURS = "Esa gema es de la joya de partida: se cambia en Joyería, y aquí llega ya cambiada"


def fresh(one: bool = False) -> dict:
    s = ST.clean({"cut": "brilliant", "w": 1.0})
    return {**GM.START, "count": 1 if one else GM.START["count"], "stone": {k: s[k] for k in ("table", "crown", "pavilion", "girdle")}, "across": False, "spot": None}


def follow(f: dict, p, gems: list[dict], across: bool = False) -> list[float]:
    """Hacia dónde sigue la hilera desde un punto de una cara: alrededor de su eje si lo tiene, y alejándose de la gema más cercana."""
    p = np.array(p, float)
    if f["kind"] == "plane":
        fr = f["frame"]
        x, y = np.array(fr["x"], float), np.array(fr["y"], float)
        c = np.array(f["center"], float) - p
        d = x if abs(c @ x) >= abs(c @ y) else y
        n = np.cross(x, y)
        d = d * (1 if c @ d >= 0 else -1)
    else:                                                       # un aro, un tubo, una moldura: alrededor de su eje
        at, ax = (np.array(v, float) for v in (f.get("round") or (f.get("at") or f["center"], f.get("axis") or (0, 0, 1))))
        r = p - at
        n = r - ax * (r @ ax)
        n = n / (np.linalg.norm(n) or 1)
        d = np.cross(ax, n)
        d = d if np.linalg.norm(d) > 1e-6 else np.array((1.0, 0, 0))
    if gems:
        near = min((np.array(g["o"], float) for g in gems), key=lambda o: np.linalg.norm(o - p))
        d = d * (-1 if (near - p) @ d > 1e-9 else 1)
    d = np.cross(n, d) if across else d
    return [float(v) for v in d / np.linalg.norm(d)]


def spot(face: dict, p) -> dict:
    """La cara tocada y el punto, para la operación. `ValueError` si esa cara no se puede seguir."""
    if not face.get("ref"):
        raise ValueError("Esta cara no se puede seguir: elige otra")
    return {"ref": copy.deepcopy(face["ref"]), "p": [round(float(x), 6) for x in p], "face": face}


def op(m: dict, gems: list[dict]) -> dict:
    """Lo elegido, como operación de la receta."""
    s = m["spot"]
    return {"face": copy.deepcopy(s["ref"]), "start": s["p"], "d": follow(s["face"], s["p"], gems, m["across"]),
            **{k: copy.deepcopy(m[k]) for k in ("count", "w", "w2", "gap", "hold", "both", "gem", "stone")}}


# ------------------------------------------------------------------ verlas
def shown(part: dict, common: dict, r: dict | None) -> list[dict]:
    """Todas las gemas de lo que se ve: {"of" = su operación o «», "id", "gem", "stone", "w", "o", "n", "x"}."""
    try:
        out = [{**g, "of": ""} for g in GM.standing(part, D.values(part, common))] if r else []
    except PA.ParamError:
        out = []
    for fid, g in ((r or {}).get("gems") or {}).items():
        out += [{**a, "of": fid, "id": f"{fid}-{i}", "gem": g["gem"], "stone": g["stone"]} for i, a in enumerate(g["at"])]
    return out


@functools.lru_cache(64)
def _cut(cut: str, long: float, ratios: tuple, girdle: bool):
    return ST.mesh({"cut": cut, "w": 10.0, **({} if cut == "brilliant" else {"l": 10.0 * long}), **dict(ratios)}, girdle=girdle)


def mesh(g: dict, girdle: bool = True) -> tuple:
    """(puntos, normales, triángulos) de una gema en su sitio. `girdle=False` = para el pintor de piedras (`jewelry.stones.facets`)."""
    s = g["stone"]
    pos, tri, nrm = _cut(g.get("cut") or s.get("cut") or "brilliant", round((g.get("l") or g["w"]) / g["w"], 4), tuple(sorted((k, s[k]) for k in GM.ROUND if k in s)), girdle)
    n, x = np.array(g["n"], float), np.array(g["x"], float)
    m = np.stack([x, np.cross(n, x), n])
    return pos * (g["w"] / 10) @ m + np.array(g["o"], float), nrm @ m, tri


def color(gid: str) -> str:
    try:
        return ST.gem(gid)["color"]
    except KeyError:
        return "#FFFFFF"


# ------------------------------------------------------------------ la tarjeta
def _look(ui, m: dict, use) -> None:
    from forms_hole_card import _combo, _field, _seg
    many = m["count"] != 1
    _combo(ui, "Gema", [(g["id"], g["name"]) for g in ST.gems()], m["gem"], lambda k: use(gem=k), "Una gema se ve, pero no es metal: ni pesa ni se exporta")
    _field(ui, "Cuántas", m["count"], lambda n: use(count=n), tip="Por lado, si marcas el otro lado")
    if many:
        _field(ui, "De", m["w"], lambda n: use(w=n), tip="Ancho de la primera, en mm")
        _field(ui, "A", m["w"] if m.get("w2") is None else m["w2"], lambda n: use(w2=n), tip="Ancho de la última, en mm")
        _field(ui, "Hueco", m["gap"], lambda n: use(gap=n), tip="Metal entre una gema y la siguiente, en mm")
    else:
        _field(ui, "Ancho", m["w"], lambda n: use(w=n, w2=None))
    from forms_panels import label
    ui.p_lay.addWidget(label("CÓMO SE SUJETAN" if many else "CÓMO SE SUJETA", "fmLbl"))
    _seg(ui, [(k, t, "") for k, t in GM.HOLDS.items()], m["hold"], lambda k: use(hold=k), "Engaste")


def _tick(ui, key: str, text: str, on: bool, done) -> None:
    b = QCheckBox(tr(text))
    b.setChecked(on)
    b.toggled.connect(done)
    ui.card[key] = b
    ui.p_lay.addWidget(b)


def _note(ui, title: str, text: str, bad: bool = False):
    from forms_panels import label
    f = QFrame()
    f.setObjectName("fmWarn" if bad else "fmFloat")
    lay = QVBoxLayout(f)
    if title:
        lay.addWidget(label(title, "fmTitle"))
    w = label(text)
    w.setStyleSheet(f"color: {T.TEXT_STRONG};")
    lay.addWidget(w)
    ui.p_lay.addWidget(f)
    return w


def fill(ui, m: dict) -> None:
    """Las próximas, con la herramienta en la mano."""
    from forms_panels import button, label
    v = ui.v
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    use = lambda **k: None if ui.hole_look else v.use_gems({**v.gem, **k})  # noqa: E731
    n = m["count"]
    at = m["spot"]
    ui._row("Cara", label(tr("La tocada") if at else tr(HINT[v.tool]), "fmHint"))
    _look(ui, m, use)
    if n != 1:
        _tick(ui, "across", "De través", m["across"], lambda on: use(across=on))
    _tick(ui, "both", "Lo mismo al otro lado", bool(m["both"]), lambda on: use(both=on))
    r, bad = v.trial, v.trial_bad()
    if at and bad:
        ui.gem_say = _note(ui, "", bad, True)
    elif at and r:
        ui.gem_say = _note(ui, *GM.say(_near(r["gems"][r["trial"]])))
    elif at:
        ui.gem_say = _note(ui, "", tr("Probando…"))
    ui.p_lay.addWidget(label("Corta los asientos de verdad. Cada hilera se puede cambiar o quitar luego. Granos, chatones y garras son un dibujo de partida, no una medida de taller."))
    many = (n if isinstance(n, (int, float)) else 0) * (2 if m["both"] else 1)
    ui.gem_go = button(tr("Engastar {} gemas").format(int(many)) if many != 1 else "Engastar la gema", v.apply, "Intro", True)
    ui.gem_go.setEnabled(bool(at and r and not bad))
    ui.p_lay.addWidget(ui.gem_go)


def _near(g: dict) -> dict:
    n = g["each"]
    return {**g, "next": [(a, b) for i, (a, b) in enumerate(zip(g["at"], g["at"][1:])) if (i + 1) % n]}


def props(ui, f: dict) -> None:
    """Las de una operación ya puesta."""
    from forms_panels import button
    v, fid = ui.v, f["id"]
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    if f.get("loop"):                                          # un halo de Joyería: se reparte allí
        _note(ui, "Halo", tr("{} gemas alrededor de la central. Cuántas son y su tamaño se cambian en Joyería.").format(f["count"]))
        ui.p_lay.addWidget(button("Quitar estas gemas", lambda: v.delete(fid), "Y sus asientos. Ctrl+Z las devuelve"))
        return

    def use(**k):
        if not ui.hole_look:
            v.change("Engaste", lambda p: D.get(p, fid).update(k), typed=True)
    _look(ui, f, use)
    _tick(ui, "both", "Lo mismo al otro lado", bool(f.get("both")), lambda on: use(both=on))
    got = ((v.s.result or {}).get("gems") or {}).get(fid)
    if got:
        ui.gem_say = _note(ui, *GM.say(_near(got)))
    ui.p_lay.addWidget(button("Quitar estas gemas", lambda: v.delete(fid), "Y sus asientos. Ctrl+Z las devuelve"))
