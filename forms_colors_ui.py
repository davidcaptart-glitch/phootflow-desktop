"""Colores de trabajo y grupos de operaciones en la ventana de FORMS (D-294, lámina FormsMaterial): la paleta del panel, el menú de un grupo, sus rótulos en
el 3D y lo que se dice cuando una cara pintada desaparece. Lo que manda y lo que se guarda es de `forms.colors`."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QColorDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget

import render_icons as RI
import theme as T
from forms import colors as CO
from forms import doc as D
from forms_canvas import ACCENT, UP
from render3d import gizmo as GZ
from settings_link import tr
from textos import claro

QSS = f"""
QPushButton#fmLink {{ border: 0; background: transparent; color: {ACCENT}; font-weight: 700; padding: 0 2px; min-height: 20px; }}
QPushButton#fmLink:hover {{ color: {RI.STRONG}; }}
QPushButton#fmLink:disabled {{ color: {T.FAINT}; }}
"""
NONE = "\0"                                                     # varios colores distintos


def dot(c: str, size: int = 12) -> QIcon:
    """El cuadradito de color de una fila; hueco si no lleva ninguno. El color es de la pieza: solo el hueco cambia con el aspecto."""
    return _dot(c, size) if c else _hollow(size)


@T.picture
def _hollow(size: int) -> QIcon:
    return _dot("", size)


def _dot(c: str, size: int) -> QIcon:
    pm = QPixmap(36, 36)                                      # como los demás iconos del árbol: 18 px, con aire alrededor
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(c or T.EDGE_HOVER), 1.2))
    p.setBrush(QColor(c) if c else Qt.NoBrush)
    p.drawRoundedRect(QRectF((18 - size) / 2, (18 - size) / 2, size, size), 3.5, 3.5)
    p.end()
    ic = QIcon(pm)
    ic.addPixmap(pm, QIcon.Selected)
    return ic


def op_color(part: dict, fid: str) -> str:
    """El color que lleva una operación, suyo o de su grupo."""
    return CO.paint(part)["ops"].get(fid) or (CO.group_of(part, fid) or {}).get("color", "")


# ------------------------------------------------------------------------------------------------- a qué se le pone
def target(v) -> tuple[str, list, str]:
    """(qué, cuáles, rótulo): el grupo o las operaciones del árbol, o las caras y los cuerpos tocados en el 3D; si no, la pieza."""
    shown = v.v.shown
    mine = {f[2] for f in v.v.faces if shown and f[0] == shown.oid}
    ops = set(v.chosen_ops())
    touched = bool(mine) and mine != {i for i, f in enumerate(shown.faces) if any(n.split("/", 1)[0] in ops for n in f["names"])}      # a mano, después de elegir en el árbol
    if v.group and not touched:
        return "group", [v.group], "COLOR DEL GRUPO"
    if len(v.picked) > 1 and not touched:
        return "op", list(v.picked), tr("COLOR DE {} OPERACIONES").format(len(v.picked))
    if v.sel and not touched:
        return "op", [v.sel], "COLOR DE LA OPERACIÓN"
    if mine:
        by: dict[str, set] = {}
        for i, f in enumerate(shown.faces):
            by.setdefault(f["body"], set()).add(i)
        whole = [k for k, s in by.items() if s <= mine]
        if len(by) > 1 and whole and set().union(*(by[k] for k in whole)) == mine:
            one, many = ("DEL TROZO", "TROZOS") if v.part.get("weld") else ("DEL CUERPO", "CUERPOS")
            return "body", whole, "COLOR " + one if len(whole) == 1 else tr("COLOR DE {} " + many).format(len(whole))
        return "face", sorted(mine), "COLOR DE LA CARA" if len(mine) == 1 else tr("COLOR DE {} CARAS").format(len(mine))
    return "piece", [], "COLOR DE LA PIEZA"


def _own(v, kind: str, ids: list) -> list[str]:
    """El color puesto justo ahí, sin contar el que venga de algo más general."""
    p = CO.paint(v.part)
    if kind == "piece":
        return [CO.color(v.part.get("color")) or D.COLOR]
    if kind == "group":
        return [(CO.get_group(v.part, k) or {}).get("color", "") for k in ids]
    if kind in ("op", "body"):
        return [p["ops" if kind == "op" else "bodies"].get(k, "") for k in ids]
    s = v.v.shown
    by = {i: CO.color(f["color"]) for f in p["faces"] for i in CO.where(f["ref"], s.faces, s.result.get("painted")) or ()}
    return [by.get(i, "") for i in ids]


def now(v) -> str:
    kind, ids, _ = target(v)
    got = set(_own(v, kind, ids))
    return got.pop() if len(got) == 1 else NONE


def seen(v) -> str:
    """El color que se ve en lo elegido, sea de quien sea: el que se copia."""
    kind, ids, _ = target(v)
    own = now(v)
    if own not in ("", NONE):
        return own
    if kind == "op":
        got = {op_color(v.part, k) for k in ids}
    elif kind == "face":
        got = {v.v.shown.colors(v.part)[i][0] for i in ids}
    else:
        got = set()
    return got.pop() if len(got) == 1 else ""


def put(v, c: str) -> None:
    """Pinta lo elegido; «» le quita el suyo."""
    kind, ids, _ = target(v)
    if kind == "op" and all(D.get(v.part, k)["type"] == "sketch" for k in ids):
        v.ui.say(tr("Un croquis no tiene caras: pinta la operación que lo usa, o su grupo"))
        return

    def go(p):
        if kind == "piece":
            p["color"] = CO.color(c) or D.COLOR
        elif kind == "group":
            CO.edit_group(p, ids[0], color=c)
        elif kind == "face":
            s = v.v.shown
            CO.set_faces(p, ids, c, s.faces, s.result.get("painted"))
        else:
            for k in ids:
                (CO.set_op if kind == "op" else CO.set_body)(p, k, c)
    what = {"piece": "de la pieza", "group": "del grupo", "op": "de la operación", "body": "del cuerpo", "face": "de la cara"}[kind]
    try:
        if v.keep(("Color " if c else "Quitar el color ") + what, go):
            v.repaint()
    except ValueError as e:
        v.ui.say(claro(e))


# ------------------------------------------------------------------------------------------------- la paleta
class ColorBox(QWidget):
    """El color de lo elegido: diez muestras, copiar, pegar y quitar."""

    def __init__(self, v):
        super().__init__()
        from forms_panels import button, label
        self.v = v
        kind, ids, title = target(v)
        cur = now(v)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(7)
        top = QHBoxLayout()
        self.title = label(title, "fmLbl", False)
        top.addWidget(self.title)
        top.addStretch(1)
        self.other = button("Otro…", self._other, "Elegir cualquier color", name="fmLink")
        top.addWidget(self.other)
        lay.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(5)
        self.dots = {}
        for c in CO.SWATCHES:
            b = QPushButton()
            b.setFixedHeight(25)
            b.setMinimumWidth(16)
            b.setMaximumWidth(30)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tr(CO.name(c).capitalize()))
            b.setAccessibleName(tr("Color") + " " + tr(CO.name(c)))
            edge = f"2px solid {RI.STRONG}" if c == cur else "2px solid transparent"
            b.setStyleSheet(f"QPushButton {{ background: {c}; border: {edge}; border-radius: 6px; padding: 0; min-height: 21px; }} QPushButton:hover, QPushButton:focus {{ border: 2px solid {T.TEXT_SOFT if c != cur else RI.STRONG}; }}")
            b.clicked.connect(lambda _=0, c=c: put(v, c))
            row.addWidget(b)
            self.dots[c] = b
        lay.addLayout(row)
        acts = QHBoxLayout()
        acts.setSpacing(6)
        self.copy = button("Copiar color", self._copy)
        self.paste = button("Pegar", lambda: put(v, v.color_clip), "Pone aquí el color copiado")
        self.clear = button("Quitar", lambda: put(v, ""), "Vuelve al color de lo que lo contiene")
        self.copy.setEnabled(bool(seen(v)))
        self.paste.setEnabled(bool(v.color_clip))
        self.clear.setEnabled(any(_own(v, kind, ids)) and (kind != "piece" or cur != D.COLOR))
        for b in (self.copy, self.paste, self.clear):
            acts.addWidget(b)
        acts.addStretch(1)
        lay.addLayout(acts)
        if cur not in ("", NONE, D.COLOR) and cur not in self.dots:
            lay.addWidget(label(tr("Ahora, un color tuyo:") + " " + cur))
        if v.materials_on:
            lay.addWidget(label("Estás viendo los materiales: donde hay uno, tapa estos colores."))

    def _other(self) -> None:
        cur = seen(self.v)
        c = self.v._color(cur or D.COLOR)
        if c:
            put(self.v, c)

    def _copy(self) -> None:
        self.v.color_clip = seen(self.v)
        self.paste.setEnabled(True)
        self.v.ui.say(tr("Color copiado"))


def ask_color(parent, now_: str) -> str:
    c = QColorDialog.getColor(QColor(now_), parent, tr("Color de trabajo"))
    return c.name().upper() if c.isValid() else ""


def order_text() -> QLabel:
    from forms_panels import label
    sep = f" <span style='color:{T.MUTED}'>›</span> "
    w = label("")
    w.setTextFormat(Qt.RichText)
    w.setText(tr("Si hay varios colores, manda el más concreto:") + f"<br><b style='color:{RI.STRONG}'>" + sep.join(tr(x) for x in ("Cara", "Operación", "Grupo", "Pieza")) + "</b>")
    return w


def fill(ui, lay) -> None:
    """El color en el panel de propiedades."""
    from forms_panels import label
    v = ui.v
    ui.color_box = ColorBox(v)
    lay.addWidget(ui.color_box)
    if v.tool == "bucket" or v.group or len(v.picked) > 1:
        lay.addWidget(order_text())
        lay.addWidget(label("Para hacer un grupo, elige operaciones seguidas y pulsa «Agrupar»."))
        lay.addWidget(label("Son colores para trabajar: no cambian de qué está hecha la pieza ni lo que pesa."))


# ------------------------------------------------------------------------------------------------- grupos
def make_group(v) -> None:
    ids = [k for k in (v.picked or [v.sel]) if k]
    if not ids:
        v.ui.say(tr("Para hacer un grupo, elige operaciones seguidas y pulsa «Agrupar». Con Ctrl o Mayús se eligen varias"))
        return
    runs = CO.runs(v.part, CO.whole(v.part, ids))
    if len(runs) > 1:
        fs = [f["id"] for f in v.part["features"]]
        first = min(runs, key=lambda r: fs.index(r[0]))
        nxt = min((r for r in runs if r is not first), key=lambda r: fs.index(r[0]))
        stray = next((k for k in nxt if k in ids), nxt[0])
        gap = [k for k in fs[fs.index(first[-1]) + 1:fs.index(nxt[0])]]
        wall = next((k for k in reversed(gap) if D.get(v.part, k)["type"] != "sketch"), gap[-1])
        n = len(runs[0])
        text = tr("«{}» va después de «{}». Agruparla cambiaría el orden, y con él la pieza.").format(v.op_name(stray), v.op_name(wall))
        if n < 2:
            v._info(tr("Solo se agrupan las seguidas") + ".\n\n" + text)
            return
        if not v._choose(tr("Solo se agrupan las seguidas"), text, tr("Agrupar solo las {} seguidas").format(n)):
            return
        ids = runs[0]
    n = len(CO.groups(v.part)) + 1
    name = v._name(tr("Nombre del grupo:"), f"{tr('Grupo')} {n}")
    if not name:
        return
    out = []
    v.keep("Agrupar", lambda p: out.append(CO.make_group(p, ids, name)))
    v.select_group(out[0])


def rename(v, gid: str) -> None:
    g = CO.get_group(v.part, gid)
    n = v._name(tr("Nombre del grupo:"), g["name"])
    if n:
        v.keep("Cambiar el nombre", lambda p: CO.edit_group(p, gid, name=n[:80]))


def hide(v, gid: str) -> None:
    g = CO.get_group(v.part, gid)
    v.keep("Enseñar un grupo" if g["hide"] else "Ocultar un grupo", lambda p: CO.edit_group(p, gid, hide=not g["hide"]))
    v.repaint()


def ungroup(v, gid: str) -> None:
    v.group = ""
    v.keep("Deshacer el grupo", lambda p: CO.ungroup(p, gid))
    v.repaint()


def is_off(v, g: dict) -> bool:
    return all(D.get(v.part, k).get("off") for k in g["ops"])


def toggle_off(v, gid: str) -> None:
    """Quita las operaciones de la pieza sin borrarlas, o las devuelve. Si otra las necesita, se dice antes."""
    g = CO.get_group(v.part, gid)
    off = is_off(v, g)
    if not off:
        more = list(dict.fromkeys(k for x in g["ops"] for k in v.dependents(x) if k not in g["ops"] and not D.get(v.part, k).get("off")))
        if more and not v._ask(tr("Se apoyan en este grupo y dejarán de salir bien: ") + ", ".join(v.op_name(k) for k in more) + ". " + tr("¿Desactivarlo igual?")):
            return

    def go(p):
        for k in g["ops"]:
            f = D.get(p, k)
            f.pop("off", None)
            if not off:
                f["off"] = True
    v.change("Activar un grupo" if off else "Desactivar un grupo", go)


def menu(v, gid: str, parent) -> QMenu:
    g, m = CO.get_group(v.part, gid), QMenu(parent)
    m.setToolTipsVisible(True)

    def act(text, fn, on=True, tip=""):
        a = m.addAction(text, fn)
        a.setEnabled(on)
        a.setToolTip(tr(tip))
    act(tr("Cambiar el nombre"), lambda: rename(v, gid))

    def copy():
        v.color_clip = g["color"]
        v.ui.sync()

    def paste():
        v.keep("Color del grupo", lambda p: CO.edit_group(p, gid, color=v.color_clip))
        v.repaint()
    act(tr("Copiar color"), copy, bool(g["color"]))
    act(tr("Pegar color"), paste, bool(v.color_clip))
    m.addSeparator()
    act(tr("Enseñar en la vista" if g["hide"] else "Ocultar en la vista"), lambda: hide(v, gid), True, "Solo deja de verse: la pieza no cambia")
    act(tr("Activar las {}" if is_off(v, g) else "Desactivar las {}").format(len(g["ops"])), lambda: toggle_off(v, gid), True, "Desactivar quita las operaciones de la pieza sin borrarlas")
    act(tr("Deshacer el grupo"), lambda: ungroup(v, gid), True, "Las operaciones se quedan donde están")
    return m


def choose(parent, title: str, text: str, yes: str) -> bool:
    """Un aviso con su salida: el botón dice lo que hace."""
    m = QMessageBox(parent)
    m.setWindowTitle("FORMS")
    m.setText(f"<b>{title}</b>")
    m.setInformativeText(text)
    b = m.addButton(yes, QMessageBox.AcceptRole)
    m.addButton(tr("Cancelar"), QMessageBox.RejectRole)
    m.setDefaultButton(b)
    m.exec()
    return m.clickedButton() is b


# ------------------------------------------------------------------------------------------------- lo que se ha perdido
class LostBar(QFrame):
    """«Se ha perdido el color de 1 cara»: dónde estaba, y dejar de avisar."""

    def __init__(self, v):
        super().__init__()
        from forms_panels import button, label
        self.v, self.on = v, False
        self.setObjectName("fmNote")
        lay = QVBoxLayout(self)
        self.text = label("")
        lay.addWidget(self.text)
        row = QHBoxLayout()
        self.where = button("Ver dónde estaba", self._where)
        row.addWidget(self.where)
        row.addWidget(button("Entendido", self._forget, "Deja de buscarla"))
        row.addStretch(1)
        lay.addLayout(row)
        self.hide()

    def gone(self) -> list[dict]:
        s = self.v.v.shown
        return CO.lost(self.v.part, s.faces, s.result.get("painted")) if s and not self.v.s.stale and s.result is self.v.s.shown else []

    def sync(self) -> None:
        g = self.gone()
        self.on = self.on and bool(g)
        self.setVisible(bool(g))
        n = len(g)
        self.text.setText(tr("Se ha perdido el color de 1 cara: ya no existe.") if n == 1 else tr("Se ha perdido el color de {} caras: ya no existen.").format(n))
        self.v.v.lost_at = [f["at"] for f in g if f.get("at")] if self.on else []

    def _where(self) -> None:
        self.on = not self.on
        self.sync()
        self.v.v.update()

    def _forget(self) -> None:
        ids = {f["id"] for f in self.gone()}
        self.on = False
        self.v.keep("Olvidar un color perdido", lambda p: CO.forget(p, ids))
        self.v.v.update()


# ------------------------------------------------------------------------------------------------- en el 3D
def spots(shown, i: int) -> list:
    """Dónde puede señalar un rótulo una cara: su centro o, si es curva, el de cada boca (el centro de un agujero queda dentro del sólido)."""
    if shown.faces[i]["kind"] != "plane":
        got = [np.mean(np.array(ln, float)[:-1], axis=0) for e, ln in zip(shown.edges, shown.lines) if i in e["faces"] and len(ln) > 3]
        if got:
            return got
    return [np.array(shown.faces[i]["center"], float)]


def tags(v) -> list[dict]:
    """Los rótulos de los colores: el nombre de cada grupo pintado y lo pintado a mano. Solo mientras se trabaja con ellos."""
    s = v.v.shown
    if not s or v.materials_on or not (v.tool == "bucket" or v.group):
        return []
    out, off = [], CO.hidden(v.part, s.faces)
    who = s.colors(v.part)
    for g in CO.groups(v.part):
        at = next((spots(s, i) for i, f in enumerate(s.faces) if i not in off and any(n.split("/", 1)[0] in g["ops"] for n in f["names"])), None)
        if at and (g["color"] or g["id"] == v.group):
            out.append({"at": at, "text": g["name"], "color": g["color"] or T.TEXT_SOFT})
    hand = [i for i, (_, w) in enumerate(who) if w == "face" and i not in off]
    if hand:
        out.append({"at": spots(s, hand[0]), "text": tr("Una cara, a mano") if len(hand) == 1 else tr("{} caras, a mano").format(len(hand)), "color": who[hand[0]][0]})
    return out


def paint(p, cam, w: int, h: int, tags_: list, lost: list) -> None:
    font = QFont(p.font())
    font.setPixelSize(12)
    font.setBold(True)
    p.setFont(font)
    fm, busy = p.fontMetrics(), []
    for t in [*tags_, *({"at": [a], "text": tr("Aquí estaba"), "color": T.WARN, "ring": True} for a in lost)]:
        pts = np.array(t["at"], float) @ UP.T
        q, ok = GZ.project(cam, w, h, pts[[int(np.argmax(pts @ cam.matrices(w / max(h, 1))[1][2, :3]))]])      # la boca que mira hacia aquí
        if not ok[0]:
            continue
        o = QPointF(*map(float, q[0]))
        tw = fm.horizontalAdvance(t["text"]) + 22
        up = o.y() < h * 0.6
        r = QRectF(min(max(o.x() - tw / 2 + (-60 if o.x() < w / 2 else 60), 8), w - tw - 8), min(max(o.y() + (-84 if up else 58), 50), h - 84), tw, 27)
        while any(r.intersects(b) for b in busy) and r.top() > 50:
            r.translate(0, -32)
        busy.append(r)
        tone = QColor(t["color"])
        p.setPen(QPen(tone, 1.4))
        p.drawLine(QPointF(min(max(o.x(), r.left() + 10), r.right() - 10), r.bottom() if r.center().y() < o.y() else r.top()), o)
        if t.get("ring"):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(tone, 2, Qt.DashLine))
            p.drawEllipse(o, 14, 14)
            p.setPen(QPen(tone, 1.4))
        else:
            p.setBrush(tone)
            p.drawEllipse(o, 2.5, 2.5)
        p.setBrush(QColor(T.CHROME))
        p.drawRoundedRect(r, 7, 7)
        p.setPen(QColor(RI.STRONG))
        p.drawText(r, Qt.AlignCenter, t["text"])
