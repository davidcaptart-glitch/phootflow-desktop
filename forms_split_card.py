"""Partir en la ventana de FORMS (lámina «Órdenes 3D» 8 y 9, D-398): un plano que se arrastra, cómo encajan los dos trozos y, después, las dos piezas sobre la base,
listas para IMPRESIÓN 3D. Lo que se puede y lo que no lo dice `forms.occt_split`; las medidas del encaje, `forms.pegs`."""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import forms_helper_card as AX
import forms_sweep_card as SW
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import holes as HO
from forms import params as PA
from forms import way as W
from textos import claro

tr = SL.tr
TOOL = "split"
AXIS = {"YZ": (0, 1), "XZ": (1, -1), "XY": (2, 1)}             # plano → (eje que corta, hacia dónde mira)
FROM = {"YZ": "Desde la izquierda", "XZ": "Desde delante", "XY": "Desde abajo"}
SMOOTH = ("fillet", "chamfer", "shell", "skim", "draft", "scale", "split", "import", "move", "rotate", "combine")      # lo que un corte cruza sin estropearlo
WHAT = {"hole": "un agujero", "slot": "una ranura", "relief": "un grabado", "gems": "un engaste"}
SMALL = 0.35                                                   # lo que ocupa menos de esta parte del largo se quiere entero


def fresh() -> dict:
    return {"body": "", "plane": "", "offset": 0.0, "pegs": {"kind": None}, "pieces": False, "edit": "", "done": ""}


def of(f: dict) -> dict:
    return {**fresh(), "body": f.get("body", ""), "plane": copy.deepcopy(f.get("plane", "XY")), "offset": f.get("offset") or 0.0, "pegs": copy.deepcopy(f.get("pegs")),
            "pieces": bool(f.get("pieces")), "edit": f["id"]}


def data(m: dict, sides: tuple[str, str]) -> dict:
    """La operación `split` de la receta. `sides` = cómo se llama cada lado, si no lo dice ya el plano."""
    return {"plane": m["plane"], "offset": m["offset"], "keep": "both", **({"body": m["body"]} if m["body"] else {}), **({"pieces": True} if m["pieces"] else {}),
            **({"pegs": {k: v for k, v in m["pegs"].items() if v is not None} or {"count": None}} if m["pegs"] else {}),
            **({"sides": list(sides)} if isinstance(m["plane"], dict) else {})}


def words(n) -> tuple[str, str]:
    """(el lado de atrás, el de delante) de un plano que mira hacia `n`."""
    n = np.array(n, float)
    i = int(np.argmax(np.abs(n)))
    if abs(n[i]) < 0.9:
        return "un lado", "el otro lado"
    a = (("izquierda", "derecha"), ("delante", "detrás"), ("abajo", "arriba"))[i]
    return a if n[i] > 0 else a[::-1]


# ------------------------------------------------------------------ el corte, en números
class Cut:
    """Dónde cae el plano en el cuerpo, y lo que mide cada lado."""

    def __init__(self, v, m: dict):
        self.m, self.ok, self.n = m, False, None
        self.box = v.split_box()
        try:
            self.vals = D.values(v.part, v.s.doc["params"])
            self.at = PA.number(m["offset"] or 0, self.vals)
        except ValueError:
            self.vals, self.at = {}, 0.0
        if self.box is None or not m["plane"]:
            return
        self.cs = np.array([[self.box[i][0], self.box[j][1], self.box[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)], float)
        self.big = float(np.linalg.norm(self.cs[7] - self.cs[0]))
        if isinstance(m["plane"], str):
            a, s = AXIS[m["plane"]]
            self.n = np.eye(3)[a] * s
            self.x = np.eye(3)[1 if a == 0 else 0]
            base = np.zeros(3)
        else:
            g = v.split_plane(m)
            if g is None:
                return
            self.n, self.x, base = (np.array(g[k], float) for k in ("n", "x", "c"))
            if "face" in m["plane"]:                           # se sabe por la cara del corte, que ya está en su sitio
                base = base - self.n * self.at
        self.y = np.cross(self.n, self.x)
        self.base, self.ok = base, True
        t = (self.cs - base) @ self.n
        self.lo, self.hi = float(t.min()), float(t.max())

    def quad(self, off: float | None = None) -> np.ndarray:
        c = self.base + self.n * (self.at if off is None else off)
        q = np.array([[(p - c) @ self.x, (p - c) @ self.y] for p in self.cs])
        lo, hi = q.min(0), q.max(0)
        far = max(0.12 * float((hi - lo).max()), 0.03 * self.big)
        lo, hi = lo - far, hi + far
        return np.array([c + self.x * u + self.y * v for u, v in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))])

    def two(self, off: float | None = None) -> tuple[float, float]:
        """Lo que mide cada lado: el de atrás y el de delante."""
        t = self.at if off is None else off
        return t - self.lo, self.hi - t

    def text(self, off: float | None = None) -> str:
        a, b = self.two(off)
        if isinstance(self.m["plane"], str) and self.n[AXIS[self.m["plane"]][0]] < 0:       # como se lee: desde el lado del que se mide
            a, b = b, a
        if min(a, b) <= 0:
            return tr("Aquí no corta la pieza")
        half = tr("A mitad") + " · " if abs(a - b) < 5e-3 else ""
        return f"{half}{W.mm(round(a, 2))} + {W.mm(round(b, 2))} mm"

    # la medida que se escribe: desde un lado de la pieza en los planos del mundo, desde el propio plano en los demás
    def shown(self):
        p = self.m["plane"]
        if not isinstance(p, str):
            return self.m["offset"]
        if isinstance(self.m["offset"], (str, dict)) and AXIS[p][1] > 0 and abs(self.lo) < 1e-9:
            return self.m["offset"]                            # una cuenta tuya
        return round(self.two()[0 if AXIS[p][1] > 0 else 1], 4)

    def typed(self, v):
        """Lo escrito → `offset`."""
        p = self.m["plane"]
        if not isinstance(p, str):
            return v
        if AXIS[p][1] > 0:
            lo = round(self.lo, 6)
            return v if abs(lo) < 1e-9 else round(lo + v, 6) if isinstance(v, (int, float)) else f"({v})+({lo!r})"
        hi = round(self.hi, 6)
        return round(hi - v, 6) if isinstance(v, (int, float)) else f"{hi!r}-({v})"


