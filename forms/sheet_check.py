"""Revisar una chapa plegada y proponer cómo arreglarla, sin Qt ni OCCT (D-276). Mira la chapa que lee `occt_sheet`.

Cada cosa por revisar dice dónde está, cuánto mide, cuánto debería y por qué, y en qué grupo va:
- «safe»: se arregla sin cambiar cómo encaja la pieza (cortes de alivio, separar una esquina, radio de un pliegue).
- «ask»: puede cambiar cómo encaja (agujeros y largo de una pestaña): se proponen opciones y decide el usuario.
- «no»: no se puede arreglar con seguridad; se dice por qué y no se toca.

Un arreglo son cortes y añadidos de contornos con altura sobre el sólido (operación `fix` de `forms.doc`), cada uno con el volumen
que tiene que cambiar (`dv`): si la pieza no es como se creía, el motor lo rechaza y no cambia nada. El archivo traído nunca se toca.

**Distancias mínimas** (`RULES`), en veces el espesor. Son orientativas: manda el taller. Cada una dice de dónde sale.
"""
from __future__ import annotations

import math

from sketch2d import geom as GE
from sketch2d import model as M

from . import sheet as S

XO = "https://www.xometry.com/resources/design-guides/design-guide-sheet-metal-fabrication/"
PL = "https://www.protolabs.com/services/sheet-metal-fabrication/design-guidelines/"
HU = "https://www.hubs.com/guides/sheet-metal-fabrication/"
GQ = "https://geomiq.com/sheet-metal-design-guide/"
FB = "https://www.thefabricator.com/article/bending/design-tips-for-sheet-metal-bend-relief-small-holes-hole-distortion-near-bends-and-minimum-flange-widths"
# clave: (veces el espesor, mínimo en mm, nombre, qué pasa si es menos, de dónde sale, [enlaces])
RULES = {
    "hole_bend": (3.5, 0.0, "De un agujero a un pliegue", "Más cerca, el agujero se deforma",
                  "2,5 espesores más el radio (Geomiq), con un radio de un espesor. Hubs pide 2 y Protolabs 4. Se mide desde donde empieza el pliegue hasta el borde del agujero.", (GQ, HU, PL)),
    "hole_hole": (2.0, 0.0, "Entre dos agujeros", "Más cerca, ese trozo se puede romper",
                  "2 espesores, para corte por láser (Hubs). Para punzonado, Geomiq y Xometry piden 6.", (HU, GQ, XO)),
    "hole_edge": (2.0, 0.0, "De un agujero al borde", "Más cerca, el borde se abomba", "2 espesores (Geomiq y Xometry). Hubs admite 1.", (GQ, XO, HU)),
    "hole": (1.0, 0.0, "Tamaño de un agujero", "Más pequeño, no se corta bien", "1 espesor de diámetro (Protolabs, Geomiq y Hubs).", (PL, GQ, HU)),
    "flange": (4.0, 0.0, "Largo de una pestaña", "Más corta, la máquina no la sujeta",
               "4 espesores, por fuera (Xometry, Protolabs y Geomiq). Depende del útil: con una V de 8 espesores harían falta unos 6.", (XO, PL, GQ, FB)),
    "radius": (1.0, 0.0, "Radio de un pliegue", "Más cerrado, la chapa se agrieta", "1 espesor (Hubs y Geomiq). En aluminio duro o acero inoxidable suele hacer falta más.", (HU, GQ)),
    "relief": (1.0, 1.0, "Ancho del corte en un pliegue", "Más estrecho, no se puede cortar bien",
               "1 espesor de ancho (Hubs, Geomiq y Xometry). El fondo, un espesor más el radio (The Fabricator).", (HU, GQ, FB)),
    "corner": (0.0, 1.0, "Hueco en las esquinas", "Sin hueco, las paredes se estorban", "1 mm: criterio nuestro. No hemos encontrado una cifra publicada.", ()),
}
CODES = ("relief", "corner", "radius", "hole_bend", "hole_edge", "hole_hole", "hole", "facing", "flange")
SAFE_ORDER = ("sharp", "relief", "corner", "radius")
EPS = 1e-6
num = S.num


def minimums(t: float, own: dict | None = None) -> dict:
    """{clave: mm} para ese espesor; `own` = las del taller o las de esta pieza, que mandan."""
    out = {k: round(max(r[0] * t, r[1]), 3) for k, r in RULES.items()}
    for k, v in (own or {}).items():
        if k in out and v is not None:
            v = float(v)
            if not (math.isfinite(v) and 0 <= v <= 1000) or (v == 0 and k == "relief"):
                raise ValueError(f"«{RULES[k][2]}» no puede ser {num(v)} mm")
            out[k] = v
    return out


# ---------------------------------------------------------------------------------------------- vectores
def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _sub(a, b):
    return [x - y for x, y in zip(a, b)]


def _add(a, b, k: float = 1.0):
    return [x + k * y for x, y in zip(a, b)]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _unit(a):
    m = math.sqrt(_dot(a, a))
    return [x / m for x in a]


# ---------------------------------------------------------------------------------------------- contornos para el motor
def _line(i, a, b) -> dict:
    return {"id": f"e{i}", "fwd": True, "kind": "line", "a": list(a), "b": list(b)}


def _poly(pts) -> list[dict]:
    if sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(pts, [*pts[1:], pts[0]])) < 0:
        pts = pts[::-1]
    return [_line(i, a, b) for i, (a, b) in enumerate(zip(pts, [*pts[1:], pts[0]]))]


