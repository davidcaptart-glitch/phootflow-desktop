"""Resistencia e Informe (ENGINEERING) en la ventana (D-552): elegir la pieza, su material, dónde se sujeta, qué fuerza lleva, calcular en un proceso aparte, ver el
resultado sobre la pieza y sacar el informe. Es lo que `engineering.view.MechanicsView` suma a la escena y a Mechanics. Lo que se dice lo decide `engineering.study.say`."""
from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLineEdit, QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget

import engineering.case as C
import engineering.materials as MA
import engineering.sheet as SH
import engineering.strength as ST
import engineering.study as S
import shell_inside as IN
import theme as T
from cinematics.model import CinemaError
from motion.player import Work
from render3d import gizmo as GZ

SOON = " · Próximamente"
STRENGTH = [("piece", "Elegir", "La pieza que se calcula"), ("material", "Material", "De qué es: su rigidez y hasta dónde aguanta"), ("hold", "Sujetar", "Las caras que no se mueven"),
            ("force", "Cargar", "Qué fuerza lleva, dónde y hacia dónde"), ("mesh", "Malla", "Cuánto detalle tiene el cálculo"), None,
            ("calc", "Calcular", "Calcular con lo que has puesto"), ("result", "Resultado", "Dónde sufre, cuánto se dobla y si te puedes fiar"),
            ("compare", "Comparar", "Los cálculos que has hecho con esta pieza")]
REPORT = [("what", "Qué lleva", "Lo que sale en el informe"), ("notes", "Notas", "Algo que quieras añadir"), ("views", "Vistas", "Varios dibujos de la pieza" + SOON),
          ("brand", "Marca", "Tu logotipo y tus colores" + SOON), None, ("pdf", "Guardar PDF", "El informe, en un archivo")]
TASKS = [*STRENGTH, None, *REPORT]
PANELS = {t[0]: t[1] for t in TASKS if t} | {"piece": "La pieza", "hold": "Dónde se sujeta", "force": "Qué fuerza lleva", "what": "Qué lleva el informe"}
SAMPLES = {"material": ("Aluminio",), "hold": ("8",), "force": ("48 000 N",), "mesh": ("Rápida",)}
PARTS = (("strength", "Resistencia", tuple(t[0] for t in STRENGTH if t)), ("heat", "Calor", ()), ("flow", "Aire", ()), ("report", "Informe", tuple(t[0] for t in REPORT if t)))
LATER = ("heat", "flow")
SETUP = ("material", "hold", "force", "mesh", "calc")       # con una de estas abierta se ve la pieza por hacer; con el resto, el resultado
SPENDS = {"fast": "Para probar. Suele tardar menos de un minuto.", "normal": "La que conviene. Suele tardar dos o tres minutos.", "fine": "Para dar una cifra por buena. Puede tardar bastante más."}
SEEN = (("mises", "Tensión"), ("move", "Se dobla"), ("margin", "Margen"))


def number(s: str) -> float | None:
    """Lo escrito, con coma o con punto; los espacios separan miles."""
    try:
        return C._number(float(s.replace(" ", "").replace("\u202f", "").replace(",", ".")))
    except ValueError:
        return None


class _Tell(QObject):
    said = Signal(float, str)


