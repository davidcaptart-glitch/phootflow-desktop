"""El anillo como receta de FORMS (sin Qt ni OCCT): unas pocas elecciones → una pieza con medidas con nombre que se abre y se retoca en FORMS.

    {"size": 54.0, "metal": "gold750y",
     "band": {"type": "half_round" | "flat" | "comfort", "width": 2.2, "thick": 1.7},
     "setting": {"type": "none" | "prongs" | "bezel", …},
     "stone": {"cut": "brilliant", "gem": "diamond", "w": 6.5} | None}

Es la **joya terminada**: la garra ya está doblada sobre la piedra y el asiento, cortado. Ejes: el dedo va a lo largo de Y, la piedra mira hacia +Z y el
centro del aro es el origen. Lo que se da de partida (`START`) es un dibujo nuestro para empezar, **no un mínimo de taller**.

Las medidas que se cambian (talla, ancho, piedra, garra…) son parámetros; las demás son cuentas sobre ellas: al cambiar una en FORMS, el anillo se rehace.
Solo piedras redondas en estos engastes; los de las demás tallas vendrán con su fase.
"""
from __future__ import annotations

import math

from forms import doc as D
from forms import params as PA
from sketch2d import model as SK
from textos import coma

from . import metals as ME
from . import sizes as SZ
from . import stones as ST

BANDS = {"half_round": "Media caña", "flat": "Plano", "comfort": "Cómodo, curvo por dentro y por fuera"}
SETTINGS = {"none": "Sin piedra", "prongs": "Garras", "bezel": "Chatón"}
START = {"band": {"type": "half_round", "width": 2.2, "thick": 1.7},
         "prongs": {"count": 6, "tilt": 75.0, "cut": 0.4, "cover": 0.4, "air": 0.5},
         "bezel": {"wall": 0.5, "lip": 0.35, "air": 0.5}}
#        clave: (de, a, cómo se dice)
RANGES = {"width": (1.0, 15.0, "El ancho del aro"), "thick": (0.6, 5.0, "El grosor del aro"), "tilt": (60.0, 88.0, "La inclinación de las garras"),
          "prong": (0.3, 3.0, "El grosor de la garra"), "cut": (0.05, 0.7, "El corte del asiento"), "cover": (0.1, 0.8, "Lo que cubre la garra"),
          "air": (0.0, 5.0, "La distancia de la piedra al dedo"), "wall": (0.2, 3.0, "La pared del chatón"), "lip": (0.05, 1.5, "El apoyo del chatón")}


def prong_for(w: float) -> float:
    """Garra de partida según la piedra: 0,7 mm para 2,5 mm y 1 mm para 8 (ejemplo de Formlabs, 2017), a la décima."""
    return round(min(max(0.7 + (w - 2.5) * 0.3 / 5.5, 0.5), 1.5), 1)


def _num(d: dict, k: str, start):
    v = d.get(k)
    v = start if v is None else v
    lo, hi, what = RANGES[k]
    if type(v) not in (int, float) or not lo <= v <= hi:
        raise ValueError(f"{what} va de {coma(lo):g} a {coma(hi):g}{'°' if k == 'tilt' else '' if k in ('cut', 'cover') else ' mm'}")
    return float(v)


def clean(r: dict) -> dict:
    """Las elecciones completas. `ValueError` con lo que no vale; no toca lo que recibe."""
    band, setting, stone = r.get("band") or {}, r.get("setting") or {}, r.get("stone")
    metal = r.get("metal", "silver925")
    try:
        ME.get(metal)
    except KeyError:
        raise ValueError(f"No conozco el metal «{metal}»") from None
    bt, kind = band.get("type", "half_round"), setting.get("type", "prongs" if stone else "none")
    if bt not in BANDS:
        raise ValueError(f"No conozco el aro «{bt}»")
    if kind not in SETTINGS:
        raise ValueError(f"No conozco el engaste «{kind}»")
    if (kind == "none") != (not stone):
        raise ValueError("Un engaste necesita su piedra" if not stone else "Falta elegir cómo se sujeta la piedra")
    out = {"size": SZ.check(r.get("size", 54.0)), "metal": metal,
           "band": {"type": bt, **{k: _num(band, k, START["band"][k]) for k in ("width", "thick")}}, "setting": {"type": kind}, "stone": None}
    if kind == "none":
        return out
    s = out["stone"] = ST.clean(stone)
    if s["cut"] != "brilliant":
        raise ValueError(f"El engaste para la talla {ST.CUTS[s['cut']]['name'].lower()} aún no está: de momento, brillante redondo")
    st, base = out["setting"], START[kind]
    keys = ("tilt", "cut", "cover", "air") if kind == "prongs" else ("wall", "lip", "air")
    st.update({k: _num(setting, k, base[k]) for k in keys})
    outer = SZ.diameter(out["size"]) / 2 + out["band"]["thick"]
    if kind == "prongs":
        n = setting.get("count", base["count"])
        if n not in (4, 6, 8) or type(n) is not int:
            raise ValueError("Las garras son 4, 6 u 8")
        st["count"], st["prong"] = n, _num(setting, "prong", prong_for(s["w"]))
        if 2 * math.sin(math.pi / n) * (s["w"] / 2) <= st["prong"]:
            raise ValueError("Las garras se juntan: pon menos o más finas")
    elif st["lip"] >= s["w"] / 2 * 0.6:
        raise ValueError("El apoyo del chatón tapa demasiada piedra")
    if s["w"] / 2 + (st.get("wall") or st.get("prong") or 0) > 0.8 * outer:
        raise ValueError("La piedra es demasiado grande para este aro")
    return out