def _disc(c, r) -> list[dict]:
    a, b = [c[0] + r, c[1]], [c[0] - r, c[1]]
    return [{"id": "e0", "fwd": True, "kind": "circle", "c": list(c), "r": r, "a": a, "b": b}, {"id": "e1", "fwd": True, "kind": "circle", "c": list(c), "r": r, "a": b, "b": a}]


def _step(op, o, x, n, loop, h, dv=None) -> dict:
    return {"op": op, "frame": {"o": list(o), "x": list(x), "n": list(n)}, "loop": loop, "h": h, "dv": dv}


# ---------------------------------------------------------------------------------------------- la chapa, por caras planas
class Plate:
    """Una cara plana: su sitio, sus contornos, sus agujeros redondos y las líneas donde empiezan sus pliegues."""

    def __init__(self, f: dict, links: list, t: float):
        self.id, self.t = f["face"], t
        self.o, self.x, self.y, self.n = f["frame"]
        self.links = links                                     # [(cara del pliegue, a, b)]
        ents = [{**e, "link": None} for e in f["edges"]] + [{"type": "line", "a": a, "b": b, "link": j, "square": True} for j, a, b in links]
        self.loops = _loops(ents)
        self.area = f["area"]
        big = max(range(len(self.loops)), key=lambda i: abs(_area(self.loops[i])))
        self.outer = self.loops[big]
        self.polys = [_points(lp) for lp in self.loops]
        self.holes, self.windows = [], []                      # {c, r, square, i} y los recortes que no son redondos
        for i, lp in enumerate(self.loops):
            if i == big:
                continue
            c = _round(lp)
            if c:
                self.holes.append({"c": c[0], "r": c[1], "square": all(e.get("square") for e in lp), "i": i})
            else:
                self.windows.append(i)

    def at(self, p) -> list:
        return [o + p[0] * x + p[1] * y for o, x, y in zip(self.o, self.x, self.y)]

    def to(self, p) -> list:
        w = _sub(p, self.o)
        return [_dot(w, self.x), _dot(w, self.y)]

    def has(self, p) -> bool:
        n = 0
        for poly in self.polys:
            for (x0, y0), (x1, y1) in zip(poly, [*poly[1:], poly[0]]):
                if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0):
                    n += 1
        return n % 2 == 1

    def cut(self, loop, op="cut", dv=None) -> dict:
        """Un contorno de esta cara, por todo el espesor."""
        return _step(op, _add(self.o, self.n, -self.t), self.x, self.n, loop, self.t, dv)

    def limits(self, i: int) -> list:
        """Lo que tiene alrededor el contorno `i`: [(tipo, curva u otro agujero)]."""
        out = [("hole_bend", GE.Line(a, b)) for _j, a, b in self.links]
        for k, lp in enumerate(self.loops):
            h = next((h for h in self.holes if h["i"] == k), None)
            if k == i:
                continue
            if h:
                out.append(("hole_hole", h))
            else:
                out += [("hole_edge", _curve(e)) for e in lp if e["link"] is None]
        return out


def _curve(e):
    sk = S._sketch([{k: v for k, v in e.items() if k in ("type", "a", "b", "c", "r", "a0", "sweep", "degree", "poles", "knots", "weights")}], None)
    return GE.curve(sk, M.curves(sk)[0])


def _points(lp) -> list:
    out = []
    for e in lp:
        c = _curve(e)
        n = 1 if e["type"] == "line" else 48
        pts = [list(c.point(c.t0 + (c.t1 - c.t0) * k / n)) for k in range(n + 1)]
        if out and math.dist(out[-1], pts[-1]) < math.dist(out[-1], pts[0]):
            pts.reverse()
        elif not out and len(lp) > 1:                          # la primera, mirando a la segunda
            tips = S._tips(lp[1])
            if tips and min(math.dist(pts[0], q) for q in tips) < min(math.dist(pts[-1], q) for q in tips):
                pts.reverse()
        out += pts if not out else pts[1:]
    return out[:-1] if len(out) > 1 and math.dist(out[0], out[-1]) < 1e-3 else out


def _area(lp) -> float:
    p = _points(lp)
    return sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(p, [*p[1:], p[0]])) / 2


def _loops(ents: list) -> list:
    """Las aristas de una cara, en contornos seguidos."""
    left, out = list(ents), []
    while left:
        lp = [left.pop(0)]
        tips = S._tips(lp[0])
        end = tips[1] if tips else None
        while end is not None:
            k, q = min(((k, q) for k, e in enumerate(left) for q in S._tips(e)), key=lambda x: math.dist(x[1], end), default=(None, None))
            if k is None or math.dist(q, end) > 1e-3 or math.dist(end, tips[0]) < 1e-6:
                break
            e = left.pop(k)
            a, b = S._tips(e)
            end = b if math.dist(a, q) < math.dist(b, q) + 1e-12 else a
            lp.append(e)
        out.append(lp)
    return out


def _round(lp):
    if lp[0]["type"] == "circle":
        return lp[0]["c"], lp[0]["r"]
    if all(e["type"] == "arc" and math.dist(e["c"], lp[0]["c"]) < 1e-5 and abs(e["r"] - lp[0]["r"]) < 1e-5 for e in lp) \
            and abs(sum(abs(e["sweep"]) for e in lp) - 2 * math.pi) < 1e-5:
        return lp[0]["c"], lp[0]["r"]
    return None


