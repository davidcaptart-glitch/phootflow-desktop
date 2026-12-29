"""Piezas de muestra hechas en FORMS, inventadas por nosotros: una rueda deportiva, un encapsulado de cerámica y oro, una transmisión por correa, un
instrumento de latón y una válvula. Sirven para enseñar RENDER (`tools/renders_muestra.py`) sin usar nada de nadie.

    python tools/piezas_muestra.py <carpeta de datos>      # las guarda como piezas de FORMS, para abrirlas con el programa

Cada una es un documento con un cuerpo por material. El eje de lo que gira es Z."""
from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forms import doc as D  # noqa: E402
from sketch2d import model as M  # noqa: E402
from sketch2d.spline import spline_through  # noqa: E402

TAU = 2 * math.pi


# ------------------------------------------------------------------ dibujar
def poly(sk: dict, pts: list) -> None:
    ids = [M.add_point(sk, *p) for p in pts]
    for a, b in zip(ids, ids[1:] + ids[:1]):
        M.add_line(sk, a, b)


def rounded(sk: dict, pts: list, r) -> None:
    """Un contorno con las esquinas redondeadas a `r` (uno, o uno por esquina)."""
    n, ends = len(pts), []
    for i in range(n):
        p, a, b = pts[i], pts[i - 1], pts[(i + 1) % n]
        u, v = [math.atan2(q[1] - p[1], q[0] - p[0]) for q in (a, b)]
        half = abs((v - u + math.pi) % TAU - math.pi) / 2
        k = (r[i] if isinstance(r, (list, tuple)) else r)
        d = min(k / math.tan(half), .49 * math.dist(p, a), .49 * math.dist(p, b))
        k = d * math.tan(half)
        mid = math.atan2(math.sin(u) + math.sin(v), math.cos(u) + math.cos(v))
        c = (p[0] + math.cos(mid) * k / math.sin(half), p[1] + math.sin(mid) * k / math.sin(half))
        s, e = (p[0] + math.cos(u) * d, p[1] + math.sin(u) * d), (p[0] + math.cos(v) * d, p[1] + math.sin(v) * d)
        ccw = (s[0] - c[0]) * (e[1] - c[1]) - (s[1] - c[1]) * (e[0] - c[0]) > 0
        ends.append((M.add_point(sk, *s), M.add_point(sk, *e), M.add_point(sk, *c), ccw))
    for i, (s, e, c, ccw) in enumerate(ends):
        M.add_arc(sk, c, s, e, ccw)
        M.add_line(sk, e, ends[(i + 1) % n][0])


def smooth(sk: dict, *parts) -> None:
    """Un contorno cerrado de tramos: cada uno, sus puntos. Con más de dos es una curva suave que pasa por todos; con dos, una recta."""
    for i, p in enumerate(parts):
        a, b = p[0], parts[(i + 1) % len(parts)][0]
        if len(p) == 2:
            M.add_line(sk, a, b)
        else:
            q = spline_through(p)
            M.add_bspline(sk, [a, *map(tuple, q["poles"][1:-1]), b], q["degree"], q["knots"])


def circles(sk: dict, items) -> None:
    for x, y, r in items:
        M.add_circle(sk, M.add_point(sk, x, y), r)


def ring(n: int, r: float, k: float, first: float = 0.0) -> list:
    return [(r * math.cos(first + TAU * i / n), r * math.sin(first + TAU * i / n), k) for i in range(n)]


def turned(pts: list, a: float) -> list:
    c, s = math.cos(a), math.sin(a)
    return [(c * x - s * y, s * x + c * y) for x, y in pts]


def loops(sk: dict, regs: list, at=lambda x, y: (x, y)) -> None:
    """Letras o dibujos (`relief_art.regions`) como contornos del croquis."""
    for reg in regs:
        for lp in (reg["outer"], *reg["holes"]):
            ends = [at(*s[0]) for s in lp]
            for i, s in enumerate(lp):
                a, b = ends[i], ends[(i + 1) % len(ends)]
                if len(s) == 2:
                    M.add_line(sk, a, b)
                else:
                    M.add_bspline(sk, [a, at(*s[1]), at(*s[2]), b])


