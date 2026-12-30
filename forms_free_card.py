"""«Superficies» en la ventana de FORMS (D-555): empezar desde una forma y estirarla con el ratón, darle grosor o hacerla maciza.

Al tirar solo se suma sobre la malla de `forms.subd` y se enseña eso; al soltar, el motor rehace la forma exacta en su hilo. Se puede seguir tirando mientras tanto:
manda siempre lo último. `Stretch` es la capa del lienzo (con el mismo trato que `forms_grip_card.Grips`) y `FreeMixin`, lo de la ventana.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QSlider, QToolButton, QWidget

import forms_grip as GP
import render_icons as RI
import settings_link as SL
import theme as T
from forms import doc as D
from forms import params as PA
from forms import subd as S
from textos import claro

tr = SL.tr
TOOL, SOLID, WALL = "stretch", "fr_solid", "fr_wall"
TOOLS = (TOOL, SOLID, WALL)
SOON = (("Línea", "Dibujar una línea en un plano o en el aire"), ("Piel", "Una superficie entre líneas"), ("Cortar", "Cortar con una línea o con otra piel"),
        ("Unir", "Pasar suave de una superficie a otra"))
SHAPES = (("plate", "losa", "Un trozo plano, para curvarlo"), ("tube", "cilindro", "Con el fondo cerrado y la boca abierta"), ("ball", "esfera", "Redonda, para darle forma"),
          ("box", "cubo", "Con los cantos ya redondos"))
SYM = (("x", "Dos lados", "Lo que haces a un lado, también al otro"), ("turn", "Alrededor", "Toda la vuelta a la vez, como en un torno"), ("", "Sin ella", "Solo donde tiras"))
START = {"plate": "", "tube": "turn", "ball": "turn", "box": "x"}
REACH = 45                       # el regulador «Lo de alrededor», de 0 a 100
NEAR = 12                        # px: hasta dónde se coge un borde


def reach_mm(i: float, size: float) -> float:
    return size * (0.04 + 0.96 * (i / 100) ** 1.7) * 0.75


def feature(part: dict, sel: str = "") -> dict | None:
    """La forma libre de la que se trabaja: la elegida o la última."""
    have = [f for f in part["features"] if f["type"] == "free" and not f.get("off")]
    return next((f for f in have if f["id"] == sel), have[-1] if have else None)


def title(v) -> str:
    return "Nueva superficie" if feature(v.part, v.sel) is None else {TOOL: "Estirar", SOLID: "Maciza", WALL: "Grosor"}[v.tool]


def has(part: dict) -> bool:
    return feature(part) is not None


class Stretch:
    """La forma encima del lienzo mientras «Estirar» está en la mano."""

    def __init__(self, canvas, view, f: dict):
        self.c, self.v, self.fid = canvas, view, f["id"]
        self.sym, self.cage = f.get("sym") or "", {"v": f["cage"]["v"], "f": f["cage"]["f"]}
        self.net = S.net(self.cage)
        self.tri = self.net.tri.astype(np.uint32)
        self.hov: dict | None = None
        self.held: dict | None = None
        self.typed, self.drawn = "", False
        self.p = self.net.surface(self.cage["v"])
        self.size = float(np.linalg.norm(np.ptp(self.p, axis=0)))

    # --- lo que se ve al tirar
    def skin(self, p: np.ndarray) -> None:
        """Pone esta superficie en el sitio del cuerpo, sin pasar por el motor."""
        from forms_canvas import G, SC
        c = self.c
        if not c.sc:
            return
        if not self.drawn:                                     # el cuerpo exacto se aparta; los demás siguen
            self.drawn = True
            sh = c.shown
            mine = [n for n in c.sc["nodes"] if sh and n["id"] == sh.oid or str(n["id"]).startswith("body-")]
            c._no_ghost()
            c._aside += mine
            c.sc["nodes"] = [n for n in c.sc["nodes"] if n not in mine]
            self.mat = SC.add_material(c.sc, SC.material(color=c.color, double_sided=True))
            if sh:
                off = np.array([f["body"] != self.fid for f in sh.faces])[sh.face] if len(sh.faces) else np.zeros(len(sh.tri), bool)
                if off.any():
                    SC.add_object(c.sc, SC.prim(sh.pos, sh.tri[off], sh.nrm, mat=self.mat), "Lo demás", G.ZUP, oid="ghost-rest")
            self.node = None
        nrm = self.net.normals(p)
        q = SC.prim(p, self.tri, nrm, mat=self.mat)
        q["drawn"] = q["lines"] = np.zeros((0, 2, 3))
        q["live"] = True
        if self.node is None:
            self.node = SC.add_object(c.sc, q, "Forma", G.ZUP, oid="ghost-free")
        node = next(n for n in c.sc["nodes"] if n["id"] == "ghost-free")
        c.sc["meshes"][node["mesh"]]["prims"] = [q]
        self.p = p
        c._dirty = True
        c.update()

    # --- sitios
    def _px(self, i: int, p):
        from forms_canvas import GZ, UP
        _a, _b, w, h = self.c._rect(i)
        q, ok = GZ.project(self.c.layout3d.cams[i], w, h, np.asarray(p, float).reshape(-1, 3) @ UP.T)
        return q, ok

    def _ray(self, i: int, x, y):
        from forms_canvas import TO
        a, b, w, h = self.c._rect(i)
        o, u = self.c.layout3d.cams[i].ray(x - a, y - b, w, h)
        u = TO @ u
        return TO @ o, u / np.linalg.norm(u)

    def rims(self) -> list[np.ndarray]:
        return [np.vstack([self.p[r], self.p[r[:1]]]) for r in self.net.rims]

    def touch(self, x, y) -> dict | None:
        """Lo que se cogería ahí: un borde abierto, o el punto de la superficie."""
        i = self.c.layout3d.at(x, y, self.c.width(), self.c.height())
        if i is None:
            return None
        a, b, w, h = self.c._rect(i)
        at = np.array([x - a, y - b])
        for k, r in enumerate(self.rims()):
            q, ok = self._px(i, r)
            if not ok.all():
                continue
            s, d = q[:-1], np.diff(q, axis=0)
            t = np.clip(((at - s) * d).sum(1) / np.maximum((d * d).sum(1), 1e-9), 0, 1)
            far = np.linalg.norm(s + d * t[:, None] - at, axis=1)
            j = int(np.argmin(far))
            if far[j] < NEAR:
                p = r[j] + (r[j + 1] - r[j]) * t[j]
                return {"kind": "rim", "rim": k, "at": p, "pane": i, "xy": (x, y)}
        hit = self._hit(i, x, y)
        return {"kind": "zone" if self.v.fre["flat"] else "point", "rim": None, "at": hit, "pane": i, "xy": (x, y)} if hit is not None else None

    def _hit(self, i: int, x, y):
        """Dónde toca el rayo en lo que se ve ahora."""
        o, u = self._ray(i, x, y)
        p0, p1, p2 = (self.p[self.tri[:, k]] for k in range(3))
        e1, e2 = p1 - p0, p2 - p0
        h = np.cross(u, e2)
        a = (e1 * h).sum(1)
        ok = np.abs(a) > 1e-12
        a, s = np.where(ok, a, 1.0), o - p0
        uu, q = (s * h).sum(1) / a, np.cross(s, e1)
        vv, t = (q @ u) / a, (e2 * q).sum(1) / a
        ok &= (uu >= -1e-9) & (vv >= -1e-9) & (uu + vv <= 1 + 1e-9) & (t > 1e-6)
        if ok.any():
            return o + u * float(t[ok].min())
        a, b, _w, _h = self.c._rect(i)                         # justo en la silueta: lo más cercano
        px, seen = self._px(i, self.p)
        far = np.where(seen, np.hypot(px[:, 0] + a - x, px[:, 1] + b - y), np.inf)
        k = int(np.argmin(far))
        return self.p[k] if far[k] < NEAR * .7 else None

    # --- ratón
    def look(self, x, y) -> bool:
        got = self.touch(x, y)
        if got or self.hov:
            self.hov = got
            self.c.setCursor(Qt.OpenHandCursor if got else Qt.ArrowCursor)
            self.c.update()
        return got is not None

    def _take(self, got: dict) -> dict:
        """Coge ese sitio: prepara el tirón y hacia dónde puede ir."""
        f = self.v.fre
        reach = reach_mm(f["reach"], self.size)
        flat = reach * .6 if f["flat"] and got["rim"] is None else 0.0
        pl = S.Pull(self.cage, got["at"], reach, flat, got["rim"], self.sym)
        n = self.net.normals(self.p)[pl.i]
        z = np.array([0, 0, 1.0])
        if got["rim"] is not None:                             # un borde sale hacia donde ya va la pared
            r = self.p[self.net.rims[got["rim"]]]
            mid, up = r.mean(0), self.p.mean(0)
            n = mid - up
            n = n / max(np.linalg.norm(n), 1e-9)
            n = max((s * e for e in np.eye(3) for s in (1, -1)), key=lambda e: float(e @ n)) if max(abs(n)) > .85 else n
        ways = []
        if self.sym == "turn":
            out = np.array([*pl.at[:2], 0.0])
            out = out / np.linalg.norm(out) if np.linalg.norm(out) > 1e-3 else None
            ways = [z] if out is None else [z, out] if got["rim"] is not None or abs(n[2]) > .7 else [out, z]
        else:
            ways = [n, *(e for e in (np.eye(3)[2], np.eye(3)[0], np.eye(3)[1]) if abs(e @ n) < .98)]
        return {**got, "pull": pl, "ways": ways, "way": ways[0], "d": np.zeros(3), "moved": False, "free": False, "raw": None}

    def press(self, x, y) -> bool:
        got = self.touch(x, y)
        if got is None:
            if self.held:
                self.drop()
            return False
        if self.held and self.held["moved"]:
            self.drop()
        self.held, self.typed = self._take(got), ""
        self.held["down"] = True
        self.c.setCursor(Qt.ClosedHandCursor)
        self.c.update()
        return True

    def move(self, x, y, free: bool) -> None:
        H = self.held
        if H is None or not H.get("down") or self.typed:
            return
        dx = np.array([x - H["xy"][0], y - H["xy"][1]])
        far = float(np.hypot(*dx))
        if not H["moved"] and far < 5:
            return
        i, at = H["pane"], H["pull"].at
        if far < 40 or not H["moved"]:                          # hacia dónde va: lo que más se parece a lo que hace la mano; se decide al arrancar
            q, ok = self._px(i, np.array([at, *(at + w * self.size * .05 for w in H["ways"])]))
            if ok.all():
                best = []
                for k, w in enumerate(H["ways"]):
                    s = q[k + 1] - q[0]
                    n = float(np.hypot(*s))
                    best.append(abs(float(s @ dx)) / max(n * far, 1e-9) * (1.06 if k == 0 else 1) if n > 2 else -1)
                k = int(np.argmax(best))
                if best[k] <= 0:
                    self.c.said.emit("Desde esta vista no se ve hacia dónde tira: gírala un poco")
                    return
                H["way"] = H["ways"][k]
        a0, a1 = self._along(i, *H["xy"], at, H["way"]), self._along(i, x, y, at, H["way"])
        if a0 is None or a1 is None:
            return
        v = a1 - a0
        H["moved"], H["free"] = True, free
        if self.c.magnet and not free:
            from forms_canvas import fine_step
            st = max(fine_step(self.c._scale(i, at)), .1)
            v = round(v / st) * st
            H["step"] = st
        self.go(v)

    def _along(self, i: int, x, y, at, way) -> float | None:
        """Lo que ha corrido el ratón a lo largo de esa dirección."""
        o, u = self._ray(i, x, y)
        k = float(way @ u)
        den = 1 - k * k
        if den < 1e-4:
            return None
        w = at - o
        return float((k * (u @ w) - way @ w) / den)

    def go(self, v: float) -> None:
        H = self.held
        H["v"], H["d"] = v, H["way"] * v
        self.skin(H["pull"].surface(H["d"]))
        self.v.free_measures(H)
        self.c._tell()

    def release(self) -> None:
        H = self.held
        if H is None:
            return
        H["down"] = False
        self.c.setCursor(Qt.OpenHandCursor)
        if self.typed:
            return
        if not H["moved"]:                                     # un clic: queda elegido, para escribir cuánto
            self.v.free_picked()
            return
        self.settle()

    def settle(self) -> None:
        """Se queda como está: la malla nueva, a la receta, y el motor la rehace."""
        H = self.held
        if H and abs(H.get("v") or 0) > 1e-6:
            self.cage = H["pull"].to(H["d"])
            last = {"before": H["pull"].cage, "at": H["pull"].at, "rim": H["rim"], "way": H["way"], "v": H["v"], "raw": H["raw"], "flat": H["kind"] == "zone"}
            self.held = None
            self.v.free_done(self.cage, last)
        else:
            self.drop()

    def drop(self) -> None:
        """Suelta sin cambiar nada."""
        H, self.held, self.typed = self.held, None, ""
        if H and H["moved"]:
            self.skin(self.net.surface(self.cage["v"]))
        self.v.free_measures(None)
        self.c._tell()
        self.c.update()

    # --- teclado y medida
    def key(self, e) -> bool:
        H, t, k = self.held, e.text(), e.key()
        if H is None:
            return False
        if k == Qt.Key_Escape:
            self.drop()
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.typed:
            if not self.amount(self.typed):
                return True
            self.typed = ""
            self.settle()
        elif k == Qt.Key_Backspace and self.typed:
            self.typed = self.typed[:-1]
        elif t and (t in "0123456789,." or t == "-" and not self.typed):
            self.typed += t
        else:
            return False
        self.c._tell()
        self.c.update()
        return True

    def amount(self, text: str) -> bool:
        """Pone cuánto, escrito: con signo menos, al revés de como iba."""
        H = self.held
        try:
            v = float(PA.number(self.v.read(text), self.v._vals()))
        except (ValueError, PA.ParamError) as err:
            self.c.said.emit(claro(err))
            return False
        if H.get("v", 0) < 0 and not text.strip().startswith("-"):
            v = -v
        H["moved"], H["raw"] = True, text
        self.go(v)
        return True

    def measure(self) -> tuple[str, str]:
        H = self.held
        if H is None or not H["moved"] and not self.typed:
            return "", ""
        return "Cuánto", self.typed + "▏" if self.typed else self.now()

    def now(self) -> str:
        from forms_canvas import GZ
        return GZ.show(abs(self.held.get("v") or 0.0))

    # --- pintar
    def before(self, p, cam, w, h) -> None:
        pass

    def top(self, p, cam, w, h) -> None:
        from forms_canvas import MARK as ACCENT
        i = next((k for k, c in enumerate(self.c.layout3d.cams) if c is cam), 0)
        H, hov = self.held, self.hov
        on = (H or hov or {}).get("rim")
        for k, r in enumerate(self.rims()):
            self.c.many(p, cam, w, h, [r], ACCENT if k == on else T.WARN, 4.0 if k == on else 2.6)
        if H is None:
            if hov:
                q, ok = self._px(i, hov["at"])
                if ok[0]:
                    GP.paint(p, q[0], ACCENT, "over")
                    GP.label(p, w, h, q[0], self.word(hov), ACCENT)
            return
        spot = H["pull"].spot(H["d"]) if H["moved"] else H["pull"].at
        q, ok = self._px(i, np.array([H["pull"].at, spot, spot + H["way"] * self.size * .01]))
        if not ok.all():
            return
        if H["moved"]:
            self.c.many(p, cam, w, h, [np.array([H["pull"].at, spot])], ACCENT, 3.0)
        GP.paint(p, q[1], ACCENT, "held", [tuple(q[2] - q[1])])
        if H["moved"] or self.typed:
            step = tr("Imán:") + " " + GP.SL.tr(self._step()) if H.get("step") and not H["free"] and not self.typed else ""
            GP.label(p, w, h, q[1], self.typed + "▏" if self.typed else self.now(), ACCENT, step)
        else:
            GP.label(p, w, h, q[1], self.word(H), ACCENT, tr("Arrastra o escribe cuánto"))

    def _step(self) -> str:
        from forms_canvas import GZ
        return GZ.show(self.held["step"])

    def word(self, got: dict) -> str:
        return tr({"rim": "Borde", "zone": "Zona", "point": "Punto"}[got["kind"]])


class FreeMixin:
    """Lo que hace la ventana de FORMS con las superficies."""
    fre: dict = {"reach": REACH, "flat": False, "last": None, "fid": ""}
    _fr_wait = False

    def begin_free(self, tool: str) -> None:
        self.fre = {**self.fre, "last": None}
        f = feature(self.part, self.sel)
        self.sel = f["id"] if f else ""
        if tool != TOOL and f is None:
            self.ui.say("Aún no hay ninguna superficie: empieza por una forma")
        self._show()
        if f is not None and tool != TOOL:
            self.free_finish(tool)

    def free_new(self, shape: str) -> bool:
        """Una forma de partida, como cuerpo aparte. Con «Estirar» ya en la mano."""
        if self.tool != TOOL:
            self.set_tool(TOOL)
        name = S.SHAPES[shape]

        def fn(p):
            return D.add(p, "free", op="new", shape=shape, cage=S.start(shape), sym=START[shape], finish="solid" if shape in ("ball", "box") else "")
        first = not D.alive(self.part)
        return self.change(name, fn, first)

    def show_free(self) -> None:
        """La capa de estirar, sobre la forma de ahora."""
        if self.tool != TOOL:
            if isinstance(self.v.grips, Stretch):
                self.v.grips = None
            return
        f = feature(self.part, self.sel)
        old = self.v.grips
        if f is None or not self.has_engine or self.asm:
            self.v.grips = None
            return
        if isinstance(old, Stretch) and old.fid == f["id"] and old.held:
            return
        L = self.v.grips = Stretch(self.v, self, f)
        if any(x["feature"] == f["id"] for x in self.s.failed) or self.s.shown is None:      # no sale: se ve la forma igual, para arreglarla tirando
            L.skin(L.p)
        self.v.update()

    def free_held(self) -> bool:
        L = self.v.grips
        return isinstance(L, Stretch) and L.held is not None

    def free_picked(self) -> None:
        """Hay un sitio elegido: la casilla «Cuánto» es para él."""
        self.fre["last"] = None
        self.free_measures(self.v.grips.held)

    def free_done(self, cage: dict, last: dict | None) -> None:
        self.fre["last"] = last
        self._fr_ask = cage
        self._free_send()

    _fr_ask: dict | None = None

    def _free_send(self) -> None:
        """La última malla, a la receta. Si el motor aún está con otra, esa se deja a medias y se va a por esta."""
        cage, L = self._fr_ask, self.v.grips
        if cage is None or self.closed:
            return
        fid = L.fid if isinstance(L, Stretch) else (feature(self.part, self.sel) or {}).get("id")
        if fid is None:
            return
        if self.busy and not self._typed:                      # algo que no se puede dejar a medias: al acabar
            QTimer.singleShot(60, self, self._free_send)
            return
        self._fr_ask = None

        def fn(p):
            f = next((f for f in p["features"] if f["id"] == fid), None)
            if f is not None:
                f["cage"] = cage
            return fid
        self.change("Estirar", fn, typed=True)

    def free_set(self, name: str, **data) -> None:
        f = feature(self.part, self.sel)
        if f is None:
            return
        fid = f["id"]
        self.change(name, lambda p: next(x for x in p["features"] if x["id"] == fid).update(data) or fid)

    def free_again(self, text) -> None:
        """La casilla «Cuánto»: pone la medida de lo elegido, o cambia la del último tirón."""
        L, last = self.v.grips, self.fre["last"]
        if not isinstance(L, Stretch):
            return
        if L.held is None and last:
            L.cage = last["before"]
            L.p = L.net.surface(L.cage["v"])
            kind = "rim" if last["rim"] is not None else "zone" if last["flat"] else "point"
            L.held = L._take({"kind": kind, "rim": last["rim"], "at": last["at"], "pane": 0, "xy": (0, 0)})
            L.held.update(way=last["way"], v=last["v"])
        if L.held is None:
            return self.ui.say("Toca antes un punto o un borde de la forma")
        if L.amount(str(text)):
            L.settle()

    def free_reach(self, i: int, end: bool = True) -> None:
        """«Lo de alrededor»: vale para el siguiente tirón y, si se acaba de tirar, también para ese."""
        self.fre["reach"] = i
        L, last = self.v.grips, self.fre["last"]
        if isinstance(L, Stretch) and L.held:
            H = L.held
            n = L._take({k: H[k] for k in ("kind", "rim", "at", "pane", "xy")})
            n.update(way=H["way"], moved=H["moved"], raw=H["raw"])
            L.held = n
            if H["moved"]:
                L.go(H["v"])
        elif isinstance(L, Stretch) and last and end:
            self.free_again(f"{abs(last['v']):.6g}")

    def free_measures(self, H: dict | None) -> None:
        """Lo que se lee en el panel mientras se tira."""
        look = getattr(self.ui, "free_look", None)
        if look and self.tool == TOOL:
            try:
                look(H)
            except RuntimeError:                               # el panel se está rehaciendo
                pass

    def free_error(self) -> dict | None:
        f = feature(self.part, self.sel)
        return next((x for x in self.s.failed if f and x["feature"] == f["id"]), None)

    def free_finish(self, tool: str) -> None:
        """«Maciza» y «Grosor»: se ponen al momento y su tarjeta queda delante para cambiarlas."""
        f = feature(self.part, self.sel)
        if f is None:
            return
        if tool == SOLID and f.get("finish") != "solid":
            self.free_set("Maciza", finish="solid")
        elif tool == WALL and f.get("finish") != "wall":
            most, _at = S.thickest(f["cage"], bool(f.get("out")))
            self.free_set("Grosor", finish="wall", thickness=f.get("thickness") or (2 if most > 2.05 else max(math.floor(most * 9) / 10, .1)))


# ------------------------------------------------------------------ el panel
def tile(name: str, text: str, tip: str, fn) -> QToolButton:
    from forms_canvas import ACCENT
    import shell_buttons as B
    b = QToolButton()
    b.setText(tr(text))
    b.setToolTip(tr(tip))
    b.setAccessibleName(tr(text))
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    b.setIcon(QIcon(B.task_icon(name, 26, ACCENT)))
    b.setIconSize(QSize(26, 26))
    b.setCursor(Qt.PointingHandCursor)
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    from forms_canvas import MARK as ACCENT
    b.setStyleSheet(f"QToolButton {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; font-weight: 600; font-size: 13px; color: {T.TEXT_STRONG}; padding: 8px 4px; min-width: 116px; min-height: 56px; max-height: 56px; }}"
                    f" QToolButton:hover, QToolButton:focus {{ border-color: {ACCENT}; }} QToolButton:disabled {{ color: {T.MUTED}; }}")
    b.clicked.connect(lambda *_: fn())
    return b


def fill_start(ui) -> None:
    """«Nueva superficie»: desde qué empezar."""
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    lay.addWidget(label("DESDE UNA FORMA", "fmLbl"))
    box = QWidget()
    g = QGridLayout(box)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(8)
    for i, (k, icon, tip) in enumerate(SHAPES):
        ui.card[k] = b = tile(icon, S.SHAPES[k], tip, lambda k=k: v.free_new(k))
        g.addWidget(b, i // 2, i % 2)
    lay.addWidget(box)
    lay.addWidget(label("DE OTRO SITIO", "fmLbl"))
    ui.card["traer"] = button("Traer un STEP o un IGES…", v.import_dialog, "También si llega abierto")
    lay.addWidget(ui.card["traer"])
    lay.addWidget(label("PRÓXIMAMENTE", "fmLbl"))
    lay.addWidget(label("Dibujar una línea, o poner una imagen y calcarla."))


def fill(ui) -> None:
    from forms_hole_card import _field, _seg
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    ui.card, ui.hole_look, ui.hole_ahead, ui.free_look = {}, False, lambda _m: None, None
    f = feature(v.part, v.sel)
    if f is None:
        return fill_start(ui)
    bad, way = v.free_error(), f.get("finish") or ""
    if v.tool == TOOL:
        _stretch(ui, f)
    elif v.tool == WALL:
        lay.addWidget(label("Una pared del mismo grosor en toda la forma"))
        _field(ui, "Grosor", f.get("thickness", 2), lambda x: None if ui.hole_look else v.free_set("Grosor", finish="wall", thickness=x))
        lay.addWidget(label("HACIA", "fmLbl"))
        _seg(ui, (("in", "Dentro", "Lo de fuera se queda como está"), ("out", "Fuera", "Lo de dentro se queda como está")), "out" if f.get("out") else "in",
             lambda k: v.free_set("Grosor", finish="wall", out=k == "out"), "Hacia")
    else:
        lay.addWidget(label("Rellena por dentro: cada boca abierta se tapa"))
    if v.tool != TOOL and bad:
        from forms_sweep_card import _note
        most = (bad.get("info") or {}).get("most")
        acts = [(tr("Poner {} mm").format(f"{most:g}".replace(".", ",")), "El máximo que cabe", lambda: v.free_set("Grosor", thickness=most))] if most else []
        _note(ui, "bad", "Así no sale", bad["message"], acts)
    elif v.tool != TOOL and way:
        b = next((b for b in (v.s.shown or {}).get("bodies") or () if b["id"] == f["id"]), None)
        if b and not b.get("open"):
            from forms_sweep_card import _note
            _note(ui, "ok", "Cerrada y comprobada", "Ya pesa, se imprime y se guarda en STEP.")
    lay.addStretch(1)
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 6, 0, 0)
    if v.tool != TOOL and way:
        ui.card["abrir"] = button("Dejarla abierta", lambda: (v.free_set("Dejarla abierta", finish=""), v.set_tool(TOOL)), "Quita el grosor o el relleno; la forma sigue igual")
        h.addWidget(ui.card["abrir"], 1)
    else:
        ui.card["deshacer"] = button("Deshacer", v.undo, "Ctrl+Z")
        h.addWidget(ui.card["deshacer"], 1)
    ui.card["hecho"] = button("Hecho", lambda: (v.set_tool("select"), ui.fit()), "Suelta la herramienta y encaja la forma en la vista", True)
    h.addWidget(ui.card["hecho"], 2)
    lay.addWidget(row)


def _stretch(ui, f: dict) -> None:
    from forms_canvas import ACCENT, GZ
    from forms_hole_card import _field, _seg
    from forms_panels import label
    v, lay, last = ui.v, ui.p_lay, ui.v.fre["last"]
    _field(ui, "Cuánto", None if not last else round(abs(last["v"]), 3), lambda x: None if ui.hole_look or x is None else v.free_again(x), "0", "Lo que se ha movido; escríbelo para dejarlo exacto")
    much = ui.card["Cuánto"]
    lay.addWidget(label("COGER", "fmLbl"))
    _seg(ui, (("point", "Un punto", "Lo de alrededor acompaña desde ahí"), ("zone", "Una zona", "Un trozo se mueve entero, y lo de alrededor acompaña")), "zone" if v.fre["flat"] else "point",
         lambda k: (v.fre.update(flat=k == "zone"), ui._fill_props()), "Coger")
    lay.addWidget(label("LO DE ALREDEDOR", "fmLbl"))
    s = ui.card["alrededor"] = QSlider(Qt.Horizontal)
    s.setRange(0, 100)
    s.setValue(v.fre["reach"])
    s.setAccessibleName(tr("Lo de alrededor"))
    s.setStyleSheet(f"QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {T.SURFACE_4}; }} QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }} "
                    f"QSlider::handle:horizontal {{ background: {RI.STRONG}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}")
    s.valueChanged.connect(lambda i: v.free_reach(i, not s.isSliderDown()))
    s.sliderReleased.connect(lambda: v.free_reach(s.value()))
    lay.addWidget(s)
    ends = QWidget()
    h = QHBoxLayout(ends)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(label("Solo esto", wrap=False))
    h.addStretch(1)
    h.addWidget(label("Acompaña mucho", wrap=False))
    lay.addWidget(ends)
    lay.addWidget(label("SIMETRÍA", "fmLbl"))
    _seg(ui, SYM, f.get("sym") or "", lambda k: v.free_set("Simetría", sym=k), "Simetría")
    lay.addWidget(label("LA FORMA", "fmLbl"))
    names, box = {}, QWidget()
    g = QGridLayout(box)
    g.setContentsMargins(2, 0, 2, 0)
    g.setVerticalSpacing(8)
    lay.addWidget(box)

    def rows(cage_p, net) -> dict:
        lo, hi = cage_p.min(0), cage_p.max(0)
        d = hi - lo
        if (f.get("sym") or "") == "turn":
            r = np.hypot(cage_p[:, 0], cage_p[:, 1])
            mouths = [("Boca" if len(net.rims) == 1 else tr("Boca {}").format(k + 1), "Ø " + GZ.show(2 * float(r[x].mean()))) for k, x in enumerate(net.rims)]
            return dict([*mouths, ("Lo más ancho", "Ø " + GZ.show(2 * float(r.max()))), ("Alto", GZ.show(float(d[2])))])
        return {"Ancho": GZ.show(float(d[0])), "Fondo": GZ.show(float(d[1])), "Alto": GZ.show(float(d[2]))}

    def look(H) -> None:
        L = v.v.grips
        p, net = (L.p, L.net) if isinstance(L, Stretch) and L.fid == f["id"] else (S.net(f["cage"]).surface(f["cage"]["v"]), S.net(f["cage"]))
        for k, t in rows(p, net).items():
            if k not in names:
                a, b = QLabel(tr(k)), QLabel()
                a.setObjectName("fmBody")
                b.setObjectName("fmHint")
                b.setAlignment(Qt.AlignRight)
                g.addWidget(a, len(names), 0)
                g.addWidget(b, len(names), 1)
                names[k] = b
            names[k].setText(t)
        if H and not much.hasFocus():
            much.setText(f"{abs(H.get('v') or 0):g}".replace(".", ","))
    ui.free_look = look
    look(None)