# ---------------------------------------------------------------------------------------------- pliegues
def corner(f: dict, spans: list, t: float) -> dict:
    """El vértice de fuera de un pliegue: donde se cruzarían las dos caras de fuera, y hacia dónde va cada ala."""
    r, g, (o, d), m = f["r"] if f["hollow"] else f["r"] - t, f["angle"], f["axis"], f["mid"]
    p, c, s = _cross(d, m), math.cos(g / 2), math.sin(g / 2)
    a, b = ([-s * x + k * c * y for x, y in zip(m, p)] for k in (1, -1))
    return {"o": _add(o, m, (r + t) / c), "a": a, "b": b, "d": d, "r": r, "angle": g, "spans": spans}


def _bend_loop(g: float, r: float, t: float, leg: float) -> tuple[list, float]:
    """(contorno, área) del canto de un pliegue desde el vértice de fuera, con alas hasta `leg`. x va por la primera ala.
    `r` = 0: los dos lados en pico."""
    k = math.tan(g / 2)
    fi = math.pi - g
    a, b, na, nb = (1.0, 0.0), (math.cos(fi), math.sin(fi)), (0.0, 1.0), (math.sin(fi), -math.cos(fi))

    def pt(u, n, x, y):
        return [u[0] * x + n[0] * y, u[1] * x + n[1] * y]
    if r <= 0:
        return _poly([[0.0, 0.0], pt(a, na, leg, 0), pt(a, na, leg, t), pt(a, na, t * k, t), pt(b, nb, leg, t), pt(b, nb, leg, 0)]), 2 * t * (leg - t * k / 2)
    s = (r + t) * k
    c = pt(a, na, s, r + t)
    out = [{"id": "out", "fwd": True, "kind": "circle", "c": c, "r": r + t, "a": pt(b, nb, s, 0), "b": pt(a, na, s, 0)}]
    tail = leg > s + EPS
    if tail:
        out += [_line(1, pt(a, na, s, 0), pt(a, na, leg, 0))]
    out += [_line(2, pt(a, na, leg if tail else s, 0), pt(a, na, leg if tail else s, t))]
    if tail:
        out += [_line(3, pt(a, na, leg, t), pt(a, na, s, t))]
    out += [{"id": "in", "fwd": False, "kind": "circle", "c": c, "r": r, "a": pt(b, nb, s, t), "b": pt(a, na, s, t)}]
    if tail:
        out += [_line(4, pt(b, nb, s, t), pt(b, nb, leg, t))]
    out += [_line(5, pt(b, nb, leg if tail else s, t), pt(b, nb, leg if tail else s, 0))]
    if tail:
        out += [_line(6, pt(b, nb, leg, 0), pt(b, nb, s, 0))]
    return out, 2 * t * max(leg - s, 0.0) + g / 2 * ((r + t) ** 2 - r * r)


def _bend_step(op, c: dict, r: float, t: float, leg: float, z0: float, z1: float, check: bool = True) -> dict:
    loop, area = _bend_loop(c["angle"], r, t, leg)
    dv = [area]
    if r <= 0:                                                 # por fuera puede estar ya redondeado
        dv.append(2 * t * (leg - t * math.tan(c["angle"] / 2)) + c["angle"] / 2 * t * t)
    y = _unit(_add(c["b"], c["a"], -_dot(c["a"], c["b"])))
    n = _cross(c["a"], y)
    k = 1 if _dot(n, c["d"]) > 0 else -1
    lo = min(z0 * k, z1 * k)
    return _step(op, _add(c["o"], n, lo), c["a"], n, loop, abs(z1 - z0), [v * abs(z1 - z0) for v in dv] if check else None)


def rebend(c: dict, r: float, t: float) -> list[dict]:
    """Los pasos que cambian el radio interior de un pliegue sin mover sus caras de fuera."""
    if c["angle"] > math.radians(170):
        raise ValueError("Un pliegue tan cerrado no se puede rehacer con seguridad")
    leg = (max(r, c["r"]) + t) * math.tan(c["angle"] / 2)
    return [_bend_step(op, c, rr, t, leg, a, b) for a, b in c["spans"] for op, rr in (("cut", c["r"]), ("add", r))]


class _Sheet:
    """La chapa leída, por caras planas y pliegues de la piel de dentro."""

    def __init__(self, sheet: dict):
        self.t, self.raw, self.side = sheet["t"], sheet, S.inside(sheet)
        skin = sheet["skins"][self.side]
        by = {f["face"]: f for f in skin["faces"]}
        near: dict = {}
        self.near = {}                                         # pliegue -> [(cara plana, a, b)]
        for x in skin["links"]:
            for i, j, e in ((x["a"], x["b"], x["ea"]), (x["b"], x["a"], x["eb"])):
                if by[i]["kind"] == "plane" and by[j]["kind"] == "cylinder" and e["type"] == "line":
                    near.setdefault(i, []).append((j, e["a"], e["b"]))
                    self.near.setdefault(j, []).append((i, e["a"], e["b"]))
        self.plates = {f["face"]: Plate(f, near.get(f["face"], []), self.t) for f in skin["faces"] if f["kind"] == "plane"}
        self.folds = {f["face"]: f for f in skin["faces"] if f["kind"] == "cylinder"}
        self.names = S.numbers(sheet)

    def corner(self, k: int) -> dict:
        f = self.folds[k]
        o, d = f["axis"]
        zs = []
        for i, a, b in self.near.get(k, ()):
            zs.append(sorted(_dot(_sub(self.plates[i].at(p), o), d) for p in (a, b)))
        if len(zs) != 2 or max(abs(x - y) for x, y in zip(*zs)) > 1e-4:
            raise ValueError("Este pliegue tiene cortes o puntas en bisel: no se puede rehacer con seguridad")
        return corner(f, [zs[0]], self.t)

    def radius(self, k: int) -> float:
        f = self.folds[k]
        return f["r"] if f["hollow"] else f["r"] - self.t

    def ends(self, k: int) -> list:
        """Las cuatro puntas de un pliegue, vistas desde sus dos caras: [(cara, punto, hacia fuera del pliegue, hacia dentro de la cara)]."""
        out = []
        for i, a, b in self.near.get(k, ()):
            p = self.plates[i]
            u = _unit(_sub(b, a))
            v = [-u[1], u[0]]
            m = [(x + y) / 2 for x, y in zip(a, b)]
            if not p.has(_add(m, v, 0.01 * self.t)):
                v = [-x for x in v]
            out += [(p, a, [-x for x in u], v), (p, b, u, v)]
        return out