def crossed(v, r: dict, m: dict, cut: Cut) -> dict | None:
    """Lo pequeño que el corte parte: {op, what, span}. Una cara del cuerpo que ha quedado en los dos trozos es que la cruza el plano."""
    from forms_canvas import G
    fid = r["trial"]
    home = m["body"] or D.alive(v.part, m["edit"])[0]
    faces = r["topology"]["faces"]
    has = {b: {n for f in faces if f["body"] == b for n in f["names"]} for b in (home, fid)}
    both = {n for n in has[home] & has[fid] if not n.startswith(fid + "/")}
    ops = {f["id"]: f for f in v.part["features"]}
    sh, best = G.Shown(r), None
    for n in sorted(both):
        f = ops.get(n.split("/", 1)[0])
        if f is None or f["type"] in SMOOTH or f["type"] == "sketch":
            continue
        on = np.array([n in x["names"] for x in faces])[sh.face]
        t = (sh.pos[sh.tri[on].reshape(-1)] - cut.base) @ cut.n
        if not len(t) or t.max() - t.min() > SMALL * (cut.hi - cut.lo):
            continue
        got = {"op": f["id"], "what": WHAT.get(f["type"], "un hueco" if f.get("op") == "cut" else "un saliente"), "span": (float(t.min()), float(t.max()))}
        if best is None or (f["type"] in WHAT) > (ops[best["op"]]["type"] in WHAT):
            best = got
    return best


