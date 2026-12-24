"""Las páginas de Impresión 3D (Qt): Piezas, Revisar, Ahorrar y Bandeja. Cada una trae su lado derecho en `side`.

`refresh()` las pone al día con el trabajo de la ventana (`view.Print3DView`); no calculan nada en el hilo de la ventana.
El visor 3D es uno solo y va a la página que se ve (`StagePage.take`).
"""
from __future__ import annotations

import copy
import json
import os

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget

import theme as T
import ui as UI
import workspaces.view_kit as VK

from . import cards_ui as CU
from . import estimate as E
from . import hollow as H
from . import job as J
from . import orient as O
from . import picture as PI
from . import piece as P
from . import plate as PL
from . import stage as S
from . import ui_kit as U

CUT, STAND = (240, 400), (300, 300)
SAY = {"menos soportes": ("Menos soportes", "La que menos aire deja que rellenar"), "más rápida": ("Más rápida", "La más baja"),
       "mejor cara a la vista": ("Mejor cara", "Sin marcas en el lado que has señalado")}


class Side(QWidget):
    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)

    def fill(self, *rows) -> None:
        VK.clear_layout(self.lay)
        for w in rows:
            if w is not None:
                self.lay.addWidget(w)


head = U.head


def act(text: str, fn, kind: str = "ghost", tip: str = "", on: bool = True):
    b = VK.button(text, kind, tip=tip)
    b.setEnabled(on)
    b.clicked.connect(lambda _=False: fn())
    return b


class Base(QWidget):
    def __init__(self, view):
        super().__init__()
        self.v, self.side = view, Side()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 10, 12, 10)
        self.lay.setSpacing(8)

    def bar(self, *widgets) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(6)
        for w in widgets:
            h.addStretch(1) if w is None else h.addWidget(w)
        self.lay.addLayout(h)
        return h


class StagePage(Base):
    def __init__(self, view):
        super().__init__(view)
        self.hold = QWidget()
        self.hold.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.hold.installEventFilter(self)

    def eventFilter(self, w, e) -> bool:
        if w is self.hold and self.v.stage.home is self:
            if e.type() in (QEvent.Resize, QEvent.Move, QEvent.Show):
                self.fit_stage()
                QTimer.singleShot(0, self.fit_stage)                   # con el sitio ya repartido
            elif e.type() == QEvent.Hide:
                self.v.stage.hide()
        return False

    def fit_stage(self) -> None:
        """El visor vive en la ventana y se pone encima de este hueco: cambiarlo de padre la pararía medio segundo."""
        st = self.v.stage
        if st.home is self and self.hold.isVisible():
            st.setGeometry(QRect(self.hold.mapTo(self.v, QPoint()), self.hold.size()))
            st.show()
            st.raise_()

    def take(self, movable: bool = False, mode: str = "") -> S.Stage:
        st = self.v.stage
        if st.home is not self:
            st.home = self
            self.fit_stage()
        st.movable, st.mode = movable, mode
        return st

    def alone(self, x: dict, colored: bool, mode: str = "") -> bool:
        """La pieza sola en el visor. False si aún se está preparando."""
        st = self.take(mode=mode)
        prims = self.v.prims_for(x, colored, self.v._show_page)
        if prims is None:
            return False
        st.show_pieces([{"node": x["id"] + ":0", "prims": prims}])
        return True


class PiecesPage(StagePage):
    def __init__(self, view):
        super().__init__(view)
        fit = UI.chip("Encuadrar", "fit" if "fit" in UI.I._P else None, checkable=False)
        fit.clicked.connect(lambda: view.stage.look())
        self.tools = QWidget()
        h = QHBoxLayout(self.tools)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(fit)
        h.addStretch(1)
        self.lay.addWidget(self.tools)
        self.empty = VK.note("Trae la primera pieza: de un archivo STL, 3MF, OBJ, PLY, GLB o STEP, de FORMS o de SCULPT. También puedes soltarla aquí.", "empty")
        self.b_add = act("Añadir una pieza…", lambda: view.add_files(), "primary")
        self.lay.addWidget(self.empty)
        self.lay.addWidget(self.b_add, 0, Qt.AlignHCenter)
        self.lay.addWidget(self.hold, 1)
        self.fill = QWidget()
        self.lay.addWidget(self.fill, 1)

    def refresh(self) -> None:
        v, x = self.v, self.v.piece()
        for w, on in ((self.empty, x is None), (self.b_add, x is None), (self.fill, x is None), (self.hold, x is not None), (self.tools, x is not None)):
            w.setVisible(on)
        if x is None:
            self.side.fill(VK.note("Aquí verás los datos de la pieza elegida.", "muted"))
            return
        st = self.take()
        st.marks = []
        st.caption = "" if self.alone(x, False) else "Preparando la vista…"
        qty = U.Counter("Copias", 1, J.MOST)
        qty.set(x["qty"])
        qty.changed.connect(v.set_qty)
        r = v.review_of(x)
        if r is None:
            tell = U.Notice("info", "Revisando la pieza…", "Puedes seguir trabajando.")
        elif bad := v.warns(x):
            stop = any(i["level"] == "stop" for i in bad)
            tell = U.Notice("bad" if stop else "warn", f"{len(bad)} aviso{'' if len(bad) == 1 else 's'}", bad[0]["text"])
        else:
            tell = U.Notice("ok", "Nada grave a la vista", "Es lo que PhootFlow sabe mirar; no asegura que salga bien.")
        h = x["hollow"]
        self.side.fill(head(x["name"].upper()), U.line("Medida", U.size(x["size"])), U.line("Volumen", U.cm3(x["mm3"])), U.line("Copias", qty),
                       U.line("Postura", x["posture"] or "Como llegó"), U.line("Vaciado", f"pared {U.num(h['wall'])} mm" if h else "No"), tell,
                       act("Revisar ›", lambda: v.frame.go("review"), "primary"))


