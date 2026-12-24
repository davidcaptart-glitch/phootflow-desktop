"""Los engastes de una piedra (sin Qt ni OCCT), comunes a cualquier joya: garras, chatón y granos, dibujados sobre el eje de su piedra.

Una joya pone el engaste en su sitio y lo une a lo suyo (`rings`: un aro). Las medidas de cada engaste son parámetros de la pieza de FORMS; las de un grupo de
gemas llevan su nombre delante («lateral_piedra», «hilera_hueco»), y las de la piedra central, ninguno («piedra»).
Lo que se da de partida (`START`) es un dibujo nuestro para empezar, **no un mínimo de taller**.
"""
from __future__ import annotations

import math
import re

from forms import doc as D
from forms import params as PA
from sketch2d import model as SK
from textos import coma

SETTINGS = {"none": "Sin piedra", "prongs": "Garras", "bezel": "Chatón"}
START = {"prongs": {"count": 6, "tilt": 75.0, "cut": 0.4, "cover": 0.4, "air": 0.5}, "bezel": {"wall": 0.5, "lip": 0.35, "air": 0.5}}
#        clave: (de, a, cómo se dice)
RANGES = {"tilt": (60.0, 88.0, "La inclinación de las garras"), "prong": (0.3, 3.0, "El grosor de la garra"), "cut": (0.05, 0.7, "El corte del asiento"),
          "cover": (0.1, 0.8, "Lo que cubre la garra"), "air": (0.0, 5.0, "La distancia de la piedra al dedo"), "wall": (0.2, 3.0, "La pared del chatón"),
          "lip": (0.05, 1.5, "El apoyo del chatón"), "gap": (0.0, 1.5, "El hueco entre gemas")}
# las medidas propias de un engaste; las demás son de la joya (radio, grueso, pulido…)
OWN = ("piedra tabla corona culata filetin aire hundir de_mas garras garra inclina corte cubre galeria giro base alto bisel fuera codo codo_x codo_z pie_x punta pared apoyo borde "
       "angulo sitio cuantas hueco paso grano hondo lado").split()
_OWN = re.compile(r"\b(" + "|".join(OWN) + r")\b")


def prong_for(w: float) -> float:
    """Garra de partida según la piedra: 0,7 mm para 2,5 mm y 1 mm para 8 (ejemplo de Formlabs, 2017), a la décima."""
    return round(min(max(0.7 + (w - 2.5) * 0.3 / 5.5, 0.5), 1.5), 1)


def number(d: dict, k: str, start, ranges: dict = RANGES) -> float:
    v = d.get(k)
    v = start if v is None else v
    lo, hi, what = ranges[k]
    if type(v) not in (int, float) or not lo <= v <= hi:
        raise ValueError(f"{what} va de {coma(lo):g} a {coma(hi):g}{'°' if k == 'tilt' else '' if k in ('cut', 'cover') else ' mm'}")
    return float(v)


def clean(kind: str, setting: dict, stone: dict) -> dict:
    """El engaste completo para esa piedra (`stones.clean`). `ValueError` con lo que no puede ser."""
    base, st = START[kind], {"type": kind}
    st.update({k: number(setting, k, base[k]) for k in (("tilt", "cut", "cover", "air") if kind == "prongs" else ("wall", "lip", "air"))})
    if kind == "prongs":
        n = setting.get("count", base["count"] if stone["w"] >= 4 else 4)
        if n not in (4, 6, 8) or type(n) is not int:
            raise ValueError("Las garras son 4, 6 u 8")
        st["count"], st["prong"] = n, number(setting, "prong", prong_for(stone["w"]))
        if 2 * math.sin(math.pi / n) * (stone["w"] / 2) <= st["prong"]:
            raise ValueError("Las garras se juntan: pon menos o más finas")
    elif st["lip"] >= stone["w"] / 2 * 0.6:
        raise ValueError("El apoyo del chatón tapa demasiada piedra")
    return st


