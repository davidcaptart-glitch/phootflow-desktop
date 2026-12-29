"""En un ensamblaje: hasta dónde llega una unión con medida (una bisagra, un cajón), con su deslizador, y las posiciones con nombre («Abierto», «Cerrado»).
Las cuentas, en `forms.assembly` (`set_limits`, `save_pose`, `use_pose`); los mandos de los topes, los mismos que los de una pieza (`forms_limits_ui`)."""
from __future__ import annotations

from PySide6.QtWidgets import QLineEdit, QWidget

import forms_limits_ui as LIM
import settings_link as SL
from forms import assembly as A
from textos import claro

tr = SL.tr
TIP = "Hasta dónde puede llegar al moverla. Con los dos puestos sale un deslizador"


def joint_row(ui, j: dict, name: str, e) -> None:
    """Debajo de una unión con medida: sus topes y, con los dos, el deslizador. `e` = la casilla de su medida."""
    from forms_assembly_panels import line
    from forms_panels import written
    v, jid, key = ui.v, j["id"], A.VALUE[j["type"]]
    ui.stops_open = getattr(ui, "stops_open", set())
    both, lo, hi = LIM.pair(name, j, lambda a, b: v.set_stops(jid, a, b), 16)
    b = LIM.flip("Topes", TIP, "min" in j or "max" in j, ui.stops_open, jid, both, lo)
    b.setObjectName("faLink")
    s = None
    if "min" in j and "max" in j and isinstance(j[key], (int, float)):
        def look(x):
            e.setText(written(x))
            v.try_joint(jid, x)

        def done(x):
            if abs(x - j[key]) > 1e-9:
                v.set_joint_value(jid, written(x))
        s = LIM.slider(name, j[key], j["min"], j["max"], " mm" if key == "distance" else "°", look, done)
    _put(ui, line(b, (s, 1) if s else None), 14)
    ui.p_lay.addWidget(both)
    ui.stops[jid] = {"button": b, "lo": lo, "hi": hi, "slider": s}


def _put(ui, h, left: int = 0) -> None:
    w = QWidget()
    h.setContentsMargins(left, 0, 0, 0)
    w.setLayout(h)
    ui.p_lay.addWidget(w)


def poses(ui) -> None:
    """«Posiciones»: las guardadas y cómo está ahora."""
    from forms_assembly_panels import line
    from forms_panels import button, label
    v = ui.v
    all_ = v.doc.get("poses") or []
    if not (all_ or v.doc["joints"]):
        return
    ui._head("POSICIONES", str(len(all_)) if all_ else "")
    ui.poses = {}
    for q in all_:
        go = button(q["name"], lambda _=0, i=q["id"]: v.use_pose(i), "Llevarlo todo a esta posición")
        ui.poses[q["id"]] = go
        _put(ui, line((go, 1), button("Poner la de ahora", lambda _=0, i=q["id"], n=q["name"]: v.save_pose(n, i), "Cambiar esta posición por como está todo ahora", name="faLink"),
                      button("×", lambda _=0, i=q["id"]: v.remove_pose(i), "Quitar esta posición", name="faX")))
    n = QLineEdit()
    n.setPlaceholderText(tr("Abierto, Cerrado…"))
    n.setAccessibleName(tr("Nombre de la posición"))
    save = button("Guardar cómo está", lambda: v.save_pose(n.text()), "Guarda dónde está cada pieza, para volver con un clic")
    n.returnPressed.connect(save.click)
    ui.pose_name = n
    _put(ui, line((n, 1), save))
    if not all_:
        ui.p_lay.addWidget(label("Ponlo como quieras, dale un nombre y vuelve a ello con un clic."))


class StopsMixin:
    """Lo mismo, en `forms_assembly_view.AssemblyView`."""

    def set_stops(self, jid: str, lo: str, hi: str) -> bool:
        try:
            two = []
            for t in (lo, hi):
                x = self.read(t) if t.strip() else None
                if isinstance(x, str):
                    raise ValueError("Un tope es un número, no una cuenta")
                two.append(x)
            A.set_limits(self.a.trial().doc, jid, *two)
        except ValueError as e:
            self.ui.say(claro(e))
            return False
        return self.do("Topes de la unión", lambda a: a.change("Topes de la unión", lambda d: A.set_limits(d, jid, *two)))

    def try_joint(self, jid: str, value: float) -> None:
        """Mientras se tira del deslizador: solo se ve."""
        if self.busy:
            return
        try:
            t = self.a.trial()
            t.set_joint(jid, **{A.VALUE[A.item(t.doc, "joints", jid)["type"]]: value})
            self.v.preview_at({c["id"]: c["m"] for c in t.doc["copies"]})
        except (ValueError, RuntimeError):
            return

    def save_pose(self, name: str, pid: str = "") -> None:
        try:
            A.save_pose(self.a.trial().doc, name, pid)
        except ValueError as e:
            self.ui.say(claro(e))
            return
        self.do("Guardar la posición", lambda a: a.change("Guardar la posición", lambda d: A.save_pose(d, name, pid)), lambda _o: self.ui.say(tr("Guardada: «{}»").format(name.strip())))

    def use_pose(self, pid: str) -> None:
        name = A.item(self.doc, "poses", pid)["name"]
        self.do("Posición", lambda a: a.change(f"Posición: {name}", lambda d: A.use_pose(d, pid)))

    def remove_pose(self, pid: str) -> None:
        self.do("Quitar la posición", lambda a: a.change("Quitar la posición", lambda d: A.remove_pose(d, pid)))
