"""«Peso y centro» de FORMS (D-295, lámina FormsMaterial): el mismo panel en la pieza, la chapa, la soldada y el ensamblaje, y su marca en el 3D.
Las cuentas son de `forms.mass`; aquí se cuentan en llano: lo que falta se dice y nunca se supone."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

import render_icons as RI
import theme as T
from forms import mass as MA
from forms import materials as FM
from forms import weld_pick as WP
from forms_canvas import ACCENT, UP
from render3d import gizmo as GZ
from textos import claro

AXIS = ("#E5636B", "#7BC96F", "#5B9BF0")


def fresh() -> dict:
    """Lo que se mira: solo lo elegido, la marca en el 3D y si se está escribiendo un peso."""
    return {"some": False, "mark": True, "write": False}


def kg(v: float | None) -> str:
    """«29,3 kg»; lo que pesa poco, con más cifras."""
    return "—" if v is None else f"{WP.num(v, 1 if v >= 10 else 2 if v >= 1 else 3)} kg"


def at(c) -> str:
    return " · ".join(f"{k} {WP.num(x)}" for k, x in zip("XYZ", c))


# ------------------------------------------------------------------------------------------------- qué se enseña
def of_piece(v) -> dict | None:
    """Lo de la pieza abierta: {r, some, can, say, rows, notes, missing: [(título, texto, cuerpos, material)]}."""
    s = v.s.shown or {}
    bodies = s.get("bodies") or []
    if not bodies or any("center" not in b and not b.get("open") for b in bodies):
        return None
    lib = v.materials()
    dens, sel = FM.densities(lib, v.part), v.chosen_bodies()
    some = v.mass["some"] and bool(sel)
    r = MA.part(v.part, bodies, dens, set(sel) if some else None)
    w, rows, notes = v.part.get("weld"), [], []
    if w:
        b = MA.beads(w, {k: x for k, x in (s.get("seams") or {}).items()}, dens)
        if w["beads"] and not some:
            rows = [("Tubos y placas", kg(r.kg)), ("Cordones, aproximado", kg(b["kg"]) if b["kg"] else f"{WP.num(b['mm'] / 1000, 2)} m")]
            notes.append("Los cordones van aparte: no se suman al peso ni al centro.")
    if s.get("simple"):
        notes.append("Cuenta con el agujero simplificado: la hélice de las roscas modeladas no se descuenta.")
    if v.s.stale:
        notes.append("Es de lo que sí sale: hay una operación que falla." if v.s.shown is v.s.result else "Es de la última pieza buena: hay una operación que falla.")
    hand = MA.hand(v.part)
    say = ("Solo lo elegido: " + v.say_bodies(sel)) if some else "Peso puesto a mano." if hand else \
        "Es la pieza soldada entera, con los taladros descontados." if w else "Es la pieza entera, con los agujeros descontados."
    by: dict[str, list] = {}
    for x in r.rows:
        if x["kg"] is None and not x.get("open"):
            by.setdefault(x["material"], []).append(x)
    missing = [_lack(m, [x["name"] for x in xs], [x["id"] for x in xs], len(xs) == len(r.rows)) for m, xs in by.items()]
    missing = [("Aún no pesa: está abierta", "Es una superficie sin cerrar. Hazla maciza o dale grosor.", [x["id"]], None) for x in r.rows if x.get("open")] + missing
    mats = list(dict.fromkeys(x["material"] for x in r.rows))
    return {"r": r, "some": some, "can": bool(sel) and len(bodies) > 1, "many": len(bodies) > 1, "say": say, "rows": rows, "notes": notes, "missing": missing,
            "materials": mats, "count": len(r.rows), "what": ("cuerpo", "cuerpos") if not w else ("trozo", "trozos"), "hand": v.part, "name": v.part["name"]}


def whole(v) -> MA.Report:
    """El ensamblaje entero."""
    return _asm(v, None)


def _asm(v, pick) -> MA.Report:
    got = v.got
    dens = FM.densities(v.host.materials(), *v.doc["parts"], *got["recipes"].values())
    return MA.assembly(v.doc, got["recipes"], got["bodies"], dens, pick, v.names)


def of_assembly(v) -> dict | None:
    """Lo del ensamblaje: lo mismo, por piezas."""
    got = v.got
    if not v.doc["copies"]:
        return None
    some = v.mass["some"] and bool(v.sel)
    r = _asm(v, set(v.sel) if some else None)
    by = {}
    for x in r.rows:
        if x["kg"] is None or x["missing"]:
            by.setdefault(x["part"], []).append(x)
    of = {p["id"]: p for p in v.doc["parts"]}
    missing = []
    for pid, xs in by.items():
        if pid in got["errors"]:
            missing.append((f"«{of[pid]['name']}» no se puede calcular", got["errors"][pid], [pid], None))
        else:
            missing.append(_lack(xs[0]["material"], [of[pid]["name"]], [pid], False, bool((got["recipes"].get(pid) or {}).get("weld"))))
    on = {c["part"] for c in v.doc["copies"] if c["id"] in v.sel}
    one = of[next(iter(on))] if len(on) == 1 else None
    hands = sum(x["by"] == "hand" for x in r.rows)
    n = len(r.rows)
    say = ("Solo lo elegido: " if some else "") + (f"{'las ' if some else 'Las '}{n} piezas." if n != 1 else "1 pieza.") + \
        (f" {'Una de ellas' if hands == 1 else f'{hands} de ellas'}, con el peso puesto a mano." if hands and n > 1 else " Con el peso puesto a mano." if hands else "")
    return {"r": r, "some": some, "can": bool(v.sel), "many": n > 1 or some, "say": say, "rows": [], "notes": [], "missing": missing, "materials": [], "count": n,
            "what": ("pieza", "piezas"), "hand": one, "name": v.doc["name"]}


def _lack(material: str, names: list[str], ids: list[str], all_: bool, weld: bool = False) -> tuple:
    who = f"«{names[0]}»" if len(names) == 1 else "toda la pieza" if all_ else f"{len(names)} cosas"
    if weld:
        return (f"Falta material en {who}", "Es una pieza soldada: ábrela en FORMS y ponlo allí.", ids, None)
    if material:
        return (f"«{material}» no tiene densidad", f"Lo lleva {who}. Escríbela, con la ficha del tuyo, o pon otro material.", ids, material)
    return (f"Falta el material de {who}", "No suponemos ninguno: con acero o con madera pesaría muy distinto.", ids, "")


def text(m: dict, tr) -> str:
    """Los datos, para pegarlos en una hoja de cálculo."""
    r = m["r"]
    out = [(m["name"], tr("parcial") if r.partial else ""), (tr("Peso"), kg(r.kg))]
    out += [(tr(a), b) for a, b in m["rows"]]
    if r.center:
        out += [(f"{tr('Centro')} {k} (mm)", WP.num(x, 2)) for k, x in zip("XYZ", r.center)]
    out += [(tr("Volumen (cm³)"), WP.num(r.volume / 1000, 2)), (tr("Superficie (m²)"), WP.num(r.area / 1e6, 4))]
    out += [(tr("Sin sumar"), n) for n in r.missing] + [(tr("Sin contar en el centro"), n) for n in r.loose]
    out += [("", ""), (tr("Qué"), tr("Material"), tr("Peso"))] + [(x["name"], x["material"] or tr("Sin material"), kg(x["kg"])) for x in r.rows]
    return "\n".join("\t".join(x) for x in out)


# ------------------------------------------------------------------------------------------------- el panel
def fill(ui, m: dict | None, act) -> None:
    """Pone el panel en `ui.p_lay`. `act` = lo que hace el módulo: scope(bool), mark(bool), material(ids), density(ids, nombre), write(bool, ids),
    save(kg, centro, fuente), copy()."""
    from forms_panels import button, label, put, tr
    lay, v = ui.p_lay, ui.v
    if m is None:
        lay.addWidget(label("Todavía no hay nada que pesar."))
        return
    r = m["r"]
    if m["many"] or m["can"]:
        seg = QFrame()
        seg.setObjectName("fmSeg")
        h = QHBoxLayout(seg)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        ui.mass_seg = {}
        for t, k in (("Todo", False), ("Lo elegido", True)):
            b = ui.mass_seg[k] = QPushButton(tr(t))
            b.setCheckable(True)
            put(b, m["some"] == k)
            b.setEnabled(not k or m["can"])
            b.clicked.connect(lambda _=0, k=k: act.scope(k))
            h.addWidget(b, 1)
        lay.addWidget(seg)
    box = QFrame()
    box.setObjectName("fmMass")
    box.setStyleSheet(f"QFrame#fmMass {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}")
    b = QVBoxLayout(box)
    b.setContentsMargins(13, 9, 13, 10)
    b.setSpacing(3)
    h = QHBoxLayout()
    much = kg(r.kg) if r.kg is not None else tr("Sin peso")
    big = ui.mass_big = label(much, "fmBody", False)
    big.setText(much)
    f = QFont(big.font())
    big.setStyleSheet(f"color: {T.WARN if r.partial else RI.STRONG}; font-size: 25px; font-weight: 700;")
    big.setFont(f)
    h.addWidget(big, 1)
    if r.partial and r.kg is not None:
        p = label("Parcial", "fmHint", False)
        p.setStyleSheet(f"color: {T.WARN}; background: {RI.veil(T.WARN, 34)}; border-radius: 6px; padding: 2px 8px; font-weight: 700;")
        h.addWidget(p, 0, Qt.AlignVCenter)
    b.addLayout(h)
    lack = sum(x["kg"] is None or bool(x.get("missing")) for x in r.rows)
    one, many = m["what"]
    b.addWidget(label(f"{'Falta' if lack == 1 else 'Faltan'} por sumar {lack} {one if lack == 1 else many} de {m['count']}." if r.partial and m["count"] > 1 else m["say"] if not r.partial else "Le falta el material."))
    lay.addWidget(box)
    for t, x in m["rows"]:
        _pair(lay, t, x)
    for title, say, ids, mat in m["missing"][:3]:
        w = QFrame()
        w.setObjectName("fmLack")
        w.setStyleSheet(f"QFrame#fmLack {{ background: {RI.veil(T.WARN, 18)}; border: 1px solid {T.WARN}; border-radius: 10px; }}")
        q = QVBoxLayout(w)
        q.setContentsMargins(12, 9, 12, 10)
        q.setSpacing(6)
        a = label(title, "fmBody")
        a.setStyleSheet(f"color: {RI.STRONG}; font-weight: 700;")
        q.addWidget(a)
        q.addWidget(label(say))
        h = QHBoxLayout()
        h.setSpacing(6)
        if mat:
            h.addWidget(button("Escribir la densidad", lambda i=ids, n=mat: act.density(i, n), "", True))
            h.addWidget(button("Buscar otro", lambda i=ids: act.material(i)))
        elif mat == "":
            h.addWidget(button("Poner material…", lambda i=ids: act.material(i), "", True))
        if not mat and act.can_write(ids):
            h.addWidget(button("Escribir el peso", lambda i=ids: act.write(True, i)))
        h.addStretch(1)
        q.addLayout(h)
        lay.addWidget(w)
    if len(m["missing"]) > 3:
        lay.addWidget(label(f"{tr('Y a otras')} {len(m['missing']) - 3}."))
    if r.kg is not None:
        h = QHBoxLayout()
        h.setContentsMargins(0, 6, 0, 0)
        h.addWidget(label("CENTRO DE GRAVEDAD", "fmLbl", False), 1)
        n = label("provisional" if r.partial else "mm", "fmHint", False)
        if r.partial:
            n.setStyleSheet(f"color: {T.WARN};")
        h.addWidget(n)
        _wrap(lay, h)
        if r.center:
            h = QHBoxLayout()
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(6)
            for k, x, c in zip("XYZ", r.center, AXIS):
                e = label("", "fmBody", False)
                e.setText(f"<b style='color: {c};'>{k}</b>&nbsp; <span style='color: {RI.STRONG};'>{WP.num(x)}</span>")
                e.setStyleSheet(f"background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 7px; padding: 5px 8px;")
                e.setAccessibleName(f"{k}: {WP.num(x)} mm")
                h.addWidget(e, 1)
            _wrap(lay, h)
            lay.addWidget(label("Medido desde el origen: el cruce de los ejes, en el suelo."))
        else:
            lay.addWidget(label("No se sabe dónde tiene el centro."))
        if r.loose and r.center:
            lay.addWidget(label(tr("Sin contar {}: no se sabe dónde tiene el centro.").format(", ".join(f"«{x}»" for x in r.loose[:3]) + (f" {tr('y')} {len(r.loose) - 3} {tr('más')}" if len(r.loose) > 3 else ""))))
        if r.partial:
            lay.addWidget(label("Cambiará al poner lo que falta."))
        c = QCheckBox(tr("Ver la marca en el 3D"))
        put(c, v.mass["mark"])
        c.setEnabled(bool(r.center))
        c.toggled.connect(act.mark)
        lay.addWidget(c)
    if r.volume:
        lay.addWidget(label("ADEMÁS", "fmLbl"))
        _pair(lay, "Volumen", f"{WP.num(r.volume / 1000, 0 if r.volume >= 1e6 else 2)} cm³")
        _pair(lay, "Superficie, con el interior", f"{WP.num(r.area / 1e6, 2)} m²" if r.area >= 1e5 else f"{WP.num(r.area / 100, 1)} cm²")
        if m["materials"]:
            _pair(lay, "Material", (m["materials"][0] or tr("Sin material")) if len(m["materials"]) == 1 else tr("Varios"))
    for n in m["notes"]:
        lay.addWidget(label(n))
    if m["hand"] is not None:
        _hand(ui, m["hand"], act)
    lay.addWidget(label("Se rehace solo con cada cambio. PhootFlow no calcula si aguanta."))
    b = ui.mass_copy = button("Copiar, como parcial" if r.partial else "Copiar los datos", act.copy)
    b.setMinimumHeight(32)
    lay.addWidget(b)


def _wrap(lay, h) -> None:
    w = QWidget()
    w.setLayout(h)
    lay.addWidget(w)


def _pair(lay, t: str, x: str) -> None:
    from forms_panels import label
    h = QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(label(t, "fmHint", False), 1)
    b = label("", "fmBody", False)
    b.setText(x)
    b.setStyleSheet(f"color: {RI.STRONG}; font-weight: 700;")
    h.addWidget(b)
    _wrap(lay, h)


def _hand(ui, part: dict, act) -> None:
    """El peso a mano: lo comprado o lo importado, que no dice de qué está hecho."""
    from forms_panels import button, label, tr
    lay, v, had = ui.p_lay, ui.v, MA.hand(part)
    if not had and not v.mass["write"]:
        b = button("Escribir el peso a mano…", lambda: act.write(True, []), "Para algo comprado o pesado en la báscula")
        lay.addWidget(b)
        return
    lay.addWidget(label("PESO A MANO", "fmLbl"))
    lay.addWidget(label(tr("De «{}». Manda sobre lo calculado.").format(part["name"])))
    kilos = QLineEdit(WP.num(had[0], 4) if had else "")
    kilos.setPlaceholderText("kg")
    know = QComboBox()
    know.addItem(tr("No lo sé"), False)
    know.addItem(tr("Lo sé"), True)
    where = [QLineEdit(WP.num(x, 3) if had and had[1] else "") for x in (had[1] if had and had[1] else (0, 0, 0))]
    src = QLineEdit(str((part.get("weight") or {}).get("source") or ""))
    src.setPlaceholderText(tr("Etiqueta, báscula…"))
    ui.mass_hand = {"kg": kilos, "know": know, "center": where, "source": src}
    ui._row("Peso a mano, kg", kilos)
    ui._row("Su centro", know)
    xyz = QWidget()
    h = QHBoxLayout(xyz)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(5)
    for k, e in zip("XYZ", where):
        e.setPlaceholderText(k)
        e.setAccessibleName(tr("Centro") + " " + k)
        h.addWidget(e, 1)
    lay.addWidget(xyz)
    know.currentIndexChanged.connect(lambda i: xyz.setVisible(i == 1))
    know.setCurrentIndex(1 if had and had[1] else 0)
    xyz.setVisible(know.currentIndex() == 1)
    xyz.setProperty("mass_hidden", know.currentIndex() != 1)
    ui._row("De dónde sale", src)

    def save() -> None:
        try:
            n = _number(kilos.text())
            c = [_number(e.text()) for e in where] if know.currentData() else None
        except ValueError:
            ui.say(tr("Escribe un número: el peso en kilos y el centro en milímetros"))
            return
        act.save(n, c, src.text().strip())
    for e in (kilos, src, *where):
        e.returnPressed.connect(save)
    h = QHBoxLayout()
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(button("Guardar el peso", save, "Intro", True), 1)
    h.addWidget(button("Quitarlo" if had else "Cancelar", lambda: act.save(None, None, "") if had else act.write(False, [])))
    _wrap(lay, h)


def _number(t: str) -> float:
    """«0,65» o «1.250,5» → número."""
    t = t.strip().replace(" ", "")
    return float(t.replace(".", "").replace(",", ".") if "," in t else t)


class PieceAct:
    """Lo que hacen los botones en una pieza, una chapa o una soldada."""

    def __init__(self, v, m):
        self.v, self.m = v, m

    def _again(self) -> None:
        self.v.ui._fill_props()

    def scope(self, some: bool) -> None:
        self.v.mass["some"] = some
        self._again()

    def mark(self, on: bool) -> None:
        self.v.mass["mark"] = on
        self.v.v.balance = mark(self.m, on)
        self.v.v.update()

    def write(self, on: bool, _ids) -> None:
        self.v.mass["write"] = on
        self._again()

    def can_write(self, ids) -> bool:
        return len(ids) == len(self.v.s.shown["bodies"])      # el peso a mano es de la pieza entera

    def material(self, ids) -> None:
        self.v.pick_material(None if self.can_write(ids) else ids)

    def density(self, ids, name: str) -> None:
        lib = self.v.materials()
        m = write_density(self.v, lib, name)
        if m is None:
            return self.material(ids) if lib.named(name) is None else None
        if m["name"] != name:
            self.v.set_material(m, None if self.can_write(ids) else ids)
        elif not self.v.keep("Densidad de " + name, lambda p: FM.refresh(p, self.v.materials())):
            self.v.ui.sync()

    def save(self, n, c, source: str) -> None:
        def go(p):
            MA.set_weight(p, n, c)
            if n is not None and source:
                p["weight"]["source"] = source
        self.v.mass["write"] = False
        try:
            if not self.v.keep("Peso a mano" if n is not None else "Quitar el peso a mano", go):
                self._again()
        except ValueError as e:
            self.v.mass["write"] = True
            self.v.ui.say(claro(e))

    def copy(self) -> None:
        copy(self.v.ui, self.m)


class AssemblyAct(PieceAct):
    """Lo mismo en un ensamblaje, donde `ids` son piezas."""

    def _again(self) -> None:
        self.v.ui.sync()

    def write(self, on: bool, ids) -> None:
        self.v.mass["write"] = on
        if ids:
            return self.v.select([c["id"] for c in self.v.doc["copies"] if c["part"] in ids])
        self._again()

    def can_write(self, ids) -> bool:
        return True

    def _part(self, pid: str) -> dict:
        return next(p for p in self.v.doc["parts"] if p["id"] == pid)

    def material(self, ids) -> None:
        q = self._part(ids[0])
        d = self.v.host._materials_dialog(q.get("material") or "", tr_("Poner a «{}»").format(q["name"]))
        if d.exec() and d.chosen:
            self.v.do("Material " + d.chosen["name"], lambda a: a.dress(ids[0], d.chosen))
        else:
            self._again()

    def density(self, ids, name: str) -> None:
        lib = self.v.host.materials()
        m = write_density(self.v, lib, name)
        if m is None:
            return self.material(ids) if lib.named(name) is None else None
        if m["name"] == name and self._part(ids[0]).get("material") != name:
            return self._again()
        self.v.do("Material " + m["name"], lambda a: a.dress(ids[0], m))

    def save(self, n, c, source: str) -> None:
        pid = self.m["hand"]["id"]
        try:
            MA.set_weight({}, n, c)
        except ValueError as e:
            return self.v.ui.say(claro(e))
        self.v.mass["write"] = False
        self.v.do("Peso a mano" if n is not None else "Quitar el peso a mano", lambda a: a.weigh(pid, n, c, source))


def tr_(t: str) -> str:
    from forms_panels import tr
    return tr(t)


def write_density(v, lib, name: str):
    """Escribe la densidad de un material: la del tuyo en él; la de uno incluido, en uno tuyo que sale de él. Devuelve su ficha, o None."""
    from PySide6.QtWidgets import QDialog

    import forms_materials_ui as MU
    m = lib.named(name)
    if m is None:
        return None
    d = MU.OwnDialog(v, lib, m, m["mine"])
    return lib.get(d.made) if d.exec() == QDialog.Accepted else None


def copy(ui, m: dict) -> None:
    from forms_panels import tr
    QApplication.clipboard().setText(text(m, tr))
    ui.say(tr("Copiado: pégalo en una hoja de cálculo o en un mensaje"))


# ------------------------------------------------------------------------------------------------- la marca en el 3D
def mark(m: dict | None, on: bool) -> dict | None:
    """Lo que pinta el lienzo: {at, text, soft}."""
    if not m or not on or not m["r"].center:
        return None
    return {"at": m["r"].center, "text": at(m["r"].center), "soft": m["r"].partial}


def paint(p, cam, w: int, h: int, b: dict) -> None:
    """El centro de gravedad: el círculo a cuadros, la caída hasta el suelo y sus medidas."""
    c = np.array(b["at"], float)
    q, ok = GZ.project(cam, w, h, np.array([c, [c[0], c[1], 0.0]]) @ UP.T)
    if not ok[0]:
        return
    o = QPointF(*map(float, q[0]))
    if ok[1]:
        f = QPointF(*map(float, q[1]))
        p.setPen(QPen(QColor(RI.STRONG), 1.4, Qt.DashLine))
        p.drawLine(o, f)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(RI.STRONG))
        p.drawEllipse(f, 5, 2.6)
    r = 11.0
    box = QRectF(o.x() - r, o.y() - r, 2 * r, 2 * r)
    tone = QColor(T.WARN if b.get("soft") else ACCENT)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(box)
    p.setBrush(QColor("#10131B"))
    for a in (0, 180):
        path = QPainterPath(o)
        path.arcTo(box, a, 90)
        path.closeSubpath()
        p.drawPath(path)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(tone, 2.4))
    p.drawEllipse(box)
    font = QFont(p.font())
    font.setPixelSize(12)
    font.setBold(True)
    p.setFont(font)
    tw = p.fontMetrics().horizontalAdvance(b["text"]) + 20
    x = o.x() + 24 if o.x() + 24 + tw < w - 6 else o.x() - 24 - tw
    tag = QRectF(x, min(max(o.y() - 44, 6), h - 32), tw, 25)
    p.setPen(QPen(tone, 1.4))
    p.setBrush(QColor(T.CHROME))
    p.drawRoundedRect(tag, 7, 7)
    p.setPen(QColor(RI.STRONG))
    p.drawText(tag, Qt.AlignCenter, b["text"])
