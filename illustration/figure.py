"""El personaje vestido, por piezas (sin ventanas): cada una es un grupo de VECTOR con su nombre y su color.

`STYLES` = los estilos de dibujo: «plano» (Sencillo) y «comic» (`illustration.comic`, D-374). Mismas medidas, posturas, cara, manos y
aspecto: se puede pasar de uno a otro."""
from __future__ import annotations

import math
import re

import vector_geom as VG
import vector_model as VM
from illustration import anatomy as AN
from illustration import face as F
from illustration import hands as M
from illustration.ink import INK, alpha, at, box, group, limb, line, mix, oval, shape

DEFAULT_STYLE = "plano"
STYLES = {"plano": ("Sencillo", True), "comic": ("Cómic", True)}   # (nombre, se puede usar)

HAIR = {   # (detrás, delante), en cabezas
    "calvo": ("Calvo", "", "M-.41 .1C-.45 -.02 -.44 -.14 -.4 -.2C-.35 -.14 -.35 0 -.36 .1ZM.41 .1C.45 -.02 .44 -.14 .4 -.2C.35 -.14 .35 0 .36 .1Z"),
    "corto": ("Corto", "", "M-.41 .02C-.47 -.34 -.28 -.6 .02 -.59C.32 -.58 .47 -.32 .41 .03C.36 -.08 .33 -.17 .28 -.22C.1 -.14 -.14 -.16 -.27 -.25C-.33 -.16 -.37 -.08 -.41 .02Z"),
    "largo": ("Largo", "M-.44 -.1C-.52 -.72 .52 -.72 .44 -.1C.46 .25 .5 .5 .54 .72C.2 .84 -.2 .84 -.54 .72C-.5 .5 -.46 .25 -.44 -.1Z",
              "M-.42 .08C-.48 -.34 -.3 -.6 0 -.6C.3 -.6 .48 -.34 .42 .08C.36 -.1 .22 -.2 .08 -.33C-.02 -.18 -.32 -.12 -.42 .08Z"),
    "moño": ("Moño", "M-.17 -.68a.17 .17 0 1 0 .34 0a.17 .17 0 1 0 -.34 0Z",
             "M-.41 .04C-.47 -.34 -.28 -.58 0 -.58C.28 -.58 .47 -.34 .41 .04C.37 -.12 .28 -.24 .17 -.3C.03 -.24 -.17 -.24 -.29 -.21C-.35 -.14 -.39 -.06 -.41 .04Z"),
    "rizos": ("Rizos", "M-.42 .2C-.66 .16 -.66 -.14 -.52 -.2C-.62 -.44 -.4 -.6 -.27 -.55C-.2 -.76 .1 -.76 .15 -.62C.34 -.72 .54 -.5 .47 -.33C.66 -.2 .62 .12 .42 .2Z",
              "M-.4 -.02C-.44 -.2 -.36 -.36 -.24 -.36C-.2 -.5 0 -.52 .06 -.4C.18 -.5 .34 -.4 .32 -.26C.42 -.22 .44 -.1 .4 0C.3 -.14 .2 -.2 .1 -.2C-.06 -.14 -.2 -.18 -.26 -.18C-.34 -.14 -.38 -.08 -.4 -.02Z"),
    "melena": ("Melena", "M-.44 -.1C-.52 -.72 .52 -.72 .44 -.1C.5 .1 .52 .28 .46 .44C.2 .5 -.2 .5 -.46 .44C-.52 .28 -.5 .1 -.44 -.1Z",
               "M-.42 .1C-.48 -.34 -.3 -.6 0 -.6C.3 -.6 .48 -.34 .42 .1C.38 -.06 .34 -.14 .3 -.2C.1 -.14 -.1 -.14 -.3 -.2C-.34 -.14 -.38 -.06 -.42 .1Z"),
    "coleta": ("Coleta", "M.2 -.5C.5 -.76 .84 -.5 .76 -.1C.74 .16 .66 .3 .56 .42C.6 .1 .52 -.2 .2 -.3Z",
               "M-.41 .04C-.47 -.34 -.28 -.58 0 -.58C.28 -.58 .47 -.34 .41 .04C.37 -.12 .28 -.24 .17 -.3C.03 -.24 -.17 -.24 -.29 -.21C-.35 -.14 -.39 -.06 -.41 .04Z"),
}
WEAR = {"pantalon": "Pantalón", "corto": "Pantalón corto", "falda": "Falda"}
EXTRAS = {"sombrero": "Sombrero", "gorra": "Gorra", "gorro": "Gorro de cocina", "bruja": "Sombrero de pico", "casco": "Casco", "gafas": "Gafas",
          "antifaz": "Antifaz", "barba": "Barba", "bigote": "Bigote", "pajarita": "Pajarita", "fonendo": "Fonendoscopio", "bufanda": "Bufanda", "mochila": "Mochila", "tirantes": "Tirantes", "delantal": "Delantal",
          "puños": "Puños", "dorsal": "Dorsal", "capa": "Capa", "cola": "Cola", "guitarra": "Guitarra", "camara": "Cámara de fotos", "pecas": "Pecas"}