class ReviewPage(StagePage):
    """Avisos sobre la pieza, tres posturas y girarla a mano."""

    def __init__(self, view):
        super().__init__(view)
        self.at, self.poses, self.pose, self.shut = "look", {}, 0, ""
        self.b_look = UI.chip("Avisos")
        self.b_pose = UI.chip("Posturas")
        self.b_hand = UI.chip("Girarla a mano")
        self.b_fit = UI.chip("Encuadrar", checkable=False)
        for b, m in ((self.b_look, "look"), (self.b_pose, "pose"), (self.b_hand, "hand")):
            b.clicked.connect(lambda _=False, m=m: self.mode(m))
        self.b_fit.clicked.connect(lambda: view.stage.look())
        self.legend = QLabel()
        self.legend.setTextFormat(Qt.RichText)
        self.bar(self.b_look, self.b_pose, self.b_hand, None, self.legend, self.b_fit)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.hold)
        w = QWidget()
        g = QVBoxLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        self.said = VK.note("", "muted")
        g.addWidget(self.said)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.cards = [U.Choice(view.color) for _ in range(3)]
        for i, c in enumerate(self.cards):
            c.clicked.connect(lambda _=False, i=i: self.choose(i))
            row.addWidget(c, 1)
        g.addLayout(row, 1)
        self.stack.addWidget(w)
        self.lay.addWidget(self.stack, 1)
        view.stage.faced.connect(self._faced)
        view.stage.marked.connect(self._marked)
        self.notices: list = []

    def mode(self, m: str, show: bool = True) -> None:
        self.at = m
        if show:
            self.refresh()

    # ---------------------------------------------------------------- lo que se ve
    def refresh(self) -> None:
        v, x = self.v, self.v.piece()
        if x is None:
            return
        for b, m in ((self.b_look, "look"), (self.b_pose, "pose"), (self.b_hand, "hand")):
            b.setChecked(m == self.at or m == "pose" and self.at == "show")
        self.stack.setCurrentIndex(1 if self.at == "pose" else 0)
        self.b_fit.setVisible(self.at != "pose")
        {"look": self._look, "pose": self._pose, "hand": self._hand, "show": self._hand}[self.at](x)

    def _look(self, x: dict) -> None:
        v, r = self.v, self.v.review_of(x)
        resin = v.printer().get("kind") == "resin"
        dots = [(S.FAIL, "Puede fallar"), (S.HANG, "Muy inclinado: quizá pida soportes" if resin else "Pedirá soportes"), (S.GREY, "Bien")]
        self.legend.setText("&nbsp;&nbsp;&nbsp;".join(f"<span style='color:{c}'>●</span> {t}" for c, t in dots))
        st = self.take()
        st.marks, self.notices = [], []
        ready = self.alone(x, r is not None)
        st.caption = "" if ready else "Preparando la vista…"
        if r is None:
            self.side.fill(head(x["name"].upper()), U.Notice("info", "Revisando la pieza…", "Puedes seguir trabajando."))
            return
        rows, n = [], 0
        issues = [i for i in r["issues"] if i["key"] not in x["fine"] or i["level"] == "stop"]
        for i in issues:
            tone = {"stop": S.FAIL, "risk": S.HANG if i["key"] in ("islands", "cups", "base") else S.FAIL, "info": T.ICON}[i["level"]]
            num = ""
            if i["at"]:
                n += 1
                num = str(n)
                st.marks.append((num, tone, np.asarray(i["at"], float)))
            w = U.Notice({"stop": "bad", "risk": "warn", "info": "info"}[i["level"]], i["text"], f"{i['why']}. {i['fix']}.", self._buttons(x, i), num, tone)
            rows.append(w)
        self.notices = rows
        let = [i for i in r["issues"] if i["level"] == "risk" and i["key"] in x["fine"]]
        count = len(rows)
        out = [head(f"{x['name']} · {count} aviso{'' if count == 1 else 's'}".upper()), *rows]
        if not rows:
            out.append(U.Notice("ok", "No he encontrado nada", "Es lo que PhootFlow sabe mirar; no asegura que salga bien."))
        if let:
            out.append(U.Notice("info", f"Has dejado pasar {len(let)}", "; ".join(i["text"] for i in let), (("Volver a verlos", self._recall),)))
        if r["skipped"]:
            out.append(head("NO SE HA PODIDO MIRAR"))
            out.append(VK.note("\n".join(r["skipped"]), "muted"))
            out.append(act("Completar la ficha…", self._card))
        out.append(act("Ver posturas ›", lambda: self.mode("pose"), "primary"))
        self.side.fill(*out)
        st.update()

    def _card(self) -> None:
        v = self.v
        pr, mt = v.printer(), v.material()
        lacks_wall = any("pared mínima" in s for s in (v.review_of(v.piece()) or {}).get("skipped", ()))
        if pr and lacks_wall and not any("impresora" in s for s in v.review_of(v.piece())["skipped"]):
            v.edit_card("material", mt or None)
        else:
            v.edit_card("printer", pr or None)

    def _buttons(self, x: dict, i: dict) -> list:
        k, out = i["key"], []
        if i["at"]:
            out.append(("Ir al sitio", lambda: self.v.stage.go_to(i["at"][0])))
        if k in ("open", "inside_out"):
            out.append(("Arreglar", lambda: self.repair(False)))
        elif k == "cuts":
            out.append(("Una sola piel", lambda: self.repair(True)))
        elif k == "loose":
            out.append(("Unir los que se tocan", lambda: self.repair(True)))
        elif k in ("fits", "islands", "overhang", "base"):
            out.append(("Ver posturas", lambda: self.mode("pose")))
        elif k == "cups":
            out.append(("Ver posturas", lambda: self.mode("pose")))
        elif k == "thin":
            out.append(("Engordar en SCULPT", self.to_sculpt))
        if k in ("trapped", "cups") and self.v.printer().get("kind") == "resin" and (k == "cups" or x["hollow"]):
            out.append(("Ahorrar ›", lambda: self.v.frame.go("save")))
        if i["level"] == "risk":
            out.append(("Seguir así", lambda: self.let_go(k)))
        return out

    def _marked(self, i: int) -> None:
        w = next((w for w in self.notices if w.findChild(QLabel).text() == str(i + 1)), None)
        if w is not None:
            self.v.props.findChildren(type(self.v.props.body.parentWidget().parentWidget()))[0].ensureWidgetVisible(w)

    def let_go(self, key: str) -> None:
        x = self.v.piece()
        x["fine"] = [*x["fine"], key]
        self.v.commit("Dejar pasar un aviso")

    def _recall(self) -> None:
        self.v.piece()["fine"] = []
        self.v.commit("Volver a ver los avisos")

    def repair(self, one_skin: bool) -> None:
        from . import check as C
        v, x = self.v, self.v.piece()
        if x["hollow"] and not v._yes("Al arreglarla se quita el vaciado y hay que hacerlo otra vez. ¿Sigo?"):
            return
        doc = v.doc

        def work(y):
            p, t = J.stored(v.cfg, doc, y.get("fix") or y["src"])
            q, s, notes = C.repair(p, t, one_skin)
            J.set_fix(v.cfg, doc, y, q, s)
            return notes
        v.edit(x, "Arreglar " + x["name"], work, "Arreglando " + x["name"], lambda notes: notes and v._info("\n".join(notes)))

    def to_sculpt(self) -> None:
        from . import save as SV
        v, x = self.v, copy.deepcopy(self.v.piece())
        if v.host is None:
            v._info("Se abre desde la ventana de PhootFlow.")
            return
        folder = os.path.join(J.folder(v.cfg, v.doc), "salidas")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "".join(c for c in x["name"] if c not in '<>:"/\\|?*').strip(" .") + " " + J.signature(x)[:6] + ".3mf")
        doc = v.doc

        def work():
            p, t = J.base(v.cfg, doc, x)
            return SV.save(path, [{"name": x["name"], "pos": p, "tri": t}], x["name"], overwrite=True)
        v.run.go("sculpt", work, lambda got: v.host.open_in("sculpt", got["path"], "ws:print3d", True), "Llevando a SCULPT", first=True)

    # ---------------------------------------------------------------- posturas
    def _key(self, x: dict) -> str:
        pr = self.v.printer()
        return json.dumps([x.get("fix") or x["src"], x.get("show"), {k: pr.get(k) for k in ("kind", "x_mm", "y_mm", "z_mm", "margin_mm", "overhang_deg")}])

    def _pose(self, x: dict) -> None:
        v, key = self.v, self._key(x)
        self.legend.setText("")
        got = self.poses.get(key)
        if got is None:
            for c in self.cards:
                c.setVisible(c is not self.cards[2] or bool(x.get("show")))
                c.tell(title="", text2="", big="", more="", rows=[], wait="Probando posturas…")
                c.setChecked(False)
            self.said.setText("")
            doc, y, pr = v.doc, copy.deepcopy(x), v.printer()

            def work():
                p, t = J.stored(v.cfg, doc, y.get("fix") or y["src"])
                props = O.propose(p, t, pr, y.get("show"))
                return [(q, PI.draw(P.drop(p, q["turn"]), t, 2 * STAND[0], 2 * STAND[1], yaw=-20, pitch=8, bed=S.BED)) for q in props]

            def end(res, key=key):
                self.poses[key] = [(q, U.pixmap(img, 2.0)) for q, img in res]
                self.pose = 0
                v._show_page()

            def bad(e, key=key):
                self.poses[key] = []
                v._warn(v.says(e))
                v._show_page()
            v.run.go("pose", work, end, "Probando posturas de " + x["name"], bad, first=True)
            self.side.fill(head("¿CÓMO LA PONGO?"), VK.note("Estoy probando muchas posturas. Con piezas grandes tarda un poco.", "muted"))
            return
        if not got:
            self.said.setText("No cabe en la impresora en ninguna postura de las probadas. Pártela o hazla más pequeña.")
        resin = v.printer().get("kind") == "resin"
        self.pose = min(self.pose, max(0, len(got) - 1))
        for i, c in enumerate(self.cards):
            c.setVisible(i < len(got))
            if i >= len(got):
                continue
            q, pix = got[i]
            f = q["facts"]
            rows = [("Aire bajo lo que cuelga", U.cm3(f["support_cm3"] * 1000)), ("Pide soportes", f"{U.num(f['support_mm2'] / 100)} cm²"), ("Alto", f"{U.num(f['height'])} mm")]
            if resin:
                s = E.resin_time(f["height"], v.printer(), v.material())
                rows.append(("Tiempo", "falta un dato" if s["missing"] else U.clock(s["seconds"])))
            names = [SAY[w][0] for w in q["why"]]
            c.tell(title=" y ".join([names[0], *[n.lower() for n in names[1:]]]), text2=SAY[q["why"][0]][1], rows=rows, pix=pix, wait="")
            c.setChecked(i == self.pose)
        if got:
            self.said.setText(f"He probado {got[0][0]['facts']['tried']} posturas y propongo estas. Los datos son calculados.")
        now = got and np.allclose(got[self.pose][0]["turn"], np.eye(3) if x["turn"] is None else np.array(x["turn"]), atol=1e-6)
        notes = [U.Notice("info", "Es una propuesta", "Si hay una cara que no quieres marcar, dímelo.", (("Señalar esa cara", lambda: self.mode("show")),))]
        if got and got[0][0]["facts"]["guessed"]:
            notes.append(U.Notice("info", "Comparadas a 45°", "No sé cuánto se puede inclinar en tu impresora sin soportes." + ("" if resin else " Ponlo en su ficha y lo repito.")))
        if resin and got:
            f = got[self.pose][0]["facts"]
            if f.get("islands") or f.get("cups"):
                bits = [f"{f['islands']} zona{'' if f['islands'] == 1 else 's'} empieza{'' if f['islands'] == 1 else 'n'} en el aire"] if f.get("islands") else []
                bits += ["hace ventosa"] if f.get("cups") else []
                notes.append(U.Notice("warn", "En esta postura", " y ".join(bits).capitalize() + "."))
        self.side.fill(head("¿CÓMO LA PONGO?"), *notes, act("Ya está puesta así" if now else "Usar esta", self.use, "primary", on=bool(got) and not now),
                       act("Girarla a mano", lambda: self.mode("hand")), act("Quitar la cara señalada", self._forget) if x.get("show") else None)

    def choose(self, i: int) -> None:
        self.pose = i
        self.refresh()

    def _turn(self, turn, name: str) -> None:
        v, x = self.v, self.v.piece()
        if x["hollow"] and not v._yes("Los agujeros se hicieron para la postura de ahora: al girarla se quita el vaciado. ¿Sigo?"):
            return
        doc = v.doc
        v.edit(x, "Cambiar la postura", lambda y: J.set_turn(v.cfg, doc, y, turn, name), "Girando " + x["name"])

    def use(self) -> None:
        q = self.poses[self._key(self.v.piece())][self.pose][0]
        self._turn(q["turn"], SAY[q["why"][0]][0])

    def _forget(self) -> None:
        self.v.piece().pop("show", None)
        self.v.commit("Quitar la cara señalada")

    # ---------------------------------------------------------------- a mano, o señalar una cara
    def _hand(self, x: dict) -> None:
        self.legend.setText("")
        show = self.at == "show"
        st = self.v.stage
        st.marks = []
        ready = self.alone(x, False, "face")
        st.caption = "Preparando la vista…" if not ready else "Toca la cara que no quieres marcar" if show else "Toca la cara que irá apoyada"
        if show:
            self.side.fill(head("LA CARA BUENA"), VK.note("Toca en la pieza el lado que se tiene que ver bien. Buscaré una postura que no le ponga soportes.", "muted"),
                           act("Volver a las posturas", lambda: self.mode("pose")))
            return
        from ui import flow
        turns = [("Hacia delante", (0, 1)), ("Hacia atrás", (0, -1)), ("A la izquierda", (1, -1)), ("A la derecha", (1, 1))]
        self.side.fill(head("GIRARLA A MANO"), VK.note("Toca la cara que quieres apoyar en la cama, o túmbala un cuarto de vuelta.", "muted"),
                       flow([act(n, lambda a=a: self.tip(*a)) for n, a in turns]), U.line("Alto", f"{U.num(x['size'][2])} mm"), U.line("Postura", x["posture"] or "Como llegó"),
                       act("Como llegó", lambda: self._turn(None, "")) if x["turn"] else None, act("Ver los avisos", lambda: self.mode("look")))

    def _now(self, x: dict) -> np.ndarray:
        """El giro que lleva la pieza como llegó a como se ve."""
        a = np.radians(x["spin"])
        spin = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
        return spin @ (np.eye(3) if x["turn"] is None else np.array(x["turn"]))

    def tip(self, axis: int, way: int) -> None:
        r = np.eye(3)
        i, j = (1, 2) if axis == 0 else (2, 0)
        r[i, i] = r[j, j] = 0.0
        r[i, j], r[j, i] = -way, way
        self._turn(r @ self._now(self.v.piece()), "A mano")

    def _faced(self, normal, _point) -> None:
        x = self.v.piece()
        if self.v.frame.current() != "review" or x is None:
            return
        if self.at == "show":
            x["show"] = [round(float(c), 6) for c in self._now(x).T @ np.asarray(normal)]
            self.at = "pose"
            self.pose = 0
            self.v.commit("Señalar la cara buena")
        elif self.at == "hand":
            self._turn(O.turn_to(normal) @ self._now(x), "A mano")