def reach(stone: dict, st: dict) -> float:
    """mm desde el eje de la piedra hasta lo de más afuera de su engaste."""
    return stone["w"] / 2 + (st.get("wall") or st.get("prong") or 0)


# ---------------------------------------------------------------------------------------------- medidas
class Names:
    """Las medidas de un engaste con su nombre delante: `n("0.75*garra")` → «0.75*lateral_garra»."""

    def __init__(self, params: dict, prefix: str = ""):
        self.params, self.prefix = params, prefix

    def __call__(self, e: str) -> str:
        return _OWN.sub(lambda m: f"{self.prefix}_{m[1]}", e) if self.prefix else e

    def put(self, items: dict) -> None:
        for k, v in items.items():
            self.params[self(k)] = {"expr": self(v)} if isinstance(v, str) else {"value": float(v)}

    def local(self, vals: dict) -> dict:
        """Los números de este engaste con sus nombres cortos, y los de la joya."""
        if not self.prefix:
            return vals
        cut = self.prefix + "_"
        return {**vals, **{k[len(cut):]: v for k, v in vals.items() if k.startswith(cut)}}


def measures(n: Names, stone: dict, st: dict, cast: dict | None, sink: float) -> None:
    """Las medidas del engaste, desde la superficie de la joya (`radio+grueso`) y su hueco (`radio`)."""
    n.put({"piedra": stone["w"], "tabla": f"{stone['table']!r}*piedra", "corona": f"{stone['crown']!r}*piedra", "culata": f"{stone['pavilion']!r}*piedra",
           "filetin": f"{stone['girdle']!r}*piedra", "aire": st["air"], "hundir": sink})
    if cast:
        n.put({"de_mas": cast["extra"]})
    if st["type"] == "bezel":
        n.put({"pared": st["wall"], "apoyo": st["lip"], "base": "sqrt((radio+grueso)**2-(piedra/2+pared)**2)-0.2-hundir",
               "alto": "max(radio+aire+culata+filetin/2, radio+grueso+0.4)",
               # en la fundida, abierto: la pared sube recta lo que después se cierra, y algo más
               "borde": "alto+filetin/2+apoyo*sqrt(((piedra-tabla)/2)**2+corona**2)/((piedra-tabla)/2)+0.15+de_mas+pulido" if cast
               else "alto+filetin/2+apoyo*corona/((piedra-tabla)/2)+0.15"})
        return
    half = "((piedra-tabla)/2)"
    n.put({"garras": st["count"], "garra": st["prong"], "inclina": st["tilt"], "corte": st["cut"], "cubre": st["cover"], "galeria": "0.75*garra",
           "giro": 180 / st["count"] if st["count"] == 4 else 0.0,
           "base": "sqrt((radio+grueso)**2-(0.4*piedra)**2)-hundir",
           "alto": "max(radio+aire+culata+filetin/2, radio+grueso+1.2*garra)",
           "bisel": f"sqrt({half}**2+corona**2)",
           "fuera": "garra*(0.5-corte)",                       # del canto de la piedra al eje de la garra
           "codo": f"fuera/(1+(sin(inclina)*corona-cos(inclina)*{half})/bisel)",
           "codo_x": "piedra/2+codo*(sin(inclina)+corona/bisel)",
           "codo_z": f"alto+filetin/2+codo*({half}/bisel-cos(inclina))",
           "pie_x": "codo_x-(codo_z-base)/tan(inclina)",
           "punta": "max(cubre*bisel-sqrt((0.475*garra)**2-fuera**2), 0.05*garra)"})