SHIRTS = {"camisa": "Camisa", "camiseta": "Camiseta", "deporte": "De deporte, sin mangas"}        # solo cambia en el cómic
KINDS = {"persona": "Persona", "robot": "Robot", "zorro": "Zorro"}
LOOK = {"kind": "persona", "skin": "#E8B48F", "hair": "corto", "hair_color": "#3A2A24", "top": "#4F6FA8", "sleeves": True,
        "bottom": "#39465E", "wear": "pantalon", "shoes": "#2B2F3E", "straw": "#C79A5B", "eye": "#5B3A1E",
        "shirt": "camisa", "with": [], "shades": {}, "ink": 1.0, "shade": 1.0}
COLOR_NAMES = {"skin": "Piel", "hair_color": "Pelo", "top": "Ropa", "bottom": "Pantalón", "shoes": "Zapatos", "straw": "Paja", "eye": "Ojos"}
COMIC_NAMES = {"straw": "Sombrero", "shoes": "Botas"}
RANGES = {"ink": (.5, 1.8), "shade": (0.0, 2.0)}         # grosor de la línea y cuánta sombra (cómic)


def clean_look(v: dict | None) -> dict:
    v = v if isinstance(v, dict) else {}
    out = {}
    for k, d in LOOK.items():
        x = v.get(k, d)
        if k == "with":
            x = [e for e in EXTRAS if e in (x if isinstance(x, (list, tuple)) else ())]
        elif k == "sleeves":
            x = bool(x)
        elif k == "shades":                                        # la sombra elegida a mano de un color
            x = {c: h.upper() for c, h in x.items() if c in COLOR_NAMES and isinstance(h, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", h)} if isinstance(x, dict) else {}
        elif k in RANGES:
            x = AN._num(x, *RANGES[k], d)
        elif isinstance(d, str) and d.startswith("#"):
            x = x.upper() if isinstance(x, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", x) else d
        else:
            x = x if x in {"kind": KINDS, "hair": HAIR, "wear": WEAR, "shirt": SHIRTS}[k] else d
        out[k] = x
    return out


def colors(look: dict, style: str = DEFAULT_STYLE) -> list[tuple[str, str, str]]:
    """[(clave, nombre, color)] de lo que lleva puesto."""
    w = clean_look(look)
    keys = ["skin", "hair_color", "top", "bottom", "shoes"] if w["kind"] == "persona" else ["hair_color", "top", "bottom", "shoes"] \
        if w["kind"] == "zorro" else ["top", "bottom", "shoes"]
    if "sombrero" in w["with"]:
        keys.append("straw")
    names = dict(COLOR_NAMES, bottom=WEAR[w["wear"]].split()[0])
    if style == "comic":
        keys.append("eye") if w["kind"] != "robot" else None
        names.update(COMIC_NAMES, top=SHIRTS[w["shirt"]].split()[0] if w["shirt"] != "deporte" else "Camiseta", shoes="Botas" if w["wear"] == "pantalon" else "Zapatos")
    return [(k, names[k], w[k]) for k in keys]


# ---------------------------------------------------------------- la cabeza, en cabezas
def head(char: dict, o: float) -> dict:
    """La cabeza entera con el centro en 0, 0. `o` = línea en cabezas."""
    w, f = clean_look(char["look"]), F.clean(char["face"])
    X, hair, skin = w["with"], w["hair_color"], w["skin"]
    lw, turn = o * 1.7, math.sin(math.radians(f["yaw"]))
    back, front = [], []
    if w["kind"] == "robot":
        face = robot_head(w, f, o)
    elif w["kind"] == "zorro":
        face = fox_head(w, f, o)
    else:
        _n, b, fr = HAIR[w["hair"]]
        if b:
            back.append(shape(b, hair, lw, "Pelo de detrás", m=at(-.05 * turn, 0)))
        ears = [] if w["hair"] == "largo" else [oval(k * .4 - .12 * turn, .06, .065, .1, skin, lw, "Oreja") for k in (-1, 1)
                                                if not (abs(turn) > .3 and (k > 0) == (turn > 0))]
        face = [group(ears, "Orejas") if ears else None, shape(F.HEAD, skin, lw, "Cara"), group(F.features(f, o), "Gesto")]
        if fr:
            front.append(shape(fr, hair, lw, "Pelo", m=at(.05 * turn, 0)))
    P = F.turned(f)
    if "barba" in X:
        front.append(shape(F._path(P, [("M", (-.37, .1)), ("C", (-.3, .24), (-.2, .2), (0, .19)), ("C", (.2, .2), (.3, .24), (.37, .1)),
                                       ("C", (.36, .42), (.2, .6), (0, .6)), ("C", (-.2, .6), (-.36, .42), (-.37, .1))]) + "Z" +
                           F._path(P, [("M", (-.1, .31)), ("Q", (0, .42), (.1, .31)), ("Q", (0, .29), (-.1, .31))]) + "Z",
                           hair, lw, "Barba", rule="evenodd"))
    if "bigote" in X:
        front.append(shape(F._path(P, [("M", (0, .2)), ("C", (.1, .14), (.2, .18), (.27, .29)), ("C", (.18, .31), (.08, .3), (0, .26)),
                                       ("C", (-.08, .3), (-.18, .31), (-.27, .29)), ("C", (-.2, .18), (-.1, .14), (0, .2))]) + "Z", hair, lw * .7, "Bigote"))
    if "antifaz" in X:                                             # debajo del gesto: los ojos quedan a la vista
        face.insert(-1, shape(F._path(P, [("M", (-.38, -.12)), ("C", (-.2, -.16), (-.1, -.1), (0, -.06)), ("C", (.1, -.1), (.2, -.16), (.38, -.12)),
                                          ("C", (.38, .14), (.2, .26), (0, .1)), ("C", (-.2, .26), (-.38, .14), (-.38, -.12))]) + "Z", "#D8304A", lw * .7, "Antifaz"))
    if "gafas" in X:
        g = []
        for k in (-1, 1):
            x, y = P(k * .165, .06)
            g.append(oval(x, y, .115 * F._squash(P, k * .165, .06), .115, alpha("#FFFFFF", .18), o * 1.3, "Cristal"))
        a, b = P(-.05, .05), P(.05, .05)
        front.append(group(g + [line([a, b], o * 1.3, INK, "Puente")], "Gafas"))
    hat = {"sombrero": [("M-.72 -.26Q0 -.5 .72 -.26Q0 -.08 -.72 -.26Z", w["straw"]),
                        ("M-.34 -.33C-.34 -.78 .34 -.78 .34 -.33Q0 -.24 -.34 -.33Z", w["straw"])],
           "gorro": [("M-.36 -.26L-.38 -.5C-.66 -.56 -.56 -.96 -.28 -.88C-.18 -1.08 .18 -1.08 .28 -.88C.56 -.96 .66 -.56 .38 -.5L.36 -.26Q0 -.18 -.36 -.26Z", "#FBFAF5")],
           "bruja": [("M-.74 -.24Q0 -.44 .74 -.24Q0 -.06 -.74 -.24Z", mix(w["top"], "#201040", .35)),
                     ("M-.36 -.3Q-.2 -.8 .22 -1.2Q.2 -.8 .36 -.3Q0 -.2 -.36 -.3Z", mix(w["top"], "#201040", .35))],
           "gorra": [("M-.4 -.18C-.44 -.66 .44 -.66 .4 -.18Q.62 -.16 .7 -.06Q.2 -.16 -.4 -.18Z", "#2F7BE0")],
           "casco": [("M-.44 -.18C-.48 -.74 .48 -.74 .44 -.18Q0 -.28 -.44 -.18Z", "#FFC42E"), ("M-.52 -.2Q0 -.34 .52 -.2Q.5 -.1 .44 -.12Q0 -.22 -.44 -.12Q-.5 -.1 -.52 -.2Z", "#FFC42E"),
                     ("M-.08 -.63H.08V-.28H-.08Z", "#F2A81C")]}
    for k, parts in hat.items():
        if k in X:
            front.append(group([shape(d, c, lw, EXTRAS[k]) for d, c in parts], EXTRAS[k]))
    return group(back + face + front, "Cabeza")


def robot_head(w: dict, f: dict, o: float) -> list:
    v, P = F.values(f), F.turned(f)
    eyes = []
    for k in (-1, 1):
        x, y = P(k * .15, 0)
        r = .065 * f["eyes"]
        eyes.append(oval(x, y, r, max(.014, r * min(1.3, v["open"])), "#6FE3FF", 0, "Ojo"))
    x, y = P(0, .32)
    mouth = (box(x - v["wide"], y - v["top"], 2 * v["wide"], v["top"] + v["jaw"], .03, "#15243B", o * 1.3, "Boca") if v["jaw"] > .03 else
             shape(f"M{x - .12} {y - v['curve'] * .3}Q{x} {y + v['curve'] * .8} {x + .12} {y - v['curve'] * .3}", None, o * 1.6, "Boca"))
    return [line([(0, -.5), (0, -.68)], o * 1.8, INK, "Antena"), oval(0, -.72, .06, .06, "#FF6B57", o * 1.5, "Luz"),
            box(-.44, -.5, .88, .94, .2, mix(w["top"], "#7F93B0", .3), o * 1.7, "Cabeza"),
            box(-.33, -.22, .66, .42, .13, "#15243B", 0, "Pantalla"), group(eyes, "Ojos"), mouth]


def fox_head(w: dict, f: dict, o: float) -> list:
    v, P, fur = F.values(f), F.turned(f), w["hair_color"]
    lw, eyes = o * 1.7, []
    for k in (-1, 1):
        if v["open"] < .3:
            q = v["lid"] * 1.5
            eyes.append(shape(F._path(P, [("M", (k * .19 - .07, -.04)), ("Q", (k * .19, -.04 - q), (k * .19 + .07, -.04))]), None, lw, "Ojo"))
        else:
            x, y = P(k * .19, -.04)
            eyes.append(oval(x, y, .05 * f["eyes"], .07 * f["eyes"] * v["open"], INK, 0, "Ojo"))
    x, y = P(0, .33)
    mouth = shape(f"M{x - v['wide']} {y + .07}Q{x} {y + .07 + v['jaw'] + max(.03, v['curve'])} {x + v['wide']} {y + .07}" + ("Z" if v["jaw"] > .03 else ""),
                  "#7A2434" if v["jaw"] > .03 else None, o * 1.2, "Boca") if v["jaw"] > .03 else None
    return [shape("M-.4 -.12L-.4 -.66L-.08 -.4ZM.4 -.12L.4 -.66L.08 -.4Z", mix(fur, "#A04010", .25), lw, "Orejas"),
            shape("M-.46 -.06C-.42 -.44 -.2 -.5 0 -.5C.2 -.5 .42 -.44 .46 -.06C.4 .14 .22 .3 0 .48C-.22 .3 -.4 .14 -.46 -.06Z", fur, lw, "Cara"),
            shape("M-.44 0C-.24 -.02 -.1 .06 0 .2C.1 .06 .24 -.02 .44 0C.38 .16 .2 .3 0 .46C-.2 .3 -.38 .16 -.44 0Z", "#FFF3E4", 0, "Hocico"),
            group(eyes, "Ojos"), mouth, oval(x, y, .075, .055, INK, 0, "Nariz")]


# ---------------------------------------------------------------- el cuerpo, en px
def flat(char: dict, J: dict, o: float) -> list[dict]:
    """Las piezas del personaje en su postura, de detrás a delante."""
    u, k = J["u"], J["k"]
    w = clean_look(char["look"])
    X, kind, skin, top, bot, shoes = w["with"], w["kind"], w["skin"], w["top"], w["bottom"], w["shoes"]
    lw, aw, tw = o * 1.7, (.27 + .05 * (1 - k)) * u, (.36 + .04 * (1 - k)) * u
    S, H, E, W, K, A, nk, hip = (J[x] for x in ("S", "H", "E", "W", "K", "A", "neck", "hip"))
    out = []
    if "capa" in X:
        a, b = A
        out.append(shape(f"M{S[0][0]} {S[0][1]}C{S[0][0] - .8 * u} {nk[1] + 2 * u} {a[0] - u} {a[1] - 1.2 * u} {a[0] - .85 * u} "
                         f"{a[1] - .3 * u}Q{nk[0]} {a[1] + .1 * u} {b[0] + .85 * u} {b[1] - .3 * u}C{b[0] + u} {b[1] - 1.2 * u} "
                         f"{S[1][0] + .8 * u} {nk[1] + 2 * u} {S[1][0]} {S[1][1]}Z", mix(top, "#101020", .35), lw, "Capa"))
    if "cola" in X:
        x, y = H[1]
        out.append(shape(f"M{x} {y}q{1.5 * u} {.1 * u} {1.35 * u} {-1.5 * u}q{.75 * u} {1.6 * u} {-.5 * u} {2.1 * u}"
                         f"q{-.6 * u} {.2 * u} {-.95 * u} {-.2 * u}Z", w["hair_color"], lw, "Cola"))
    if "mochila" in X:
        out.append(VM.rect(-.95 * u, -.05 * u, 1.9 * u, min(1.9 * u, J["T"] + .15 * u), .4 * u, box(0, 0, 1, 1, 0, "#A5672F", lw)["style"], "Mochila"))
        out[-1]["transform"] = at(*nk, char["pose"]["ln"])

    def leg(i):
        d = 1 if (J["side"] or (1 if A[i][0] >= hip[0] else -1)) > 0 else -1
        ax, ay = A[i]
        turn = -char["pose"]["sh"][i]
        if abs(turn) > 40:                                         # el pie en el aire sigue a la pierna, con la punta hacia abajo
            d = 1 if turn > 0 else -1
        shoe = shape(f"M{ax - d * .2 * u} {ay - .16 * u}q{d * .02 * u} {.32 * u} 0 {.32 * u}h{d * .62 * u}q{d * .02 * u} {-.24 * u} "
                     f"{-d * .24 * u} {-.32 * u}Z", shoes, lw, "Zapato")
        if abs(turn) > 40:
            shoe["transform"] = VG.mul(at(ax, ay, turn), at(-ax, -ay))
        P = [H[i], K[i], A[i]]
        if w["wear"] == "pantalon":
            body = limb(P, tw, bot, o, "Pantalón")
        else:
            body = limb(P, tw * .72, skin if kind == "persona" else mix(bot, "#FFFFFF", .15), o, "Pierna")
            if w["wear"] == "corto":
                kx, ky = K[i]
                body += limb([H[i], (H[i][0] + (kx - H[i][0]) * .72, H[i][1] + (ky - H[i][1]) * .72)], tw, bot, o, "Pantalón corto")
        return group([shoe] + body, f"Pierna {AN.SIDES[i]}")
    out += [leg(0), leg(1)]

    def hand(i):
        h = char["hands"][i]
        a = math.atan2(W[i][1] - E[i][1], W[i][0] - E[i][0])
        x, y = W[i]
        paw = mix(top, "#5A6880", .5) if kind == "robot" else skin
        if h["shape"]:                                             # la elegida, girada con el antebrazo
            up = math.degrees(a) + 90
            k_ = .62 * u * h["size"]
            flip = (i == 1) != (math.sin(a) < -.25)                # el pulgar, hacia el cuerpo
            return group(M.draw(h["shape"], paw, o / k_), "Mano", at(x, y, up + h["turn"], k_, flip != h["flip"]))
        if kind == "robot":
            c = math.cos(a) * .12 * u, math.sin(a) * .12 * u
            return oval(x + c[0], y + c[1], .2 * u * h["size"], .2 * u * h["size"], paw, lw, "Mano")
        s = u * h["size"]
        pa, fa = a + (1.1 if i == 0 else -1.1) * (-1 if h["flip"] else 1), a + math.radians(h["turn"])
        th = [(x, y), (x + math.cos(pa) * .24 * s, y + math.sin(pa) * .24 * s)]
        fi = [(x, y), (x + math.cos(fa) * .30 * s, y + math.sin(fa) * .30 * s)]
        return group([line(th, .1 * s + 2 * o, INK, "Línea"), line(fi, .22 * s + 2 * o, INK, "Línea"), line(th, .1 * s, paw, "Pulgar"),
                      line(fi, .22 * s, paw, "Mano")], "Mano")

    def arm(i):
        a, e, q = S[i], E[i], W[i]
        a = (a[0] + (nk[0] - a[0]) * .16, a[1] + (nk[1] - a[1]) * .16 + .13 * u)
        s = [hand(i)]
        if w["sleeves"]:
            s += limb([a, e, q], aw, top, o, "Manga")
            if "puños" in X:
                s += limb([(e[0] + (q[0] - e[0]) * .93, e[1] + (q[1] - e[1]) * .93), q], aw * .98, mix(top, "#000000", .22), o * .6, "Puño")
        else:
            s += limb([a, e, q], aw * .78, skin if kind == "persona" else top, o, "Brazo")
            s += limb([a, (a[0] + (e[0] - a[0]) * .52, a[1] + (e[1] - a[1]) * .52)], aw * 1.12, top, o, "Manga corta")
        return group(s, f"Brazo {AN.SIDES[i]}")
    behind = [q[1] < nk[1] or abs(q[0] - nk[0]) > .9 * u for q in W]
    out += [arm(i) for i in (0, 1) if behind[i]]
    if w["wear"] == "falda":
        yk = (K[0][1] + K[1][1]) / 2
        sp = max(abs(K[i][0] - hip[0]) for i in (0, 1)) + .42 * u
        out.append(shape(f"M{H[0][0] - .1 * u} {H[0][1] - .3 * u}L{hip[0] - sp} {yk - .1 * u}Q{hip[0]} {yk + .18 * u} {hip[0] + sp} "
                         f"{yk - .1 * u}L{H[1][0] + .1 * u} {H[1][1] - .3 * u}Z", bot, lw, "Falda"))
    C = J["C"]
    neck = limb([nk, (nk[0] * .55 + C[0] * .45, nk[1] * .55 + C[1] * .45)], .30 * u,
                mix(skin, "#7A3E2A", .22) if kind == "persona" else mix(bot, "#202020", .15), o, "Cuello")
    out.append(group(neck, "Cuello"))
    out.append(shape(f"M{nk[0] - .16 * u} {nk[1] - .06 * u}Q{S[0][0] + .05 * u} {S[0][1] - .06 * u} {S[0][0] - .02 * u} {S[0][1] + .2 * u}"
                     f"Q{(S[0][0] + H[0][0]) / 2 + .16 * u} {S[0][1] * .4 + H[0][1] * .6} {H[0][0] - .2 * u} {H[0][1] + .14 * u}"
                     f"Q{hip[0]} {hip[1] + .24 * u} {H[1][0] + .2 * u} {H[1][1] + .14 * u}"
                     f"Q{(S[1][0] + H[1][0]) / 2 - .16 * u} {S[1][1] * .4 + H[1][1] * .6} {S[1][0] + .02 * u} {S[1][1] + .2 * u}"
                     f"Q{S[1][0] - .05 * u} {S[1][1] - .06 * u} {nk[0] + .16 * u} {nk[1] - .06 * u}"
                     f"Q{nk[0]} {nk[1] + .14 * u} {nk[0] - .16 * u} {nk[1] - .06 * u}Z", top, lw, "Ropa"))
    out += _over(char, J, w, o)
    out += [arm(i) for i in (0, 1) if not behind[i]]
    h = head(char, o / u)
    h["transform"] = at(*C, J["tilt"], u)
    return out + [h]


def _over(char: dict, J: dict, w: dict, o: float) -> list[dict]:
    """Lo que va por encima de la ropa: sigue la inclinación del tronco."""
    u, nk, hip, X, lw = J["u"], J["neck"], J["hip"], w["with"], o * 1.7
    T = math.dist(nk, hip)
    m = at(*nk, char["pose"]["ln"])                                # el cuello en 0, 0 y la cadera en 0, T
    s = []
    if "delantal" in X:
        s.append(shape(f"M{-.36 * u} {.55 * u}H{.36 * u}L{.62 * u} {T - .3 * u}L{.66 * u} {T + 1.1 * u}Q0 {T + 1.3 * u} {-.66 * u} "
                       f"{T + 1.1 * u}L{-.62 * u} {T - .3 * u}Z", "#F6F1E6", lw, "Delantal", m=m))
    if "tirantes" in X:
        s.append(group([line([(z * .42 * u, .06 * u), (z * .4 * u, T)], .11 * u, "#7B3B2A", "Tirante") for z in (-1, 1)], "Tirantes", m))
    if "mochila" in X:
        s.append(group([line([(z * .55 * u, .06 * u), (z * .5 * u, min(1.2 * u, T))], .15 * u, "#7A4A20", "Correa") for z in (-1, 1)], "Correas", m))
    if "pajarita" in X:
        s.append(shape(f"M0 {.12 * u}L{-.24 * u} {0 * u}V{.26 * u}ZM0 {.12 * u}L{.24 * u} {0 * u}V{.26 * u}Z", "#C62E4B", lw * .8, "Pajarita", m=m))
    if "fonendo" in X:
        s.append(group([shape(f"M{-.2 * u} {0 * u}Q{-.32 * u} {.6 * u} 0 {.7 * u}Q{.32 * u} {.6 * u} {.2 * u} {0 * u}M0 {.7 * u}V{.95 * u}", None, .07 * u, "Tubo"),
                        oval(0, 1.0 * u, .1 * u, .1 * u, "#C9D2DE", lw * .7, "Campana")], "Fonendoscopio", m))
    if "dorsal" in X:
        n = VM.text("7", 0, T * .5 + .28 * u, VM.style(fill="#FFFFFF"), "Dorsal", size=.8 * u, weight=800, align="center")
        n["transform"] = m
        s.append(n)
    if w["kind"] == "robot":
        s.append(group([box(-.42 * u, .3 * u, .84 * u, .5 * u, .1 * u, "#15243B", o * 1.3, "Panel"),
                        oval(-.18 * u, .55 * u, .1 * u, .1 * u, "#FFC44D", 0, "Luz"), oval(.16 * u, .55 * u, .1 * u, .1 * u, "#3DD68C", 0, "Luz")], "Panel", m))
    if "camara" in X:
        y = min(.95 * u, T * .62)
        s.append(group([line([(-.24 * u, 0), (-.32 * u, y)], .07 * u, "#3A3F4E", "Correa"), line([(.24 * u, 0), (.32 * u, y)], .07 * u, "#3A3F4E", "Correa"),
                        box(-.16 * u, y - .4 * u, .32 * u, .2 * u, .05 * u, "#3A3F4E", lw, "Visor"), box(-.46 * u, y - .3 * u, .92 * u, .58 * u, .1 * u, "#4A5062", lw, "Cuerpo"),
                        oval(0, y, .2 * u, .2 * u, "#3C6FA8", o * 2.4, "Objetivo")], "Cámara", m))
    if "bufanda" in X:
        s.append(group(limb([(.2 * u, 0), (.34 * u, .95 * u)], .22 * u, "#D8453B", o, "Punta") +
                       limb([(-.3 * u, -.02 * u), (.3 * u, -.02 * u)], .26 * u, "#D8453B", o, "Vuelta"), "Bufanda", m))
    if "guitarra" in X:
        g = limb([(.4 * u, 0), (2.15 * u, 0)], .15 * u, "#5B3520", o, "Mástil")
        g.append(shape(f"M{-.85 * u} 0C{-.85 * u} {-.6 * u} {-.2 * u} {-.62 * u} 0 {-.36 * u}C{.2 * u} {-.5 * u} {.66 * u} {-.4 * u} {.62 * u} 0"
                       f"C{.66 * u} {.4 * u} {.2 * u} {.5 * u} 0 {.36 * u}C{-.2 * u} {.62 * u} {-.85 * u} {.6 * u} {-.85 * u} 0Z", "#D88B3A", lw, "Caja"))
        g += [oval(.08 * u, 0, .17 * u, .17 * u, "#3A2016", 0, "Boca"), box(2.1 * u, -.15 * u, .36 * u, .3 * u, .06 * u, "#5B3520", o * 1.4, "Clavijero")]
        s.append(group(g, "Guitarra", at(hip[0] - .15 * u, hip[1] - .55 * u, -24)))
    return s


# ---------------------------------------------------------------- entrada
def ink_width(h: float) -> float:
    return max(1.1, h / 190)


def pieces(c: dict, J: dict, o: float) -> list[dict]:
    if c["style"] == "comic":
        from illustration import comic
        return comic.draw(c, clean_look(c["look"]), J, o * .82)
    return flat(c, J, o)


def draw(char: dict, h: float = 1000.0, cx: float = 0.0, base: float = 0.0, name: str = "") -> dict:
    """El personaje entero en un grupo, de `h` px de alto y con los pies en (cx, base)."""
    c = AN.clean_character(char)
    J = AN.skeleton(c["body"], c["pose"], h, cx, base)
    return group(pieces(c, J, ink_width(h)), name or c["name"])


def draw_head(char: dict, size: float, cx: float, cy: float) -> dict:
    """Solo la cabeza, con `size` px de alto de cabeza."""
    c = AN.clean_character(char)
    if c["style"] == "comic":
        from illustration import comic
        h = group(comic.head(c, clean_look(c["look"]), .016), "Cabeza")
    else:
        h = head(c, .018)
    h["transform"] = at(cx, cy, 0, size)
    return h