# ---------------------------------------------------------------------------------------------- revisar
def check(sheet: dict, own: dict | None = None) -> list[dict]:
    """Lo que hay que revisar, numerado: lo seguro primero. `own` = distancias mínimas que mandan sobre las propuestas."""
    q, t = minimums(sheet["t"], own), sheet["t"]
    s, out = _Sheet(sheet), []

    def item(code, group, title, short, why, now, want, at3, **kw):
        out.append({"code": code, "group": group, "title": title, "short": short, "why": why, "now": now, "want": want, "at3": at3, **kw})
    # --- pliegues: sin radio, con poco radio, sin alivio
    for o in sheet["odd"]:
        c = o.get("corner")
        if o["kind"] == "sharp" and c:
            r = q["radius"] or t
            try:
                fix = rebend(c, r, t)
            except ValueError as e:
                item("sharp", "no", "Un pliegue sin radio", "No se puede arreglar", f"{e}.", 0.0, r, [o["at"]])
                continue
            item("sharp", "safe", "Pliegue sin radio: la chapa se rompería", f"Radio de {num(r)} mm", "Una chapa no se dobla en pico. Por fuera mide lo mismo.",
                 0.0, r, [o["at"]], fix=fix, what="Radio de un pliegue")
    for k in s.folds:
        n, r = s.names[k], s.radius(k)
        big = max(r, q["radius"])
        if r < q["radius"] - 1e-4:
            at = [_fold_at(s, k)]
            text = f"Con menos de {num(q['radius'])} mm la chapa se puede agrietar por fuera. Por fuera la pieza mide lo mismo."
            try:
                item("radius", "safe", "Pliegue demasiado cerrado: la chapa puede agrietarse", f"Radio de {num(r)} a {num(q['radius'])} mm", text, r, q["radius"], at,
                     fold=n, fix=rebend(s.corner(k), q["radius"], t), what=f"Radio del pliegue {n}")
            except ValueError as e:
                item("radius", "no", "Pliegue demasiado cerrado", "No se puede arreglar", f"{e}.", r, q["radius"], at, fold=n)
        cuts, at, w = [], [], q["relief"]
        g = s.folds[k]["angle"]
        deep = max(t + big, (big - r) * math.tan(min(g, 3.0) / 2) + t)
        for p, e, u, v in s.ends(k):
            if not any(p.has(_add(_add(e, u, a * w), v, 0.05 * t)) for a in (0.03, 0.25, 0.5, 0.75, 0.97)):
                continue
            box = [_add(_add(e, u, a), v, b) for a, b in ((0, -(r + t)), (w, -(r + t)), (w, deep), (0, deep))]
            clash = any(_touches(box, a, b) for j, a, b in p.links if j != k)
            cuts.append(None if clash else p.cut(_poly(box)))
            at.append(p.at(e))
        if cuts:
            m = f"{len(cuts)} {'corte' if len(cuts) == 1 else 'cortes'} de {num(w)} × {num(deep)} mm"
            why = "Junto a la punta del pliegue sigue habiendo chapa plana: al doblar, tira de ella y la rasga."
            if None in cuts:
                item("relief", "no", "La chapa se rasgaría en las puntas de este pliegue", "No cabe el corte", why + " El corte tocaría otro pliegue.", 0.0, w, at, fold=n)
            else:
                item("relief", "safe", "La chapa se rasgaría en las puntas de este pliegue", m, why, 0.0, w, at, fold=n, deep=deep, fix=cuts, what="Cortes en las puntas del pliegue")
    # --- paredes que se estorban
    for x in sheet.get("walls", ()):
        if x["gap"] >= q["corner"] - 1e-4 or x["a"] not in s.plates or x["b"] not in s.plates:
            continue
        why = "Al doblar la segunda, choca con la primera." if x["gap"] < 1e-4 else f"Solo quedan {num(x['gap'])} mm entre las dos: al doblar se pueden tocar."
        try:
            fix = _split(s, x["a"], x["b"], q["corner"])
            item("corner", "safe", "Dos paredes se estorban en la esquina", f"Dejar {num(q['corner'])} mm entre las dos", why, x["gap"], q["corner"], [x["p"]], fix=fix, what="Hueco en la esquina")
        except ValueError as e:
            item("corner", "no", "Dos paredes se estorban en la esquina", "No se puede arreglar", f"{why} {e}.", x["gap"], q["corner"], [x["p"]])
    _tips(s, item)
    _holes(s, q, item)
    _facing(s, q, item)
    _flanges(s, q, item)
    return arrange(out)


def arrange(items: list[dict]) -> list[dict]:
    """Lo seguro, lo que se decide y lo que no se puede arreglar; cada cosa con su número."""
    items.sort(key=lambda x: ("safe", "ask", "no").index(x["group"]))
    for i, x in enumerate(items, 1):
        x["n"] = i
    return items