# ---------------------------------------------------------------------------------------------- dibujar con cuentas
class Draw:
    """Un croquis cuyos puntos son cuentas con los parámetros de la pieza: cada uno lleva sus dos cotas desde el origen. `turn` = lo gira ese ángulo (una
    cuenta, en grados) alrededor del eje del dedo: así se dibuja en su sitio lo que no está arriba del todo."""

    def __init__(self, vals: dict, n: Names | None = None, turn: str = ""):
        self.vals, self.n, self.turn, self.sk = vals, n or Names({}), turn, SK.new_sketch()
        self.o = SK.add_point(self.sk, 0, 0, construction=True)
        SK.add_constraint(self.sk, "fixed", [self.o])

    def value(self, e: str) -> float:
        return PA.number(self.n(e), self.vals)

    def pt(self, x: str, y: str, **kw) -> str:
        if self.turn:
            x, y = f"({x})*cos({self.turn})+({y})*sin({self.turn})", f"({y})*cos({self.turn})-({x})*sin({self.turn})"
        x, y = self.n(x), self.n(y)
        v = [PA.number(e, self.vals) for e in (x, y)]
        p = SK.add_point(self.sk, *v, **kw)
        for kind, same, e, k in (("horizontal", "vertical", x, v[0]), ("vertical", "horizontal", y, v[1])):
            if abs(k) < 1e-9:
                SK.add_constraint(self.sk, same, [self.o, p])
            else:                                              # la cota dice cuánto; el lado, el de ahora
                SK.add_dim(self.sk, kind, [self.o, p], value={"expr": e if k > 0 else f"-({e})"}, driving=True)
        return p

    def path(self, pts: list[str]) -> list[str]:
        """Una vuelta cerrada de rectas."""
        return [SK.add_line(self.sk, a, b) for a, b in zip(pts, pts[1:] + pts[:1])]


def revolve(part: dict, name: str, plane: str, dr: Draw, axis: str, offset=None, **kw) -> str:
    at = {} if offset is None else {"offset": offset}
    return D.add(part, "revolve", sketch=D.add(part, "sketch", plane=plane, sketch=dr.sk, name=name, **at), axis=axis, name=name, **kw)


def _capsule(part: dict, name: str, vals: dict, n: Names, p0, p1, r: str, d, side, body: str) -> str:
    """Una varilla de puntas redondas de `p0` a `p1` en el plano XZ, girada sobre su eje: `d` = su dirección y `side` = su costado, los dos de largo 1."""
    dr = Draw(vals, n)

    def at(p, k, v):
        return dr.pt(*(f"({a})+{k}*({r})*({b})" for a, b in zip(p, v)))
    c0, c1 = dr.pt(*p0, construction=True), dr.pt(*p1, construction=True)
    a0, b0, b1, a1 = at(p0, "(-1)", d), at(p0, "1", side), at(p1, "1", side), at(p1, "1", d)
    turn = dr.value(f"({d[0]})*({side[1]})-({d[1]})*({side[0]})") > 0       # hacia qué lado queda el costado
    SK.add_arc(dr.sk, c0, a0, b0, ccw=not turn)
    SK.add_line(dr.sk, b0, b1)
    SK.add_arc(dr.sk, c1, b1, a1, ccw=not turn)
    axis = SK.add_line(dr.sk, a1, a0)
    return revolve(part, name, "XZ", dr, axis, op="add", body=body)


def _rail(part: dict, name: str, vals: dict, n: Names, x: str, z: str, body: str = "") -> str:
    """Un aro fino alrededor del eje de la piedra; sin `body`, empieza el engaste."""
    dr = Draw(vals, n)
    k = SK.add_circle(dr.sk, dr.pt(x, z, construction=True), dr.value("galeria/2+pulido"))
    SK.add_dim(dr.sk, "diameter", [k], value={"expr": n("galeria+2*pulido")}, driving=True)
    return revolve(part, name, "XZ", dr, "Y", **({"op": "add", "body": body} if body else {"op": "new"}))


