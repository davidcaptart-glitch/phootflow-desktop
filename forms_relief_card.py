"""«Grabar y relieve» en FORMS (lámina «Grabar», D-386 y D-392): la tarjeta de la derecha y el marco que se arrastra sobre la pieza.

Con la herramienta en la mano se toca una cara y se escribe, o se trae un dibujo; se prueba sin cambiar la receta y «Grabar» lo deja. Uno ya puesto se cambia igual al
elegirlo en el árbol. Los contornos los hace `relief_art`; el sólido y la revisión, `forms.occt_relief`; los avisos, `forms.relief`.
"""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QButtonGroup, QFontComboBox, QHBoxLayout, QLineEdit, QMenu, QToolButton, QVBoxLayout, QWidget

import relief_art as RA
import settings_link as SL
import render_icons as RI
import theme as T
from forms import relief as RL
from textos import claro

tr = SL.tr
TOOL = "text3d"
KEYS = ("deep", "depth", "angle", "way", "center", "move", "to", "gap", "around")
EDGES = (((-1, 0), "Al borde izquierdo"), ((1, 0), "Al borde derecho"), ((0, 1), "Al borde de arriba"), ((0, -1), "Al borde de abajo"))
AIR = 1.0                                                      # mm alrededor de un agujero al rodearlo; se cambia en la tarjeta
WEIGHTS = ((400, "Normal"), (700, "Negrita"), (900, "Muy gruesa"))
GRIP = 9                                                       # px


def fresh(art: dict | None = None) -> dict:
    return {**copy.deepcopy(RL.START), "art": art or dict(RA.TEXT), "spot": None}


def of(f: dict) -> dict:
    """Lo de una operación ya puesta."""
    return {**{k: copy.deepcopy(f.get(k, RL.START[k])) for k in KEYS}, "art": copy.deepcopy(f["art"]), "spot": {"ref": f["face"], "p": f["p"]}}


def spot(face: dict, p) -> dict:
    if not face.get("ref"):
        raise ValueError("Esta cara no se puede seguir: elige otra")
    return {"ref": copy.deepcopy(face["ref"]), "p": [round(float(x), 6) for x in p]}


def ready(m: dict) -> bool:
    return bool(m["spot"]) and (m["art"]["kind"] == "drawing" or bool(m["art"]["text"].strip()))


def data(m: dict) -> dict:
    """Lo elegido, como datos de la operación. `ValueError` si el texto o el dibujo no valen."""
    return {"face": copy.deepcopy(m["spot"]["ref"]), "p": list(m["spot"]["p"]), **{k: copy.deepcopy(m[k]) for k in KEYS}, "art": RA.clean(m["art"]),
            "shapes": RL.packed(RA.regions(m["art"]))}


def seen(r: dict | None, fid: str) -> dict | None:
    """Lo que ha medido el motor de esa operación, haya salido o no."""
    if not r:
        return None
    return (r.get("reliefs") or {}).get(fid) or next((f.get("info") for f in r["failed"] if f["feature"] == fid), None)


# ------------------------------------------------------------------ los arreglos
def scaled(m: dict, k: float) -> dict:
    a = {**m["art"], "size": round(m["art"]["size"] * k, 2)}
    return {**m, "art": a}


def middle(m: dict) -> dict:
    return {**m, "center": True, "move": [0.0, 0.0], "to": [0, 0]}


def beside(m: dict, to) -> dict:
    """Pegado a ese borde; si ya lo estaba a uno de los otros dos, a la esquina."""
    new = [a or b for a, b in zip(to, m["to"])]
    return {**m, "center": True, "to": new, "move": [0.0 if a else b for a, b in zip(new, m["move"])]}


def two_lines(words: str) -> str | None:
    """El texto partido por el espacio que deja las dos líneas más parecidas."""
    if "\n" in words or " " not in words.strip():
        return None
    cuts = [i for i, c in enumerate(words) if c == " "]
    i = min(cuts, key=lambda i: abs(i - len(words) / 2))
    return words[:i].rstrip() + "\n" + words[i:].lstrip()