# ------------------------------------------------------------------ hacer cuerpos
class Part:
    def __init__(self, name: str):
        self.doc = D.new_form(name)
        self.p = D.first(self.doc)

    def name(self, fid: str, name: str, material: str = "") -> str:
        D.get(self.p, fid)["name"] = name
        if material:
            self.p.setdefault("materials", {})[fid] = material
        return fid

    def up(self, draw, z: float, h: float, op: str = "new", body: str = "") -> str:
        """Empujar: el dibujo en horizontal, a la altura `z`."""
        sk = M.new_sketch()
        draw(sk)
        s = D.add(self.p, "sketch", plane="XY", sketch=sk, offset=z)
        return D.add(self.p, "extrude", sketch=s, op=op, distance=h, **({"body": body} if body else {}))

    def spin(self, draw, op: str = "new", body: str = "") -> str:
        """Revolución alrededor de Z: el dibujo en (radio, altura)."""
        sk = M.new_sketch()
        draw(sk)
        s = D.add(self.p, "sketch", plane="XZ", sketch=sk)
        return D.add(self.p, "revolve", sketch=s, axis="Y", op=op, **({"body": body} if body else {}))

    def side(self, draw, plane: str, at: float, h: float, op: str = "new", body: str = "") -> str:
        sk = M.new_sketch()
        draw(sk)
        s = D.add(self.p, "sketch", plane=plane, sketch=sk, offset=at)
        return D.add(self.p, "extrude", sketch=s, op=op, distance=h, **({"body": body} if body else {}))


def word(text: str, size: float, font: str = "Bahnschrift", weight: int = 700, gap: float = 0.0) -> list:
    import relief_art as RA
    return RA.regions(RA.text(text, size, font, weight, gap=gap))


def bent(r: float, a: float, top: bool = True):
    """Un texto recto puesto en círculo: a radio `r`, centrado en el ángulo `a`."""
    def at(x, y):
        k, t = (r + y, a - x / r) if top else (r - y, a + x / r)
        return k * math.cos(t), k * math.sin(t)
    return at