# ---------------------------------------------------------------------------------------------- dibujar con cuentas
class _Draw:
    """Un croquis cuyos puntos son cuentas con los parámetros de la pieza: cada uno lleva sus dos cotas desde el origen."""

    def __init__(self, part: dict):
        self.part, self.vals, self.sk = part, D.values(part), SK.new_sketch()
        self.o = SK.add_point(self.sk, 0, 0, construction=True)
        SK.add_constraint(self.sk, "fixed", [self.o])

    def pt(self, x: str, y: str, **kw) -> str:
        v = [PA.number(e, self.vals) for e in (x, y)]
        p = SK.add_point(self.sk, *v, **kw)
        for kind, same, e, n in (("horizontal", "vertical", x, v[0]), ("vertical", "horizontal", y, v[1])):
            if abs(n) < 1e-9:
                SK.add_constraint(self.sk, same, [self.o, p])
            else:                                              # la cota dice cuánto; el lado, el de ahora
                SK.add_dim(self.sk, kind, [self.o, p], value={"expr": e if n > 0 else f"-({e})"}, driving=True)
        return p

    def path(self, pts: list[str]) -> list[str]:
        """Una vuelta cerrada de rectas."""
        return [SK.add_line(self.sk, a, b) for a, b in zip(pts, pts[1:] + pts[:1])]


def _params(part: dict, items: dict) -> None:
    for k, v in items.items():
        D.set_param(part, k, v)


def _revolve(part: dict, name: str, plane: str, dr: _Draw, axis: str, **kw) -> str:
    return D.add(part, "revolve", sketch=D.add(part, "sketch", plane=plane, sketch=dr.sk, name=name), axis=axis, name=name, **kw)


def _band(part: dict, kind: str) -> str:
    """El perfil en el plano YZ (a lo ancho, hacia fuera), girado alrededor del dedo."""
    dr = _Draw(part)
    if kind == "flat":
        dr.path([dr.pt("-ancho/2", "radio"), dr.pt("ancho/2", "radio"), dr.pt("ancho/2", "radio+grueso"), dr.pt("-ancho/2", "radio+grueso")])
    elif kind == "half_round":
        a, b = dr.pt("-ancho/2", "radio+canto"), dr.pt("ancho/2", "radio+canto")
        c, d = dr.pt("-ancho/2", "radio"), dr.pt("ancho/2", "radio")
        for p, q in ((c, d), (d, b), (a, c)):
            SK.add_line(dr.sk, p, q)
        SK.add_arc(dr.sk, dr.pt("0", "radio+grueso-curva", construction=True), b, a)
    else:
        a, b = dr.pt("-ancho/2", "radio+grueso-lomo"), dr.pt("ancho/2", "radio+grueso-lomo")
        c, d = dr.pt("-ancho/2", "radio+lomo"), dr.pt("ancho/2", "radio+lomo")
        SK.add_line(dr.sk, d, b)
        SK.add_line(dr.sk, a, c)
        SK.add_arc(dr.sk, dr.pt("0", "radio+grueso-curva", construction=True), b, a)
        SK.add_arc(dr.sk, dr.pt("0", "radio+curva", construction=True), c, d)
    return _revolve(part, "Aro", "YZ", dr, "X", op="new")