STOPS = {"ring": ("Es una pieza cerrada: no hay por dónde abrirla", "Hay que decidir antes por dónde se corta."),
         "overlap": ("Al abrirse, unas partes caen encima de otras", "No sale de una sola chapa: habría que hacerla en dos y unirlas."),
         "volume": ("Hay un trozo de otro espesor", "No es la misma chapa: se fresa o se añade aparte."),
         "joint": ("Dos caras se unen por una curva", "Ahí no hay un pliegue recto."), "open": ("El contorno no cierra", "No se puede cortar así."),
         "curved": ("Agujero encima de un pliegue", "Al doblar se deforma. Si tiene que quedar redondo, hazlo después de plegar.")}
SHAPES = {"torus": ("Hueco hecho con molde", "Este hueco se hace con un molde, no doblando. No se puede sacar de una chapa plana."),
          "cone": ("Una forma de cono", "FORMS solo abre caras planas y pliegues rectos."), "other": ("Una curva libre", "FORMS solo abre caras planas y pliegues rectos."),
          "plane": STOPS["volume"], "cylinder": ("Un canto redondeado", "No es un pliegue: esa parte no se abre.")}


def hopeless(u: dict | None, error: str, items: list[dict]) -> list[dict]:
    """Lo que no deja desplegar la pieza y no se arregla solo."""
    out = []
    if error:
        out.append({"code": "unfold", "group": "no", "title": "No se puede desplegar", "short": "No se puede arreglar", "why": error + ".", "now": None, "want": None, "at3": []})
    sharp = any(x["code"] == "sharp" for x in items)
    tied = any(x["code"] in ("relief", "corner") and x["group"] == "safe" for x in items)      # se tocan solo porque falta ese corte
    for x in u["notes"] if u else ():
        if tied and x["code"] == "overlap":
            continue
        if x.get("kind") == "sharp" and sharp or sharp and x["code"] in ("volume", "open"):
            continue
        title, why = SHAPES.get(x.get("kind"), SHAPES["torus"] if x.get("kind") == "sphere" else SHAPES["other"]) if x["code"] == "odd" else STOPS.get(x["code"], ("", ""))
        if title and not any(o["title"] == title for o in out):
            out.append({"code": x["code"], "group": "no", "title": title, "short": "No se puede arreglar", "why": why, "now": None, "want": None, "at3": x.get("at3") or [], "at2": x.get("at2") or []})
    return out


def flat(sheet: dict, u: dict, p) -> list | None:
    """Dónde cae en el desplegado un punto de la pieza."""
    best = None
    for f in (f for skin in sheet["skins"] for f in skin["faces"]):
        if f["kind"] != "plane" or str(f["face"]) not in u["places"]:
            continue
        o, x, y, n = f["frame"]
        w = _sub(p, o)
        q = [_dot(w, x), _dot(w, y)]
        out = min(_curve(e).nearest(q)[2] for e in f["edges"]) if f["edges"] else 0.0
        if best is None or (round(abs(_dot(w, n)), 4), out) < best[0]:
            best = (round(abs(_dot(w, n)), 4), out), list(S.VB.ap(u["places"][str(f["face"])], q))
    return best and best[1]


def _fold_at(s: _Sheet, k: int) -> list:
    i, a, b = s.near[k][0]
    return s.plates[i].at([(x + y) / 2 for x, y in zip(a, b)])


def _touches(box, a, b) -> bool:
    """¿Entra el tramo a–b en el rectángulo?"""
    e1, e2 = _sub(box[1], box[0]), _sub(box[3], box[0])
    l1, l2 = _dot(e1, e1), _dot(e2, e2)
    for k in range(65):
        w = _sub(_add(a, _sub(b, a), k / 64), box[0])
        if 1e-6 < _dot(w, e1) / l1 < 1 - 1e-6 and 1e-6 < _dot(w, e2) / l2 < 1 - 1e-6:
            return True
    return False


# --- esquinas
def _tips(s: _Sheet, item) -> None:
    """La punta de un pliegue que sobresale de la base y toca el pliegue de al lado (pasa al dar más radio a uno que hace esquina)."""
    for k in s.folds:
        near = s.near.get(k, ())
        if len(near) != 2:
            continue
        o, d = s.folds[k]["axis"]
        ext = [sorted((_dot(_sub(s.plates[i].at(x), o), d), i, x) for x in (a, b)) for i, a, b in near]
        for e, way in ((0, -1), (1, 1)):
            (z0, i, p), (z1, j, e2) = sorted((x[e] for x in ext), key=lambda x: way * x[0])      # la que se queda corta, primero
            cut = abs(z1 - z0)
            P, W = s.plates[i], s.plates[j]
            if cut < 1e-4 or not any(math.dist(x, p) < 1e-3 for j2, a, b in P.links if j2 != k for x in (a, b)):
                continue
            c = corner(s.folds[k], [], s.t)
            u = _sub(W.to(_add(W.at(e2), d, way)), e2)
            v = [-u[1], u[0]]
            if not W.has(_add(_add(e2, u, -cut / 2), v, 0.01 * s.t)):
                v = [-x for x in v]
            top = max(_dot(_sub(x, e2), v) for x in _points(W.outer)) + 1
            a, b = _add(e2, u, 1.0), _add(e2, u, -cut)
            fix = [_bend_step("cut", c, c["r"], s.t, (c["r"] + s.t) * math.tan(c["angle"] / 2), z0, z1), W.cut(_poly([a, b, _add(b, v, top), _add(a, v, top)]))]
            item("corner", "safe", "Dos pliegues se tocan en el rincón", f"Recortar {num(cut)} mm la punta de uno", "Sin ese recorte, al abrir la chapa uno cae encima del otro.",
                 0.0, cut, [P.at(p)], fold=s.names[k], fix=fix, what="Recorte en el rincón de dos pliegues")