# ------------------------------------------------------------------ las piezas
def wheel() -> dict:
    """La rueda: cubierta con dibujo y letras, llanta de cinco radios, cinco luces, tapa, tornillos y disco de freno. En mm."""
    w = Part("Rueda deportiva")
    out = [(219, 96), (236, 108), (262, 113), (292, 110), (311, 98), (321, 80), (325, 45), (326, 0), (325, -45), (321, -80), (311, -98), (292, -110), (262, -113), (236, -108), (219, -96)]
    inn = [(219, -84), (236, -94), (262, -99), (290, -94), (304, -76), (308, -40), (308, 40), (304, 76), (290, 94), (262, 99), (236, 94), (219, 84)]
    tyre = w.name(w.spin(lambda s: smooth(s, out, [out[-1], inn[0]], inn, [inn[-1], out[0]])), "Cubierta")
    for z in (-54, -18, 18, 54):                                       # los canales
        w.spin(lambda s, z=z: poly(s, [(316.5, z - 3.4), (333, z - 4.6), (333, z + 4.6), (316.5, z + 3.4)]), "cut", tyre)
    cuts = []                                                          # los tacos: cortes inclinados, a los dos lados
    for side in (1, -1):
        shape = [(-3 * side, 58 * side), (9 * side, 116 * side), (14 * side, 116 * side), (2 * side, 58 * side)]
        cuts.append(w.side(lambda s, shape=shape: poly(s, shape), "YZ", 312, 24, "cut", tyre))
        mid = [(-10, 22 * side), (4, 50 * side), (7.4, 50 * side), (-6.6, 22 * side)]
        cuts.append(w.side(lambda s, mid=mid: poly(s, mid), "YZ", 319, 14, "cut", tyre))
    D.add(w.p, "circular", of=cuts, axis="Z", count=54, angle=360, body=tyre)
    big = word("PHOOTFLOW SPORT", 25, gap=60)
    small = word("225/45 R17", 17, gap=60)

    def letters(sk):
        loops(sk, big, bent(262, math.pi / 2))
        loops(sk, small, bent(262, -math.pi / 2, False))
    w.name(w.up(letters, 104, 11.2), "Letras")
    barrel = [(222, 104), (236, 104), (236, 98), (219, 94), (216, 84), (208, 62), (200, 20), (200, -52), (214, -84), (219, -94), (236, -98), (236, -104), (214, -104),
              (206, -86), (192, -54), (192, 18), (200, 62), (206, 88)]
    rim = w.name(w.spin(lambda s: poly(s, barrel)), "Llanta")
    face = [(24, 34), (24, 66), (62, 66), (74, 72), (150, 86), (203, 96), (207, 90), (203, 74), (150, 58), (74, 38)]
    w.spin(lambda s: poly(s, face), "add", rim)

    def windows(sk):
        for i in range(5):
            a = TAU * i / 5 + math.pi / 2 + TAU / 10
            t = [(r * math.cos(b), r * math.sin(b)) for r, b in ((88, -.30), (187, -.42), (193, -.21), (195, 0), (193, .21), (187, .42), (88, .30))]
            rounded(sk, turned(t, a), [12, 16, 1, 1, 1, 16, 12])
    w.up(windows, 20, 100, "cut", rim)

    def slots(sk):                                                     # una acanaladura en cada radio
        for i in range(5):
            a = TAU * i / 5 + math.pi / 2
            rounded(sk, turned([(96, -4), (182, -11), (182, 11), (96, 4)], a), [3, 6, 6, 3])
    w.up(slots, 62, 60, "cut", rim)

    def blades(sk):
        for i in range(5):
            a = TAU * i / 5 + math.pi / 2
            rounded(sk, turned([(97, -3.4), (181, -10.4), (181, 10.4), (97, 3.4)], a), [3, 5.6, 5.6, 3])
    w.up(lambda s: circles(s, ring(5, 46, 8.5, math.pi / 2)), 50, 60, "cut", rim)
    w.name(w.up(blades, 61.5, 4), "Luces")

    def dashes(sk):                                                    # el aro de trazos, junto al borde
        for i in range(40):
            if i % 8 < 6:
                a = TAU * i / 40
                poly(sk, [(r * math.cos(b), r * math.sin(b)) for r, b in ((211, a), (211, a + .1), (214.5, a + .1), (214.5, a))])
    w.name(w.up(dashes, 86, 15.5), "Aro de trazos")
    cap = w.name(w.spin(lambda s: poly(s, [(0, 58), (23.6, 58), (23.6, 68), (21, 71), (0, 72)])), "Tapa")
    w.up(lambda s: loops(s, word("PF", 15)), 71.2, 3, "cut", cap)
    nuts = w.up(lambda s: [rounded(s, [(x + 7.4 * math.cos(TAU * k / 6), y + 7.4 * math.sin(TAU * k / 6)) for k in range(6)], .8) for x, y, _ in ring(5, 46, 1, math.pi / 2)], 38, 24)
    w.name(nuts, "Tornillos")
    disc = w.name(w.spin(lambda s: poly(s, [(62, -8), (158, -8), (158, 14), (62, 14)])), "Disco de freno")
    holes = [c for k, r in enumerate((86, 108, 130)) for c in ring(18, r, 4, k * TAU / 54)]
    w.up(lambda s: circles(s, holes), -20, 60, "cut", disc)
    return w.doc