class SavePage(StagePage):
    """Resina: maciza, hueca o hueca con refuerzo, con la pieza cortada. Filamento: paredes y relleno."""

    def __init__(self, view):
        super().__init__(view)
        self.got: dict[str, dict] = {}
        self.recipes: dict[str, dict] = {}
        self.at, self.where = 1, "cards"
        self.said = VK.note("", "muted")
        self.lay.addWidget(self.said)
        self.stack = QStackedWidget()
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.cards = [U.Choice(view.color) for _ in range(3)]
        for i, c in enumerate(self.cards):
            c.clicked.connect(lambda _=False, i=i: self.choose(i))
            row.addWidget(c, 1)
        self.stack.addWidget(w)
        self.stack.addWidget(self.hold)
        self.table = QWidget()
        self.rows = QVBoxLayout(self.table)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.table)
        self.lay.addWidget(self.stack, 1)
        self.wait = QTimer(self, singleShot=True, interval=500, timeout=view._show_page)
        self._sliding = False
        view.stage.faced.connect(self._faced)

    def reset(self) -> None:
        self.where = "cards"

    def stopped(self) -> None:
        for k in [k for k, g in self.got.items() if g.get("wait")]:
            self.got[k] = {"error": "Parado. Mueve un regulador para volver a calcularlo."}

    def recipe(self, x: dict) -> dict:
        """La que se está probando. Empieza por la que lleva la pieza o por la pared mínima de su ficha."""
        if x["id"] not in self.recipes:
            least = self.v.material().get("min_wall_mm") or self.v.printer().get("min_wall_mm") or 0
            h = (x["hollow"] or {}).get("recipe") or {}
            brace = h.get("brace") or {"kind": "diagonal", "cell_mm": 12.0, "thick_mm": 2.0}
            self.recipes[x["id"]] = {"wall_mm": h.get("wall_mm") or max(2.0, least), "hole_mm": h.get("hole_mm") or 3.0, "brace": brace,
                                     "solid": list(h.get("solid") or ()), "extra": list(h.get("extra") or ())}
            if x["hollow"]:
                self.at = 2 if h.get("brace") else 1
        return self.recipes[x["id"]]

    def _full(self, x: dict, i: int) -> dict:
        r = self.recipe(x)
        out = {"wall_mm": r["wall_mm"], "hole_mm": r["hole_mm"], "solid": r["solid"], "extra": r["extra"]}
        return {**out, "brace": r["brace"]} if i == 2 else out

    def _key(self, x: dict, i: int) -> str:
        return json.dumps([x["id"], x.get("fix") or x["src"], x["turn"], i, self._full(x, i) if i else None])

    def refresh(self) -> None:
        v, x = self.v, self.v.piece()
        if x is None or self._sliding:
            return
        kind = v.printer().get("kind")
        why = ("Elige antes tu impresora", "Con resina se vacía la pieza; con filamento se ahorra con paredes y relleno.") if not kind else \
            ("No se vacía", x["no_hollow"]) if x["no_hollow"] and kind == "resin" else None
        if why is None and (r := v.review_of(x)) and any(i["key"] in ("open", "inside_out", "empty") for i in r["issues"]):
            why = ("Antes hay que arreglarla", "La malla está abierta o del revés: no se sabe qué es dentro.")
        if why:
            self.stack.hide()
            self.said.setText("")
            fn = (("Elegir mi impresora…", lambda: v.edit_card("printer")),) if not kind else (("Revisar", lambda: v.frame.go("review")),) if why[0].startswith("Antes") else ()
            self.side.fill(head(x["name"].upper()), U.Notice("info", *why, fn))
            return
        self.stack.show()
        self._resin(x) if kind == "resin" else self._filament(x)

    # ---------------------------------------------------------------- resina
    def _ask(self, x: dict, i: int) -> dict:
        key = self._key(x, i)
        if key in self.got:
            return self.got[key]
        while len(self.got) > 24:
            self.got.pop(next(iter(self.got)))
        self.got[key] = {"wait": True}
        v, doc, y, recipe = self.v, self.v.doc, copy.deepcopy(x), copy.deepcopy(self._full(x, i))

        def work():
            p, t = J.base(v.cfg, doc, y)
            made = H.make(p, t, recipe) if i else None
            if made:
                p, t = made["pos"], made["tri"]
            img = PI.draw(p, t, 2 * CUT[0], 2 * CUT[1], yaw=0, pitch=0, cut=True, color=v.color)
            return made, img

        def end(res):
            self.got[key] = {"made": res[0], "pix": U.pixmap(res[1], 2.0)}
            v._show_page()

        def bad(e):
            self.got[key] = {"error": v.says(e)}
            v._show_page()
        v.run.go(f"save:{i}", work, end, ("Cortando ", "Vaciando ", "Poniendo el refuerzo a ")[i] + x["name"], bad, first=i == self.at)
        return self.got[key]

    def _solid(self, x: dict) -> float:
        r = self.v.review_of({**x, "hollow": None, "spin": 0.0})
        return (r or {}).get("facts", {}).get("volume") or x["mm3"] + (x["hollow"] or {}).get("saved", 0.0)

    def _price(self, mm3: float) -> str:
        m = self.v.material()
        c = E.cost([{"mm3": mm3, "height": 0}], {}, m) if m else {"lines": []}
        line = next((x for x in c["lines"] if x["what"] == "Material"), None)
        return "" if line is None else "· " + U.money(line["value"])

    def _resin(self, x: dict) -> None:
        r, solid = self.recipe(x), self._solid(x)
        titles = ("Maciza", f"Hueca, pared de {U.num(r['wall_mm'])} mm", "Hueca con refuerzo")
        res = [self._ask(x, i) for i in (self.at, *(k for k in range(3) if k != self.at))]
        res = [self._ask(x, i) for i in range(3)]
        for i, (c, g) in enumerate(zip(self.cards, res)):
            m = g.get("made")
            c.setChecked(i == self.at)
            if "pix" in g:
                vol = m["volume"] if m else solid
                c.tell(title=titles[i], text2="" if not m else f"Ahorra {U.num(100 * m['saved'] / max(solid, 1e-9), 0)} %", big=U.cm3(vol), more=self._price(vol), pix=g["pix"], wait="")
            else:
                c.tell(title=titles[i], text2="", big="", more="", pix=None, wait="Calculando…" if g.get("wait") else g["error"])
        g = res[self.at]
        m = g.get("made")
        self.said.setText("Cortadas por la mitad. En verde, lo macizo. Son cifras calculadas, sin soportes." if self.where == "cards" else "")
        out = [head(x["name"].upper())]
        if self.where != "cards":
            self._stage(x, m)
            out.append(VK.note("Toca en la pieza dónde quieres el agujero: abajo, junto a la plataforma, o lejos del que ya haya." if self.where == "hole" else "Gira la pieza para ver el agujero.", "muted"))
            out.append(act("Volver a los cortes", self._cards))
            self.side.fill(*out)
            return
        self.stack.setCurrentIndex(0)
        if self.at:
            out.append(self._slider("Pared", r["wall_mm"], 0.5, 8, 0.1, lambda n: r.update(wall_mm=n)))
            out.append(self._slider("Agujeros de salida", r["hole_mm"], 1.0, 12, 0.5, lambda n: r.update(hole_mm=n)))
        if self.at == 2:
            out.append(self._slider("Una barra cada", r["brace"]["cell_mm"], 5, 60, 1, lambda n: r["brace"].update(cell_mm=n)))
            out.append(self._slider("Grueso de la barra", r["brace"]["thick_mm"], 0.8, 8, 0.1, lambda n: r["brace"].update(thick_mm=n)))
        ok, why, put = True, "", len(out)
        if g.get("wait"):
            ok = False
        elif "error" in g:
            ok = False
            out.append(U.Notice("bad", "Así no sale", g["error"]))
        elif m:
            if m["trapped"]:
                n = len(m["trapped"])
                ml = sum(q["mm3"] for q in m["trapped"])
                out.append(U.Notice("bad", "Queda resina dentro", f"{n} hueco{'' if n == 1 else 's'} sin salida, {U.cm3(ml)}. Así no se puede usar.",
                                    (("Dejarlo macizo", lambda: self.fill_in(m)), ("Poner un agujero", self.ask_hole))))
                ok, why, put = False, "Queda resina dentro", len(out)
            if m["holes"]:
                out.append(head("AGUJEROS"))
                for k, h in enumerate(m["holes"]):
                    out.append(U.line(f"{k + 1} · {U.num(h['d'])} mm, a {U.num(h['at'][2])} mm de alto", act("Ver", lambda h=h: self.see(h), "flat")))
            for t in m["notes"]:
                if not (m["trapped"] and "sin salida" in t):
                    out.append(U.Notice("warn", t))
            if m["cups"]:
                out.append(U.Notice("warn", "Hace ventosa", "Pon un agujero más cerca de la plataforma.", (("Poner un agujero", self.ask_hole),)))
            out.append(act("Otro agujero…", self.ask_hole))
        if r["solid"] or r["extra"]:
            out.append(act("Quitar lo que he añadido", self._plain))
        same = not x["hollow"] if self.at == 0 else bool(x["hollow"] and x["hollow"]["recipe"] == self._full(x, self.at))
        label = "Ya va así" if same else "Dejarla maciza" if self.at == 0 else "Usar este" if ok or not why else "Falta 1 cosa ›"
        out.insert(put, act(label, self.use, "primary", why, ok and not same))
        if x["hollow"] and self.at:
            out.append(act("Quitar vaciado", self.clear))
        out.append(VK.note("Cuánta fuerza gana con el refuerzo no lo sabemos. Tu pieza original no cambia." if self.at == 2 else "Tu pieza original no cambia.", "faint"))
        self.side.fill(*out)

    def _slider(self, name: str, val: float, lo: float, hi: float, step: float, put) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        top = U.line(name, f"{U.num(val)} mm")
        s = QSlider(Qt.Horizontal)
        s.setAccessibleName(name)
        s.setRange(round(lo / step), round(hi / step))
        s.setValue(round(val / step))

        def moved(n):
            put(round(n * step, 3))
            top.value.setText(f"{U.num(n * step)} mm")
            if not s.isSliderDown():                                  # teclado o rueda
                self.wait.start()

        def down():
            self._sliding = True

        def up():
            self._sliding = False
            self.wait.start()
        s.valueChanged.connect(moved)
        s.sliderPressed.connect(down)
        s.sliderReleased.connect(up)
        lay.addWidget(top)
        lay.addWidget(s)
        return w

    def choose(self, i: int) -> None:
        self.at = i
        self.refresh()

    def _cards(self) -> None:
        self.where = "cards"
        self.refresh()

    def fill_in(self, m: dict) -> None:
        r = self.recipe(self.v.piece())
        r["solid"] = [*r["solid"], *[list(map(float, q["at"])) for q in m["trapped"]]]
        self.refresh()

    def _plain(self) -> None:
        self.recipe(self.v.piece()).update(solid=[], extra=[])
        self.refresh()

    def ask_hole(self) -> None:
        self.where, self.look = "hole", None
        self.refresh()

    def see(self, h: dict) -> None:
        self.where, self.look = "see", h
        self.refresh()

    def _stage(self, x: dict, m: dict | None) -> None:
        self.stack.setCurrentIndex(1)
        st = self.take(mode="face" if self.where == "hole" else "")
        key = "hollow:" + self._key(x, self.at)
        v = self.v
        if key not in v._prims:
            doc, y = v.doc, copy.deepcopy(x)

            def end(got):
                v._prims[key] = got
                v._show_page()
            v.run.go("show:" + key, lambda: S.shown(*((m["pos"], m["tri"]) if m else J.base(v.cfg, doc, y))), end, "", first=True)
            st.caption = "Preparando la vista…"
            return
        st.caption = ""
        st.show_pieces([{"node": x["id"] + ":0", "prims": v._prims[key]}])
        st.marks = [(str(k + 1), v.color, np.array([h["at"]])) for k, h in enumerate((m or {}).get("holes", ()))]
        if self.look is not None:
            st.go_to(self.look["at"])
            self.look = None
        st.update()

    def _faced(self, _normal, point) -> None:
        x = self.v.piece()
        if self.v.frame.current() == "save" and self.where == "hole" and x is not None:
            r = self.recipe(x)
            r["extra"] = [*r["extra"], {"at": [float(c) for c in point], "d": r["hole_mm"]}]
            self._cards()

    def use(self) -> None:
        v, x = self.v, self.v.piece()
        if not self.at:
            self.clear()
            return
        recipe, got, doc = copy.deepcopy(self._full(x, self.at)), self.got[self._key(x, self.at)]["made"], v.doc
        v.edit(x, "Vaciar " + x["name"], lambda y: J.set_hollow(v.cfg, doc, y, recipe, got), "Guardando el vaciado")

    def clear(self) -> None:
        v, doc = self.v, self.v.doc
        v.edit(v.piece(), "Quitar el vaciado", lambda y: J.clear_hollow(v.cfg, doc, y), "Quitando el vaciado")

    # ---------------------------------------------------------------- filamento
    def _filament(self, x: dict) -> None:
        v, pr, mt = self.v, self.v.printer(), self.v.material()
        self.stack.setCurrentIndex(2)
        VK.clear_layout(self.rows)
        self.said.setText("En filamento no se vacía: se ahorra con paredes y relleno. Lo eliges aquí para calcular y lo pones igual en tu programa.")
        if not pr.get("nozzle_mm"):
            self.rows.addStretch(1)
            self.side.fill(head(x["name"].upper()), U.Notice("warn", "Falta la boquilla", "Con su medida sé cuánto plástico lleva cada pared.",
                                                             (("Completar la ficha…", lambda: v.edit_card("printer", pr)),)))
            return
        key = json.dumps(["fill", J.signature(x), x["fill"], pr["nozzle_mm"], mt.get("density")])
        g = self.got.get(key)
        if g is None:
            g = self.got[key] = {"wait": True}
            y, now = copy.deepcopy(x), dict(x["fill"])

            def end(rows):
                self.got[key] = {"rows": rows}
                v._show_page()

            def bad(e):
                self.got[key] = {"error": v.says(e)}
                v._show_page()
            v.run.go("fills", lambda: E.fills(*v.mesh_of(y), pr["nozzle_mm"], now, mt.get("density")), end, "Calculando paredes y rellenos", bad, first=True)
        if "rows" not in g:
            self.rows.addWidget(VK.note(g.get("error") or "Calculando…", "empty"))
            self.rows.addStretch(1)
        walls = sorted({r["walls"] for r in g.get("rows", ())})
        fills = sorted({r["infill"] for r in g.get("rows", ())})
        from PySide6.QtWidgets import QGridLayout
        grid = QGridLayout()
        grid.setSpacing(8)
        for j, f in enumerate(fills):
            grid.addWidget(VK.note(f"Relleno {U.num(100 * f, 0)} %", "muted"), 0, j + 1, Qt.AlignCenter)
        for i, w in enumerate(walls):
            grid.addWidget(VK.note(f"{w} paredes", "muted"), i + 1, 0)
            for j, f in enumerate(fills):
                r = next((r for r in g["rows"] if (r["walls"], r["infill"]) == (w, f)), None)
                if r is None:
                    continue
                text = f"{U.num(r['grams'], 0 if r['grams'] >= 10 else 1)} g" if r["grams"] else U.cm3(r["mm3"])
                b = UI.chip(text)
                b.setMinimumHeight(44)
                b.setChecked(r["now"])
                b.setAccessibleName(f"{w} paredes y relleno del {U.num(100 * f, 0)} %: {text}")
                b.clicked.connect(lambda _=False, r=r: self.set_fill(r))
                grid.addWidget(b, i + 1, j + 1)
        if walls:
            self.rows.addLayout(grid)
            self.rows.addStretch(1)
        now = next((r for r in g.get("rows", ()) if r["now"]), None)
        self.side.fill(head(x["name"].upper()), U.line("Paredes", str(x["fill"]["walls"])), U.line("Relleno", f"{U.num(100 * x['fill']['infill'], 0)} %"),
                       U.line("Plástico", U.cm3(now["mm3"])) if now else None, U.line("Coste", self._price(now["mm3"]).strip("· ") or "falta el precio") if now else None,
                       VK.note("Calculado, sin soportes. Cuál aguanta lo que le vas a pedir no lo sabemos.", "faint"),
                       act("Bandeja ›", lambda: v.frame.go("tray"), "primary"))

    def set_fill(self, r: dict) -> None:
        self.v.piece()["fill"] = {"walls": r["walls"], "infill": r["infill"]}
        self.v.commit("Paredes y relleno")