def _split(s: _Sheet, a: int, b: int, gap: float) -> list[dict]:
    """Recorta la punta de una de las dos paredes hasta dejar `gap` con la otra."""
    t, why = s.t, "Las paredes no están a escuadra o se cruzan"
    for i, j in ((a, b), (b, a)):
        A, B = s.plates[i], s.plates[j]
        if len(A.links) != 1:
            continue
        fold, la, lb = A.links[0]
        u = _unit(_sub(lb, la))
        pts = [_add(A.at(p), A.n, -h) for p in _points(A.outer) for h in (0.0, t)]
        far = [_dot(_sub(p, B.o), B.n) for p in pts]
        if min(far) >= -1e-3:
            sign, off = 1.0, 0.0                               # A queda del lado que se ve de B
        elif max(far) <= -t + 1e-3:
            sign, off = -1.0, -t
        else:
            continue
        g = [sign * _dot(A.x, B.n), sign * _dot(A.y, B.n)]    # cuánto se aleja de B al moverse por A
        if abs(abs(_dot(g, u)) - 1) > 1e-4:
            continue
        if _dot(g, u) < 0:
            la, lb, u = lb, la, [-x for x in u]                # u se aleja de B

        def dist(p):
            return sign * _dot(_sub(A.at(p), B.o), B.n) - sign * off
        v = [-u[1], u[0]]
        if not A.has(_add([(x + y) / 2 for x, y in zip(la, lb)], v, 0.01 * t)):
            v = [-x for x in v]
        top = max(_dot(_sub(p, la), v) for p in _points(A.outer))
        near = min(dist(p) for p in _points(A.outer))
        start = _add(la, u, gap - dist(la))                    # hasta aquí hay que quitar
        back = gap - near + 1.0
        fix = [A.cut(_poly([start, _add(start, v, top + 1), _add(_add(start, v, top + 1), u, -back), _add(start, u, -back)]))]
        cut = gap - dist(la)                                   # lo que se mete en el propio pliegue
        if cut > 1e-4:
            fix += _corner_cut(s, fold, j, cut, gap)
        return fix
    raise ValueError(why)


def _corner_cut(s: _Sheet, fold: int, j: int, cut: float, gap: float) -> list[dict]:
    """El corte del rincón cuando la separación entra en el pliegue: las dos puntas y la esquina de la base."""
    t, no = s.t, ValueError("La separación tendría que entrar en los pliegues y ahí no hay una esquina a escuadra")
    B = s.plates[j]
    if len(B.links) != 1:
        raise no
    other = B.links[0][0]
    base = next((i for i, _a, _b in s.near[fold] if any(i == k for k, _x, _y in s.near[other])), None)
    if base is None:
        raise no
    P = s.plates[base]
    ea = [(e, u, v) for p, e, u, v in s.ends(fold) if p is P]
    eb = [(e, u, v) for p, e, u, v in s.ends(other) if p is P]
    (e, u, v), (f, w, z) = min(((x, y) for x in ea for y in eb), key=lambda q: math.dist(q[0][0], q[1][0]))
    if math.dist(e, f) > 1e-3 or abs(_dot(u, w)) > 1e-4:
        raise no

    def slab(k, end, into, size):
        """Un trozo de `size` mm de la punta de un pliegue."""
        c = s.corner(k)
        a, b = (_dot(_sub(P.at(p), c["o"]), c["d"]) for p in (end, _add(end, into, -size)))
        return _bend_step("cut", c, c["r"], t, (c["r"] + t) * math.tan(c["angle"] / 2), a, b)
    q = [P.cut(_poly([e, _add(e, u, -cut), _add(_add(e, u, -cut), v, gap), _add(e, v, gap)])), slab(fold, e, u, cut), slab(other, f, w, gap)]
    x, wa, wb = B.links[0]
    ends = [(p, du, dv) for pl, p, du, dv in s.ends(x) if pl is B]
    p, du, dv = min(ends, key=lambda k: math.dist(B.at(k[0]), P.at(f)))
    q.append(B.cut(_poly([p, _add(p, du, -gap), _add(_add(p, du, -gap), dv, gap), _add(_add(p, dv, gap), du, s.t + gap), _add(p, du, s.t + gap)])))
    return q


# --- agujeros
def _gaps(p: Plate, i: int, c, r: float, q: dict) -> list:
    """Lo que le falta a un agujero en `c`: [(cuánto falta, tipo, distancia que hay, hacia dónde apartarlo)], lo peor primero."""
    out = []
    for kind, x in p.limits(i):
        if kind == "hole_hole":
            at, d = x["c"], math.dist(x["c"], c) - x["r"] - r
        else:
            _t, at, far = x.nearest(c)
            d = far - r
        if d < q[kind] - 1e-4:
            away = _sub(c, at)
            out.append((q[kind] - d, kind, d, _unit(away) if math.hypot(*away) > 1e-9 else [1.0, 0.0]))
    return sorted(out, key=lambda x: -x[0])