def package() -> dict:
    """Un encapsulado de potencia: base dorada, cerámica blanca con el rótulo grabado y sus patas. En mm."""
    w = Part("Encapsulado PF-250")
    base = w.name(w.up(lambda s: rounded(s, [(-24, -6.4), (24, -6.4), (24, 6.4), (-24, 6.4)], .5), 0, 3.2), "Base")
    w.up(lambda s: circles(s, [(-18.4, 0, 2.1), (18.4, 0, 2.1)]), -1, 8, "cut", base)
    top = w.name(w.up(lambda s: rounded(s, [(-6.4, -6.2), (6.4, -6.2), (6.4, 6.2), (-6.4, 6.2)], .35), 3.2, 5.2), "Cerámica")
    w.up(lambda s: loops(s, word("PF-250", 2.1), lambda x, y: (x, y + 1.5)), 8.28, 1, "cut", top)
    w.up(lambda s: loops(s, word("50 Ω", 2.1), lambda x, y: (x, y - 1.9)), 8.28, 1, "cut", top)
    ink = w.up(lambda s: (loops(s, word("PF-250", 2.1), lambda x, y: (x, y + 1.5)), loops(s, word("50 Ω", 2.1), lambda x, y: (x, y - 1.9))), 8.2, .09)
    w.name(ink, "Rótulo")
    w.name(w.up(lambda s: (poly(s, [(-1.6, 6.0), (1.6, 6.0), (1.6, 17), (-1.6, 17)]), poly(s, [(-1.6, -6.0), (-1.6, -17), (1.6, -17), (1.6, -6.0)])), 4.6, .22), "Patas")
    return w.doc


def drive() -> dict:
    """Una transmisión por correa: soporte, alojamiento, eje, dos rodamientos, dos poleas, chavetas y tornillos. El eje, en Z. En mm."""
    w = Part("Transmisión por correa")
    foot = w.name(w.up(lambda s: poly(s, [(-62, -112), (62, -112), (62, -98), (40, -94), (40, 0), (-40, 0), (-40, -94), (-62, -98)]), 0, 18), "Soporte")
    w.up(lambda s: circles(s, [(0, 0, 56)]), 0, 18, "add", foot)
    w.up(lambda s: poly(s, [(-62, -112), (62, -112), (62, -98), (-62, -98)]), -34, 86, "add", foot)
    w.side(lambda s: poly(s, [(-99, 17), (-99, 50), (-60, 17)]), "YZ", -6, 12, "add", foot)           # el nervio
    w.up(lambda s: circles(s, [(0, 0, 31)]), -10, 60, "cut", foot)
    bolts = ring(6, 45, 4.5, TAU / 12)
    w.up(lambda s: circles(s, bolts), -10, 60, "cut", foot)
    w.side(lambda s: circles(s, [(x, z, 5.5) for x in (-50, 50) for z in (-20, 38)]), "XZ", 90, 40, "cut", foot)
    house = w.name(w.spin(lambda s: poly(s, [(24, -14), (31, -14), (31, 18), (56, 18), (56, 30), (38, 34), (38, 74), (24, 74)])), "Alojamiento")
    w.spin(lambda s: poly(s, [(20, -10), (26, -10), (26, 3), (20, 3)]), "cut", house)
    w.spin(lambda s: poly(s, [(20, 57), (26, 57), (26, 70), (20, 70)]), "cut", house)
    w.up(lambda s: circles(s, bolts), 0, 60, "cut", house)
    shaft = w.name(w.spin(lambda s: poly(s, [(0, -66), (11, -66), (12, -65), (12, -16), (15, -16), (15, 76), (12, 76), (12, 141), (11, 142), (0, 142)])), "Eje")
    for z in (-60, 86):
        w.side(lambda s, z=z: poly(s, [(-4, z), (4, z), (4, z + 34), (-4, z + 34)]), "YZ", 8, 12, "cut", shaft)

    def pulley(r, z, n, hub):                                          # canales en V de 14 mm de paso
        prof = [(12, z), (hub, z), (hub, z + 6), (r - 22, z + 9), (r - 22, z)] if hub else [(12, z)]
        prof.append((r - 1, z))
        for k in range(n):
            c = z + 7 + 14 * k + 1
            prof += [(r, c - 5.4), (r - 12, c - 2.6), (r - 12, c + 2.6), (r, c + 5.4)]
        top = z + 14 * n + 2
        prof += [(r - 1, top), (r - 22, top), (r - 22, top - 9), (hub, top - 6), (hub, top), (12, top)] if hub else [(r - 1, top), (12, top)]
        return prof
    big = w.name(w.spin(lambda s: poly(s, pulley(92, -62, 3, 26))), "Polea grande")
    w.up(lambda s: circles(s, ring(6, 48, 11)), -80, 80, "cut", big)
    small = w.name(w.spin(lambda s: poly(s, pulley(44, 82, 4, 0))), "Polea pequeña")
    for body, z in ((big, -60), (small, 86)):
        w.side(lambda s, z=z: poly(s, [(-4, z - 10), (4, z - 10), (4, z + 60), (-4, z + 60)]), "YZ", 8, 7.4, "cut", body)
    w.name(w.side(lambda s: [poly(s, [(-4, z), (4, z), (4, z + 34), (-4, z + 34)]) for z in (-60, 86)], "YZ", 8, 7.4), "Chavetas")
    for k, z in enumerate((-10, 57)):
        w.name(w.spin(lambda s, z=z: (poly(s, [(15, z + .4), (18, z + .4), (18, z + 12.6), (15, z + 12.6)]), poly(s, [(23, z + .4), (26, z + .4), (26, z + 12.6), (23, z + 12.6)]))), f"Rodamiento {k + 1}")
    w.name(w.up(lambda s: circles(s, bolts), -8, 44.5), "Tornillos")
    heads = [[(x + 7.6 * math.cos(TAU * k / 6), y + 7.6 * math.sin(TAU * k / 6)) for k in range(6)] for x, y, _ in bolts]
    w.name(w.up(lambda s: [poly(s, h) for h in heads], 30, 6), "Cabezas")
    w.name(w.up(lambda s: [poly(s, h) for h in heads], -6.5, 6.4), "Tuercas")
    w.name(w.spin(lambda s: poly(s, [(0, 142.2), (17, 142.2), (17, 146), (6, 146), (6, 151), (0, 151)])), "Arandela y tornillo")
    w.name(w.spin(lambda s: poly(s, [(38.2, 75), (52, 75), (52, 157), (0, 157), (0, 154.5), (49.5, 154.5), (49.5, 77.5), (38.2, 77.5)])), "Tapa")
    return w.doc