class TrayPage(StagePage):
    def __init__(self, view):
        super().__init__(view)
        self.node, self.said, self.left = "", "", []
        self.b_place = act("Colocar solas", self.place, tip="Las reparte otra vez. Las que llevan «No mover» se quedan.")
        self.b_top = UI.chip("Desde arriba", checkable=False)
        self.b_top.clicked.connect(lambda: view.stage.from_top())
        self.b_fit = UI.chip("Encuadrar", checkable=False)
        self.b_fit.clicked.connect(lambda: view.stage.look())
        self.trays = QHBoxLayout()
        self.trays.setSpacing(6)
        h = self.bar(self.b_place, self.b_top, self.b_fit)
        h.addStretch(1)
        h.addLayout(self.trays)
        self.lay.addWidget(self.hold, 1)
        self.foot = QHBoxLayout()
        self.foot.setSpacing(24)
        self.lay.addLayout(self.foot)

    def first_node(self, pid: str) -> str:
        d, k = self.v.doc, self.v.tray
        for i in (k, *range(len(d["trays"]))):
            for o in d["trays"][i] if i < len(d["trays"]) else ():
                if o["id"] == pid:
                    self.v.tray = i
                    return f"{pid}:{o['copy']}"
        return ""

    def _item(self) -> dict | None:
        d, k = self.v.doc, self.v.tray
        return next((o for o in (d["trays"][k] if k < len(d["trays"]) else ()) if f"{o['id']}:{o['copy']}" == self.node), None)

    def _try(self, fn, label: str) -> None:
        try:
            got = fn(self.v.doc, self.v.printer())
        except ValueError:
            return                                                     # la página dice qué falta
        self.left = got["left"]
        self.v.commit(label)

    def arrive(self) -> None:
        """Al entrar, lo que no tiene sitio se coloca; lo ya puesto no se mueve."""
        if J.unplaced(self.v.doc):
            self._try(J.put_new, "Colocar en la bandeja")
        if self._item() is None and self.v.cur:
            self.node = self.first_node(self.v.cur)

    def place(self) -> None:
        self._try(J.place, "Colocar solas")

    def move(self, node: str, dx: float, dy: float) -> None:
        self.node = node
        o = self._item()
        if o and not o["locked"]:
            o["x"], o["y"] = round(o["x"] + dx, 2), round(o["y"] + dy, 2)
            self.v.commit("Mover en la bandeja")

    def _change(self, label: str, **kw) -> None:
        o = self._item()
        if o:
            o.update(kw)
            self.v.commit(label)

    def go(self, k: int) -> None:
        self.v.tray = k
        d = self.v.doc
        if d["trays"][k]:
            o = d["trays"][k][0]
            self.node, self.v.cur = f"{o['id']}:{o['copy']}", o["id"]
            self.v.strip.set_current(o["id"])
        self.v._show_page()

    def _spin(self) -> None:
        """Un cuarto de vuelta de esa copia, sobre su centro."""
        o, x = self._item(), self.v.piece()
        a, b, _c = PL.extent(o, x["size"])
        if o.get("rot"):
            J.pose_copy(x, o, self.v.solid_of(x).p, PL.QUARTER @ np.array(o["rot"]))
            self._change("Girar en la bandeja")
        else:
            self._change("Girar en la bandeja", turned=not o["turned"], x=o["x"] + (a - b) / 2, y=o["y"] + (b - a) / 2)

    # ---------------------------------------------------------------- lo que se ve
    def refresh(self) -> None:
        v, d, pr = self.v, self.v.doc, self.v.printer()
        x, st = v.piece(), self.take(movable=True)
        VK.clear_layout(self.trays)
        VK.clear_layout(self.foot)
        st.marks = []
        if x is None:
            return
        try:
            PL.bed(pr)
        except ValueError:
            self.b_place.setEnabled(False)
            st.caption = ""
            st.show_pieces([])
            self.side.fill(head("BANDEJA"), U.Notice("warn", "Faltan las medidas de tu impresora", "Sin ellas no sé si las piezas caben.",
                                                     (("Completar la ficha…", lambda: v.edit_card("printer", pr or None)),)))
            return
        self.b_place.setEnabled(True)
        resin = pr["kind"] == "resin"
        word = "Cuba" if resin else "Bandeja"
        if self._item() is None:
            self.node = self.first_node(v.cur)
        for k in range(len(d["trays"])):
            b = UI.chip(f"{word} {k + 1}")
            b.setChecked(k == v.tray)
            b.clicked.connect(lambda _=False, k=k: self.go(k))
            self.trays.addWidget(b)
        items, late = self._items()
        st.fixed = {f"{o['id']}:{o['copy']}" for tr in d["trays"] for o in tr if o["locked"]}
        st.show_pieces(items, bed=(pr["x_mm"], pr["y_mm"]), lit=self.node)
        st.caption = "Preparando las piezas…" if late else "Propuesta: puedes mover cualquiera"
        got = v.found_of(v.tray)
        st.marks = [(str(n + 1), T.DANGER, np.array(c["at"][len(c["at"]) // 2:][:1])) for n, c in enumerate((got or {}).get("clash", ())[:9])]
        self._totals(resin)
        self._side(x, resin, word)

    def show_tray(self, caption: str) -> None:
        """La bandeja tal cual en el visor de otra página."""
        v, d, pr = self.v, self.v.doc, self.v.printer()
        items, late = self._items()
        v.stage.marks = []
        v.stage.show_pieces(items, bed=(pr["x_mm"], pr["y_mm"]))
        v.stage.caption = "Preparando las piezas…" if late else caption

    def _items(self) -> tuple[list[dict], bool]:
        v, d = self.v, self.v.doc
        items, late = [], False
        for o in d["trays"][v.tray] if v.tray < len(d["trays"]) else ():
            y = J.piece(d, o["id"])
            prims = v.prims_for(y, False, v._show_page)
            if prims is None:
                late = True
                continue
            r, at = PL.pose(o, y["size"])
            items.append({"node": f"{o['id']}:{o['copy']}", "prims": prims, "rot": r, "at": at})
        return items, late

    def _notices(self, resin: bool, word: str) -> list:
        v, d = self.v, self.v.doc
        out = []
        lost = J.unplaced(d)
        if lost:
            why = {(o["id"], o["copy"]): o["why"] for o in self.left}
            names = dict.fromkeys(J.piece(d, i)["name"] + (f": {why[(i, c)].lower()}" if (i, c) in why else "") for i, c in lost)
            out.append(U.Notice("bad", f"{len(lost)} sin sitio", "; ".join(names), (("Colocarlas", lambda: self._try(J.put_new, "Colocar en la bandeja")),)))
        if v.tray < len(d["trays"]) and d["trays"][v.tray]:
            off, got = J.outside(d, v.tray, v.printer()), v.found_of(v.tray)
            if off:
                names = dict.fromkeys(J.piece(d, k[0])["name"] for k in off)
                out.append(U.Notice("bad", "Se sale de la zona", ", ".join(names)))
            if got is None:
                out.append(U.Notice("info", "Mirando si se tocan…"))
            for n, c in enumerate((got or {}).get("clash", ())[:4]):
                out.append(U.Notice("bad", "Dos piezas " + J.HOW[c["how"]], f"{J.names(d, [c['a'], c['b']])}: saldrían pegadas.",
                                    (("Ir al sitio", lambda c=c: v.stage.go_to(c["at"][0])),), str(n + 1)))
            if len((got or {}).get("clash", ())) > 4:
                out.append(VK.note(f"Y {len(got['clash']) - 4} choques más.", "muted"))
            for s in (got or {}).get("stuck", ()):
                if not s["meant"]:
                    more = (f"{J.names(d, s['who'][:1])}, dentro de {J.names(d, s['who'][1:])}. No hemos encontrado por dónde sacarla." if s["how"] == "inside" else
                            f"{J.names(d, s['who'])}. No se tocan, pero no hemos encontrado por dónde sacarlas.")
                    out.append(U.Notice("bad", "Quedaría encerrada" if s["how"] == "inside" else "Quedarían como una cadena", more, (("Es a propósito", lambda s=s: self._mean(s)),)))
            if got and got["close"]:
                c = got["close"][0]
                out.append(U.Notice("warn", "Van muy juntas", f"{J.names(d, [c['a'], c['b']])}: {U.num(c['mm'])} mm" + (f", y {len(got['close']) - 1} más" if len(got["close"]) > 1 else "")))
            if got is not None and not (lost or off or got["close"] or got["clash"] or got["stuck"]):
                n = sum(len(t) for t in d["trays"])
                out.append(U.Notice("ok", "Cabe" if n == 1 else f"Caben las {n}", f"En {len(d['trays'])} {word.lower()}s" if len(d["trays"]) > 1 else "No se toca ninguna" if n > 1 else ""))
        bad = J.blocked(d, v.tray, v.review_of) if v.tray < len(d["trays"]) else []
        if bad:
            x = J.piece(d, bad[0][0])
            out.append(U.Notice("bad", f"{x['name']} no se puede preparar", bad[0][1], (("Revisar", lambda: (v.pick(x["id"]), v.frame.go("review"))),)))
        waxes = [x for x in d["pieces"] if x["no_hollow"]]
        if waxes and resin:
            out.append(U.Notice("info", f"{waxes[0]['name']}: no se vacía", waxes[0]["no_hollow"]))
        return out

    def _side(self, x: dict, resin: bool, word: str) -> None:
        v, d, o = self.v, self.v.doc, self._item()
        qty = U.Counter("Copias", 1, J.MOST)
        qty.set(x["qty"])
        qty.changed.connect(self._qty)
        gap = U.Counter("Entre piezas, en milímetros", 0, 50)
        gap.set(round(d["gap_mm"]))
        gap.changed.connect(self._gap)
        h = x["hollow"]
        rows = [head(x["name"].upper()), U.line("Medida", U.size(x["size"])), U.line("Vaciado", f"pared {U.num(h['wall'])} mm" if h else "No") if resin else None, U.line("Copias", qty)]
        if o:
            lock = UI.chip("No mover")
            lock.setChecked(o["locked"])
            lock.clicked.connect(lambda on: self._change("No mover", locked=bool(on)))
            rows.append(UI.flow([act("Girar 90°", self._spin, on=not o["locked"]), lock, act("Quitar", v.remove, tip="Quita la pieza y sus copias del trabajo. Ctrl+Z la devuelve.")]))
        pr = v.printer()
        rows += [head(word.upper()), U.line("Zona", f"{U.num(pr['x_mm'])} × {U.num(pr['y_mm'])} × {U.num(pr['z_mm'])} mm"), U.line("Entre piezas (mm)", gap), *self._notices(resin, word)]
        on = v.tray < len(d["trays"]) and bool(d["trays"][v.tray]) and not v.run.busy("export")
        got = v.found_of(v.tray) or {"clash": [], "stuck": []}                     # mientras se mira, quien manda es `view.gate`
        why = J.stops(d, v.tray, pr, v.review_of, got) if on else []
        on, tip = on and not why, "\n".join(why[:4])
        two = QWidget()
        two_l = QHBoxLayout(two)
        two_l.setContentsMargins(0, 0, 0, 0)
        two_l.addWidget(act("Guardar 3MF", lambda: v.save_as(".3mf"), tip=tip, on=on))
        two_l.addWidget(act("STL", lambda: v.save_as(".stl"), tip=tip, on=on))
        rows += [act("Abrir en mi programa ›", v.open_in_program, "primary", tip or "Guarda la bandeja y la abre con el programa que Windows tenga para los 3MF", on), two]
        if self.said:
            rows.append(VK.note(self.said, "muted"))
        rows.append(VK.note("PhootFlow prepara la bandeja. No enciende la impresora. Los soportes los pone, por ahora, tu programa.", "faint"))
        self.side.fill(*rows)

    def _mean(self, s: dict) -> None:
        self.v.doc["meant"].append(s["key"])
        self.v.commit("Enganchadas a propósito")

    def _qty(self, n: int) -> None:
        J.set_qty(self.v.doc, self.v.piece(), n)
        try:
            self.left = J.put_new(self.v.doc, self.v.printer())["left"]
        except ValueError:
            pass
        self.v.commit("Copias", key="qty:" + self.v.cur)

    def _gap(self, n: int) -> None:
        self.v.doc["gap_mm"] = float(n)
        self.v.commit("Separación", key="gap")

    def _totals(self, resin: bool) -> None:
        v, d = self.v, self.v.doc
        plastic = {x["id"]: v.plastic_of(x) for x in d["pieces"]}
        pr, mt = v.printer(), v.material()
        got = J.totals(d, v.tray, pr, mt, plastic)
        name = "Resina" if resin else "Material"
        if got["waiting"]:
            cells = [(name, "falta la boquilla" if not pr.get("nozzle_mm") else "calculando…", "")]
        else:
            grams = f" · {U.num(got['grams'], 0)} g" if got["grams"] else ""
            line = next((x for x in got["lines"] if x["what"] == "Material"), None)
            cells = [(name, U.cm3(got["cm3"] * 1000) + grams, "calculado, sin soportes")]
            cells.append(("Coste del material", U.money(line["value"]) if line else "—", line["how"] if line else "falta " + ("el precio" if mt else "elegir el material")))
            if resin:
                cells.append(("Tiempo", U.clock(got["seconds"]) if got["seconds"] else "—", "calculado con tus segundos" if got["seconds"] else "faltan datos en las fichas"))
            else:
                cells.append(("Tiempo", "—", "lo dirá tu programa"))
        for a, b, c in cells:
            self.foot.addWidget(U.cell(a, b, c))
        self.foot.addStretch(1)