def _spot(p: Plate, i: int, c, r: float, q: dict):
    """El sitio más cercano que cumple todas las distancias, apartándolo de lo que le estorba. None si no lo hay cerca."""
    at = list(c)
    for _ in range(200):
        bad = _gaps(p, i, at, r, q)
        if not bad:
            return at if p.has(at) or math.dist(at, c) < r else None
        at = _add(at, bad[0][3], bad[0][0] + 1e-6)
        if math.dist(at, c) > 20 * max(q["hole_bend"], q["hole_edge"], p.t):
            return None
    return None


def _move(p: Plate, h: dict, to, r: float | None = None) -> list[dict]:
    a = math.pi * h["r"] ** 2 * p.t
    r = r or h["r"]
    return [p.cut(_disc(h["c"], h["r"]), "add", [a]), p.cut(_disc(to, r), "cut", [math.pi * r * r * p.t])]


KEEP = {"id": "keep", "text": "Dejarlo como está", "sub": "Quedará marcado como aviso.", "fix": None}
NEAR = {"hole_bend": ("del pliegue", "Al doblar, la chapa se estira por ahí y el agujero quedaría ovalado."), "hole_edge": ("del borde", "El borde se abomba o se rompe."),
        "hole_hole": ("de otro agujero", "El trozo que queda entre los dos se puede romper.")}


def _holes(s: _Sheet, q: dict, item) -> None:
    done = set()
    for p in s.plates.values():
        for h in p.holes:
            at, d = p.at(h["c"]), 2 * h["r"]
            gone = {"id": "remove", "text": "Quitarlo", "sub": "La pieza se queda sin ese agujero.", "fix": [p.cut(_disc(h["c"], h["r"]), "add", [math.pi * h["r"] ** 2 * p.t])]}
            if not h["square"]:
                gone = None                                    # avellanado o en bisel: no se tapa con un disco
            if d < q["hole"] - 1e-4:
                why = f"Mide {num(d)} mm de diámetro y la chapa {num(p.t)} de espesor: no se corta bien."
                if gone:
                    r = q["hole"] / 2
                    opts = [{"id": "grow", "text": f"Agrandarlo a {num(2 * r)} mm", "sub": "No se mueve de sitio.", "fix": _move(p, h, h["c"], r)}, KEEP, gone]
                    item("hole", "ask", f"Agujero de {num(d)} mm: demasiado pequeño para este espesor", opts[0]["text"], why, d, 2 * r, [at], r=h["r"], options=opts, what="Tamaño de un agujero")
                else:
                    item("hole", "no", "Agujero demasiado pequeño para este espesor", "No se puede arreglar", why + " No es recto: no se toca.", d, q["hole"], [at])
            bad = [g for g in _gaps(p, h["i"], h["c"], h["r"], q) if not (g[1] == "hole_hole" and _pair(p, h, g) in done)]
            if not bad:
                continue
            _need, kind, now, _dir = bad[0]
            other = None
            if kind == "hole_hole":
                done.add(_pair(p, h, bad[0]))
                other = min((x for x in p.holes if x is not h), key=lambda x: math.dist(x["c"], h["c"]) - x["r"])
            title = f"Agujero a {num(max(now, 0))} mm {NEAR[kind][0]}" + (": quedaría ovalado" if kind == "hole_bend" else "")
            if not gone:
                item(kind, "no", title, "No se puede mover", NEAR[kind][1] + " No es un agujero recto: no se toca.", now, q[kind], [at])
                continue
            to, opts = _spot(p, h["i"], h["c"], h["r"], q), []
            if to:
                far = math.dist(to, h["c"])
                opts.append({"id": "move", "text": f"Moverlo {num(far)} mm", "sub": f"Queda a {num(q[kind])} mm {NEAR[kind][0]}.", "by": far, "to3": p.at(to), "fix": _move(p, h, to)})
            if other and other["square"] and abs(other["r"] - h["r"]) < 1e-4:
                opts.append({"id": "join", "text": "Juntarlos en uno alargado", "sub": "Queda un solo hueco con las puntas redondas.", "fix": _merge(p, h, other)})
            opts += [KEEP, gone]
            item(kind, "ask", title, opts[0]["text"], NEAR[kind][1], now, q[kind], [at], r=h["r"], options=opts, what=RULES[kind][2],
                 warn=f"Si ahí va un tornillo, el agujero de la otra pieza también tendría que moverse {num(far)} mm." if to else "No hay sitio cerca donde quepa cumpliendo las distancias.")
        for i in p.windows:
            for lk, a, b in p.links:
                line = GE.Line(a, b)
                now = min(line.nearest(x)[2] for x in _points(p.loops[i]))
                if now < q["hole_bend"] - 1e-4:
                    c = min(_points(p.loops[i]), key=lambda x: line.nearest(x)[2])
                    item("hole_bend", "no", f"Recorte a {num(now)} mm del pliegue", "No se puede mover solo", "Al doblar se deforma. No es redondo: moverlo podría cambiar cómo encaja.", now, q["hole_bend"], [p.at(c)], fold=s.names[lk])


def _pair(p: Plate, h: dict, g) -> tuple:
    o = min((x for x in p.holes if x is not h), key=lambda x: math.dist(x["c"], h["c"]) - x["r"])
    return p.id, *sorted((h["i"], o["i"]))


def _merge(p: Plate, a: dict, b: dict) -> list[dict]:
    u = _unit(_sub(b["c"], a["c"]))
    v, r = [-u[1], u[0]], a["r"]
    return [p.cut(_poly([_add(a["c"], v, r), _add(a["c"], v, -r), _add(b["c"], v, -r), _add(b["c"], v, r)]))]