def head(part: dict, vals: dict, n: Names, st: dict, cast: bool, label: str = "") -> str:
    """El engaste como cuerpo aparte, de pie sobre el eje Z. Devuelve su id."""
    say = lambda t: f"{label}: {t[0].lower() + t[1:]}" if label else t  # noqa: E731
    v = n.local(vals)
    if st["type"] == "bezel":                                  # una pared alrededor de la piedra que se cierra un poco sobre la corona (`apoyo`)
        dr, out = Draw(vals, n), "piedra/2+pared+pulido"
        dr.path([dr.pt("piedra/2-apoyo", "base"), dr.pt(out, "base"), dr.pt(out, "borde"), dr.pt("piedra/2-apoyo", "borde")])
        return revolve(part, say("Chatón"), "XZ", dr, "Y", op="new")
    # La garra sube inclinada hasta el filetín, pasa por fuera de él y se dobla sobre la corona. `corte` = cuánto de su grosor se come el asiento;
    # `cubre` = cuánta corona tapa. Dos aros de galería las unen.
    half = "((piedra-tabla)/2)"
    hid = _rail(part, say("Galería de abajo"), vals, n, "pie_x", "base")
    end = ("codo_x", "codo_z")
    if cast:                                                   # sin doblar: lo que irá sobre la corona sigue recto, y algo más
        end = ("codo_x+(punta+de_mas)*cos(inclina)", "codo_z+(punta+de_mas)*sin(inclina)")
    do = [_capsule(part, say("Garra"), vals, n, ("pie_x", "base"), end, "garra/2+pulido", ("cos(inclina)", "sin(inclina)"), ("sin(inclina)", "-cos(inclina)"), hid)]
    if not cast and v["punta"] > 0.1 * v["garra"]:             # más corta, queda dentro del codo
        do.append(_capsule(part, say("Punta de la garra"), vals, n, ("codo_x", "codo_z"), (f"codo_x-punta*{half}/bisel", "codo_z+punta*corona/bisel"), "0.475*garra",
                           (f"-{half}/bisel", "corona/bisel"), ("corona/bisel", f"{half}/bisel"), hid))
    D.add(part, "circular", of=do, axis="Z", count=n("garras"), body=hid, name=say("Todas las garras"))
    if v["alto"] - v["base"] > 2.2 * v["garra"] + v["filetin"]:
        z = "(base+0.55*(alto-base))"
        _rail(part, say("Galería de arriba"), vals, n, f"codo_x-(codo_z-{z})/tan(inclina)", z, hid)
    if v["giro"]:
        D.add(part, "rotate", turns=[{"axis": "Z", "angle": n("giro")}], about=[0, 0, 0], body=hid, name=say("Orientar las garras"))
    return hid


def seat(part: dict, vals: dict, n: Names, kind: str, cast: str, name: str = "Asiento de la piedra", turn: str = "") -> str:
    """El hueco de la piedra. En la joya terminada, a su medida exacta: donde está la piedra no hay metal. En la fundida, con el asiento hecho («cut»: la muesca de la
    garra, o el chatón abierto por arriba para que entre) o sin él («leave»: solo se deja sitio a la culata). `kind` «open» = abierto por arriba, para una hilera."""
    dr = Draw(vals, n, turn)
    low, up = "alto-filetin/2", "alto+filetin/2"
    if cast == "leave":
        w = "(piedra/2-corte*garra)" if kind == "prongs" else "(0.36*piedra)" if kind == "open" else "(piedra/2-apoyo)"
        pts = [("0", f"{low}-culata"), (w, f"{low}-culata*(1-{w}/(piedra/2))"), (w, f"{up}+piedra"), ("0", f"{up}+piedra")]
    elif kind == "open" or (cast and kind == "bezel"):
        pts = [("0", f"{low}-culata"), ("piedra/2", low), ("piedra/2", f"{up}+piedra"), ("0", f"{up}+piedra")]
    else:
        pts = [("0", f"{low}-culata"), ("piedra/2", low), ("piedra/2", up), ("tabla/2", f"{up}+corona"), ("0", f"{up}+corona")]
    lines = dr.path([dr.pt(*p) for p in pts])
    return revolve(part, name, "XZ", dr, lines[-1] if turn else "Y", op="cut")