def _capsule(part: dict, name: str, p0, p1, r: str, d, n, body: str) -> str:
    """Una varilla de puntas redondas de `p0` a `p1` en el plano XZ, girada sobre su eje: `d` = su dirección y `n` = su costado, los dos de largo 1."""
    dr = _Draw(part)

    def at(p, k, v):
        return dr.pt(*(f"({a})+{k}*({r})*({b})" for a, b in zip(p, v)))
    c0, c1 = dr.pt(*p0, construction=True), dr.pt(*p1, construction=True)
    a0, b0, b1, a1 = at(p0, "(-1)", d), at(p0, "1", n), at(p1, "1", n), at(p1, "1", d)
    turn = PA.number(f"({d[0]})*({n[1]})-({d[1]})*({n[0]})", dr.vals) > 0       # hacia qué lado queda el costado
    SK.add_arc(dr.sk, c0, a0, b0, ccw=not turn)
    SK.add_line(dr.sk, b0, b1)
    SK.add_arc(dr.sk, c1, b1, a1, ccw=not turn)
    axis = SK.add_line(dr.sk, a1, a0)
    return _revolve(part, name, "XZ", dr, axis, op="add", body=body)


def _rail(part: dict, name: str, x: str, z: str, body: str = "") -> str:
    """Un aro fino alrededor del eje de la piedra; sin `body`, empieza el engaste."""
    dr = _Draw(part)
    k = SK.add_circle(dr.sk, dr.pt(x, z, construction=True), PA.number("galeria/2", dr.vals))
    SK.add_dim(dr.sk, "diameter", [k], value={"expr": "galeria"}, driving=True)
    return _revolve(part, name, "XZ", dr, "Y", **({"op": "add", "body": body} if body else {"op": "new"}))


def _seat(part: dict) -> str:
    """El hueco de la piedra, a su medida exacta: donde está la piedra no hay metal."""
    dr = _Draw(part)
    dr.path([dr.pt("0", "alto-filetin/2-culata"), dr.pt("piedra/2", "alto-filetin/2"), dr.pt("piedra/2", "alto+filetin/2"),
             dr.pt("tabla/2", "alto+filetin/2+corona"), dr.pt("0", "alto+filetin/2+corona")])
    return _revolve(part, "Asiento de la piedra", "XZ", dr, "Y", op="cut")


def build(ring: dict, name: str = "") -> dict:
    """La pieza de FORMS (`forms.doc.new_part`). Su material lleva solo el nombre: la densidad la pone quien la sepa (`metals.weight`)."""
    r = clean(ring)
    m, b, st, s = ME.get(r["metal"]), r["band"], r["setting"], r["stone"]
    part = D.new_part(name or title(r))
    part["material"] = m["name"]
    _params(part, {"talla": r["size"], "ancho": b["width"], "grueso": b["thick"], "radio": "talla/(2*pi)"})
    if b["type"] == "half_round":                              # sin filo: un canto recto pequeño a cada lado
        # si el aro es más alto que medio ancho, el canto crece: si no, el lomo daría la vuelta
        _params(part, {"canto": "max(min(0.3, grueso/4), grueso-0.95*ancho/2)", "curva": "((grueso-canto)**2+(ancho/2)**2)/(2*(grueso-canto))"})
    elif b["type"] == "comfort":
        _params(part, {"lomo": "min(0.25*grueso, 0.15*ancho)", "curva": "(lomo**2+(ancho/2)**2)/(2*lomo)"})
    body = _band(part, b["type"])
    if not s:
        return part
    _params(part, {"piedra": s["w"], "tabla": f"{s['table']!r}*piedra", "corona": f"{s['crown']!r}*piedra", "culata": f"{s['pavilion']!r}*piedra",
                   "filetin": f"{s['girdle']!r}*piedra", "aire": st["air"]})
    (_prongs if st["type"] == "prongs" else _bezel)(part, st, body)
    _seat(part)
    _finger(part)
    return part