class Sheets(QWidget):
    """Las hojas del informe, enteras en su hueco."""

    def __init__(self, view):
        super().__init__(view)
        self.view, self.pages, self._of, self.area = view, [], None, QRectF()
        self.setAccessibleName("El informe")
        self.hide()

    def paintEvent(self, _e):
        got = self.view.sheet_args()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if got is None:
            p.end()
            return
        key, paper, a, kw = got
        w, h = SH.PAPERS[paper]
        k = self.devicePixelRatioF()
        room = self.area
        if self._of != (key, room, k):
            n = max(1, len(SH.images(.2, paper, *a, **kw)))
            self.zoom = max(.1, min((room.width() - 20 * (n - 1)) / (w * n), room.height() / h))
            self.pages, self._of = SH.images(self.zoom * k, paper, *a, **kw), (key, QRectF(room), k)
        x = room.x() + (room.width() - len(self.pages) * w * self.zoom - 20 * (len(self.pages) - 1)) / 2
        for im in self.pages:
            r = QRectF(x, room.y(), w * self.zoom, h * self.zoom)
            p.drawImage(r, im)
            p.setPen(QPen(QColor(T.EDGE), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r)
            x += r.width() + 20
        p.end()


class StudyPages:
    """Lo que se suma a la ventana de la escena. Va delante de `MechPages`."""

    def _own_pages(self) -> None:
        super()._own_pages()
        self._pc = self._res = self._scene = self._lines = None        # la pieza, el resultado y la escena que se ven, cada uno con su huella
        self._calc_job = self._calc_work = None
        self._calc_said, self._calc_error, self.seen, self.times, self.ghost = (0.0, ""), "", "mises", 1.0, True
        self._tell = _Tell(self)
        self._tell.said.connect(self._calc_at)
        self.sheets = Sheets(self)
        self._piece_page()
        self._material_page()
        self._faces_pages()
        self._mesh_page()
        self._calc_page()
        self._result_page()
        self._report_pages()

    # ------------------------------------------------------------- el caso
    def studying(self) -> bool:
        return self.part in ("strength", "report")

    def case(self, nid: str = "") -> dict:
        return C.clean((self.doc.get("studies") or {}).get(nid or self.study_on()))

    def study_on(self) -> str:
        """La pieza que se calcula: la elegida, o la única que hay."""
        if self.sc is None:
            return ""
        have = [i for i, _n in S.solids(self.sc)]
        on = self.doc.get("study_on")
        return on if on in have else have[0] if len(have) == 1 else ""

    def piece(self) -> S.Piece | None:
        nid = self.study_on()
        key = (id(self.sc), nid)
        if self._pc is None or self._pc[0] != key:
            self._pc = key, S.piece(self.sc, nid) if nid else None, self.sc
        return self._pc[1]

    def set_case(self, label: str, fn, *a) -> None:
        """Un cambio del caso, con su paso en el historial."""
        nid = self.study_on()
        if not nid:
            self.say("Elige antes la pieza.")
            return

        def go(d):
            d.setdefault("studies", {})[nid] = fn(C.clean(d.get("studies", {}).get(nid)), *a)
            d["study_on"] = nid
        self._calc_error = ""
        self.act(label, go)

    def result(self) -> dict | None:
        """El resultado de lo que hay puesto ahora mismo, si ya se calculó."""
        pc, c = self.piece(), self.case()
        k = (self.stamp, id(self.sc), self.study_on())
        if self._res is None or self._res[0] != k:
            key = S.key(c, pc)
            old = self._res
            self._res = k, key, old[2] if old and old[1] == key and old[2] else S.load(self.cfg, key) if key else None
        return self._res[2]

    # ------------------------------------------------------------- la escena
    def now(self):
        got = self.here()
        import cinematics.camera as CC
        return got and CC.look(self.doc, got[0], got[1], super().posed())

    def posed(self, t=None):
        if t is not None or not self.studying() or self.sc is None:
            return super().posed(t)
        pc = self.piece()
        if pc is None or self.open_page == "piece":
            return super().posed()
        r = None if self.open_page in SETUP else self.result()
        key = (self.stamp, id(self.sc), pc.id, r is not None, r is not None and (self.seen, self.times))
        if self._scene is None or self._scene[0] != key:
            c = self.case()
            self._scene = key, S.result_scene(self.sc, pc, c, r, self.seen, self.times) if r else S.setup_scene(self.sc, pc, c)
        return self._scene[1]

    def set_part(self, part: str) -> None:
        was, on = self.studying(), self.part
        super().set_part(part)
        if self.part == on:
            return
        self.player.stop()
        if self.studying():
            self.stage.select([])
            self.stage.set_tool("select")
            if self.part == "strength" and not self.open_page:
                self.show_page("piece" if not self.study_on() else "result" if self.result() else "material")
            elif self.part == "report":
                self.show_page("what")
        self.line.setVisible(self.wants_line() and self.has())
        if was != self.studying():
            self.stage.fit()
        self.resizeEvent()
        self._sync()

    def part_for(self, last: str) -> str:
        return last if last in [k for k, _w, ts in self.PARTS if ts] else self.part

    def wants_line(self) -> bool:
        """Lo que está quieto no lleva línea de tiempo."""
        return not self.studying()

    def show_page(self, key: str) -> None:
        before = self.open_page
        super().show_page(key)
        if self.studying() and "piece" in (before, key) and before != key:
            self.stage.fit()

    def press(self, key: str) -> None:
        if key == "calc" and self.bt[key].isEnabled():
            self.show_page("calc")
            if self._calc_work is None and self.result() is None and not self.lacks():
                self.calculate()
        elif key == "pdf" and self.bt[key].isEnabled():
            self.save_report()
        else:
            super().press(key)

    def touched(self, hit: dict | None) -> None:
        """Un toque en la pieza, según lo que esté abierto."""
        if hit is None:
            return
        if self.open_page == "piece":
            self.pick_piece(hit["node"])
        elif self.open_page in ("hold", "force"):
            pc = self.piece()
            if pc is not None:
                self.set_case("Sujetar una cara" if self.open_page == "hold" else "Poner una fuerza", S.touch, pc, {"hold": "holds", "force": "forces"}[self.open_page], hit["point"],
                              hit["normal"])

    def clashes_now(self) -> list:
        return [] if self.studying() else super().clashes_now()

    def red(self) -> set:
        return set() if self.studying() else super().red()

    # ------------------------------------------------------------- las páginas
    def _piece_page(self) -> None:
        p = self._page("piece")
        self.l_piece = IN.text("")
        p.addWidget(self.l_piece)
        self.piece_box = QVBoxLayout()
        self.piece_box.setSpacing(6)
        p.addLayout(self.piece_box)
        p.addWidget(IN.text("Se calcula una pieza cada vez, de una sola pieza. Los tornillos, las soldaduras y lo que se toca con otra no se calculan."))
        p.addStretch(1)

    def _fill_piece(self) -> None:
        rows, on = S.solids(self.sc) if self.sc else [], self.study_on()
        self.l_piece.setText("Tócala en la escena o elígela aquí." if len(rows) > 1 else "La única que hay." if rows else "Trae una pieza de Forms.")
        if getattr(self.piece_box, "of", None) == (rows, on):
            return
        self._empty(self.piece_box)
        self.piece_box.of = rows, on
        for nid, name in rows:
            b = IN.button(name, lambda nid=nid: self.pick_piece(nid), "inMain" if nid == on else "")
            b.setAccessibleName(name + (", elegida" if nid == on else ""))
            self.piece_box.addWidget(b)

    def pick_piece(self, nid: str) -> None:
        if nid != self.doc.get("study_on"):
            self._calc_error = ""
            self.act("Elegir la pieza", lambda d: d.update(study_on=nid))
        self.show_page("result" if self.result() else "material")

    def _field(self, name: str, fn, wide: int = 0) -> QLineEdit:
        e = QLineEdit()
        e.setAccessibleName(name)
        e.setStyleSheet("padding: 0 8px;")
        if wide:
            e.setFixedWidth(wide)
        e.editingFinished.connect(lambda: e.isModified() and (e.setModified(False), fn(e.text())))
        return e

    def _material_page(self) -> None:
        p = self._page("material")
        self.m_of = self._combo("Material", self._take)
        self.m_of.addItem("Elige un material…", "")
        for k, (name, _v, _n) in MA.TABLE.items():
            self.m_of.addItem(name, k)
        p.addWidget(self.m_of)
        self.m_box = QWidget()
        q = QVBoxLayout(self.m_box)
        q.setContentsMargins(0, 4, 0, 0)
        q.setSpacing(5)
        self.m_state = self._field("Aleación o tratamiento", lambda s: self.set_case("Tratamiento del material", lambda c: C.choose(c, c["material"]["name"], s)))
        self.m_state.setPlaceholderText("6061-T6, templado…")
        q.addLayout(IN.row("Tratamiento", self.m_state))
        self.m_note = IN.text("")
        q.addWidget(self.m_note)
        self.m_vals, self.m_src = {}, {}
        for k, name in (("young", "Rigidez"), ("poisson", "Poisson"), ("limit", "Cede a"), ("density", "Densidad")):
            h = QHBoxLayout()
            h.setSpacing(8)
            lb = IN.text(name, "", False)
            lb.setToolTip(C.MATERIAL[k][0].capitalize())
            h.addWidget(lb, 1)
            e = self.m_vals[k] = self._field(C.MATERIAL[k][0].capitalize(), lambda s, k=k: self._typed(k, s), 96)
            e.setAlignment(Qt.AlignRight)
            h.addWidget(e)
            u = IN.text(C.MATERIAL[k][1], "inSoft", False)
            u.setFixedWidth(48)
            h.addWidget(u)
            q.addLayout(h)
            self.m_src[k] = IN.text("")
            q.addWidget(self.m_src[k])
        self.b_confirm = IN.button("Están bien: usar estas cifras", lambda: self.set_case("Confirmar el material", MA.confirm), "inMain", "Sin confirmarlas no se calcula")
        q.addWidget(self.b_confirm)
        self.l_confirm = IN.text("")
        q.addWidget(self.l_confirm)
        p.addWidget(self.m_box)
        p.addStretch(1)

    def _take(self, key: str) -> None:
        if key and not self._filling and key != self.case()["material"].get("key"):
            self.set_case("Elegir el material", MA.take, key)

    def _typed(self, k: str, s: str) -> None:
        v = number(s)
        if s.strip() and v is None:
            self.say("Ahí va un número.")
            self._fill()
            return
        self.set_case("Una cifra del material", C.put, "material", k, v, MA.YOURS if v is not None else "")

    def _fill_material(self) -> None:
        m, some = self.case()["material"], bool(self.study_on())
        key = m.get("key") if m.get("key") in MA.TABLE else ""
        self.m_of.setEnabled(some)
        self.m_of.setCurrentIndex(max(0, self.m_of.findData(key)))
        self.m_box.setVisible(bool(key))
        if not key:
            return
        if not self.m_state.hasFocus():
            self.m_state.setText(m["state"])
        self.m_note.setText(MA.TABLE[key][2])
        self.m_note.setVisible(bool(MA.TABLE[key][2]))
        for k, e in self.m_vals.items():
            x = m["values"][k]
            if not (e.hasFocus() and e.isModified()):
                e.setText("" if x["v"] is None else S.num(x["v"], 6))
            self.m_src[k].setText(x["source"] if x["v"] is not None else "Falta" + (" (solo para saber cuánto pesa)" if k == "density" else ""))
        ready = all(m["values"][k]["v"] is not None for k in C.NEEDED)
        wait = MA.waiting(self.case())
        self.b_confirm.setVisible(wait)
        self.b_confirm.setEnabled(ready)
        self.l_confirm.setText("Compáralas con la ficha de tu material antes de darlas por buenas." if wait else "Confirmadas por ti. Si cambias algo, habrá que confirmarlo otra vez." if ready else "")

    def _faces_pages(self) -> None:
        p = self._page("hold")
        p.addWidget(IN.text("Toca en la pieza las caras que están agarradas. Tocarla otra vez la suelta."))
        self.hold_box = QVBoxLayout()
        self.hold_box.setSpacing(6)
        p.addLayout(self.hold_box)
        p.addWidget(IN.text("Una cara sujeta no se mueve nada, como soldada a algo que no cede. De verdad casi todo cede un poco."))
        p.addStretch(1)
        p = self._page("force")
        p.addWidget(IN.text("Toca en la pieza la cara que lleva la fuerza. Se reparte por toda la cara."))
        self.force_box = QVBoxLayout()
        self.force_box.setSpacing(8)
        p.addLayout(self.force_box)
        p.addWidget(IN.text("1 kg colgado son unos 10 N. El peso de la propia pieza no se cuenta."))
        p.addStretch(1)

    def _fill_hold(self) -> None:
        c, pc = self.case(), self.piece()
        self._face_cards(self.hold_box, c["holds"], pc, "holds")

    def _fill_force(self) -> None:
        c, pc = self.case(), self.piece()
        self._face_cards(self.force_box, c["forces"], pc, "forces")

    def _face_cards(self, lay, items: list, pc, kind: str) -> None:
        of = [dict(x) for x in items], pc and id(pc)
        if getattr(lay, "of", None) == of:
            return
        self._empty(lay)
        lay.of = of
        for i, x in enumerate(items):
            f, v = IN.card(10, 6)
            t = S.face_of(pc, x) if pc else ()
            h = QHBoxLayout()
            h.addWidget(IN.text(f"Cara {i + 1}" if kind == "holds" else f"Fuerza {i + 1}", "inStrong", False), 1)
            h.addWidget(IN.text(f"{S.num(S.about(pc, t)[2])} mm²" if len(t) else "Ya no está", "inSoft", False))
            v.addLayout(h)
            if kind == "forces":
                h = QHBoxLayout()
                h.setSpacing(8)
                e = self._field("Fuerza en newtons", lambda s, x=x: self._newtons(x["id"], s), 96)
                e.setAlignment(Qt.AlignRight)
                n = C._number(x.get("newtons"))
                e.setText("" if n is None else S.num(n, 6))
                e.setPlaceholderText("¿Cuánta?")
                h.addWidget(e)
                h.addWidget(IN.text("N" + (f"  ·  unos {S.num(n / S.G, 2 if n < 980 else 3)} kg" if n else ""), "", False), 1)
                v.addLayout(h)
                way = self._combo("Hacia dónde", lambda k, x=x: self._force_way(x["id"], k))
                for k, (name, _v) in S.DIRS.items():
                    way.addItem(name, k)
                way.setCurrentIndex(max(0, way.findData(x.get("dir"))))
                v.addWidget(way)
            v.addWidget(IN.button("Quitar", lambda x=x: self.set_case("Quitar una cara", self._without, kind, x["id"]), "inQuiet"))
            lay.addWidget(f)

    @staticmethod
    def _without(c: dict, kind: str, i: str) -> dict:
        c[kind] = [x for x in c[kind] if x.get("id") != i]
        return c

    @staticmethod
    def _with(c: dict, i: str, **k) -> dict:
        c["forces"] = [{**x, **k} if x.get("id") == i else x for x in c["forces"]]
        return c

    def _newtons(self, i: str, s: str) -> None:
        v = number(s)
        if v is None or v <= 0:
            self.say("La fuerza es un número mayor que cero. Hacia dónde va se elige debajo.")
            self.force_box.of = None
            self._fill()
            return
        self.set_case("Cuánta fuerza", lambda c: self._with(c, i, newtons=v))

    def _force_way(self, i: str, k: str) -> None:
        x = next(f for f in self.case()["forces"] if f["id"] == i)

        def go(c):
            S.vector(self.piece(), {**x, "newtons": x.get("newtons") or 1.0, "dir": k})      # si esa dirección no vale en esa cara, lo dice
            return self._with(c, i, dir=k)
        self.set_case("Hacia dónde va la fuerza", go)
        self.force_box.of = None
        self._sync()

    def _mesh_page(self) -> None:
        p = self._page("mesh")
        self.mesh_of = IN.Segments([(k, n) for k, (n, _t) in ST.LEVELS.items()], "normal")
        self.mesh_of.changed.connect(lambda k: self.set_case("Cuánto detalle", lambda c: {**c, "level": k}))
        p.addWidget(self.mesh_of)
        self.l_mesh = IN.text("")
        p.addWidget(self.l_mesh)
        p.addWidget(IN.text("La pieza se parte en trozos pequeños y se calcula tres veces, cada una con trozos más finos. Si al afinar la tensión casi no cambia, te puedes fiar; si cambia, se dice."))
        p.addStretch(1)

    def _fill_mesh(self) -> None:
        k = S.level(self.case())
        self.mesh_of.set(k)
        self.l_mesh.setText(SPENDS[k])

    # ------------------------------------------------------------- calcular
    def _calc_page(self) -> None:
        p = self._page("calc")
        self.calc_box = QVBoxLayout()
        p.addLayout(self.calc_box)
        self.calc_bar = QProgressBar()
        self.calc_bar.setRange(0, 1000)
        self.calc_bar.setTextVisible(False)
        self.calc_bar.setFixedHeight(8)
        self.calc_bar.setStyleSheet(f"QProgressBar {{ background: {T.SURFACE_4}; border: 0; border-radius: 4px; }} QProgressBar::chunk {{ background: {self.TONE}; border-radius: 4px; }}")
        p.addWidget(self.calc_bar)
        self.l_calc = IN.text("")
        p.addWidget(self.l_calc)
        self.b_calc = IN.button("Calcular", self.calculate, "inMain")
        self.b_stop_calc = IN.button("Cancelar", self.stop_calc)
        self.b_see = IN.button("Ver el resultado", lambda: self.show_page("result"), "inMain")
        for b in (self.b_calc, self.b_stop_calc, self.b_see):
            p.addWidget(b)
        p.addWidget(IN.text(ST.TR.NOTICE))
        p.addStretch(1)

    def lacks(self) -> list[str]:
        return S.missing(self.case(), self.piece())

    def _fill_calc(self) -> None:
        busy, gone, less = self._calc_work is not None, ST.missing(), self.lacks()
        done = not busy and self.result() is not None
        of = busy, tuple(gone), tuple(less), self._calc_error, done
        if getattr(self.calc_box, "of", None) != of:
            self._empty(self.calc_box)
            self.calc_box.of = of
            if gone:
                self.calc_box.addWidget(IN.notice("warn", "Aquí no se puede calcular", "Faltan piezas que se instalan aparte: " + ", ".join(gone) + ". Todo lo demás de Engineering funciona igual."))
            elif less and not busy:
                self.calc_box.addWidget(IN.notice("warn", "Falta algo", "Hay que poner " + _list(less) + "."))
            elif self._calc_error and not busy:
                self.calc_box.addWidget(IN.notice("error", "No se ha podido calcular", self._calc_error))
        self.calc_bar.setVisible(busy)
        self.calc_bar.setValue(round(self._calc_said[0] * 1000))
        self.l_calc.setText(self._calc_said[1] + ". Puedes seguir con otra cosa." if busy else "Hecho: es el resultado de lo que hay puesto ahora." if done else
                            "" if gone or less else "Se calcula en tu equipo; nada sale de él.")
        self.b_calc.setVisible(not busy and not done)
        self.b_calc.setEnabled(not gone and not less)
        self.b_stop_calc.setVisible(busy)
        self.b_see.setVisible(done)

    def calculate(self) -> None:
        pc, c = self.piece(), self.case()
        if self._calc_work is not None or self.lacks() or ST.missing():
            self.show_page("calc")
            return
        try:
            o = S.order(c, pc)
        except CinemaError as e:
            self._calc_error = str(e)
            self.show_page("calc")
            return
        key, cfg, tell = S.key(c, pc), self.cfg, self._tell.said.emit
        info = {"project": self.doc["id"], "part": pc.id, "name": pc.name, "material": " ".join(x for x in (c["material"]["name"], c["material"]["state"]) if x), "load": S.load_text(c),
                "limit": o["material"]["limit"], "level": o["level"], "density": C.value(c, "material", "density"), "holds": len(c["holds"])}
        self._calc_error, self._calc_said = "", (0.0, "Preparando la pieza")
        job = self._calc_job = ST.Job(pc.pos, pc.tri, tell=tell, **o)

        def go():
            try:
                S.save(cfg, key, job.run(), info)
            except (RuntimeError, OSError) as e:
                raise CinemaError(str(e)) from e
            return key
        w = self._calc_work = Work(go, self)
        w.finished.connect(lambda: self._calculated(w))
        w.start()
        self.show_page("calc")

    def _calc_at(self, v: float, text: str) -> None:
        self._calc_said = v, text
        if self.open_page == "calc" and self._calc_work is not None:
            self._fill_calc()

    def stop_calc(self) -> None:
        if self._calc_job is not None:
            self._calc_job.cancel()

    def _calculated(self, w) -> None:
        self._calc_work = self._calc_job = None
        w.deleteLater()
        if self.gone:
            return
        self._res = None
        self._calc_error = "" if w.error == "Cancelado." else w.error
        if w.out and self.result() is not None and self._res[1] == w.out:
            self._fresh_result()
            if self.part == "strength":
                self.show_page("result")
                return
        elif w.out:
            self.say("El cálculo ha acabado, pero has cambiado algo mientras tanto: está en Comparar.")
        self._sync()

    def _fresh_result(self) -> None:
        """Lo que se ve al estrenar un resultado."""
        r = self.result()
        self.times, self.seen = S.exaggerate(r), "mises"

    def _own_stop(self) -> tuple:
        self.stop_calc()
        return (*super()._own_stop(), self._calc_work)

    # ------------------------------------------------------------- el resultado
    def _result_page(self) -> None:
        p = self._page("result")
        self.r_box = QVBoxLayout()
        self.r_box.setSpacing(8)
        p.addLayout(self.r_box)
        self.r_more = QWidget()
        q = QVBoxLayout(self.r_more)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(6)
        q.addWidget(IN.section("Qué se ve"))
        self.r_seen = IN.Segments(SEEN, "mises")
        self.r_seen.changed.connect(lambda k: self._see(seen=k))
        q.addWidget(self.r_seen)
        self.r_times = IN.Slider("Exagerar la forma", 0, 4, 2, step=.25, fmt=lambda v: S.num(self._times(v)) + " ×")
        self.r_times.changed.connect(lambda v, _done: None if self._filling else self._see(times=self._times(v)))
        q.addWidget(self.r_times)
        self.r_ghost = IN.check("Ver cómo era", True, lambda on: self._see(ghost=on))
        q.addWidget(self.r_ghost)
        q.addWidget(IN.section("¿Te puedes fiar?"))
        self.r_why = IN.text("")
        q.addWidget(self.r_why)
        self.b_top = IN.button("Ir a lo más cargado", self.see_top, "inMain")
        q.addWidget(self.b_top)
        q.addWidget(IN.button("Ver el informe", lambda: self.go_part("report")))
        q.addWidget(IN.text(ST.TR.NOTICE))
        p.addWidget(self.r_more)
        p.addStretch(1)

    def _times(self, v: float) -> float:
        """El mando va de verse tal cual (0: sin doblar) a cuatro medias vueltas de lo que conviene."""
        r = self.result()
        return round(v / 2 * S.exaggerate(r), 2) if r else 1.0

    def _see(self, **k) -> None:
        if self._filling:
            return
        for name, v in k.items():
            setattr(self, name, v)
        self._pose()
        self.stage.update()

    def _fill_result(self) -> None:
        r, c = self.result(), self.case()
        self.r_more.setVisible(r is not None)
        of = self._res and self._res[1], r is not None
        if getattr(self.r_box, "of", None) != of:
            self._empty(self.r_box)
            self.r_box.of = of
            if r is None:
                self.r_box.addWidget(IN.notice("warn", "Aún no hay resultado", "Pon el material, dónde se sujeta y qué fuerza lleva, y calcula. Si has cambiado algo, el de antes ya no vale.",
                                               IN.button("Calcular", lambda: self.press("calc"))))
                return
            if self.times == 1.0:
                self.times = S.exaggerate(r)
            s, w = S.say(c, r), S.weight(c, r)
            self.r_box.addWidget(IN.notice(s["kind"], s["head"], s["more"]))
            self.r_box.addLayout(IN.pair("Margen", f"{S.num(s['margin'], 2)} veces" if s["margin"] else "No se puede dar"))
            self.r_box.addLayout(IN.pair("Se dobla", S.num(r["move"], 2) + " mm"))
            if w is not None:
                self.r_box.addLayout(IN.pair("Pesa", S.num(w) + " g"))
            self.r_why.setText("\n".join(s["why"]))
            self.r_seen.b["margin"].setEnabled(s["margin"] is not None)
            if s["margin"] is None and self.seen == "margin":
                self.seen = "mises"
            self._pose()
        if r is not None:
            self.r_seen.set(self.seen)
            self.r_times.set(self.times / S.exaggerate(r) * 2)
            self.r_ghost.setChecked(self.ghost)

    def top_at(self) -> np.ndarray | None:
        """Dónde está lo más cargado (de lo que vale), en la escena y tal como se ve doblado."""
        r = self.result()
        if r is None:
            return None
        s = S.say(self.case(), r)
        at = np.asarray(r["calm_at" if s["near"] or s["peak"] is None else "top_at"], float)
        k = int(((r["pos"] - at) ** 2).sum(1).argmin())
        return r["pos"][k] + r["moves"][k] * self.times + self.piece().off

    def see_top(self) -> None:
        at = self.top_at()
        if at is None:
            return
        cam, reach = self.stage.layout3d.cams[self.stage.layout3d.main], .18 * self.piece().size
        cam.fit((at - reach, at + reach), max(1, self.stage.free.width()) / max(1, self.stage.free.height()))
        self.stage.update()

    def _fill_compare(self) -> None:
        pc = self.piece()
        rows = S.before(self.cfg, self.doc["id"], pc.id) if pc else []
        of = [r["key"] for r in rows], self._res and self._res[1]
        if getattr(self.cmp_box, "of", None) == of:
            return
        self._empty(self.cmp_box)
        self.cmp_box.of = of
        if not rows:
            self.cmp_box.addWidget(IN.text("Aún no hay ninguno. Cambia el material, la forma o la fuerza, calcula otra vez y aquí los ves uno al lado del otro."))
        for r in rows:
            i, f, v = r["info"], *IN.card(10, 4)
            v.addWidget(IN.text(i["material"] + (" · el de ahora" if r["key"] == of[1] else ""), "inStrong"))
            v.addWidget(IN.text(f"{i['load']}. Sujeta por {i['holds']} cara{'s' * (i['holds'] != 1)}. Malla {ST.LEVELS[i['level']][0].lower()}."))
            good = r["verdict"] if r["verdict"]["ok"] else r["rest"] if r["rest"]["ok"] else None
            v.addLayout(IN.pair("Margen" + (" fuera de la sujeción" if good and good is r["rest"] else ""), f"{S.num(good['margin'], 2)} veces" if good else "No se puede dar"))
            v.addLayout(IN.pair("Se dobla", S.num(r["move"], 2) + " mm"))
            if i.get("density"):
                v.addLayout(IN.pair("Pesa", S.num(r["volume"] / 1000 * i["density"]) + " g"))
            self.cmp_box.addWidget(f)

    # ------------------------------------------------------------- el informe
    def _report_pages(self) -> None:
        p = self._page("compare")
        self.cmp_box = QVBoxLayout()
        self.cmp_box.setSpacing(8)
        p.addLayout(self.cmp_box)
        p.addStretch(1)
        p = self._page("what")
        self.w_parts = {}
        for k, name in SH.PARTS:
            self.w_parts[k] = IN.check(name, True, lambda on, k=k: None if self._filling else self._skip(k, on))
            p.addWidget(self.w_parts[k])
        p.addWidget(IN.text("«Orientativo, no certificado», lo que no cuadra y lo que no se ha tenido en cuenta salen siempre: no se pueden quitar."))
        p.addWidget(IN.section("Hoja"))
        self.w_paper = IN.Segments([(k, k) for k in SH.PAPERS], "A4")
        self.w_paper.changed.connect(lambda k: self._sheet("Hoja del informe", paper=k))
        p.addWidget(self.w_paper)
        self.b_pdf = IN.button("Guardar PDF", self.save_report, "inMain")
        p.addWidget(self.b_pdf)
        b = IN.button("Llevar a Flow" + SOON, lambda: None)
        b.setEnabled(False)
        p.addWidget(b)
        p.addStretch(1)
        p = self._page("notes")
        self.w_notes = QPlainTextEdit()
        self.w_notes.setAccessibleName("Notas del informe")
        self.w_notes.setPlaceholderText("Para quién es, qué se ha supuesto, qué falta por mirar…")
        self.w_notes.setMinimumHeight(180)
        p.addWidget(self.w_notes)
        p.addWidget(IN.button("Poner en el informe", lambda: self._sheet("Notas del informe", notes=self.w_notes.toPlainText()), "inMain"))
        p.addStretch(1)

    def _sheet(self, label: str, **k) -> None:
        self.set_case(label, lambda c: {**c, "sheet": {**(c.get("sheet") if isinstance(c.get("sheet"), dict) else {}), **k}})

    def _skip(self, part: str, on: bool) -> None:
        now = set(self._wants()["skip"]) - {part} | (set() if on else {part})
        self._sheet("Qué lleva el informe", skip=[k for k, _n in SH.PARTS if k in now])

    def _wants(self) -> dict:
        s = self.case().get("sheet")
        s = s if isinstance(s, dict) else {}
        return {"paper": s.get("paper") if s.get("paper") in SH.PAPERS else "A4", "notes": str(s.get("notes") or ""), "skip": [k for k in s.get("skip") or [] if isinstance(k, str)]}

    def _fill_what(self) -> None:
        w = self._wants()
        for k, b in self.w_parts.items():
            b.setChecked(k not in w["skip"])
        self.w_paper.set(w["paper"])
        self.b_pdf.setEnabled(self.result() is not None)

    def _fill_notes(self) -> None:
        if not self.w_notes.hasFocus():
            self.w_notes.setPlainText(self._wants()["notes"])

    def sheet_args(self):
        """(huella, papel, lo que pide `sheet.write`) o None si aún no hay resultado."""
        r = self.result()
        if r is None:
            return None
        w, c, pc = self._wants(), self.case(), self.piece()
        if self.times == 1.0:
            self.times = S.exaggerate(r)
        k = (self.stamp, self._res[1], self.seen, self.times)
        if getattr(self, "_shot_of", None) != k:
            self._shot, self._shot_of = self._picture(), k
        lo, what, hi = self.legend()
        return (k, self._shot.cacheKey()), w["paper"], (self.doc["name"], c, pc, r, self._shot, (what, lo, hi), w["notes"], tuple(w["skip"])), {}

    def _picture(self):
        """La pieza con su color, vista desde donde se mira ahora."""
        import math

        from render3d import shots as SHO
        pc, r = self.piece(), self.result()
        sc = S.result_scene(self.sc, pc, self.case(), r, self.seen, self.times)
        cam = self.stage.layout3d.cams[self.stage.layout3d.main]
        s = SHO.new(sc, "Informe", [1600, 900], 60)
        c = SHO.camera(s)
        c.yaw, c.pitch = cam.yaw, cam.pitch
        c.fit((r["pos"].min(0) + pc.off, r["pos"].max(0) + pc.off), 16 / 9)
        s["view"] = c.state()
        assert math.isfinite(c.dist)
        return self.stage.frame_image({**s, "exposure": 0, "tone": "neutral"}, 1600, 900, sc)

    def save_report(self) -> None:
        got = self.sheet_args()
        if got is None:
            self.say("Aún no hay resultado: calcula antes en Resistencia.")
            return
        p = self._ask_pdf(self.doc["name"])
        if not p:
            return
        try:
            SH.pdf(p, got[1], *got[2], **got[3])
        except OSError:
            self.say("No se ha podido guardar ahí. Prueba en otra carpeta o cierra el PDF si está abierto.")
            return
        import export_visible as EV
        EV.note_exports([p], None, "engineering")
        self.say("Informe guardado en " + os.path.basename(p), "Abrir", lambda: _open(p))

    def _ask_pdf(self, name: str) -> str:
        import export_visible as EV
        import free_export_ui as FEU
        if not FEU.ask(self, "cinematics"):
            return ""
        folder = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        return QFileDialog.getSaveFileName(self, "Guardar el informe", os.path.join(folder, EV.safe_name(name) + ".pdf"), "PDF (*.pdf)")[0]

    def export(self) -> None:
        self.save_report() if self.studying() else super().export()

    # ------------------------------------------------------------- al día
    def _own_sync(self) -> tuple[dict, dict]:
        can, says = super()._own_sync()
        if not self.studying():
            return can, says
        c, some, r = self.case(), bool(self.study_on()), self.result()
        ns = [C._number(f.get("newtons")) or 0 for f in c["forces"]]
        can = {**can, **dict.fromkeys(("material", "hold", "force", "mesh", "calc", "result", "compare"), some), "piece": self.has(), "what": some, "notes": some, "views": False,
               "brand": False, "pdf": r is not None}
        says = {**says, "material": c["material"]["name"].split(" ")[-1] if c["material"]["name"] else "", "hold": str(len(c["holds"]) or ""),
                "force": f"{S.num(sum(ns), 4)} N" if sum(ns) else "", "mesh": ST.LEVELS[S.level(c)][0]}
        return can, says

    def _sync(self) -> None:
        super()._sync()
        if self.studying():
            self._pose()
            self.b_export.setEnabled(self.result() is not None)
        self._show_sheets()

    def _show_sheets(self) -> None:
        on = self.part == "report" and self.has()
        if on and self.result() is None and self.study_on():
            on = False
        self.sheets.setVisible(on)
        if on:
            self.sheets.raise_()
            for g in (self.panel, self.left, self.right, self.low, self.bar, self.notice):
                if g is not None and g.isVisible() and g.parent() is self:
                    g.raise_()
            self.sheets.update()

    def lay_picture(self, r) -> None:
        super().lay_picture(r)
        self.sheets.setGeometry(self.rect())
        self.sheets.area = QRectF(r)
        self.sheets.update()

    # ------------------------------------------------------------- sobre la pieza
    def legend(self) -> tuple[str, str, str]:
        """(abajo, qué es, arriba) de la escala de color."""
        _v, top, unit, more = S.values(self.case(), self.result(), self.seen)
        name = dict(SEEN)[self.seen]
        return ("5 veces o más", name, "1 vez") if self.seen == "margin" else ("0 " + unit, name, f"{S.num(top)} {unit}" + (" o más" if more else ""))

    def paint_mech(self, p, cam, w: int, h: int, tone: QColor, clear) -> None:
        if not self.studying():
            return super().paint_mech(p, cam, w, h, tone, clear)
        pc = self.piece()
        if pc is None or self.stage.sc is None or self.open_page == "piece" or self.sheets.isVisible():
            return
        c, r = self.case(), None if self.open_page in SETUP else self.result()
        if r is not None and self.ghost:
            if self._lines is None or self._lines[0] is not pc:
                self._lines = pc, S.edges(pc)
            e = self._lines[1]
            q, ok = GZ.project(cam, w, h, e.reshape(-1, 3))
            p.setPen(QPen(QColor(T.INK), 1.4, Qt.DashLine))      # el fondo de la escena es claro de noche y de día
            for i in range(0, len(q), 2):
                if ok[i] and ok[i + 1]:
                    p.drawLine(QPointF(*map(float, q[i])), QPointF(*map(float, q[i + 1])))
        far, used = .16 * pc.size, []
        for f in c["forces"]:
            t = S.face_of(pc, f)
            if not len(t):
                continue
            mid, way = S.about(pc, t)[0] + pc.off, None
            try:
                way = S.vector(pc, {**f, "newtons": 1.0})
            except CinemaError:
                pass
            n = C._number(f.get("newtons"))
            tail = mid if way is None else mid - way * far
            self._arrow(p, cam, w, h, tail, mid)
            self._tag(p, cam, w, h, tail, f"{S.num(n, 4)} N (unos {S.num(n / S.G, 2 if n < 980 else 3)} kg)" if n else "¿Cuánta fuerza?", QColor(S.LOADED), used)
        for i, x in enumerate(c["holds"]):
            t = S.face_of(pc, x)
            if len(t):
                self._tag(p, cam, w, h, S.about(pc, t)[0] + pc.off, "Sujeta", QColor(S.HELD), used)
        if r is not None:
            s = S.say(c, r)
            if s["peak"]:
                self._tag(p, cam, w, h, self.top_at(), f"Lo más cargado: {S.num(s['peak'])} MPa", QColor(T.DANGER), used)
            self._draw_scale(p)

    def _arrow(self, p, cam, w, h, a, b) -> None:
        q, ok = GZ.project(cam, w, h, [a, b])
        if not ok.all():
            return
        a, b = (np.asarray(v, float) for v in q)
        d = b - a
        size = float(np.hypot(*d))
        if size < 4:
            return
        d /= size
        n = np.array([-d[1], d[0]])
        head = QPolygonF([QPointF(*v) for v in (b, b - d * 15 + n * 8, b - d * 15 - n * 8)])
        for ink, wide in ((QColor(T.WHITE), 7.0), (QColor(T.INK), 3.4)):
            p.setPen(QPen(ink, wide, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(ink)
            p.drawLine(QPointF(*a), QPointF(*(b - d * 12)))
            p.setPen(QPen(ink, max(1.0, wide - 3)))
            p.drawPolygon(head)

    def _tag(self, p, cam, w, h, at, text: str, ink: QColor, used: list) -> None:
        """Una etiqueta con su línea, sin ponerse encima de otra."""
        q, ok = GZ.project(cam, w, h, [at])
        if not ok[0]:
            return
        c = QPointF(*map(float, q[0]))
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        tw, free = p.fontMetrics().horizontalAdvance(text) + 22, QRectF(self.stage.free)
        spots = [QRectF(c.x() + dx, c.y() + dy, tw, 30) for dx, dy in ((-tw - 36, -80), (36, -80), (36, 50), (-tw - 36, 50), (36, -130), (-tw - 36, -130), (36, 100), (-tw - 36, 100))]
        good = [r for r in spots if (free.isNull() or free.contains(r)) and not any(r.adjusted(-6, -6, 6, 6).intersects(u) for u in used)]
        r = (good or spots)[0]
        used.append(r)
        p.setPen(QPen(ink, 1.6))
        p.drawLine(QPointF(max(r.left(), min(c.x(), r.right())), r.bottom() if r.center().y() < c.y() else r.top()), c)
        p.setBrush(ink)
        p.drawEllipse(c, 3.5, 3.5)
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 7, 7)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(r, Qt.AlignCenter, text)

    def _draw_scale(self, p) -> None:
        free = self.stage.free
        if free.isNull() or self.stage.layout3d.mode == "quad":
            return
        lo, name, hi = self.legend()
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        m = p.fontMetrics()
        tall = min(260, free.height() - 90)
        if tall < 80:
            return
        box = QRectF(free.x() + 6, free.y() + 6, max(m.horizontalAdvance(x) for x in (lo, hi)) + 58, tall + 56)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(box, 9, 9)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(box.x() + 14, box.y() + 10, box.width(), 22), Qt.AlignLeft | Qt.AlignVCenter, name)
        y, k = box.y() + 42, tall / len(S.STRESS)
        for i, col in enumerate(reversed(S.STRESS)):
            p.fillRect(QRectF(box.x() + 14, y + i * k, 22, k + .5), QColor(col))
        p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
        p.drawText(QRectF(box.x() + 46, y - 4, box.width(), 20), Qt.AlignLeft | Qt.AlignVCenter, hi)
        p.drawText(QRectF(box.x() + 46, y + tall - 16, box.width(), 20), Qt.AlignLeft | Qt.AlignVCenter, lo)


def _list(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " y " + words[-1]


def _open(path: str) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))