def _facing(s: _Sheet, q: dict, item) -> None:
    """Agujeros de dos paredes paralelas que casi coinciden: un tornillo recto no pasaría."""
    all_ = [(p, h) for p in s.plates.values() for h in p.holes if h["square"]]
    pairs = []
    for i, (p, h) in enumerate(all_):
        for o, k in all_[i + 1:]:
            if o is p or abs(_dot(p.n, o.n)) < 1 - 1e-6 or not 0.5 <= h["r"] / k["r"] <= 2:
                continue
            w = _sub(o.at(k["c"]), p.at(h["c"]))
            z = _dot(w, p.n)
            if abs(z) > 2 * p.t:
                pairs.append((math.sqrt(max(_dot(w, w) - z * z, 0.0)), p, h, o, k))
    used = set()
    for off, p, h, o, k in sorted(pairs, key=lambda x: x[0]):
        if off >= h["r"] + k["r"] or (p.id, h["i"]) in used or (o.id, k["i"]) in used:
            continue
        used |= {(p.id, h["i"]), (o.id, k["i"])}
        if off <= 0.05:
            continue
        opts = []
        for a, x, b, y, name in ((p, h, o, k, "el primero"), (o, k, p, h, "el segundo")):
            to = a.to(b.at(y["c"]))
            ok = a.has(to) or math.dist(to, x["c"]) < x["r"]
            if ok and not _gaps(a, x["i"], to, x["r"], q):
                opts.append({"id": "move" + str(len(opts) + 1), "text": f"Mover {name} {num(off)} mm", "sub": "Quedan uno enfrente del otro.", "by": off, "r": x["r"], "at3": a.at(x["c"]), "to3": a.at(to), "fix": _move(a, x, to)})
        opts += [{**KEEP, "text": "Dejarlos como están"}] + [
            {"id": "remove" + str(n), "text": f"Quitar {name}", "sub": "La pieza se queda sin ese agujero.", "r": x["r"], "at3": a.at(x["c"]), "fix": [a.cut(_disc(x["c"], x["r"]), "add", [math.pi * x["r"] ** 2 * a.t])]}
            for n, (a, x, name) in enumerate(((p, h, "el primero"), (o, k, "el segundo")), 1)]
        item("facing", "ask", "Dos agujeros enfrentados no coinciden: un tornillo no pasa", opts[0]["text"], f"Hay {num(off)} mm de diferencia entre los dos.", off, 0.0,
             [p.at(h["c"]), o.at(k["c"])], options=opts, what="Diferencia entre los agujeros enfrentados", warn="Mira cuál de los dos tiene que casar con otra pieza y mueve el otro.")


# --- pestañas
def _flanges(s: _Sheet, q: dict, item) -> None:
    big = max(s.plates.values(), key=lambda p: p.area, default=None)
    for p in s.plates.values():
        if len(p.links) != 1 or p is big:
            continue
        fold, a, b = p.links[0]
        g, r, line = s.folds[fold]["angle"], s.radius(fold), GE.Line(a, b)
        u = _unit(_sub(b, a))
        v = [-u[1], u[0]]
        if not p.has(_add([(x + y) / 2 for x, y in zip(a, b)], v, 0.01 * p.t)):
            v = [-x for x in v]
        add = (r + p.t) * math.tan(min(g, math.pi / 2) / 2)
        far = max((_dot(_sub(x, a), v) for x in _points(p.outer)))
        now = far + add
        if now >= q["flange"] - 1e-4:
            continue
        ends = [e for e in p.outer if e["link"] is None and e["type"] == "line" and e.get("square") and all(abs(_dot(_sub(x, a), v) - far) < 1e-5 for x in (e["a"], e["b"]))]
        why = f"Mide {num(now)} mm por fuera. La máquina necesita unos {num(q['flange'])} mm para sujetarla."
        opts, grow = [], q["flange"] - now
        if len(ends) == 1:
            e = ends[0]
            w = math.dist(e["a"], e["b"])
            fix = p.cut(_poly([e["a"], e["b"], _add(e["b"], v, grow), _add(e["a"], v, grow)]), "add", [w * grow * p.t])
            opts.append({"id": "grow", "text": f"Alargarla a {num(q['flange'])} mm", "sub": f"Crece {num(grow)} mm por la punta.", "by": grow, "area3": [p.at(x) for x in (e["a"], e["b"], _add(e["b"], v, grow), _add(e["a"], v, grow))], "fix": [fix]})
        opts.append({**KEEP, "text": "Dejarla como está"})
        try:
            c = s.corner(fold)
            z0, z1 = c["spans"][0]
            pts = _points(p.outer)
            lo, hi = (f(_dot(_sub(x, a), u) for x in pts) for f in (min, max))
            rect = [_add(_add(a, u, i), v, j) for i, j in ((lo, 0), (hi, 0), (hi, far), (lo, far))]
            opts.append({"id": "remove", "text": "Quitar la pestaña", "sub": "La pieza se queda sin ella, con su pliegue.",
                         "fix": [p.cut(_poly(rect), "cut", [p.area * p.t]), _bend_step("cut", c, c["r"], p.t, (c["r"] + p.t) * math.tan(g / 2), z0, z1)]})
        except ValueError:
            pass
        m = line.point(0.5)
        item("flange", "ask", "Pestaña muy corta: la máquina no la puede sujetar", opts[0]["text"], why, now, q["flange"], [p.at(_add(m, v, far / 2))], fold=s.names[fold],
             options=opts, what="Largo de una pestaña", warn="Cambia una medida de fuera: mira que siga cabiendo donde va.")