def gauge() -> dict:
    """Un instrumento de latón, cobre y acero: plato, cápsula ondulada, columnas, brazo y un tubo de cobre enrollado. En mm."""
    w = Part("Cápsula barométrica")
    plate = w.name(w.spin(lambda s: poly(s, [(0, 0), (79, 0), (80, 1), (80, 4), (79, 5), (0, 5)])), "Plato")
    w.up(lambda s: circles(s, ring(12, 74, 1.8, TAU / 24)), -2, 12, "cut", plate)
    waves = [(r, 19 + 1.9 * math.cos((r - 6) / 38 * TAU * 4)) for r in [6 + 38 * i / 48 for i in range(49)]]
    low = [(r, 10.4 - 1.9 * math.cos((r - 6) / 38 * TAU * 4)) for r, _ in reversed(waves)]
    w.name(w.spin(lambda s: smooth(s, [(0, 21), (6, 20.9)], waves, [waves[-1], (47, 17)], [(47, 17), (47, 12.4)], [(47, 12.4), low[0]], low, [low[-1], (0, 8.5)], [(0, 8.5), (0, 21)])), "Cápsula")
    w.name(w.spin(lambda s: poly(s, [(0, 5), (14, 5), (14, 7), (8, 8.4), (0, 8.4)])), "Apoyo")
    posts = [(62 * math.cos(a), 62 * math.sin(a)) for a in (math.radians(100), math.radians(218), math.radians(322))]
    w.name(w.up(lambda s: circles(s, [(x, y, 4) for x, y in posts]), 5, 57), "Columnas")
    w.name(w.up(lambda s: circles(s, [(x, y, 6) for x, y in posts]), 62.05, 5), "Tuercas moleteadas")
    a, b = posts[1], posts[2]
    bar = w.name(w.up(lambda s: rounded(s, [(a[0] - 7, a[1] - 5), (b[0] + 7, b[1] - 5), (b[0] + 7, b[1] + 5), (a[0] - 7, a[1] + 5)], 4.9), 48, 4), "Puente")
    w.up(lambda s: circles(s, [(x, y, 4.05) for x, y in (a, b)]), 40, 20, "cut", bar)
    arm = w.name(w.up(lambda s: rounded(s, [(-3.4, -46), (3.4, -46), (3.4, 16), (-3.4, 16)], 3.2), 40, 2.4), "Brazo")
    w.up(lambda s: circles(s, [(0, 0, 1.6), (0, 10, 1.2), (0, -20, 1.2)]), 30, 20, "cut", arm)
    w.name(w.spin(lambda s: poly(s, [(0, 21.05), (5, 21.05), (5, 24), (1.5, 26), (1.5, 45), (3, 45), (3, 47), (0, 47)])), "Vástago")
    pts = []
    for i in range(61):                                                # vuelta y media alrededor de la cápsula, y sube
        t = TAU * 1.5 * i / 60 + math.radians(20)
        pts.append([55 * math.cos(t), 55 * math.sin(t), 9.4 + 12 * i / 60])
    tube = D.add(w.p, "tube", diameter=5.2, wall=.8, points=pts, smooth=True, op="new")
    w.name(tube, "Tubo de cobre")
    return w.doc