def fixes(m: dict, info: dict, w: dict, least: float | None) -> list[tuple[str, dict]]:
    """[(lo que dice el botón, cómo queda)] para un aviso."""
    out = []
    if w["key"] == "past":
        if w["scale"]:
            size = w["size"][0 if w["lines"] else 1]
            out.append((tr("Reducirlo a {} mm").format(RL.mm(size)), scaled(m, w["scale"])))
            t = two_lines(m["art"]["text"]) if m["art"]["kind"] == "text" and w["lines"] else None
            if t:
                out.append((tr("En dos líneas"), {**m, "art": {**m["art"], "text": t}}))
        elif any(m["move"]) or any(m["to"]) or not m["center"]:
            out.append((tr("Centrarlo en la cara"), middle(m)))
    elif w["key"] == "holes":
        d = RL.dodge(info)
        if d:
            a = math.radians(float(m["angle"]) if isinstance(m["angle"], (int, float)) else 0)
            mv = [round(m["move"][0] + d[0] * math.cos(a) - d[1] * math.sin(a), 2), round(m["move"][1] + d[0] * math.sin(a) + d[1] * math.cos(a), 2)]
            way = tr("Subirlo") if d[1] > 0 else tr("Bajarlo") if d[1] < 0 else tr("Moverlo")
            out.append((f"{way} {RL.mm(max(map(abs, d)))} mm", {**m, "move": mv}))
        out.append((tr("Rodear el agujero") if info["holes"] == 1 else tr("Rodear los agujeros"), {**m, "around": AIR}))
    elif w["key"] == "thin":
        art = RA.widen(m["art"], w["least"])
        if art:
            words = tr("Engordar a {}").format(RL.mm(w["least"])) if art["size"] == m["art"]["size"] else tr("Letra de {} mm").format(RL.mm(art["size"]))
            out.append((words, {**m, "art": art}))
    elif w["key"] == "wall":
        if w["depth"]:
            out.append((tr("Grabar {} mm").format(RL.mm(w["depth"])), {**m, "depth": w["depth"]}))
        out.append((tr("Hacerlo en relieve"), {**m, "deep": False}))
    return out