# ------------------------------------------------------------------ el lienzo
class Layer:
    """El plano sobre la pieza: se arrastra entero. Mismo trato con el lienzo que `forms_sweep_card.Layer`."""

    def __init__(self, canvas, view, cut: Cut, bad: dict | None):
        self.c, self.v, self.cut, self.bad = canvas, view, cut, bad
        self.now, self.t0 = None, None

    _on, _at, _ring, _right = SW.Layer._on, SW.Layer._at, SW.Layer._ring, staticmethod(SW.Layer._right)

    def touch(self, x: float, y: float) -> dict | None:
        """Un plano auxiliar, u otro cuerpo si hay varios."""
        g = AX.at_helper(self.c, x, y)
        if g and "quad" in g:
            return {"kind": "helper", "id": g["id"]}
        k = self.c.body_at(x, y) if len(self.v.split_bodies()) > 1 else ""
        return {"kind": "body", "body": k} if k else None

    def press(self, x, y) -> bool:
        from forms_canvas import GZ, UP
        got = self._on(x, y)
        if got is None or not self.cut.ok:
            return False
        q, ok = GZ.project(got[0], got[1], got[2], self.cut.quad() @ UP.T)
        if not ok.all() or not QPolygonF([QPointF(*map(float, p)) for p in q]).containsPoint(QPointF(*map(float, got[3])), Qt.OddEvenFill):
            return False
        self.t0 = self._along(x, y)
        return self.t0 is not None

    def _along(self, x, y) -> float | None:
        """Cuánto se ha ido por la perpendicular del plano, tirando de su centro."""
        ray = self.c._part_ray(x, y)
        if not ray:
            return None
        o, u = ray
        k, w = float(u @ self.cut.n), self.cut.quad().mean(axis=0) - o
        return None if 1 - k * k < 1e-3 else float(((w @ u) * k - w @ self.cut.n) / (1 - k * k))

    def move(self, x, y, free: bool = False) -> None:
        t = self._along(x, y)
        if t is None:
            return
        off = self.cut.at + t - self.t0
        if not free and self.c.magnet:                         # al milímetro de lo que se lee, y a la mitad
            i = self.c.layout3d.at(x, y, self.c.width(), self.c.height())
            half = (self.cut.lo + self.cut.hi) / 2
            near = 8 * self.c._scale(i, self.cut.quad().mean(axis=0)) if i is not None else 0.0
            off = half if abs(off - half) < near else self.cut.lo + round(off - self.cut.lo)
        self.now = min(max(off, self.cut.lo), self.cut.hi)
        self.c.update()

    def release(self) -> None:
        off, self.now, self.t0 = self.now, None, None
        if off is not None and abs(off - self.cut.at) > 1e-6:
            self.v.use_split({**self.v.spl, "offset": round(off, 4) + 0.0})

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT, GZ, UP
        if not self.cut.ok:
            return
        q3 = self.cut.quad(self.now)
        q, ok = GZ.project(cam, w, h, q3 @ UP.T)
        col = QColor(T.DANGER if self.bad else ACCENT)
        if ok.all():
            soft = QColor(col)
            soft.setAlpha(70)
            p.setPen(QPen(col, 2.2))
            p.setBrush(soft)
            p.drawPolygon(QPolygonF([QPointF(*map(float, x)) for x in q]))
        n = self.cut.n
        top = q3[np.argsort(q3 @ np.array([0, 0, 1.0]))[-2:]].mean(axis=0) * 0.72 + q3.mean(axis=0) * 0.28
        L = 0.09 * self.cut.big
        self._arrow(p, cam, w, h, top - n * L, top + n * L)
        self.c._tag(p, cam, w, h, q3[int(np.argmax(q3 @ self._up(cam)))], self.cut.text(self.now), col)
        if self.bad and self.bad.get("where"):
            self._ring(p, cam, w, h, self.bad["where"], 20.0)
        hov = self.c._hover.get("way")
        if hov and hov["kind"] == "helper":
            g = next((g for g in self.c.aux if g["id"] == hov["id"]), None)
            if g:
                line([*g["quad"], g["quad"][0]], RI.STRONG, 3.0)
        elif hov and hov["kind"] == "body" and self.c.shown:
            for e, ln in zip(self.c.shown.edges, self.c.shown.lines):
                if e.get("body") == hov["body"]:
                    line(ln, RI.STRONG, 2.0)

    @staticmethod
    def _up(cam) -> np.ndarray:
        from forms_canvas import UP
        z = cam.target - cam.eye()
        u = np.cross(np.cross(z, (0.0, 1.0, 0.0)), z)
        return UP.T @ u

    def _arrow(self, p, cam, w, h, a, b) -> None:
        a, b = self._at(cam, w, h, a), self._at(cam, w, h, b)
        if a is None or b is None:
            return
        d = b - a
        far = math.hypot(d.x(), d.y())
        if far < 16:                                           # de frente no se ve hacia dónde
            return
        u = QPointF(d.x() / far, d.y() / far)
        v = QPointF(-u.y(), u.x())
        p.setBrush(Qt.NoBrush)
        for col, wide in ((T.CHROME, 5.0), (RI.STRONG, 2.4)):
            p.setPen(QPen(QColor(col), wide, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawLine(a, b)
            for q, s in ((a, 1), (b, -1)):
                p.drawPolyline(QPolygonF([q + u * (8 * s) + v * 6, q, q + u * (8 * s) - v * 6]))


class Pair:
    """Las dos piezas, una al lado de la otra sobre la base: solo para verlas."""

    def __init__(self, canvas, view, sides: list[tuple], bed: dict | None, plate):
        self.c, self.v, self.sides, self.bed, self.plate = canvas, view, sides, bed, plate

    def touch(self, x, y):
        return None

    def press(self, x, y) -> bool:
        return False

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT
        for name, at, new in self.sides:
            self.c._tag(p, cam, w, h, at, name[:1].upper() + name[1:], ACCENT if new else T.TEXT_SOFT)
        if self.bed:
            k = int(np.argmin(self.plate @ Layer._up(cam)))
            self.c._tag(p, cam, w, h, self.plate[k], f"{tr('Base de')} {W.mm(self.bed['x_mm'])} × {W.mm(self.bed['y_mm'])} mm")


def lay_out(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Lo que se mueve cada trozo (sus cajas) para quedar lado a lado, apoyados y centrados: por donde el conjunto sale más corto."""
    sa, sb = a[1] - a[0], b[1] - b[0]
    gap = max(6.0, 0.12 * float(max(sa.max(), sb.max())))
    i = min((0, 1), key=lambda k: max(sa[k] + sb[k] + gap, max(sa[1 - k], sb[1 - k])))
    c, whole = (np.minimum(a[0], b[0]) + np.maximum(a[1], b[1])) / 2, sa[i] + sb[i] + gap
    out = []
    first = a if a[0][i] + a[1][i] <= b[0][i] + b[1][i] else b
    for q in (a, b):
        to = np.array([c[0], c[1], 0.0])
        s = q[1] - q[0]
        to[i] = c[i] - whole / 2 + s[i] / 2 if q is first else c[i] + whole / 2 - s[i] / 2
        by = to - (q[0] + q[1]) / 2
        by[2] = -q[0][2]
        out.append(by)
    return out[0], out[1]


def my_printer(v) -> dict:
    """La ficha de la última impresora usada en IMPRESIÓN 3D, o {}."""
    try:
        from print3d import cards as K
        qs = v.print_settings()
        lib = K.Library(v.cfg, "printer")
        return lib.get(qs.value("print3d/printer", "") or "") or {}
    except (OSError, ValueError, ImportError):
        return {}


# ------------------------------------------------------------------ la tarjeta
@T.picture
def _joint(kind: str, w: int = 132, h: int = 76) -> QPixmap:
    """El dibujo de cada encaje: los dos trozos, a punto de juntarse."""
    from forms_canvas import MARK as ACCENT
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(QColor(T.SURFACE_3))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    y0, y1, a, b = 17.0, h - 17.0, w * 0.44, w * 0.62
    grey, dark, green = QColor(T.TEXT_SOFT), QColor(T.SURFACE_3), QColor(ACCENT)
    p.setPen(Qt.NoPen)
    p.setBrush(grey)
    p.drawRect(QRectF(0, y0, a, y1 - y0))
    p.setBrush(green)
    p.drawRect(QRectF(b, y0, w - b, y1 - y0))
    if kind == "dovetail":
        m, n, k, d = h / 2, 6.0, 10.5, 15.0
        for x, col in ((a, grey), (b, dark)):
            p.setBrush(col)
            q = QPainterPath(QPointF(x - 0.5, m - n))
            for u, t in ((x + d, m - k), (x + d, m + k), (x - 0.5, m + n)):
                q.lineTo(u, t)
            q.closeSubpath()
            p.drawPath(q)
    else:
        for y in (h * 0.38, h * 0.62):
            p.setBrush(grey)
            p.drawRoundedRect(QRectF(a - 3, y - 4, 16, 8), 2.5, 2.5)
            p.setBrush(dark)
            p.drawRect(QRectF(b - 0.5, y - 4.5, 15, 9))
    p.end()
    return pm


def _planes(v, m: dict) -> list[tuple]:
    """Por dónde se puede: [(clave, nombre, ayuda)]; un auxiliar va por su id."""
    b = v.split_box()
    size = b[1] - b[0] if b is not None else np.ones(3)
    long, wide = ("YZ", "XZ") if size[0] >= size[1] else ("XZ", "YZ")
    out = [(long, "A lo largo", "Un corte a través de su lado más largo"), (wide, "A lo ancho", "Un corte a través de su otro lado"), ("XY", "A lo alto", "Un corte tumbado: una parte de arriba y otra de abajo")]
    if isinstance(m["plane"], dict) and "face" in m["plane"]:
        out.append(("face", "La cara", "Por el plano de una cara de la pieza"))
    return out


def helpers(v, before: str = "") -> list[str]:
    """Los planos auxiliares que ya están cuando se parte."""
    ids = [f["id"] for f in v.part["features"]]
    upto = ids.index(before) if before in ids else len(ids)
    got = (v.s.result or {}).get("helpers") or {}
    return [k for k in ids[:upto] if k in got and got[k]["kind"] == "plane"]


def _tiles(ui, items, now, use) -> None:
    from forms_canvas import MARK as ACCENT
    from forms_panels import label
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    for k, t, tip in items:
        on = now == k
        b = QPushButton()
        b.setObjectName("swPick")
        b.setCheckable(True)
        b.setChecked(on)
        b.setCursor(Qt.PointingHandCursor)
        b.setAccessibleName(tr(t))
        b.setToolTip(tr(tip))
        b.setFixedHeight(106)
        b.setStyleSheet(f"QPushButton#swPick {{ background: {T.SURFACE_2}; border: {2 if on else 1}px solid {ACCENT if on else T.LINE}; border-radius: 10px; padding: 0; min-height: 102px; }}")
        v = QVBoxLayout(b)
        v.setContentsMargins(3, 3, 3, 5)
        img, name = QLabel(), label(t, "fmTitle" if on else "fmBody", False)
        img.setPixmap(_joint(k))
        for w in (img, name):
            w.setAlignment(Qt.AlignCenter)
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(w)
        b.clicked.connect(lambda _=0, k=k: use(k))
        ui.card["Encaje:" + k] = b
        h.addWidget(b, 1)
    ui.p_lay.addWidget(row)


def fill(ui, m: dict) -> None:
    """El corte que se va a hacer, o uno al que se le cambia algo."""
    from forms_hole_card import _combo, _field, _seg
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    if m["done"]:
        return pair(ui, m["done"]) if any(f["id"] == m["done"] for f in v.part["features"]) else None
    bodies = v.split_bodies()
    if not bodies:
        lay.addWidget(label("Aún no hay nada que partir.", "fmTitle"))
        lay.addWidget(label("Haz antes un volumen, o importa una pieza."))
        return
    use = lambda **k: None if ui.hole_look else v.use_split({**v.spl, **k})  # noqa: E731
    cut = v.split_cut or Cut(v, m)
    lay.addWidget(label("POR DÓNDE", "fmLbl"))
    now = m["plane"] if isinstance(m["plane"], str) else "face" if "face" in m["plane"] else ""
    _seg(ui, _planes(v, m), now, lambda k: v.split_by(k), "Por dónde")
    aux = helpers(v, m["edit"])
    if aux:
        _combo(ui, "Plano auxiliar", [("", "Ninguno"), *((k, v.op_name(k)) for k in aux)], m["plane"].get("helper", "") if isinstance(m["plane"], dict) else "",
               lambda k: v.split_by({"helper": k} if k else "YZ"))
    lay.addWidget(label("Arrastra el plano o escribe la medida. También vale un plano auxiliar."))
    if len(bodies) > 1:
        _combo(ui, "Cuerpo", [(k, v.op_name(k)) for k in bodies], m["body"] or bodies[0], lambda k: v.split_body(k))
    if cut.ok:
        _field(ui, FROM[m["plane"]] if isinstance(m["plane"], str) else "Separado del plano", cut.shown(), lambda x: use(offset=cut.typed(x or 0)))
    lay.addWidget(label("CÓMO ENCAJAN", "fmLbl"))
    g, r = m["pegs"], v.split_got()
    kind = "" if not g else "dovetail" if g.get("kind") == "dovetail" else "round"
    _tiles(ui, (("round", "Pasadores", "Unos salientes en un trozo y sus huecos en el otro"), ("dovetail", "Cola de milano", "Entra deslizando y no se suelta al tirar")), kind,
           lambda k: use(pegs=None if k == kind else {"kind": "dovetail" if k == "dovetail" else None, **({"gap": g["gap"]} if g and g.get("gap") is not None else {})}))
    if g:
        got, tail = r or {}, kind == "dovetail"

        def put(key):
            return lambda x: use(pegs={**{k: y for k, y in g.items() if k != "at" or key not in ("count", "diameter")}, key: x})
        say = lambda k, d="": W.mm(round(got[k], 2)) if k in got else d  # noqa: E731
        _field(ui, "Cuántas" if tail else "Pasadores", g.get("count"), put("count"), say("count", "Los que quepan"), "Vacío = los que se proponen")
        _field(ui, "Ancho del cuello" if tail else "Diámetro", g.get("diameter"), put("diameter"), say("diameter", "El que quepa"), "Vacío = el que se propone")
        if tail:
            _combo(ui, "Desliza", [("", "Por lo más corto"), (0, "Por un lado"), (90, "Por el otro")], g.get("dir") if g.get("dir") is not None else "", lambda k: put("dir")(None if k == "" else k))
        _field(ui, "Holgura", g.get("gap"), put("gap"), W.mm(HO.GAP), "Vacío = la de partida")
        lay.addWidget(label("Hueco por lado, para que entre. Depende de tu impresora: prueba con un trozo antes."))
    else:
        lay.addWidget(label("Sin encaje: un corte liso, para pegarlo. Pulsa uno de los dos para ponerlo."))
    bad = v.split_bad()
    if bad:
        SW._note(ui, "bad", "Así no sale", bad["message"], v.split_fixes(bad))
    elif v.split_ready():
        x = v.split_cross
        if x:
            SW._note(ui, "warn", f"El corte pasa por {x['what']}", f"«{v.op_name(x['op'])}» queda partido en dos.", [("Esquivarlo", "Lleva el corte a su lado, lo justo", lambda: v.split_dodge(x))])
        else:
            SW._note(ui, "ok", "El corte no pisa nada", "Ningún agujero ni saliente queda partido.")
        if r and r.get("thin"):
            SW._note(ui, "warn", "Queda poca pared en el encaje", f"{W.mm(round(r['wall'], 2))} mm alrededor: se puede romper. Pon uno más pequeño.")
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 6, 0, 0)
    h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
    ui.split_go = button("Cambiar el corte" if m["edit"] else "Partir en dos", v.apply, "Intro", True)
    ui.split_go.setEnabled(v.split_ready() and not bad)
    h.addWidget(ui.split_go, 2)
    lay.addWidget(row)


def _mates(p: dict | None) -> tuple[str, str]:
    """Lo que lleva cada trozo: el que sobresale y el que lo recibe."""
    if not p:
        return "corte liso", "corte liso"
    n = p["count"]
    one, two = (("cola", "colas"), ("ranura", "ranuras")) if p["kind"] == "dovetail" else (("pasador", "pasadores"), ("hueco", "huecos"))
    return f"{n} {one[n != 1]}", f"{n} {two[n != 1]}"


def pair(ui, fid: str) -> None:
    """Las dos piezas, ya hechas."""
    from forms_panels import button, label
    v, lay = ui.v, ui.p_lay
    f, got = D.get(v.part, fid), {b["id"]: b for b in (v.s.shown or {}).get("bodies") or []}
    home, names, p = v.split_home(f), v.half_names(), ((v.s.result or {}).get("pegs") or {}).get(fid)
    two = [k for k in (home, fid) if k in got]
    has = dict(zip((home, fid) if not p or p["on"] == "back" else (fid, home), _mates(p)))
    lay.addWidget(label("DOS PIEZAS, CON SU NOMBRE", "fmLbl"))
    for k in two:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        name, more = label(names[k], "fmBody"), label(has[k], "fmHint", False)
        name.setTextFormat(Qt.PlainText)
        h.addWidget(name, 1)
        h.addWidget(more)
        lay.addWidget(row)
    size = {k: np.ptp(np.array(got[k]["bbox"], float), axis=0) for k in two}
    pr = my_printer(v)
    if len(two) == 2 and pr.get("x_mm") and pr.get("y_mm") and pr.get("z_mm"):
        from print3d.orient import fits
        box = np.array([got[k]["bbox"] for k in two], float)
        whole = box[:, 1].max(0) - box[:, 0].min(0)
        ok, was, most = all(fits(s, pr) for s in size.values()), fits(whole, pr), max(float(s.max()) for s in size.values())
        bed = f"{W.mm(pr['x_mm'])} × {W.mm(pr['y_mm'])} × {W.mm(pr['z_mm'])}"
        if ok:
            SW._note(ui, "ok", "Caben" if was else "Ahora sí caben", f"Entera medía {W.mm(round(float(whole.max()), 1))} mm y en tu impresora caben {bed}. Cada parte mide {W.mm(round(most, 1))} o menos.")
        else:
            SW._note(ui, "warn", "Aún no caben tal como están", f"La más grande mide {W.mm(round(most, 1))} mm y en tu impresora caben {bed}. Mueve el corte, parte otra vez o prueba a tumbarla en IMPRESIÓN 3D.")
    else:
        lay.addWidget(label("Con tu impresora puesta en IMPRESIÓN 3D, aquí verás si caben."))
    if len(two) == 2 and all(got[k]["valid"] and got[k]["solids"] == 1 for k in two):
        SW._note(ui, "ok", "Las dos están cerradas", "Sin huecos ni caras sueltas: se pueden imprimir.")
    elif len(two) == 2 and all(got[k]["valid"] for k in two):
        SW._note(ui, "warn", "Hay trozos sueltos", "Alguna de las dos son varios trozos: cada uno se imprime aparte.")
    lay.addWidget(label("SIGUEN UNIDAS A LA ORIGINAL", "fmLbl"))
    lay.addWidget(label(f"Si cambias la pieza, cambian las dos. «{v.op_name(fid)}» está en la lista: doble clic y mueves el corte."))
    lay.addWidget(label("AL MONTARLAS", "fmLbl"))
    lay.addWidget(label("Pega las dos caras del corte. Si cuelga peso, pon un tornillo a cada lado." if not p else
                        "Desliza una dentro de la otra. Una gota de pegamento la deja fija." if p["kind"] == "dovetail" else
                        "Una gota de pegamento en los pasadores. Si cuelga peso, pon un tornillo a cada lado del corte."))
    ui.card["Llevar"] = button("Llevar las dos a IMPRESIÓN 3D", lambda: v.to_print(fid), "En un trabajo nuevo. Si luego cambias la pieza aquí, allí avisa", True)
    lay.addWidget(ui.card["Llevar"])
    if p:
        ui.card["Prueba"] = button("Imprimir un trozo de prueba del encaje", lambda: v.to_print(fid, True), "Solo lo de al lado del corte, para probar la holgura sin gastar la pieza entera")
        lay.addWidget(ui.card["Prueba"])
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    ui.card["Mover"] = button("Mover el corte…", lambda: v.redo_split(fid))
    h.addWidget(ui.card["Mover"], 1)
    h.addWidget(button("Volver a la pieza", lambda: v.set_tool("select"), "Esc"), 1)
    lay.addWidget(row)


def props(ui, f: dict) -> None:
    """La de una del árbol."""
    from forms_panels import button, label
    v = ui.v
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    p = ((v.s.result or {}).get("pegs") or {}).get(f["id"])
    if f.get("keep", "both") != "both":                        # hecha fuera de aquí: se queda un solo lado
        ui.p_lay.addWidget(label("Se queda solo un lado del corte."))
        ui._field("offset", "Separación", f.get("offset") or 0)
        return
    a, b = _mates(p)
    ui.p_lay.addWidget(label("Dos piezas con un corte liso." if not p else f"Dos piezas: una con {a} y otra con {b}."))
    ui.card["Mover"] = button("Mover el corte o el encaje…", lambda: v.redo_split(f["id"]), "También con doble clic en la lista", True)
    ui.card["Ver"] = button("Ver las dos piezas…", lambda: v.see_split(f["id"]), "Una al lado de la otra, para llevarlas a IMPRESIÓN 3D")
    ui.p_lay.addWidget(ui.card["Mover"])
    ui.p_lay.addWidget(ui.card["Ver"])


# ------------------------------------------------------------------ en la ventana
class SplitMixin:
    """Lo de partir en `forms_view.FormsView`."""
    spl: dict = fresh()
    split_cut: Cut | None = None
    split_cross: dict | None = None
    _pair_seen = ""

    def print_settings(self):
        """Donde IMPRESIÓN 3D guarda qué impresora se usa."""
        return QSettings("PhootFlow", "PhootFlow")

    # --- de qué se parte
    def split_bodies(self) -> list[str]:
        return D.alive(self.part, self.spl["edit"]) if self.spl["edit"] else D.alive(self.part)

    def split_home(self, f: dict) -> str:
        return f.get("body") or next(iter(D.alive(self.part, f["id"])), "")

    def split_box(self) -> np.ndarray | None:
        """La caja del cuerpo, entero aunque ya esté partido."""
        have = self.split_bodies()
        got = [b for k in (self.spl["body"] or next(iter(have), ""), self.spl["edit"]) if k and (b := self.body_box(k)) is not None]
        return np.array([np.min([b[0] for b in got], axis=0), np.max([b[1] for b in got], axis=0)]) if got else None

    def split_plane(self, m: dict) -> dict | None:
        """{c, n, x} de un plano que no es del mundo: el auxiliar, o la cara por la que ya se ha cortado."""
        if "helper" in m["plane"]:
            return ((self.s.result or {}).get("helpers") or {}).get(m["plane"]["helper"])
        for r, fid in ((self.trial, (self.trial or {}).get("trial")), (self.s.shown, m["edit"])):
            home = m["body"] or next(iter(self.split_bodies()), "")
            f = next((f for f in ((r or {}).get("topology") or {}).get("faces") or [] if f["body"] == home and f"{fid}/cut" in f["names"]), None)
            if f:
                return {"c": f["center"], "n": f["frame"]["n"], "x": f["frame"]["x"]}
        return None

    def half_names(self) -> dict:
        return D.half_names(self.part, self.s.doc.get("name") or self.part.get("name") or tr("Pieza"))

    # --- con la herramienta en la mano
    def begin_split(self, fid: str = "") -> None:
        picked = [f["body"] for f in self.v.chosen_faces()]
        self.sel, self.trial, self.split_cross = "", None, None
        self.spl = of(D.get(self.part, fid)) if fid else fresh()
        self.ui.options()
        have = self.split_bodies()
        if not fid and len(have) > 1:
            self.spl["body"] = picked[0] if picked and picked[0] in have else have[0]
        if not fid and have:
            return self.split_by(_planes(self, self.spl)[0][0])
        self._show()
        self.preview()

    def redo_split(self, fid: str) -> bool:
        self.set_tool(TOOL)
        self.begin_split(fid)
        return True

    def open_split(self, fid) -> bool:
        """Doble clic en la lista."""
        f = next((f for f in self.part["features"] if f["id"] == fid), None)
        return bool(f and f["type"] == TOOL and f.get("keep", "both") == "both" and self.has_engine and self.redo_split(fid))

    def see_split(self, fid: str) -> None:
        self.set_tool(TOOL)
        self.sel, self.trial, self.split_cross = "", None, None
        self.spl = {**of(D.get(self.part, fid)), "done": fid}
        self.ui.options()
        self._show()

    def split_by(self, plane) -> None:
        """Otro plano: por la mitad, o justo por el auxiliar."""
        if plane == "face":
            return
        m = {**self.spl, "plane": plane, "offset": 0.0}
        if isinstance(plane, str):
            c = Cut(self, m)
            if c.ok:
                m["offset"] = round((c.lo + c.hi) / 2, 4) + 0.0
        if m["pegs"]:                                          # el sitio y hacia dónde desliza eran del otro corte
            m["pegs"] = {k: v for k, v in m["pegs"].items() if k not in ("at", "dir")}
        self.use_split(m)

    def split_body(self, k: str) -> None:
        self.spl = {**self.spl, "body": k}
        self.split_by(self.spl["plane"] if isinstance(self.spl["plane"], dict) else _planes(self, self.spl)[0][0])

    def tap_split(self, d: dict | None) -> None:
        if self.spl["done"]:
            return
        if d is None:
            raise ValueError("Arrastra el plano para mover el corte, o escribe la medida")
        if d["kind"] == "helper":
            if d["id"] not in helpers(self, self.spl["edit"]):
                raise ValueError("Ese plano se hizo después de partir: no se puede usar aquí")
            self.split_by({"helper": d["id"]})
        elif d["body"] in self.split_bodies() and d["body"] != self.spl["body"]:
            self.split_body(d["body"])

    def use_split(self, m: dict) -> None:
        self.spl, self.trial, self.split_cross = m, None, None
        self._show()                                           # el plano se ve ya en su sitio; el corte, cuando esté
        self.preview()

    def split_ready(self) -> bool:
        return bool(self.trial and self.trial.get("asked") == self.spl)

    def split_bad(self) -> dict | None:
        return next((f for f in self.trial["failed"] if f["feature"] == self.trial["trial"]), None) if self.split_ready() else None

    def split_got(self) -> dict | None:
        """El encaje que ha salido."""
        return (self.trial.get("pegs") or {}).get(self.trial["trial"]) if self.split_ready() else None

    def split_fixes(self, bad: dict) -> list[tuple]:
        m, g, out = self.spl, self.spl["pegs"], []
        text = bad["message"].lower()
        if "trozos sueltos" in text:
            out.append(("Aceptar trozos sueltos", "Cada trozo se imprime aparte", lambda: self.use_split({**m, "pieces": True})))
        elif g and ("encaje" in text or "cola" in text):
            if any(g.get(k) is not None for k in ("count", "diameter", "depth", "at", "dir")):
                out.append(("El que quepa", "Quita lo que has escrito y propone uno", lambda: self.use_split({**m, "pegs": {k: g[k] for k in ("kind", "gap") if k in g}})))
            if g.get("kind") == "dovetail":
                out.append(("Usar pasadores", "", lambda: self.use_split({**m, "pegs": {"kind": None}})))
            out.append(("Sin encaje", "Un corte liso, para pegarlo", lambda: self.use_split({**m, "pegs": None})))
        return out

    def split_dodge(self, x: dict) -> None:
        """El corte, al lado de lo que pisaba: hacia donde menos se mueva sin salirse."""
        c, (a, b) = Cut(self, self.spl), x["span"]
        far = max(1.0, 0.01 * (c.hi - c.lo))
        g = self.split_got() or {}
        tail = g["depth"] + g["gap"] if g.get("kind") == "dovetail" else 0.0      # la cola sale por fuera: tampoco puede pisarlo
        to = [t for t in (math.floor(a - far - tail * (g.get("on") == "back")), math.ceil(b + far + tail * (g.get("on") == "front"))) if c.lo + far < t < c.hi - far]
        if not to:
            raise ValueError("No hay sitio para esquivarlo: muévelo a mano")
        self.use_split({**self.spl, "offset": float(min(to, key=lambda t: abs(t - c.at)))})

    # --- lo que se ve
    def show_split(self) -> None:
        self.split_cut = None
        if self.tool != TOOL:
            if self._pair_seen:                                # las piezas han vuelto a su sitio
                self._pair_seen = ""
                self.v.fit()
            return
        ids = [f["id"] for f in self.part["features"]]
        if self.spl["done"] and self.spl["done"] not in ids or self.spl["edit"] and self.spl["edit"] not in ids:      # se ha deshecho
            self.spl = {**self.spl, "done": "", "edit": ""}
            QTimer.singleShot(0, self, self.preview)
        if self.spl["done"]:
            return self._show_pair(self.spl["done"])
        if self._pair_seen:
            self._pair_seen = ""
            self.v.fit()
        self.split_cut = Cut(self, self.spl)
        self.v.stamp = Layer(self.v, self, self.split_cut, self.split_bad())

    def _show_pair(self, fid: str) -> None:
        from forms_canvas import MARK as ACCENT, G, SC
        home = self.split_home(D.get(self.part, fid))
        a, b = self.body_box(home), self.body_box(fid)
        self.v.stamp = None
        if a is None or b is None or not self.v.sc:
            return
        n, by = {}, dict(zip((home, fid), lay_out(a, b)))
        for k, q in by.items():
            m = np.eye(4)
            m[:3, 3] = q
            node = next((x for x in self.v.sc["nodes"] if x["id"] == f"body-{k}"), None)
            if node:
                node["matrix"], n[k] = (G.ZUP @ m).tolist(), node
        self.v.sc["nodes"] = [x for x in self.v.sc["nodes"] if not str(x["id"]).startswith("body-") or x in n.values()]      # solo las dos
        if fid in n and not self.materials_on:
            mat = SC.add_material(self.v.sc, SC.material(color=ACCENT))
            for q in self.v.sc["meshes"][n[fid]["mesh"]]["prims"]:
                q["mat"] = mat
        pr, plate = my_printer(self), None
        bed = pr if pr.get("x_mm") and pr.get("y_mm") else None
        if bed:
            c = (np.minimum(a[0], b[0]) + np.maximum(a[1], b[1])) / 2
            hx, hy = bed["x_mm"] / 2, bed["y_mm"] / 2
            plate = np.array([[c[0] + s * hx, c[1] + t * hy, -0.4] for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))])      # bajo la rejilla del suelo, que se ve encima
            tri = [[0, 1, 2], [0, 2, 3], [6, 5, 4], [7, 6, 4], *(x for k in range(4) for x in ([k, k + 4, (k + 1) % 4], [(k + 1) % 4, k + 4, (k + 1) % 4 + 4]))]
            mat = SC.add_material(self.v.sc, SC.material(color="#232B3D"))
            SC.add_object(self.v.sc, SC.prim(np.vstack([plate, plate - [0, 0, 0.6]]), np.array(tri), mat=mat), "Base", G.ZUP, oid="ghost-bed")
        old, new = D.sides(D.get(self.part, fid))
        tops = [(name, np.array([*((q[0] + q[1]) / 2 + by[k])[:2], q[1][2] + by[k][2]]), k == fid) for name, k, q in ((old, home, a), (new, fid, b))]
        self.v.stamp = Pair(self.v, self, tops, bed, plate)
        self.v._dirty = True
        if self._pair_seen != fid:
            self._pair_seen = fid
            self.v.fit()

    # --- probar y hacer
    def _put_split(self, p: dict, m: dict) -> str:
        c = self.split_cut or Cut(self, m)
        d = data(m, words(c.n) if c.n is not None else ("un lado", "el otro lado"))
        if m["edit"]:
            f = D.get(p, m["edit"])
            for k in ("body", "pieces", "pegs", "sides"):
                f.pop(k, None)
            f.update(copy.deepcopy(d))
            return m["edit"]
        from forms import gestures as G
        fid = G.split(p, d["plane"], d["offset"], m["body"], pieces=m["pieces"], pegs=copy.deepcopy(d.get("pegs")))
        if "sides" in d:
            D.get(p, fid)["sides"] = d["sides"]
        return fid

    def _try_split(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.spl
        if m["done"] or not m["plane"] or not self.split_bodies():
            return self.changed.emit()
        if self.split_ready():
            return self.changed.emit()

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.spl != m:
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
                c = Cut(self, m)
                self.split_cross = crossed(self, r, m, c) if not self.split_bad() and c.ok else None
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: self._put_split(p, m)), end)

    def make_split(self) -> None:
        m, bad = self.spl, self.split_bad()
        if m["done"]:
            return self.set_tool("select")
        if not self.split_bodies():
            raise ValueError("Aún no hay nada que partir")
        if bad:
            raise ValueError(bad["message"])
        if not self.split_ready():
            raise ValueError("Espera un momento: aún está calculando")
        self.change("Cambiar el corte" if m["edit"] else "Partir", lambda p: self._put_split(p, m), then=lambda: self.see_split(m["edit"] or self.sel))