def valve() -> dict:
    """Una válvula antirretorno: cuerpo, asiento, bola, muelle, tapón roscado y junta. Para enseñarla abierta. En mm."""
    w = Part("Válvula antirretorno")
    body = w.name(w.spin(lambda s: poly(s, [(9, 0), (19, 0), (20, 1), (20, 16), (26, 20), (26, 74), (25, 75), (18, 75), (18, 46), (16, 46), (16, 26), (9, 20)])), "Cuerpo")
    w.up(lambda s: rounded(s, [(31 * math.cos(TAU * k / 6), 31 * math.sin(TAU * k / 6)) for k in range(6)], 2), 24, 14, "add", body)
    w.up(lambda s: circles(s, [(0, 0, 15.9)]), 22.6, 18, "cut", body)
    w.name(w.spin(lambda s: poly(s, [(7, 26), (16, 26), (16, 32), (11, 32), (7, 27.6)])), "Asiento")

    def half(sk):
        c, a, b = M.add_point(sk, 0, 38), M.add_point(sk, 0, 28), M.add_point(sk, 0, 48)
        M.add_line(sk, b, a)
        M.add_arc(sk, c, a, b, True)
    w.name(w.spin(half), "Bola")
    coil = D.add(w.p, "tube", diameter=2.0, plane="XY", offset=47.5, op="new", helix={"radius": 8.5, "pitch": 4.4, "turns": 4.2})
    w.name(coil, "Muelle")
    plug = w.name(w.spin(lambda s: poly(s, [(8, 67), (17.9, 67), (17.9, 76), (27, 76), (27, 84), (26, 85), (20, 85), (20, 104), (19, 105), (8, 105)])), "Tapón")
    w.up(lambda s: circles(s, ring(18, 27.6, 1.5)), 75, 12, "cut", plug)
    w.name(w.spin(lambda s: circles(s, [(22, 75.5, 1.4)])), "Junta")
    return w.doc


PIECES = {"rueda": wheel, "encapsulado": package, "transmision": drive, "instrumento": gauge, "valvula": valve}


def main() -> None:
    from forms.store import STORE
    for f in PIECES.values():
        d = f()
        STORE.save(sys.argv[1], d)
        print(d["name"], d["id"])


if __name__ == "__main__":
    main()