def _prongs(part: dict, st: dict, band: str) -> None:
    """La garra sube inclinada hasta el filetín, pasa por fuera de él y se dobla sobre la corona. `corte` = cuánto de su grosor se come el asiento;
    `cubre` = cuánta corona tapa. Dos aros de galería las unen. Es un cuerpo aparte hasta el final: se cambia de engaste sin rehacer el aro."""
    half = "((piedra-tabla)/2)"
    _params(part, {"garras": st["count"], "garra": st["prong"], "inclina": st["tilt"], "corte": st["cut"], "cubre": st["cover"], "galeria": "0.75*garra",
                   "giro": 180 / st["count"] if st["count"] == 4 else 0.0,
                   "base": "sqrt((radio+grueso)**2-(0.4*piedra)**2)",
                   "alto": "max(radio+aire+culata+filetin/2, radio+grueso+1.2*garra)",
                   "bisel": f"sqrt({half}**2+corona**2)",
                   "fuera": "garra*(0.5-corte)",               # del canto de la piedra al eje de la garra
                   "codo": f"fuera/(1+(sin(inclina)*corona-cos(inclina)*{half})/bisel)",
                   "codo_x": "piedra/2+codo*(sin(inclina)+corona/bisel)",
                   "codo_z": f"alto+filetin/2+codo*({half}/bisel-cos(inclina))",
                   "pie_x": "codo_x-(codo_z-base)/tan(inclina)",
                   "punta": "max(cubre*bisel-sqrt((0.475*garra)**2-fuera**2), 0.05*garra)"})
    v = D.values(part)
    head = _rail(part, "Galería de abajo", "pie_x", "base")
    do = [_capsule(part, "Garra", ("pie_x", "base"), ("codo_x", "codo_z"), "garra/2", ("cos(inclina)", "sin(inclina)"), ("sin(inclina)", "-cos(inclina)"), head)]
    if v["punta"] > 0.1 * v["garra"]:                          # más corta, queda dentro del codo
        do.append(_capsule(part, "Punta de la garra", ("codo_x", "codo_z"), (f"codo_x-punta*{half}/bisel", "codo_z+punta*corona/bisel"), "0.475*garra",
                           (f"-{half}/bisel", "corona/bisel"), ("corona/bisel", f"{half}/bisel"), head))
    D.add(part, "circular", of=do, axis="Z", count="garras", body=head, name="Todas las garras")
    if v["alto"] - v["base"] > 2.2 * v["garra"] + v["filetin"]:
        z = "(base+0.55*(alto-base))"
        _rail(part, "Galería de arriba", f"codo_x-(codo_z-{z})/tan(inclina)", z, head)
    if v["giro"]:
        D.add(part, "rotate", turns=[{"axis": "Z", "angle": "giro"}], about=[0, 0, 0], body=head, name="Orientar las garras")
    D.add(part, "combine", op="union", target=band, tools=[head], name="Unir el engaste")


def _bezel(part: dict, st: dict, band: str) -> None:
    """Una pared alrededor de la piedra que se cierra un poco sobre la corona (`apoyo`)."""
    _params(part, {"pared": st["wall"], "apoyo": st["lip"], "base": "sqrt((radio+grueso)**2-(piedra/2+pared)**2)-0.3",
                   "alto": "max(radio+aire+culata+filetin/2, radio+grueso+0.4)", "borde": "alto+filetin/2+apoyo*corona/((piedra-tabla)/2)+0.15"})
    dr = _Draw(part)
    dr.path([dr.pt("piedra/2-apoyo", "base"), dr.pt("piedra/2+pared", "base"), dr.pt("piedra/2+pared", "borde"), dr.pt("piedra/2-apoyo", "borde")])
    head = _revolve(part, "Chatón", "XZ", dr, "Y", op="new")
    D.add(part, "combine", op="union", target=band, tools=[head], name="Unir el engaste")


def _finger(part: dict) -> None:
    """Si el engaste asoma por dentro del aro, se quita: ahí va el dedo."""
    v = D.values(part)
    if v["base"] - (v["garra"] / 2 if "garra" in v else 0) >= v["radio"] - 1e-6:
        return
    dr = _Draw(part)
    dr.path([dr.pt("-ancho-piedra", "0"), dr.pt("ancho+piedra", "0"), dr.pt("ancho+piedra", "radio"), dr.pt("-ancho-piedra", "radio")])
    _revolve(part, "Hueco del dedo", "YZ", dr, "X", op="cut")


def title(ring: dict) -> str:
    r = clean(ring)
    what = {"none": "Alianza", "prongs": "Solitario", "bezel": "Solitario de chatón"}[r["setting"]["type"]]
    return f"{what} · talla {SZ.label(r['size'], 'es')}"


def document(ring: dict, name: str = "") -> dict:
    """Un documento de FORMS con el anillo dentro."""
    p = build(ring, name)
    return D.new_form(p["name"], p)


def stone_at(ring: dict) -> dict | None:
    """Dónde va la piedra en los ejes del anillo: {"stone", "z" = alto del centro del filetín}."""
    r = clean(ring)
    return None if not r["stone"] else {"stone": r["stone"], "z": D.values(build(r))["alto"]}