# ------------------------------------------------------------------ dibujitos de los botones
@T.picture
def _icon(name: str, on: bool) -> QIcon:
    from forms_canvas import ACCENT
    px = QPixmap(108, 56)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    hot, body = QColor(ACCENT if on else T.MUTED), QColor(T.LINE_STRONG if hasattr(T, "LINE_STRONG") else T.LINE)
    if name in ("deep", "raised"):
        up = name == "raised"
        s = [(4, 24), (4, 12), (18, 12), (18, 5 if up else 18), (36, 5 if up else 18), (36, 12), (50, 12), (50, 24)]
        p.setBrush(body)
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(*q) for q in s]))
        p.setPen(QPen(hot, 2))
        p.drawPolyline(QPolygonF([QPointF(*q) for q in s[2:6]]))
    elif name in ("wrap", "straight"):
        p.setPen(QPen(body, 5))
        p.drawArc(QRectF(6, 10, 42, 34), 25 * 16, 130 * 16)
        p.setPen(QPen(hot, 2))
        if name == "wrap":
            p.drawArc(QRectF(4, 5, 46, 40), 45 * 16, 90 * 16)
        else:
            p.drawLine(14, 5, 40, 5)
            for x in (18, 27, 36):
                p.drawLine(x, 5, x, 11)
    elif name.startswith("open") or name.startswith("ends"):
        way = name.split(":")[1]
        z = [(8, 21), (20, 8), (31, 17), (45, 6)]
        if name.startswith("ends"):
            z = [(8, 20), (27, 8), (46, 20)]
        round_ = way != "flat"
        q = QPainterPath(QPointF(*z[0]))
        for a in z[1:]:
            q.lineTo(*a)
        d = {"left": -3, "right": 3}.get(way, 0)
        p.setPen(QPen(body, 8, Qt.SolidLine, Qt.RoundCap if round_ else Qt.FlatCap, Qt.RoundJoin if round_ else Qt.MiterJoin))
        p.drawPath(q.translated(0, d))
        p.setPen(QPen(hot, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(q)
    else:
        way = name.split(":")[1]
        r = {"in": 6, "out": 10, "center": 8}[way]
        p.setPen(QPen(body, 5))
        p.drawEllipse(QPointF(27, 14), r, r)
        p.setPen(QPen(hot, 1.8))
        p.drawEllipse(QPointF(27, 14), 8, 8)
    p.end()
    px.setDevicePixelRatio(2)
    return QIcon(px)


def _cards(ui, name: str, items, now, done) -> None:
    """Botones con dibujo, uno al lado de otro."""
    from forms_canvas import ACCENT
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    g = QButtonGroup(box)
    for key, pic, words in items:
        b = QToolButton()
        on = key == now
        b.setText(tr(words))
        b.setIcon(_icon(pic, on))
        b.setIconSize(QSize(54, 28))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setCheckable(True)
        b.setChecked(on)
        b.setCursor(Qt.PointingHandCursor)
        b.setAccessibleName(f"{tr(name)}: {tr(words)}")
        b.setSizePolicy(b.sizePolicy().horizontalPolicy().Expanding, b.sizePolicy().verticalPolicy())
        b.setStyleSheet(f"QToolButton {{ background: {T.SURFACE_2}; border: 1px solid {ACCENT if on else T.LINE}; border-radius: 9px; padding: 5px 2px; min-width: 40px; max-width: 400px; min-height: 50px; max-height: 60px; "
                        f"color: {T.TEXT_STRONG if on else T.MUTED}; font-size: 12px; }}")
        b.clicked.connect(lambda _=0, k=key: done(k) if k != now else b.setChecked(True))
        g.addButton(b)
        lay.addWidget(b, 1)
        ui.card[f"{name}:{key}"] = b
    ui.p_lay.addWidget(box)


def _slide(ui, name: str, value, lo: float, hi: float, done) -> None:
    """El deslizador de debajo de una medida. Mientras se tira solo cambia el número; al soltar se prueba."""
    if not isinstance(value, (int, float)):
        return                                                 # es una cuenta con parámetros: la mandan ellos
    from PySide6.QtWidgets import QSlider

    from forms_canvas import ACCENT
    from forms_panels import written
    s = QSlider(Qt.Horizontal)
    s.setRange(round(lo * 10), max(round(hi * 10), round(value * 10), round(lo * 10) + 1))
    s.setValue(round(value * 10))
    s.setAccessibleName(tr(name))
    s.setStyleSheet(f"QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {T.SURFACE_4}; }} QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }} "
                    f"QSlider::handle:horizontal {{ background: {RI.STRONG}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}")
    e = ui.card[name]

    def end():
        if s.value() != round(value * 10):
            done(s.value() / 10)
    s.valueChanged.connect(lambda x: (e.setText(written(x / 10)), None if s.isSliderDown() else end()))
    s.sliderReleased.connect(end)
    ui.card[name + ":deslizador"] = s
    ui.p_lay.addWidget(s)


# ------------------------------------------------------------------ la tarjeta
def fill(ui, m: dict, use, info: dict | None, bad: str = "", fid: str = "") -> None:
    """`use(m)` pone lo cambiado. `fid`: la operación, si ya está puesta."""
    import forms_prefs as FPR
    from forms_hole_card import _field, _seg
    from forms_panels import button, label
    v, lay, art = ui.v, ui.p_lay, m["art"]
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    ui.rel_say, ui.rel_warns, ui.rel_fix = [], [], []

    def put(**k):
        if not ui.hole_look:
            use({**m, **k})

    def draw(**k):
        if not ui.hole_look:
            use({**m, "art": {**art, **k}})
    if not m["spot"]:
        lay.addWidget(label("Toca una cara de la pieza y escribe."))
    words = art["kind"] == "text"
    _seg(ui, (("text", "Texto", ""), ("drawing", "Diseño", "Un dibujo de VECTOR o un SVG")), art["kind"], lambda k: _swap(v, m, k, use), "Qué pones")
    if words:
        e = ui.rel_text = QLineEdit(art["text"].replace("\n", " / "))
        e.setPlaceholderText(tr("Escribe aquí"))
        e.setAccessibleName(tr("Texto"))
        e.setToolTip(tr("Para pasar a otra línea, escribe «/» entre espacios"))
        if fid:
            e.editingFinished.connect(lambda: _said(e) != art["text"] and _said(e).strip() and draw(text=_said(e)))
        else:
            e.textEdited.connect(lambda _t: v.type_relief(_said(e), e.cursorPosition()))
        lay.addWidget(e)
        if v.rel_at is not None and not fid:
            e.setFocus()
            e.setCursorPosition(v.rel_at)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        f = ui.rel_font = QFontComboBox()
        f.setCurrentFont(QFont(art["font"]))
        f.setAccessibleName(tr("Letra"))
        f.setMinimumWidth(60)
        f.activated.connect(lambda _i: draw(font=f.currentFont().family()))
        h.addWidget(f, 3)
        from PySide6.QtWidgets import QComboBox
        w = ui.rel_weight = QComboBox()
        for k, t in WEIGHTS:
            w.addItem(tr(t), k)
        w.setCurrentIndex(min(range(len(WEIGHTS)), key=lambda i: abs(WEIGHTS[i][0] - art["weight"])))
        w.setAccessibleName(tr("Grosor de la letra"))
        w.activated.connect(lambda _i: draw(weight=w.currentData()))
        h.addWidget(w, 2)
        lay.addWidget(row)
    else:
        ui._row(art["name"], button("Cambiar…", lambda: _bring(v, m, use), "Un dibujo de VECTOR o un SVG"))
        if art["lines"]:
            _lines(ui, art, draw)
    lay.addWidget(label("CÓMO", "fmLbl"))
    _cards(ui, "Cómo", ((True, "deep", "Hundido"), (False, "raised", "Relieve")), m["deep"], lambda k: put(deep=k))
    _field(ui, "Profundidad" if m["deep"] else "Altura", m["depth"], lambda x: put(depth=x))
    room = info["depth"] + info["left"] if m["deep"] and info and info.get("left") else 10.0
    _slide(ui, "Profundidad" if m["deep"] else "Altura", m["depth"], 0.1, min(room, 20.0), lambda x: put(depth=x))
    if info and info["kind"] in ("cylinder", "cone"):
        lay.addWidget(label("EN UNA CARA CURVA", "fmLbl"))
        _cards(ui, "En una cara curva", (("wrap", "wrap", "Envolver"), ("straight", "straight", "Recto")), m["way"], lambda k: put(way=k))
        lay.addWidget(label("Envolver conserva las medidas alrededor de la pieza." if m["way"] == "wrap" else "Recto baja derecho, como un sello: a los lados se estira."))
    elif info and info["kind"] != "plane":
        lay.addWidget(label(tr("En {} va recto, como un sello: a los lados se estira.").format(tr(RL.CURVED[info["kind"]]))))
    lay.addWidget(label("DÓNDE", "fmLbl"))
    _field(ui, "Alto de la letra" if words else "Ancho", art["size"], lambda x: draw(size=x))
    _field(ui, "Giro", m["angle"], lambda x: put(angle=x), tip="Grados")
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    mid = ui.rel_mid = button("Centrar en la cara", lambda: put(**{k: middle(m)[k] for k in ("center", "move", "to")}))
    mid.setEnabled(not m["center"] or any(m["move"]) or any(m["to"]))
    side = ui.rel_side = button("Alinear a un borde", lambda: None, "Se queda pegado aunque la pieza cambie de tamaño")
    menu = QMenu(side)
    for to, t in EDGES:
        a = menu.addAction(tr(t), lambda to=to: use(beside(m, to)))
        a.setCheckable(True)
        a.setChecked(any(x and x == y for x, y in zip(to, m["to"])))
    side.setMenu(menu)
    h.addWidget(mid, 1)
    h.addWidget(side, 1)
    lay.addWidget(row)
    if any(m["to"]):
        _field(ui, "Hasta el borde", m["gap"], lambda x: put(gap=x))
    if m["around"]:
        _field(ui, "Libre al rodear", m["around"], lambda x: put(around=x), tip="Lo que se deja sin tocar alrededor de cada agujero, en mm. Con 0 no se rodea")
    if info:
        _notes(ui, m, info, bad, use, FPR)
    elif bad:
        _box(ui, "", bad, True)
    elif ready(m) and not fid:
        _box(ui, "", tr("Probando…"))
    _least(ui, FPR)
    if fid:
        lay.addWidget(button("Quitarlo", lambda: v.delete(fid), "Ctrl+Z lo devuelve"))
        return
    many = ui.rel_warns
    ui.rel_go = button(("Grabar" if m["deep"] else "Poner el relieve") if not many else ("Grabar igual" if m["deep"] else "Ponerlo igual"), v.apply, "Intro", True)
    ui.rel_go.setEnabled(bool(info and not bad))
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    ui.rel_all = None
    if len([w for w in many if fixes(m, info, w, FPR.least("line"))]) > 1:
        ui.rel_all = button(tr("Probar los {} arreglos").format(len(many)), v.fix_relief, "El primero de cada aviso, uno detrás de otro. Se ve en la pieza y no graba nada", True)
        ui.rel_go.setObjectName("")
        h.addWidget(ui.rel_go, 1)
        h.addWidget(ui.rel_all, 2)
    else:
        h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
        h.addWidget(ui.rel_go, 2)
    lay.addWidget(row)


def _said(e) -> str:
    return "\n".join(x.strip() for x in e.text().split(" / ")) if " / " in e.text() else e.text()


def _swap(v, m: dict, kind: str, use) -> None:
    if kind == "text":
        use({**m, "art": {**RA.TEXT, "text": ""} if not m.get("words") else m["words"]})
    else:
        _bring(v, m, use)


def _bring(v, m: dict, use) -> None:
    p = v.ask_drawing()
    if not p:
        return v.changed.emit()                                  # el botón vuelve a donde estaba
    try:
        art, said = RA.load(p)
    except (OSError, ValueError) as e:
        from textos import claro
        v.ui.say(claro(e))
        return v.changed.emit()
    if said:
        v.ui.say(" ".join(said))
    keep = m["art"] if m["art"]["kind"] == "text" else m.get("words")
    use({**m, "art": art, **({"words": keep} if keep else {})})


def _lines(ui, art: dict, draw) -> None:
    from forms_hole_card import _field
    from forms_panels import button, label
    ln, lay = art["line"], ui.p_lay
    how = lambda **k: draw(line={**ln, **k})  # noqa: E731
    _field(ui, "Grosor de la línea", ln["width"], lambda x: how(width=x))
    _slide(ui, "Grosor de la línea", ln["width"], 0.1, 5.0, lambda x: how(width=x))
    if any(not x["closed"] for x in art["lines"]):
        lay.addWidget(label("HACIA DÓNDE · LÍNEAS ABIERTAS", "fmLbl"))
        _cards(ui, "Líneas abiertas", [(k, f"open:{k}", t) for k, t in RA.OPEN.items()], ln["open"], lambda k: how(open=k))
    if any(x["closed"] for x in art["lines"]):
        lay.addWidget(label("HACIA DÓNDE · LÍNEAS CERRADAS", "fmLbl"))
        _cards(ui, "Líneas cerradas", [(k, f"closed:{k}", t) for k, t in RA.CLOSED.items()], ln["closed"], lambda k: how(closed=k))
    lay.addWidget(label("PUNTAS Y ESQUINAS", "fmLbl"))
    _cards(ui, "Puntas", [(k, f"ends:{k}", t) for k, t in RA.ENDS.items()], ln["ends"], lambda k: how(ends=k))
    if art["fills"]:
        lay.addWidget(label("El grosor es solo para las líneas. Los rellenos van tal cual."))
    try:
        most = RA.touch(art)
    except ValueError:
        most = None
    if most:
        box = _box(ui, "Dos líneas se juntan", tr("Con {} mm se tocan. Puedes dejarlo unido.").format(RL.mm(ln["width"])))
        box.addWidget(button(tr("Bajar a {}").format(RL.mm(most)), lambda: how(width=most)))


def _box(ui, title: str, text: str, bad: bool = False):
    from PySide6.QtWidgets import QFrame

    from forms_panels import label
    f = QFrame()
    f.setObjectName("fmWarn" if bad else "fmFloat")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(10, 8, 10, 8)
    if title:
        lay.addWidget(label(title, "fmTitle"))
    w = label(text)
    w.setStyleSheet(f"color: {T.TEXT_STRONG};")
    lay.addWidget(w)
    ui.p_lay.addWidget(f)
    ui.rel_say.append(f"{title}. {text}" if title else text)
    return lay


def warns(m: dict, info: dict) -> list[dict]:
    """Los avisos de `relief.warn` con los mínimos del usuario."""
    import forms_prefs as FPR
    try:
        thin = RA.stroke(RA.regions(m["art"])) if FPR.least("line") else None
    except ValueError:
        thin = None
    return RL.warn(info, thin, FPR.least("line"), FPR.least("wall"), "El texto" if m["art"]["kind"] == "text" else "El dibujo")


def _notes(ui, m: dict, info: dict, bad: str, use, FPR) -> None:
    from forms_panels import button
    ws = ui.rel_warns = warns(m, info)
    for w in ws:
        lay = _box(ui, w["title"], w["text"], w["bad"])
        row = QHBoxLayout()
        if w["key"] == "thin" and m["art"]["kind"] == "text":
            row.addWidget(button("Otra letra", lambda: ui.rel_font.showPopup()))
        for words, new in fixes(m, info, w, FPR.least("line")):
            b = button(words, lambda new=new: use(new))
            row.addWidget(b)
            ui.rel_fix.append(b)
        row.addStretch(1)
        lay.addLayout(row)
    if bad and not any(w["bad"] for w in ws):
        _box(ui, "", bad, True)
    if not ws and not bad:
        _box(ui, "Cabe y aguanta" if info["deep"] and info.get("left") else "Cabe", RL.fine(info))


def _least(ui, FPR) -> None:
    """Los mínimos, que pone el taller. Vacíos no avisan."""
    from forms_hole_card import _field
    from forms_panels import label
    ui.p_lay.addWidget(label("TUS MÍNIMOS", "fmLbl"))

    def put(k, x):
        if ui.hole_look:
            return
        try:
            FPR.set_least(k, None if x is None else float(x))
        except (TypeError, ValueError):
            return ui.say("Aquí va un número en milímetros")
        ui.v.changed.emit()
    _field(ui, "Trazo", FPR.least("line"), lambda x: put("line", x), "sin poner", "El trazo más fino que hace tu máquina, en mm")
    _field(ui, "Pared", FPR.least("wall"), lambda x: put("wall", x), "sin poner", "Lo mínimo que quieres que quede debajo, en mm")
    ui.p_lay.addWidget(label("Los pones tú o tu taller. Sin ellos no se avisa."))


# ------------------------------------------------------------------ el marco sobre la pieza
class Grip:
    """El marco con sus asas: dentro mueve, una esquina cambia el tamaño y la de arriba gira. Hasta soltar solo se dibuja; al soltar se prueba."""

    def __init__(self, canvas, m: dict, info: dict, use):
        self.c, self.m, self.info, self.use = canvas, m, info, use
        a = math.radians(self.angle)
        fr = {k: np.array(v, float) for k, v in info["frame"].items()}
        self.o, self.n = fr["o"], fr["n"]
        self.x0, self.y0 = fr["x"] * math.cos(a) - fr["y"] * math.sin(a), fr["x"] * math.sin(a) + fr["y"] * math.cos(a)
        self.half = np.array(info["size"], float) / 2
        self.hold, self.d, self.k, self.turn = "", np.zeros(2), 1.0, 0.0

    @property
    def angle(self) -> float:
        return float(self.m["angle"]) if isinstance(self.m["angle"], (int, float)) else 0.0

    def _at(self, x, y):
        """El cursor en el plano que toca la cara, en mm desde el centro del dibujo, sin girar."""
        ray = self.c._part_ray(x, y)
        if not ray:
            return None
        o, u = ray
        k = float(u @ self.n)
        if abs(k) < 0.05:
            return None
        q = o + u * float((self.o - o) @ self.n) / k - self.o
        return np.array([q @ self.x0, q @ self.y0])

    def points(self) -> dict:
        """Las asas en la pieza."""
        a = math.radians(self.angle + self.turn)
        c, s = math.cos(a), math.sin(a)
        X, Y = self.x0 * c + self.y0 * s, self.y0 * c - self.x0 * s
        o = self.o + self.x0 * self.d[0] + self.y0 * self.d[1]
        h = self.half * self.k
        out = {f"size{i}": o + X * h[0] * i[0] + Y * h[1] * i[1] for i in ((-1, -1), (1, -1), (1, 1), (-1, 1))}
        out["turn"] = o + Y * (h[1] + max(2.0, 0.35 * float(h.max())))
        out["top"] = o + Y * h[1]
        return out

    def hit(self, x, y) -> str:
        i, vx, vy = self._pane(x, y)
        ps = self.points()
        for k in ("turn", *(k for k in ps if k.startswith("size"))):
            q = self._screen(i, ps[k])
            if q is not None and math.hypot(q[0] - vx, q[1] - vy) <= GRIP + 3:
                return k
        p = self._at(x, y)
        if p is None:
            return ""
        a = math.radians(self.angle)
        q = np.array([p[0] * math.cos(a) + p[1] * math.sin(a), p[1] * math.cos(a) - p[0] * math.sin(a)])
        face = self.c.face_at(x, y)
        return "move" if (abs(q) <= self.half).all() and face is not None and abs(float((np.array(face[1]) - self.o) @ self.n)) < max(self.half.max(), 5) else ""

    def _pane(self, x, y):
        for i, (px, py, w, h) in self.c.layout3d.rects(self.c.width(), self.c.height()).items():
            if px <= x < px + w and py <= y < py + h:
                return i, x - px, y - py
        return 0, x, y

    def _screen(self, i, p):
        from forms_canvas import GZ, UP
        _, _, w, h = self.c.layout3d.rects(self.c.width(), self.c.height())[i]
        q, ok = GZ.project(self.c.layout3d.cams[i], w, h, UP @ np.array(p, float))
        return q[0] if ok[0] else None

    def press(self, x, y) -> bool:
        self.hold, p = self.hit(x, y), self._at(x, y)
        if not self.hold or p is None:
            self.hold = ""
            return False
        self.p0 = p
        return True

    def move(self, x, y, free: bool = False) -> None:
        p = self._at(x, y)
        if p is None:
            return
        if self.hold == "move":
            self.d = p - self.p0
            if not free and self.m["center"]:                      # se pega al centro de la cara
                now = [v if isinstance(v, (int, float)) else 0.0 for v in self.m["move"]]
                for i in (0, 1):
                    if abs(now[i] + self.d[i]) < 0.02 * min(self.info["face"][i], 200):
                        self.d[i] = -now[i]
        elif self.hold == "turn":
            a = math.degrees(math.atan2(p[1], p[0]) - math.atan2(self.p0[1], self.p0[0]))
            t = self.angle + a
            near = round(t / 15) * 15
            self.turn = (near if not free and abs(t - near) < 4 else t) - self.angle
        else:
            self.k = max(0.05, float(np.linalg.norm(p) / max(np.linalg.norm(self.p0), 1e-6)))
        self.c.update()

    def release(self) -> None:
        kind, self.hold = self.hold, ""
        m = copy.deepcopy(self.m)
        if kind == "move" and np.linalg.norm(self.d) > 1e-3:
            m["move"] = [round((a if isinstance(a, (int, float)) else 0.0) + float(b), 2) + 0.0 for a, b in zip(m["move"], self.d)]
        elif kind == "turn" and abs(self.turn) > 0.01:
            m["angle"] = round((self.angle + self.turn + 180) % 360 - 180, 1) + 0.0
        elif kind.startswith("size") and abs(self.k - 1) > 1e-3:
            m = scaled(m, self.k)
        else:
            return
        self.use(m)

    def cursor(self, x, y):
        k = self.hit(x, y)
        return {"": None, "move": Qt.SizeAllCursor, "turn": Qt.PointingHandCursor}.get(k, Qt.SizeFDiagCursor)

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import ACCENT
        ps = self.points()
        cs = [ps[k] for k in ps if k.startswith("size")]
        still = not self.hold
        box = self.info.get("box")
        if still and box:
            for side in box:
                line(side, ACCENT, 1.4, Qt.DashLine)
        else:
            line([*cs, cs[0]], ACCENT, 1.6, Qt.DashLine)
            a = math.radians(self.angle + self.turn)
            X, Y = self.x0 * math.cos(a) + self.y0 * math.sin(a), self.y0 * math.cos(a) - self.x0 * math.sin(a)
            o = self.o + self.x0 * self.d[0] + self.y0 * self.d[1]
            for lp in self.loops():
                q = lp * self.k
                line(o + q[:, :1] * X + q[:, 1:] * Y, ACCENT, 1.6)
        line([ps["top"], ps["turn"]], ACCENT, 1.2)
        for c in cs:
            dot(c, RI.STRONG, 4.5)
        dot(ps["turn"], ACCENT, 5.5)
        info, m = self.info, self.m
        if self.hold == "turn":
            say = f"{RL.mm(round(self.angle + self.turn, 1))}°"
        elif self.hold == "move":
            say = " · ".join(RL.mm(round(float(b) + (a if isinstance(a, (int, float)) else 0), 1)) for a, b in zip(m["move"], self.d)) + " mm"
        else:
            a, b = (float(x) * self.k for x in info["size"])
            say = f"{RL.mm(round(a, 1))} × {RL.mm(round(b, 1))} mm"
            if still:
                say += f" · {RL.mm(info['depth'])} " + (tr("hundido") if m["deep"] else tr("en relieve"))
        self.c._tag(p, cam, w, h, ps["size(1, -1)"], say, ACCENT)

    def loops(self) -> list:
        try:
            regs = RA.regions(self.m["art"])
        except ValueError:
            return []
        out = [RA.points(lp, 5) for r in regs for lp in (r["outer"], *r["holes"])]
        return [np.vstack([q, q[:1]]) for q in out[:120]]


# ------------------------------------------------------------------ lo de la ventana (`forms_view.FormsView` hereda de aquí)
class ReliefMixin:
    rel_at: int | None = None                                    # dónde estaba el cursor del texto, mientras se escribe
    rel_fixed: list | None = None                                # los avisos ya arreglados con «Probar los arreglos»

    def ask_drawing(self) -> str:
        return self._open_path(tr("Un dibujo de VECTOR o un SVG"), "Dibujos (*.pfvector *.svg)")

    def use_relief(self, m: dict) -> None:
        """Lo elegido en la tarjeta, o la cara tocada: se prueba, sin cambiar la receta."""
        self.rel, self.trial, self.rel_at, self.rel_fixed = m, None, None, None
        self.preview()

    def fix_relief(self) -> None:
        """«Probar los arreglos»: el primero de cada aviso, volviendo a medir después de cada uno."""
        self.rel_fixed = []
        self._next_fix()

    def _next_fix(self) -> None:
        import forms_prefs as FPR
        t, done = self.trial, self.rel_fixed
        info = seen(t, t["trial"]) if t and t["asked"] == self.rel else None
        for w in warns(self.rel, info) if info else ():
            got = fixes(self.rel, info, w, FPR.least("line")) if w["key"] not in done and w.get("depth", 1) else ()      # sin fondo bastante, pasarlo a relieve lo decide quien graba
            if got:
                self.rel, self.trial, self.rel_at = got[0][1], None, None
                done.append(w["key"])
                return self.preview()
        self.rel_fixed = None
        if info and warns(self.rel, info):
            self.ui.say("Arreglado lo que se podía. Queda algún aviso: míralo en la tarjeta")

    def type_relief(self, words: str, at: int) -> None:
        """Mientras se escribe: se prueba al parar un momento."""
        self.rel, self.rel_at = {**self.rel, "art": {**self.rel["art"], "text": words}}, at
        if not hasattr(self, "_rel_t"):
            self._rel_t = QTimer(self, singleShot=True, interval=350, timeout=self.preview)
        self._rel_t.start()

    def _try_relief(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.rel
        if not ready(m):
            self.trial = None
            self._show()
            return
        if self.trial and self.trial["asked"] == m:
            return self.changed.emit()
        from forms import doc as D
        try:
            ask = data(m)
        except ValueError as e:
            self.trial = None
            self._show()
            return self.ui.say(claro(e))

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.rel != m:                                  # ha cambiado mientras tanto
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
            elif self.rel_fixed is not None:
                self._next_fix()
        self.work(lambda: self.s.trial(lambda p: D.add(p, "relief", **ask)), end)

    def change_relief(self, fid: str, m: dict) -> None:
        """Otro texto, otro sitio u otra altura en uno ya puesto: un paso de Ctrl+Z."""
        from forms import doc as D
        try:
            new = data(m)
        except ValueError as e:
            return self.ui.say(claro(e))
        self.change("Cambiar el relieve", lambda p: D.get(p, fid).update(new), typed=True)

    def put_relief(self) -> None:
        from forms import doc as D
        if not ready(self.rel):
            raise ValueError("Toca una cara de la pieza y escribe algo")
        if self.trial is None or self.trial_bad() or self.trial["asked"] != self.rel:
            raise ValueError(self.trial_bad() or "Espera un momento: aún está calculando")
        d = data(self.rel)
        self.rel_at = None
        self.change("Grabar" if d["deep"] else "Relieve", lambda p: D.add(p, "relief", **d), then=lambda: self.set_tool("select"))

    def relief_grip(self) -> None:
        """El marco, si lo que se está poniendo o lo elegido es un grabado."""
        f, m, use, info = self.feature(), None, None, None
        if self.tool == TOOL and self.trial and self.trial["asked"] == self.rel:
            m, use, info = self.rel, self.use_relief, seen(self.trial, self.trial["trial"])
        elif self.tool == "select" and f and f["type"] == "relief":
            m, use, info = of(f), lambda n, k=f["id"]: self.change_relief(k, n), seen(self.s.result, f["id"])
        self.v.stamp = Grip(self.v, m, info, use) if info else None


def name_of(f: dict) -> str:
    return RA.label(f["art"]) if f.get("art") else ""
