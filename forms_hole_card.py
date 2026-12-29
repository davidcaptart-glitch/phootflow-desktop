"""La tarjeta del agujero de FORMS, en el panel de la derecha: liso o con rosca, su medida, cómo se hace y la cabeza del tornillo.

La misma para el agujero elegido en el árbol y para el próximo que se va a poner (con la herramienta en la mano). `fill` la pinta
en el panel y cada cambio llama a `use(agujero)` con el agujero entero (`forms.holes`): un cambio = un paso de Ctrl+Z.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLineEdit, QPushButton

import settings_link as SL
from forms import hardware as HW
from forms import holes as H
from forms import threads as TH

tr = SL.tr

HANDS = (("right", "Derecha (la normal)"), ("left", "Izquierda"))
HEADS = (("", "Sin hueco para la cabeza"), ("bore", "Cajeado"), ("sink", "Avellanado"), ("nut", "Hueco de tuerca"), ("bearing", "Alojamiento de rodamiento"))


def _seg(ui, items, now, done, name: str) -> None:
    f = QFrame()
    f.setObjectName("fmSeg")
    f.setAccessibleName(tr(name))
    lay = QHBoxLayout(f)
    lay.setContentsMargins(3, 3, 3, 3)
    lay.setSpacing(3)
    g = QButtonGroup(f)
    for k, t, tip in items:
        b = QPushButton(tr(t))
        b.setCheckable(True)
        b.setChecked(k == now)
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(tr(tip))
        b.clicked.connect(lambda _=0, k=k: k != now and done(k))
        g.addButton(b)
        lay.addWidget(b, 1)
        ui.card[f"{name}:{k}"] = b
    ui.p_lay.addWidget(f)


def _combo(ui, text: str, items, now, done, tip: str = "") -> None:
    c = QComboBox()
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)      # un nombre largo se corta: no ensancha el panel
    c.setMinimumContentsLength(8)
    for k, t in items:
        c.addItem(tr(t), k)
    c.setCurrentIndex(max(0, c.findData(now)))
    c.setToolTip(tr(tip))
    c.activated.connect(lambda _i: c.currentData() != now and done(c.currentData()))
    ui.card[text] = c
    ui._row(text, c)


def _field(ui, text: str, value, done, empty: str = "", tip: str = "", unit: str = "mm") -> None:
    from forms_panels import Measure
    e = Measure(value, ui.reads, unit, True)
    e.setPlaceholderText(tr(empty or unit))
    e.setToolTip(tr(tip or "Un número o una cuenta con tus parámetros"))
    was = e.text()

    def ahead(t):                                              # tecla a tecla: se ve la broca, sin cambiar nada
        try:
            v = None if not t.strip() and empty else ui.v.read(t)
        except ValueError:
            return ui.hole_ahead(None)
        ui.hole_look = True
        try:
            done(v)
        finally:
            ui.hole_look = False

    def go():
        t = e.text().strip()
        e.setModified(False)
        if t == go.was:
            return ui.hole_ahead(None)
        go.was = t
        if not t and empty:
            return done(None)
        try:
            v = ui.v.read(t)
        except ValueError as x:
            ui.say(str(x))
            e.setText(was)
            go.was = was
            ui.hole_ahead(None)
            return
        done(v)
    go.was = was
    e.textEdited.connect(ahead)
    e.editingFinished.connect(go)
    ui.card[text] = ui.fields[text] = e
    ui._row(text, e)


def pitch_name(rows: list, r: dict) -> str:
    text = H.num(r["pitch"]) + " mm"
    if len(rows) == 1:
        return text
    return text + (" · normal" if r is rows[0] else " · fino" if r["kind"] == "MF" else "")


def fill(ui, h: dict, take, look=None) -> None:
    """`take(agujero)` lo pone; `look(agujero)`, si se da, enseña cómo quedaría mientras se escribe (None = ya no)."""
    from forms_panels import label
    h = copy.deepcopy(h)
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, look or (lambda _h: None)

    def use(new: dict) -> None:
        if ui.hole_look:
            return ui.hole_ahead(new)
        new = copy.deepcopy(new)
        h.update(new)                                          # la tarjeta no se rehace hasta que la pieza sale: lo siguiente parte de esto
        take(new)

    def hint(text: str) -> None:
        ui.p_lay.addWidget(label(text))

    def part(key: str, **more) -> None:
        use({**h, key: {**h[key], **more}})
    t, hd = h["thread"], h["head"]
    _seg(ui, (("", "Liso", "Un taladro sin rosca"), ("thread", "Con rosca", "Para atornillar en la pieza"),
              ("insert", "Inserto", "Para meter en caliente una rosca de latón en una pieza impresa")), "thread" if t else "insert" if h.get("insert") else "",
         lambda k: use(H.with_thread(h, "M", "M6") if k == "thread" else H.with_insert(h, "M3") if k else H.without_thread(h)), "Agujero")
    if h.get("insert"):
        _combo(ui, "Inserto", [(k, k) for k in HW.INSERTS], h["insert"], lambda k: use(H.with_insert(h, k)))
    if t:
        kind = "M" if t["kind"] == "MF" else t["kind"]
        _combo(ui, "Rosca", [(k, TH.KINDS[k]) for k in H.SHOWN], kind,
               lambda k: use(H.with_thread(h, k, {"M": "M6", "G": "G 1/4", "UNC": "1/4", "UNF": "1/4", "Tr": "Tr 12"}[k])))
        _combo(ui, "Medida", [(s, s.replace(".", ",")) for s in TH.sizes(kind)], t["size"], lambda s: use(H.with_thread(h, kind, s)))
        rows = H.pitches(kind, t["size"])
        now = next(i for i, r in enumerate(rows) if r["kind"] == t["kind"] and abs(r["pitch"] - H.row(t)["pitch"]) < 1e-9)
        if len(rows) > 1:
            _combo(ui, "Paso", [(i, pitch_name(rows, r)) for i, r in enumerate(rows)], now,
                   lambda i: use(H.with_thread(h, rows[i]["kind"], t["size"], rows[i]["pitch"])))
        else:
            ui._row("Paso", label(pitch_name(rows, rows[0])))
        _combo(ui, "Mano", HANDS, t.get("hand", "right"), lambda k: part("thread", hand=k))
        _seg(ui, (("tap", "Para el taller", "El agujero de la broca, y la rosca apuntada: rápido"),
                  ("model", "Modelada", "La hélice de verdad, para imprimir en 3D")), t.get("make", "tap"), lambda k: part("thread", make=k), "Hecha")
        r = H.row(t)
        if t.get("make", "tap") == "tap":
            ui._row("Broca", label(f"Ø {H.num(r['drill'])} mm"))
            hint("La rosca queda apuntada, no dibujada: la hace el taller con su macho. No tiene hélice: en pantalla siempre se ve con su halo.")
        else:
            _field(ui, "Holgura", t.get("gap") or 0, lambda v: part("thread", gap=v), tip="Lo que se ensancha el diámetro para que el tornillo entre")
            hint("La hélice va en lo que exportes" + (". Aquí la ves simplificada, con su halo." if ui.v.s.simple else ".")
                 + " La holgura depende de tu impresora: haz antes una prueba pequeña.")
        _field(ui, "Fondo de rosca", t.get("depth"), lambda v: part("thread", depth=v), "todo el agujero")
        _field(ui, "Fondo de broca", h["depth"], lambda v: use({**h, "depth": v}), "pasante")
    else:
        _field(ui, "Diámetro", h["diameter"], lambda v: use({**h, "diameter": v}))
        _field(ui, "Fondo", h["depth"], lambda v: use({**h, "depth": v}), "pasante")
    if h.get("insert"):
        hint("Medidas de los insertos ruthex. Si los tuyos son de otra marca, escribe las suyas.")
        for x in H.hints(h):
            hint(x)
        return
    _combo(ui, "Cabeza", HEADS, hd["type"] if hd else "", lambda k: use(H.with_head(h, k)),
           "El hueco para que la cabeza del tornillo no sobresalga")
    if hd and hd["type"] == "bearing":
        _combo(ui, "Rodamiento", [(k, "{} · {} × {} × {}".format(k, *map(H.num, v))) for k, v in HW.BEARINGS.items()], hd.get("bearing"), lambda k: use(H.with_head(h, "bearing", k)))
        _field(ui, "Ancho", hd["d"], lambda v: part("head", d=v))
        _field(ui, "Hondo", hd["h"], lambda v: part("head", h=v))
        hint(tr("El ancho lleva {} mm de holgura, un punto de partida: pruébala en tu impresora. El agujero de detrás deja libre el aro de dentro.").format(H.num(H.GAP)))
    elif hd:
        screws = [(k, k) for k in TH.SCREWS]
        if hd.get("screw") not in TH.SCREWS:
            screws.insert(0, (hd.get("screw"), "—"))
        _combo(ui, "Tornillo", screws, hd.get("screw"), lambda k: use(H.with_head(h, hd["type"], k)))
        _field(ui, "Entre caras" if hd["type"] == "nut" else "Ancho", hd["d"], lambda v: part("head", d=v))
        if hd["type"] != "sink":
            _field(ui, "Hondo", hd["h"], lambda v: part("head", h=v))
        else:
            _field(ui, "Ángulo", hd["angle"], lambda v: part("head", angle=v))
        if hd["type"] == "nut":
            _field(ui, "Girada", hd.get("turn") or 0, lambda v: part("head", turn=v), unit="°")
        hint(tr("Entre caras lleva {} mm de holgura, un punto de partida: pruébala en tu impresora.").format(H.num(H.GAP)) if hd["type"] == "nut" and hd.get("screw") else"Medidas orientativas: compruébalas con tu tornillo y cámbialas si hace falta." if hd.get("screw") else
             "No tengo la cabeza de este tornillo: mídela y escribe su ancho.")
    for x in H.hints(h):
        hint(x)
