"""Joyería › Varias tallas (Qt, lámina Joyeria4, pantalla 21): un solo diseño en las tallas que hagan falta, cada una con su peso, su archivo y su ficha.

Se llega desde «Talla ▾», en cualquier paso. Marcar una fila enseña a la derecha qué cambia y qué no al pasar a ella.
"""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK
from textos import coma

from . import hand as HD
from . import hand_page as HP
from . import make as MK
from . import several as SV
from . import shop as SH
from . import rings as R
from . import sizes as SZ
from . import ui_kit as U
from . import versions as V
from . import words as W
from .pages import Side, column

SHOWN = 4                                                      # fotos a la vez; el resto, en la tabla


class SizesPage(QWidget):
    def __init__(self, view):
        super().__init__()
        self.v, self.target, self.off, self.back, self.how = view, 0.0, set(), "design", "adapt"      # `off` = las que no se preparan
        self.pics: dict = {}
        lay, v = QVBoxLayout(self), None
        lay.setContentsMargins(0, 0, 0, 0)
        body, v = column(margins=(18, 14, 18, 12), spacing=10)
        h = QLabel("Varias tallas a la vez")
        h.setObjectName("h1")
        self.b_add = U.act("+ Otra talla", self.add)
        v.addWidget(U.row(h, U.plain("Un solo diseño: si lo cambias, cambian todas"), None, U.act("‹ Volver", self.leave), self.b_add))
        self.cards = QHBoxLayout()
        self.cards.setSpacing(10)
        v.addLayout(self.cards)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.table = QWidget()
        self.grid = QGridLayout(self.table)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(8)
        scroll.setWidget(self.table)
        v.addWidget(scroll, 1)
        self.note = VK.note("", "faint")
        self.b_check = U.act("", self.check, tip="El motor hace cada una entera y mira que salga de una pieza")
        self.b_make = U.act("", self.prepare, "primary", tip="De cada talla, su archivo para imprimir y su ficha")
        v.addWidget(U.row(self.note, None, self.b_check, self.b_make))
        lay.addWidget(body)
        self.side = Side()

    # --- qué tallas hay
    def sizes(self) -> list[float]:
        return sorted([self.v.ring["size"], *SV.clean(self.v.doc["sizes"], self.v.ring["size"])])

    def chosen(self) -> list[float]:
        return [mm for mm in self.sizes() if mm not in self.off]

    def _row(self, mm: float) -> dict:
        v = self.v
        return SV.row(v.ring, mm, v.shop, v.result().get("vol", {}), v.solved(self._ring(mm)).get("vol"))

    def _ring(self, mm: float) -> dict:
        return self.v.ring if mm == self.v.ring["size"] else R.resized(self.v.ring, mm)

    def label(self, mm: float) -> str:
        return SZ.label(mm, self.v.system)

    def add(self) -> None:
        mm = self.v.ask_size(self.sizes()[-1])
        if mm:
            self.put(mm)

    def put(self, mm: float) -> None:
        now = self.sizes()
        if len(now) > SV.MOST:
            self.v.toast(f"Caben {SV.MOST + 1} tallas a la vez.")
            return
        self.v.doc["sizes"] = SV.clean([*now, mm], self.v.ring["size"])
        self.target = round(mm, 3)
        self.v.commit("Otra talla")

    def drop(self, mm: float) -> None:
        self.v.doc["sizes"] = [x for x in SV.clean(self.v.doc["sizes"], self.v.ring["size"]) if x != mm]
        self.target = 0.0
        self.v.commit("Quitar una talla")

    def pick(self, mm: float) -> None:
        self.target = mm
        self.v.refresh()

    def leave(self) -> None:
        self.target = 0.0
        self.v.frame.go(self.back)

    def go(self) -> None:
        """Pasar a la elegida; la de antes se queda en la lista."""
        was, mm = self.v.ring["size"], self.target
        self.v.doc["sizes"] = SV.clean([*self.sizes(), was], mm)
        self.target = 0.0
        v = self.v
        if HD.made(v.ring):
            if self.how == "new":                              # esta se queda en su talla: la nueva es otra joya
                self.v.doc["sizes"] = SV.clean([*self.sizes()], was)
                ring = R.resized(v.ring, mm)
                v.trips.copy(ring, f"{v.doc['name']} · talla {self.label(mm)}")
                return
            v.trips.keep()
        v.set_size(mm, sure=True)
        self.v.toast(f"Ahora estás en la talla {self.label(mm)}. La {self.label(was)} sigue en la lista.")

    def next(self) -> tuple:
        if self.target and self.target != self.v.ring["size"]:
            return f"Pasar a la {self.label(self.target)}", self.go
        return "", None

    # --- hacerlas
    def _busy(self) -> bool:
        return self.v.work.busy("sizes")

    def check(self) -> None:
        self._solve(lambda: self.v.toast("Revisadas."))

    def _solve(self, then) -> None:
        """El motor hace las elegidas que falten y después `then()`."""
        v = self.v
        todo = [d for d in (SV.job_doc(v.doc, mm, v.system) if mm != v.ring["size"] else copy.deepcopy(v.doc) for mm in self.chosen()) if not v.solved(d["ring"])]
        if not todo:
            then()
            return
        if not v.need_engine():
            return

        def run(stop):
            for d in todo:
                v.work.tell(stop, self._one, d["ring"], v.solve(d, stop))

        def bad(e):
            v.toast("No se han podido revisar: " + v.says(e))
            v.refresh()
        v.work.go("sizes", run, lambda _g: (then(), v.refresh()), "Haciendo cada talla", bad)
        self.refresh()

    def _one(self, ring: dict, got: dict) -> None:
        self.v.keep(ring, got)
        if self.v.page() == "sizes":
            self.refresh()

    def prepare(self) -> None:
        v = self.v
        if v.deliver._denied("print"):
            return
        lost = V.missing(v.ring, v.shop)
        if lost:
            v._warn("Falta de tu taller: " + "; ".join(t.split(" (")[0].lower() for t in lost) + ". Sin eso no hay archivo para imprimir. Está en «Taller ▾ › Mi taller».")
            return
        d = v.ask_folder(f"¿Dónde guardo las {len(self.chosen())} tallas?")
        if d:
            self._solve(lambda: self._write(d))

    def _write(self, folder: str) -> None:
        v, pid = self.v, self.v.doc["id"]
        jobs, skip = [], []
        for mm in self.chosen():
            doc = SV.job_doc(v.doc, mm, v.system)
            st = v.solved(doc["ring"]).get("state")
            if not st or st[1] or self._row(mm)["stop"]:
                skip.append(self.label(mm))
            else:
                jobs.append((mm, MK.Job(v.engine, doc, copy.deepcopy(v.shop), cfg=v.cfg).take(st)))
        if not jobs:
            v._warn("Ninguna de esas tallas sale entera: mira la columna de las gemas.")
            return

        def run(_stop):
            import export_visible  # noqa: F401

            from . import sheet as SE
            out = []
            for mm, job in jobs:
                name = "".join(c for c in job.doc["name"] if c not in '<>:"/\\|?*').strip()
                out.append(("print", mm, job.write_print(os.path.join(folder, name + " - para imprimir.3mf"))["path"]))
                out.append(("shop", mm, SE.workshop(os.path.join(folder, name + " - ficha del taller.pdf"), job, None)))
            return out

        def end(got):
            if v.doc is None or v.doc["id"] != pid:
                return
            from . import project as PJ
            for k, mm, p in got:
                PJ.note(v.doc, k, p, f"Talla {self.label(mm)}")
            v.commit("Entregar varias tallas")
            v.given([p for _k, _m, p in got], f"Guardadas {len(jobs)} tallas, cada una con su archivo y su ficha." + (f" No salen: {', '.join(skip)}." if skip else ""))
        v.work.go("write", run, end, "Guardando", lambda e: v._warn("No se ha guardado. " + v.says(e)))

    # --- poner al día
    def refresh(self) -> None:
        v = self.v
        rows = [self._row(mm) for mm in self.sizes()]
        if self.target not in [r["mm"] for r in rows]:
            self.target = 0.0
        self._cards(rows)
        self._table(rows)
        n, busy = len(self.chosen()), self._busy()
        what = f"las {n}" if n > 1 else "la elegida"
        self.b_check.setText("Revisando…" if busy else f"Revisar {what}")
        self.b_make.setText(f"Preparar {what} para el taller")
        for b in (self.b_check, self.b_make):
            b.setEnabled(n > 0 and not busy)
        price = SH.get(v.shop, "price", v.ring["metal"])
        self.note.setText(f"Metal: diferencia con la {self.label(v.ring['size'])}, a {U.short(price)} €/g" if price else "Sin el precio del metal no se puede decir la diferencia.")
        self._side(rows)

    def _cards(self, rows: list) -> None:
        VK.clear_layout(self.cards)
        near = sorted(sorted(rows, key=lambda r: (not r["now"], r["mm"] != self.target, r["mm"] in self.off))[:SHOWN], key=lambda r: r["mm"])
        for r in near:
            key = str(sorted(r["ring"].items(), key=str))
            if key not in self.pics:
                if len(self.pics) > 24:
                    self.pics.clear()
                self.pics[key] = self.v.ring_picture(r["ring"], 240, 200)
            b = U.Pick(self.v.color, str(r["mm"]), f"Talla {self.label(r['mm'])}" + (" · la de ahora" if r["now"] else ""), height=170)
            if self.pics[key] is not None:
                b.set_pic(self.pics[key])
            b.setChecked(r["now"] if not self.target else r["mm"] == self.target)
            b.clicked.connect(lambda _=False, mm=r["mm"]: self.pick(mm))
            self.cards.addWidget(b, 1)
        for _ in range(3 - len(near)):
            self.cards.addStretch(1)

    def _table(self, rows: list) -> None:
        VK.clear_layout(self.grid)
        g = self.grid
        for c, t in enumerate(("", "Talla", "Por dentro", W.metal(self.v.ring["metal"]), "Metal", "Gemas" if rows[0]["ring"]["stone"] or rows[0]["ring"]["groups"] else "Pieza", "")):
            g.addWidget(U.title(t), 0, c)
        for i, r in enumerate(rows, 1):
            mm = r["mm"]
            box = QCheckBox()
            box.setChecked(mm not in self.off)
            box.setAccessibleName(f"Preparar la talla {self.label(mm)}")
            box.clicked.connect(lambda on, mm=mm: ((self.off.discard if on else self.off.add)(mm), self.refresh()))
            b = VK.button(self.label(mm), "flat")
            b.setToolTip(f"{coma(mm):g} mm de perímetro. Clic: qué cambia al pasar a ella")
            b.clicked.connect(lambda _=False, mm=mm: self.pick(mm))
            w, d = r["weight"], r["metal"]
            solid = self.v.solved(r["ring"]).get("state")
            if r["stop"]:
                fit = (r["stop"][0].text, T.DANGER)
            elif solid and solid[1]:
                fit = ("No sale entera", T.DANGER)
            else:
                fit = ("Cabe todo" + (" · revisada" if solid else ""), T.OK)
            cells = [f"{U.num(r['inside'])} mm", U.grams(w) if w and w.known else "—", "—" if r["now"] or d is None else f"{'+' if d > 0 else '−'}{abs(d):.0f} €"]
            g.addWidget(box, i, 0)
            g.addWidget(b, i, 1, Qt.AlignLeft)
            for c, t in enumerate(cells, 2):
                g.addWidget(QLabel(t), i, c)
            lab = U.strong(fit[0])
            lab.setStyleSheet(f"color: {fit[1]};")
            lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            lab.setToolTip(fit[0])
            g.addWidget(lab, i, 5)
            if not r["now"]:
                x = VK.button("×", "flat")
                x.setFixedWidth(28)
                x.setToolTip("Quitar esta talla de la lista")
                x.setAccessibleName(f"Quitar la talla {self.label(mm)}")
                x.clicked.connect(lambda _=False, mm=mm: self.drop(mm))
                g.addWidget(x, i, 6)
        for c, k in enumerate((0, 1, 2, 2, 1, 4, 0)):
            g.setColumnStretch(c, k)
        g.setRowStretch(len(rows) + 1, 1)

    def _side(self, rows: list) -> None:
        now = next(r for r in rows if r["now"])
        to = next((r for r in rows if r["mm"] == self.target and not r["now"]), None)
        cast = [x for x in self.v.doc["log"] if x.get("kind") == "print"]
        done = U.Notice("warn", "Si ya está fundida, esto no la cambia", "Agrandar una joya hecha lo hace el taller. Aquí sale un modelo nuevo.")
        if to is None:
            out = [U.strong("Una talla más", 17), VK.note("Añade las que necesites. Pulsa una para ver qué cambia y qué no antes de pasar a ella.")]
            self.side.fill(*out, *([done] if cast else []))
            return
        yes, no = SV.changes(now, to)
        out = [U.strong(f"De la {self.label(now['mm'])} a la {self.label(to['mm'])}", 17)]
        for head, items, color in (("Cambia", yes, self.v.color), ("No cambia", no, T.OK)):
            f = QFrame()
            f.setObjectName("jwChange")
            f.setStyleSheet(f"QFrame#jwChange {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}")
            b = QVBoxLayout(f)
            b.setContentsMargins(12, 8, 12, 8)
            b.setSpacing(3)
            h = U.strong(head)
            h.setStyleSheet(f"color: {color};")
            b.addWidget(h)
            for t in items:
                b.addWidget(VK.note(t))
            out.append(f)
        for i in to["stop"]:
            out.append(U.Notice("bad", i.text, f"En la talla {self.label(to['mm'])}. Se arregla en Diseño › Gemas al pasar a ella."))
        kept = f"La {self.label(now['mm'])} se queda en la lista, y Ctrl+Z la devuelve."
        if HD.made(self.v.ring):
            a, b = self.label(now["mm"]), self.label(to["mm"])
            k = R.values(to["ring"])["aro_fuera"] / R.values(now["ring"])["aro_fuera"] - 1
            stretch = f" El relieve se {'estira' if k > 0 else 'encoge'} un {coma(abs(100 * k)):.1f} % con el aro." if HD.relief(self.v.ring) else ""
            pick = HP.Choice(self.v.color, [("adapt", "Adaptar solo el aro", "Las gemas y las garras quedan igual, también lo de FORMS." + stretch),
                                            ("new", "Hacer una versión nueva", f"Esta se queda en la {a} y la nueva, otra joya, sale en la {b}.")], lambda k: setattr(self, "how", k))
            pick.set(self.how, False)
            out += [U.title("Está cambiada a mano"), pick]
            kept = f"La de la {a} se guarda antes de cambiar, y se revisa otra vez al terminar."
        out += [U.Notice("ok", "No se pierde nada", kept), done]
        self.side.fill(*out)
