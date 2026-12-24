"""SIGNAGE STUDIO · Vehículos paramétricos genéricos (sin Qt): la geometría sale de los parámetros de la ficha.

Como las prendas de Fashion, un vehículo genérico no trae un modelo: su ficha (`vehiculo.json`, origen
`parametric`) declara `params` y este módulo construye, en mm y por cara (docs/signage_studio_arquitectura.md §4–§5):

- **caras** (`left`, `right`, `front`, `rear`, `top`): rectángulo y contorno en coordenadas `proj` de la cara, vistas
  desde fuera, `u` hacia la derecha de quien mira y `v` hacia arriba (en el techo, `v` hacia el frente). Origen: en
  los laterales, el suelo y el punto medio entre ejes; en frontal y trasera, el suelo y el eje del vehículo.
- **paneles** con id, cara, nombre, polígono, caja, superficie y si se puede rotular;
- **zonas**: cristal (`glass`), no imprimible (`no_print`: manillas, faros, matrícula, rejilla) y obstáculos
  (`obstacle`: ruedas, retrovisores);
- **juntas** entre paneles vecinos de una cara (las líneas donde un vinilo no debe cruzar texto).

**Nada se completa por defecto**: los parámetros son los de la ficha y, si falta uno, la ficha no carga. Los
genéricos son siempre orientativos (`illustrative`): sirven para diseñar y presentar, no para producir.

`GENERATORS[plantilla] = (versión, función)`. La versión entra en la huella del vehículo: si cambia la forma de
construirlo, los proyectos que lo usan reciben el aviso de que el modelo cambió.
"""
from __future__ import annotations

import math
from textos import coma

# nombres de los paneles y zonas para la interfaz y las plantillas
NAMES = {
    "fender_front": "Aleta delantera", "door_front": "Puerta delantera", "sliding_door": "Puerta corredera",
    "side_panel": "Lateral", "side_panel_rear": "Lateral trasero",
    "bumper_front": "Paragolpes delantero", "front_panel": "Frontal (capó y rejilla)", "cab_front": "Marco del parabrisas",
    "bumper_rear": "Paragolpes trasero", "rear_door_l": "Puerta trasera izquierda", "rear_door_r": "Puerta trasera derecha",
    "tailgate": "Portón trasero", "rear_pillar_l": "Pilar trasero izquierdo", "rear_pillar_r": "Pilar trasero derecho",
    "rear_header": "Travesaño trasero", "hood": "Capó", "roof": "Techo",
}
SIDE = {"left": "izquierdo", "right": "derecho"}
FEM = {"fender_front", "door_front", "sliding_door"}   # «aleta/puerta … izquierda»


def side_word(base: str, face: str) -> str:
    w = SIDE[face]
    return w[:-1] + "a" if base in FEM else w
BASE_MATERIAL = "paint_white"

VAN_PARAMS = {
    # clave: (nombre, mínimo, máximo) en mm, o (nombre, opciones) en las de elegir
    "length": ("Longitud", 3000, 8000),
    "width": ("Anchura (sin retrovisores)", 1400, 2600),
    "height": ("Altura", 1400, 3200),
    "wheelbase": ("Distancia entre ejes", 2000, 5000),
    "front_overhang": ("Voladizo delantero", 500, 1500),
    "ground_clearance": ("Altura del bajo de carrocería", 100, 400),
    "wheel_radius": ("Radio de la rueda", 250, 500),
    "nose_height": ("Altura del morro", 400, 1300),
    "hood_length": ("Largo del capó", 200, 1400),
    "hood_height": ("Altura de la base del parabrisas", 700, 1600),
    "windscreen_run": ("Avance del parabrisas", 300, 1400),
    "roof_width": ("Anchura del techo", 1200, 2600),
    "bumper_height": ("Altura del paragolpes", 200, 700),
    "front_door_width": ("Ancho de la puerta delantera", 700, 1500),
    "sliding_door": ("Puerta corredera", ("right", "left", "both", "none")),
    "sliding_door_width": ("Ancho de la corredera", 0, 2000),
    "rear_doors": ("Puertas traseras", ("barn", "tailgate")),
    "side_windows": ("Ventanas en la zona de carga", (True, False)),
    "rear_windows": ("Ventanas traseras", (True, False)),
}


# ---------------------------------------------------------------------------------------------- geometría 2D
def area(poly) -> float:
    """Superficie con signo (positiva = antihoraria) de un polígono en mm²."""
    s = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        s += x0 * y1 - x1 * y0
    return s / 2


def bbox(poly) -> list[float]:
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]


def clip_rect(poly, x0, y0, x1, y1) -> list[list[float]]:
    """Sutherland–Hodgman: el polígono (cóncavo o no) recortado por un rectángulo (convexo)."""
    def cut(pts, inside, inter):
        out = []
        for i in range(len(pts)):
            a, b = pts[i - 1], pts[i]
            ia, ib = inside(a), inside(b)
            if ib:
                if not ia:
                    out.append(inter(a, b))
                out.append(b)
            elif ia:
                out.append(inter(a, b))
        return out

    def at_x(x):
        return lambda a, b: [x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])]

    def at_y(y):
        return lambda a, b: [a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]), y]

    pts = [list(p) for p in poly]
    for inside, inter in ((lambda p: p[0] >= x0, at_x(x0)), (lambda p: p[0] <= x1, at_x(x1)),
                          (lambda p: p[1] >= y0, at_y(y0)), (lambda p: p[1] <= y1, at_y(y1))):
        if not pts:
            break
        pts = cut(pts, inside, inter)
    # sin puntos repetidos seguidos
    clean = []
    for p in pts:
        if not clean or abs(p[0] - clean[-1][0]) > 1e-6 or abs(p[1] - clean[-1][1]) > 1e-6:
            clean.append(p)
    if len(clean) > 1 and abs(clean[0][0] - clean[-1][0]) < 1e-6 and abs(clean[0][1] - clean[-1][1]) < 1e-6:
        clean.pop()
    return clean


def point_in(poly, x, y) -> bool:
    inside = False
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i - 1], poly[i]
        if (y0 > y) != (y1 > y) and x < x0 + (x1 - x0) * (y - y0) / (y1 - y0):
            inside = not inside
    return inside


def _r(poly) -> list[list[float]]:
    return [[round(float(x), 1), round(float(y), 1)] for x, y in poly]


def _rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _ground(poly) -> list[float]:
    """Caja de una cara vista de lado, de frente o de atrás: desde el suelo (v = 0), donde apoyan las ruedas."""
    b = bbox(poly)
    return [b[0], 0.0, b[2], b[3]]


def _tyres(add_zone, face, W, g):
    """Las dos ruedas que asoman bajo el paragolpes, vistas de frente o desde atrás."""
    for side, sgn in (("l", -1), ("r", 1)):
        xs = sorted([sgn * (W / 2 - 70), sgn * (W / 2 - 300)])
        add_zone(f"tyre_{face}_{side}", "obstacle", face, _rect(xs[0], 0, xs[1], g + 30), "Rueda", role="wheel")


def _circle(cx, cy, r, n=24):
    return [[cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)] for i in range(n)]


# ---------------------------------------------------------------------------------------------- parámetros
def check_params(p: dict, spec: dict = VAN_PARAMS) -> dict:
    """Los parámetros de la ficha, comprobados. Sin valores por defecto: si falta uno, ValueError."""
    if not isinstance(p, dict):
        raise ValueError("Faltan los parámetros del vehículo.")
    out = {}
    missing = [k for k in spec if k not in p]
    if missing:
        raise ValueError("Faltan parámetros: " + ", ".join(spec[k][0].lower() for k in missing))
    for k, s in spec.items():
        v = p[k]
        if len(s) == 2:
            if v not in s[1]:
                raise ValueError(f"{s[0]}: valor no válido {v!r}")
            out[k] = v
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{s[0]}: no es un número ({v!r})") from None
        if not (s[1] <= v <= s[2]):
            raise ValueError(f"{s[0]}: {coma(v):g} mm fuera de lo posible ({s[1]}–{s[2]} mm)")
        out[k] = v
    return out


def _van_consistency(q: dict) -> None:
    L, H = q["length"], q["height"]
    errs = []
    if q["front_overhang"] + q["wheelbase"] + q["wheel_radius"] + 150 > L:
        errs.append("las ruedas no caben en la longitud (voladizo + batalla + rueda)")
    if q["ground_clearance"] >= q["wheel_radius"]:
        errs.append("el bajo de la carrocería tiene que quedar por debajo del eje de la rueda")
    if not q["ground_clearance"] + q["bumper_height"] < q["nose_height"] < q["hood_height"] < H - 300:
        errs.append("las alturas deben subir en orden: paragolpes < morro < base del parabrisas < techo − 300 mm")
    if q["roof_width"] > q["width"]:
        errs.append("el techo no puede ser más ancho que la carrocería")
    if q["front_overhang"] - q["wheel_radius"] - 60 < 100:
        errs.append("el voladizo delantero no deja sitio al paso de rueda")
    door_end = q["hood_length"] + q["front_door_width"]
    if q["hood_length"] + q["windscreen_run"] >= door_end - 100:
        errs.append("el parabrisas acaba detrás de la puerta delantera")
    sl = q["sliding_door_width"] if q["sliding_door"] != "none" else 0
    if q["sliding_door"] != "none" and sl < 500:
        errs.append("una puerta corredera necesita al menos 500 mm de ancho")
    if door_end + sl > L - 400:
        errs.append("las puertas no caben en el lateral")
    if errs:
        raise ValueError("Parámetros incoherentes: " + "; ".join(errs) + ".")


# ---------------------------------------------------------------------------------------------- furgoneta
def build_van(params: dict) -> dict:
    """Furgoneta genérica: perfil con morro corto, parabrisas inclinado, techo plano y caja trasera."""
    q = check_params(params)
    _van_consistency(q)
    L, W, H = q["length"], q["width"], q["height"]
    wb, fo, g, wr = q["wheelbase"], q["front_overhang"], q["ground_clearance"], q["wheel_radius"]
    hl, hh, ws, nose = q["hood_length"], q["hood_height"], q["windscreen_run"], q["nose_height"]
    Wr, bump = q["roof_width"], g + q["bumper_height"]
    belt = hh + 50                      # línea de cintura (bajo de las ventanillas)
    c = fo + wb / 2                     # centro entre ejes, desde el morro
    ra = wr + 50                        # radio del paso de rueda
    axles = (fo, fo + wb)

    # --- perfil lateral en (s = mm desde el morro, y = altura), antihorario
    def arch(sc):
        d = math.asin(min(1.0, (wr - g) / ra))
        n = 14
        return [[sc + ra * math.cos(math.pi + d - (math.pi + 2 * d) * i / n),
                 wr + ra * math.sin(math.pi + d - (math.pi + 2 * d) * i / n)] for i in range(n + 1)]

    prof = [[40, g]] + arch(axles[0]) + arch(axles[1]) + [
        [L - 40, g], [L, g + 60], [L, H - 60], [L - 60, H], [hl + ws, H], [hl, hh], [40, nose], [0, nose - 60],
        [0, g + 60]]

    def ws_s(y):                        # s del parabrisas a la altura y
        return hl + ws * (y - hh) / (H - hh)

    sA, sB = hl, hl + q["front_door_width"]
    sl_w = q["sliding_door_width"] if q["sliding_door"] != "none" else 0

    faces, panels, zones, gaps = {}, {}, [], []

    def add_panel(pid, face, poly, printable=True, name=None):
        poly = _r(poly)
        if len(poly) < 3 or abs(area(poly)) < 1:
            return
        panels[pid] = {"face": face, "name": name or NAMES.get(pid, pid),
                       "printable": printable, "base_material": BASE_MATERIAL, "poly_mm": poly,
                       "bbox_mm": bbox(poly), "area_m2": round(abs(area(poly)) / 1e6, 3)}

    def add_zone(zid, kind, face, poly, name, panel=None, role=None):
        z = {"id": zid, "kind": kind, "face": face, "name": name, "poly_mm": _r(poly)}
        if panel:
            z["panel"] = panel
        if role:
            z["role"] = role
        zones.append(z)

    # --- laterales
    for face in ("left", "right"):
        sfx = "_l" if face == "left" else "_r"
        tr = (lambda s: s - c) if face == "left" else (lambda s: c - s)

        def to_face(poly, tr=tr, face=face):
            pts = [[tr(s), y] for s, y in poly]
            return pts if face == "left" else pts[::-1]    # el espejo invierte el sentido: se mantiene antihorario

        outline = to_face(prof)
        faces[face] = {"name": f"Lateral {SIDE[face]}", "rect_mm": _ground(outline), "outline_mm": _r(outline),
                       "template": None}
        sliding_here = q["sliding_door"] in ("both", "left" if face == "left" else "right")
        cuts = [("fender_front", 0, sA), ("door_front", sA, sB)]
        if sliding_here:
            cuts += [("sliding_door", sB, sB + sl_w), ("side_panel_rear", sB + sl_w, L)]
        else:
            cuts += [("side_panel", sB, L)]
        for i, (base, s0, s1) in enumerate(cuts):
            poly = clip_rect(prof, s0, 0, s1, H)
            add_panel(base + sfx, face, to_face(poly), name=f"{NAMES[base]} {side_word(base, face)}")
            if i:
                ys = [y for s, y in poly if abs(s - s0) < 0.5]
                if ys:
                    gaps.append({"face": face, "between": [cuts[i - 1][0] + sfx, base + sfx],
                                 "line_mm": _r([[tr(s0), min(ys)], [tr(s0), max(ys)]])})
        # ventanilla de la puerta delantera (borde delantero paralelo al parabrisas)
        top = H - 120
        add_zone("glass_door_front" + sfx, "glass", face,
                 to_face([[ws_s(belt) + 80, belt], [sB - 80, belt], [sB - 80, top], [ws_s(top) + 80, top]]),
                 f"Ventanilla delantera {side_word('door_front', face)}", panel="door_front" + sfx)
        add_zone("handle_front" + sfx, "no_print", face, to_face(_rect(sB - 330, belt - 170, sB - 110, belt - 110)),
                 "Manilla de la puerta delantera", panel="door_front" + sfx)
        add_zone("mirror" + sfx, "obstacle", face,
                 to_face(_rect(ws_s(belt) - 40, belt - 40, ws_s(belt) + 190, belt + 200)),
                 f"Retrovisor {SIDE[face]}", panel="door_front" + sfx, role="mirror")
        if sliding_here:
            add_zone("handle_sliding" + sfx, "no_print", face, to_face(_rect(sB + 90, belt - 170, sB + 310, belt - 110)),
                     "Manilla de la corredera", panel="sliding_door" + sfx)
        if q["side_windows"]:
            if sliding_here:
                add_zone("glass_sliding" + sfx, "glass", face,
                         to_face(_rect(sB + 80, belt, sB + sl_w - 80, H - 160)),
                         "Ventana de la corredera", panel="sliding_door" + sfx)
            s0 = sB + sl_w if sliding_here else sB
            add_zone("glass_side_rear" + sfx, "glass", face, to_face(_rect(s0 + 100, belt, L - 400, H - 160)),
                     "Ventana lateral trasera", panel=("side_panel_rear" if sliding_here else "side_panel") + sfx)
        for k, sc in enumerate(axles):
            add_zone(f"wheel_{'front' if k == 0 else 'rear'}{sfx}", "obstacle", face, to_face(_circle(sc, wr, wr)),
                     "Rueda " + ("delantera" if k == 0 else "trasera"), role="wheel")

    # --- frontal (u: derecha de quien mira de frente = izquierda del vehículo)
    def half_w(v):                      # semiancho del frontal a la altura v
        if v <= belt:
            return W / 2
        return W / 2 + (Wr / 2 - W / 2) * min(1.0, (v - belt) / (H - 60 - belt))

    fr = [[-W / 2 + 60, g], [W / 2 - 60, g], [W / 2, g + 60], [W / 2, belt], [Wr / 2, H - 60], [Wr / 2 - 60, H],
          [-Wr / 2 + 60, H], [-Wr / 2, H - 60], [-W / 2, belt], [-W / 2, g + 60]]
    faces["front"] = {"name": "Frontal", "rect_mm": _ground(fr), "outline_mm": _r(fr), "template": None}
    bands = [("bumper_front", g, bump), ("front_panel", bump, hh), ("cab_front", hh, H)]
    for i, (pid, v0, v1) in enumerate(bands):
        poly = clip_rect(fr, -W, v0, W, v1)
        add_panel(pid, "front", poly)
        if i:
            gaps.append({"face": "front", "between": [bands[i - 1][0], pid],
                         "line_mm": _r([[-half_w(v0), v0], [half_w(v0), v0]])})
    v0, v1 = hh + 40, H - 110
    add_zone("windscreen", "glass", "front",
             [[-half_w(v0) + 90, v0], [half_w(v0) - 90, v0], [half_w(v1) - 90, v1], [-half_w(v1) + 90, v1]],
             "Parabrisas", panel="cab_front")
    lv = bump + 0.25 * (hh - bump)
    for side, sgn in (("l", 1), ("r", -1)):        # el faro izquierdo del vehículo queda a la derecha de quien mira
        xs = sorted([sgn * (W / 2 - 80), sgn * (W / 2 - 430)])
        add_zone(f"headlight_{side}", "no_print", "front", _rect(xs[0], lv, xs[1], lv + 180),
                 "Faro " + ("izquierdo" if side == "l" else "derecho"), panel="front_panel")
    add_zone("grille", "no_print", "front", _rect(-W * 0.2, lv - 40, W * 0.2, lv + 200), "Rejilla", panel="front_panel")
    pv = g + 0.35 * (bump - g)
    add_zone("plate_front", "no_print", "front", _rect(-260, pv, 260, pv + 110), "Matrícula", panel="bumper_front")
    _tyres(add_zone, "front", W, g)

    # --- trasera (u: derecha de quien mira desde atrás = derecha del vehículo)
    rr = [[-W / 2 + 40, g], [W / 2 - 40, g], [W / 2, g + 40], [W / 2, H - 80], [W / 2 - 80, H], [-W / 2 + 80, H],
          [-W / 2, H - 80], [-W / 2, g + 40]]
    faces["rear"] = {"name": "Trasera", "rect_mm": _ground(rr), "outline_mm": _r(rr), "template": None}
    pil, hdr = 150, H - 90
    add_panel("bumper_rear", "rear", clip_rect(rr, -W, g, W, bump))
    add_panel("rear_header", "rear", clip_rect(rr, -W, hdr, W, H))
    add_panel("rear_pillar_l", "rear", clip_rect(rr, -W, bump, -W / 2 + pil, hdr))
    add_panel("rear_pillar_r", "rear", clip_rect(rr, W / 2 - pil, bump, W, hdr))
    doors = ([("rear_door_l", -W / 2 + pil, 0), ("rear_door_r", 0, W / 2 - pil)] if q["rear_doors"] == "barn"
             else [("tailgate", -W / 2 + pil, W / 2 - pil)])
    for pid, u0, u1 in doors:
        add_panel(pid, "rear", clip_rect(rr, u0, bump, u1, hdr))
        if q["rear_windows"]:
            add_zone("glass_" + pid, "glass", "rear", _rect(u0 + 70, hdr - 620, u1 - 70, hdr - 110),
                     "Luna de " + NAMES[pid].lower(), panel=pid)
    seq = ["rear_pillar_l"] + [d[0] for d in doors] + ["rear_pillar_r"]
    edges = [-W / 2 + pil] + [d[2] for d in doors]
    for a, b, u in zip(seq, seq[1:], edges):
        gaps.append({"face": "rear", "between": [a, b], "line_mm": _r([[u, bump], [u, hdr]])})
    gaps.append({"face": "rear", "between": ["bumper_rear", "rear_door_l" if q["rear_doors"] == "barn" else "tailgate"],
                 "line_mm": _r([[-W / 2, bump], [W / 2, bump]])})
    for side, x0 in (("l", -W / 2 + 15), ("r", W / 2 - pil + 15)):
        add_zone(f"taillight_{side}", "no_print", "rear", _rect(x0, bump + 60, x0 + pil - 30, bump + 560),
                 "Piloto " + ("izquierdo" if side == "l" else "derecho"), panel=f"rear_pillar_{side}")
    add_zone("plate_rear", "no_print", "rear", _rect(-260, g + 120, 260, g + 230), "Matrícula", panel="bumper_rear")
    _tyres(add_zone, "rear", W, g)
    hx = doors[-1][1] + 60 if q["rear_doors"] == "barn" else -110
    add_zone("handle_rear", "no_print", "rear", _rect(hx, bump + 450, hx + 220, bump + 510), "Manilla trasera",
             panel=doors[-1][0])

    # --- techo (u: derecha del vehículo; v: hacia el frente, 0 = centro entre ejes)
    tp = [[-W / 2 + 80, c - L], [W / 2 - 80, c - L], [W / 2, c - L + 80], [W / 2, c - 120], [W / 2 - 160, c],
          [-W / 2 + 160, c], [-W / 2, c - 120], [-W / 2, c - L + 80]]
    faces["top"] = {"name": "Techo", "rect_mm": bbox(tp), "outline_mm": _r(tp), "template": None}
    add_panel("hood", "top", clip_rect(tp, -W, c - hl, W, c))
    add_panel("roof", "top", clip_rect(tp, -W, c - L, W, c - hl - ws))
    add_zone("windscreen_top", "glass", "top", _rect(-Wr / 2 + 60, c - hl - ws, Wr / 2 - 60, c - hl),
             "Parabrisas (visto desde arriba)")

    return {
        "dims_mm": {"length": L, "width": W, "height": H, "wheelbase": wb},
        "faces": faces, "panels": panels, "zones": zones, "gaps": gaps,
        "cameras": {"three_quarter_front_l": {"yaw": 35, "pitch": 8, "fov": 30},
                    "side_l": {"yaw": 90, "pitch": 0, "fov": 25},
                    "three_quarter_rear_r": {"yaw": -145, "pitch": 8, "fov": 30}},
    }


# ---------------------------------------------------------------------------------------------- piezas comunes
# (turismo, camión y autobús; la furgoneta, la primera, conserva su código para no cambiar su geometría)
NAMES.update({
    "door_rear": "Puerta trasera", "quarter": "Aleta trasera", "trunk_lid": "Tapa del maletero",
    "rear_frame": "Marco de la luna trasera", "cab_side": "Cabina", "chassis": "Bastidor",
    "box_side": "Lateral de la caja", "box_front": "Frontal de la caja", "box_front_edge_l": "Canto izquierdo de la caja",
    "box_front_edge_r": "Canto derecho de la caja", "box_roof": "Techo de la caja", "cab_roof": "Techo de la cabina",
    "shutter": "Persiana trasera", "side_front": "Esquina delantera", "entry_door": "Puerta de entrada",
    "side_mid": "Lateral central", "mid_door": "Puerta central", "side_rear": "Lateral trasero",
    "rear_panel": "Trasera",
})
FEM.update({"door_rear", "quarter", "cab_side", "entry_door", "mid_door", "side_front"})


def _arch(sc, wr, g):
    """Paso de rueda (radio de la rueda + 50 mm) desde el bajo de la carrocería, de delante hacia atrás."""
    ra = wr + 50
    d = math.asin(min(1.0, (wr - g) / ra))
    n = 14
    return [[sc + ra * math.cos(math.pi + d - (math.pi + 2 * d) * i / n),
             wr + ra * math.sin(math.pi + d - (math.pi + 2 * d) * i / n)] for i in range(n + 1)]


def _overlaps_arch(s0, s1, axles, wr) -> bool:
    ra = wr + 50
    return any(s0 < ax + ra and s1 > ax - ra for ax in axles)


class _Body:
    """Lo que construye un generador: caras, paneles, zonas y juntas (en mm de cada cara)."""

    def __init__(self):
        self.faces, self.panels, self.zones, self.gaps = {}, {}, [], []

    def face(self, fid, name, outline, ground=True):
        self.faces[fid] = {"name": name, "rect_mm": _ground(outline) if ground else bbox(outline),
                           "outline_mm": _r(outline), "template": None}

    def panel(self, pid, face, poly, printable=True, name=None):
        poly = _r(poly)
        if len(poly) < 3 or abs(area(poly)) < 1:
            return False
        self.panels[pid] = {"face": face, "name": name or NAMES.get(pid, pid), "printable": printable,
                            "base_material": BASE_MATERIAL, "poly_mm": poly, "bbox_mm": bbox(poly),
                            "area_m2": round(abs(area(poly)) / 1e6, 3)}
        return True

    def zone(self, zid, kind, face, poly, name, panel=None, role=None):
        z = {"id": zid, "kind": kind, "face": face, "name": name, "poly_mm": _r(poly)}
        if panel and panel in self.panels:
            z["panel"] = panel
        if role:
            z["role"] = role
        self.zones.append(z)

    def gap(self, face, a, b, line):
        if a in self.panels and b in self.panels:
            self.gaps.append({"face": face, "between": [a, b], "line_mm": _r(line)})

    def sides(self, prof, c, cuts, extras, axles, wr):
        """Los dos laterales a partir del perfil (s = mm desde el morro, y = altura).

        `cuts(face)` → [(base, s0, s1, y0, y1)] de delante hacia atrás (los vecinos con la misma franja de alturas
        comparten junta); `extras(face, to_face, sfx)` añade cristales, manillas y retrovisores."""
        for face in ("left", "right"):
            sfx = "_l" if face == "left" else "_r"
            tr = (lambda s: s - c) if face == "left" else (lambda s: c - s)

            def to_face(poly, tr=tr, face=face):
                pts = [[tr(s), y] for s, y in poly]
                return pts if face == "left" else pts[::-1]

            self.face(face, f"Lateral {SIDE[face]}", to_face(prof))
            prev = None
            for base, s0, s1, y0, y1 in cuts(face):
                poly = clip_rect(prof, s0, y0, s1, y1)
                pid = base + sfx
                if not self.panel(pid, face, to_face(poly), printable=base != "chassis",
                                  name=f"{NAMES[base]} {side_word(base, face)}"):
                    continue
                if prev and abs(prev[1] - s0) < 0.5 and (prev[2], prev[3]) == (y0, y1):
                    ys = [y for s, y in poly if abs(s - s0) < 0.5]
                    if ys:
                        self.gap(face, prev[0], pid, [[tr(s0), min(ys)], [tr(s0), max(ys)]])
                prev = (pid, s1, y0, y1)
            extras(face, to_face, sfx)
            for k, sc in enumerate(axles):
                name = "Rueda " + ("delantera" if k == 0 else "trasera")
                self.zone(f"wheel_{'front' if k == 0 else 'rear'}{sfx}", "obstacle", face,
                          to_face(_circle(sc, wr, wr)), name, role="wheel")

    def _tapered(self, W, Wr, g, mid, H):
        def half(v):
            return W / 2 if v <= mid else W / 2 + (Wr / 2 - W / 2) * min(1.0, (v - mid) / (H - 60 - mid))
        poly = [[-W / 2 + 60, g], [W / 2 - 60, g], [W / 2, g + 60], [W / 2, mid], [Wr / 2, H - 60],
                [Wr / 2 - 60, H], [-Wr / 2 + 60, H], [-Wr / 2, H - 60], [-W / 2, mid], [-W / 2, g + 60]]
        return poly, half

    def _bands(self, face, poly, half, bands):
        for i, (pid, v0, v1) in enumerate(bands):
            self.panel(pid, face, clip_rect(poly, -1e5, v0, 1e5, v1))
            if i:
                self.gap(face, bands[i - 1][0], pid, [[-half(v0), v0], [half(v0), v0]])

    def _trapezoid(self, half, v0, v1, inset=90):
        return [[-half(v0) + inset, v0], [half(v0) - inset, v0], [half(v1) - inset, v1], [-half(v1) + inset, v1]]

    def front_bands(self, W, Wr, g, bump, mid, H, glass_top, sign=0.0):
        """Frontal: paragolpes, zona media (faros, rejilla) y marco del parabrisas, que se estrecha hasta el techo."""
        fr, half = self._tapered(W, Wr, g, mid, H)
        self.face("front", "Frontal", fr)
        self._bands("front", fr, half, [("bumper_front", g, bump), ("front_panel", bump, mid), ("cab_front", mid, H)])
        self.zone("windscreen", "glass", "front", self._trapezoid(half, mid + 40, glass_top), "Parabrisas",
                  panel="cab_front")
        if sign:
            self.zone("destination_sign", "no_print", "front",
                      _rect(-half(H - 80) + 150, H - 80 - sign, half(H - 80) - 150, H - 80), "Indicador de destino",
                      panel="cab_front")
        lh = min(180.0, 0.4 * (mid - bump))
        lv = bump + 0.25 * (mid - bump)
        for side, sgn in (("l", 1), ("r", -1)):          # el faro izquierdo queda a la derecha de quien mira
            xs = sorted([sgn * (W / 2 - 80), sgn * (W / 2 - 80 - min(350.0, W * 0.18))])
            self.zone(f"headlight_{side}", "no_print", "front", _rect(xs[0], lv, xs[1], lv + lh),
                      "Faro " + ("izquierdo" if side == "l" else "derecho"), panel="front_panel")
        self.zone("grille", "no_print", "front", _rect(-W * 0.2, lv, W * 0.2, lv + lh), "Rejilla", panel="front_panel")
        pv = g + 0.35 * (bump - g)
        self.zone("plate_front", "no_print", "front", _rect(-260, pv, 260, pv + 110), "Matrícula",
                  panel="bumper_front")
        _tyres(self.zone, "front", W, g)

    def rear_bands(self, W, Wr, g, bump, mid, H, mid_id, glass):
        """Trasera de turismo o autobús: paragolpes, zona media (maletero, portón o motor) y marco de la luna."""
        rr, half = self._tapered(W, Wr, g, mid, H)
        self.face("rear", "Trasera", rr)
        self._bands("rear", rr, half, [("bumper_rear", g, bump), (mid_id, bump, mid), ("rear_frame", mid, H)])
        if glass:
            self.zone("rear_window", "glass", "rear", self._trapezoid(half, mid + 40, H - 90), "Luna trasera",
                      panel="rear_frame")
        th = min(220.0, 0.5 * (mid - bump))
        for side, sgn in (("l", -1), ("r", 1)):
            xs = sorted([sgn * (W / 2 - 40), sgn * (W / 2 - 40 - min(380.0, W * 0.2))])
            self.zone(f"taillight_{side}", "no_print", "rear", _rect(xs[0], mid - th - 30, xs[1], mid - 30),
                      "Piloto " + ("izquierdo" if side == "l" else "derecho"), panel=mid_id)
        pv = g + 0.35 * (bump - g)
        self.zone("plate_rear", "no_print", "rear", _rect(-260, pv, 260, pv + 110), "Matrícula", panel="bumper_rear")
        _tyres(self.zone, "rear", W, g)

    def result(self, dims) -> dict:
        return {"dims_mm": dims, "faces": self.faces, "panels": self.panels, "zones": self.zones, "gaps": self.gaps,
                "cameras": {"three_quarter_front_l": {"yaw": 35, "pitch": 8, "fov": 30},
                            "side_l": {"yaw": 90, "pitch": 0, "fov": 25},
                            "three_quarter_rear_r": {"yaw": -145, "pitch": 8, "fov": 30}}}


def _incoherent(errs):
    if errs:
        raise ValueError("Parámetros incoherentes: " + "; ".join(dict.fromkeys(errs)) + ".")


def _common_checks(q, errs):
    if q["front_overhang"] + q["wheelbase"] + q["wheel_radius"] + 150 > q["length"]:
        errs.append("las ruedas no caben en la longitud (voladizo + batalla + rueda)")
    if q["front_overhang"] - q["wheel_radius"] - 60 < 100:
        errs.append("el voladizo delantero no deja sitio al paso de rueda")
    if q["ground_clearance"] >= q["wheel_radius"]:
        errs.append("el bajo de la carrocería tiene que quedar por debajo del eje de la rueda")
    if q["roof_width"] > q["width"]:
        errs.append("el techo no puede ser más ancho que la carrocería")


def _top(W, c, L, r_back, r_front):
    """Contorno del techo visto desde arriba (frente hacia arriba) con las esquinas achaflanadas."""
    return [[-W / 2 + r_back, c - L], [W / 2 - r_back, c - L], [W / 2, c - L + r_back], [W / 2, c - r_front],
            [W / 2 - r_front, c], [-W / 2 + r_front, c], [-W / 2, c - r_front], [-W / 2, c - L + r_back]]


# ---------------------------------------------------------------------------------------------- turismo
CAR_PARAMS = {
    "length": ("Longitud", 3000, 5600), "width": ("Anchura (sin retrovisores)", 1400, 2200),
    "height": ("Altura", 1100, 2100), "wheelbase": ("Distancia entre ejes", 1800, 3500),
    "front_overhang": ("Voladizo delantero", 500, 1300),
    "ground_clearance": ("Altura del bajo de carrocería", 80, 350),
    "wheel_radius": ("Radio de la rueda", 250, 450), "bumper_height": ("Altura del paragolpes", 200, 600),
    "nose_height": ("Altura del morro", 400, 1100), "hood_length": ("Largo del capó", 700, 2000),
    "hood_height": ("Altura de la base del parabrisas", 700, 1400),
    "windscreen_run": ("Avance del parabrisas", 400, 1300), "roof_length": ("Largo del techo", 600, 2600),
    "rear_window_run": ("Avance de la luna trasera", 150, 1300),
    "deck_height": ("Altura del maletero o del portón", 700, 1500),
    "roof_width": ("Anchura del techo", 1000, 2000), "doors": ("Puertas laterales por lado", (1, 2)),
    "front_door_width": ("Ancho de la puerta delantera", 800, 1600),
    "rear_door_width": ("Ancho de la puerta trasera", 0, 1300),
    "rear_style": ("Trasera", ("trunk", "hatch")),
}


def build_car(params: dict) -> dict:
    """Turismo genérico (berlina, compacto o SUV): capó, parabrisas, techo, luna trasera y maletero o portón."""
    q = check_params(params, CAR_PARAMS)
    L, W, H = q["length"], q["width"], q["height"]
    wb, fo, g, wr = q["wheelbase"], q["front_overhang"], q["ground_clearance"], q["wheel_radius"]
    hl, hh, ws, nose = q["hood_length"], q["hood_height"], q["windscreen_run"], q["nose_height"]
    rw = q["rear_window_run"]
    sR = hl + ws + q["roof_length"]
    sD = sR + rw
    deck, bump, Wr = q["deck_height"], g + q["bumper_height"], q["roof_width"]
    axles = (fo, fo + wb)
    two = q["doors"] == 2
    sA, sB = hl, hl + q["front_door_width"]
    sC = sB + (q["rear_door_width"] if two else 0)
    errs = []
    _common_checks(q, errs)
    if not bump < nose < hh < H - 250:
        errs.append("las alturas deben subir en orden: paragolpes < morro < base del parabrisas < techo − 250 mm")
    if not hh <= deck < H - 200:
        errs.append("el maletero o el portón debe quedar entre la base del parabrisas y el techo − 200 mm")
    if sD > L - 60:
        errs.append("capó + parabrisas + techo + luna trasera no caben en la longitud")
    if two and q["rear_door_width"] < 500:
        errs.append("una puerta trasera necesita al menos 500 mm de ancho")
    if sA < axles[0] + wr + 50 - 150:
        errs.append("la puerta delantera empieza encima de la rueda delantera (alarga el capó)")
    if sC > axles[1] - (wr + 50) + 80:
        errs.append("las puertas llegan a la rueda trasera")
    if sC > sD - 100:
        errs.append("las puertas acaban detrás de la luna trasera")
    _incoherent(errs)
    belt, c = hh + 60, fo + wb / 2
    prof = ([[40, g]] + _arch(axles[0], wr, g) + _arch(axles[1], wr, g) +
            [[L - 40, g], [L, g + 60], [L, deck - 60], [L - 60, deck], [sD, deck], [sR, H], [hl + ws, H], [hl, hh],
             [60, nose], [0, nose - 60], [0, g + 60]])

    def ws_s(y):
        return hl + ws * (y - hh) / (H - hh)

    def c_s(y):                                   # s del pilar trasero (luna trasera) a la altura y
        return sR + rw * (H - y) / (H - deck)

    def cuts(face):
        out = [("fender_front", 0, sA, 0, H), ("door_front", sA, sB, 0, H)]
        if two:
            out.append(("door_rear", sB, sC, 0, H))
        return out + [("quarter", sC, L, 0, H)]

    def extras(face, to_face, sfx):
        top = H - 80
        body.zone("glass_door_front" + sfx, "glass", face,
                  to_face([[ws_s(belt) + 70, belt], [sB - 60, belt], [sB - 60, top], [ws_s(top) + 70, top]]),
                  f"Ventanilla delantera {side_word('door_front', face)}", panel="door_front" + sfx)
        lim = sC - 60 if two else float("inf")
        s0, rb, rt = sB + 60, min(lim, c_s(belt) - 150), min(lim, c_s(top) - 150)
        if rb - s0 > 150 and rt - s0 > 50:
            body.zone("glass_rear" + sfx, "glass", face, to_face([[s0, belt], [rb, belt], [rt, top], [s0, top]]),
                      "Ventanilla trasera" if two else "Ventanilla lateral trasera",
                      panel=("door_rear" if two else "quarter") + sfx)
        body.zone("handle_front" + sfx, "no_print", face, to_face(_rect(sB - 300, belt - 160, sB - 110, belt - 110)),
                  "Manilla delantera", panel="door_front" + sfx)
        if two:
            body.zone("handle_rear" + sfx, "no_print", face, to_face(_rect(sC - 300, belt - 160, sC - 110, belt - 110)),
                      "Manilla trasera", panel="door_rear" + sfx)
        body.zone("mirror" + sfx, "obstacle", face,
                  to_face(_rect(ws_s(belt) - 20, belt - 30, ws_s(belt) + 170, belt + 140)),
                  f"Retrovisor {SIDE[face]}", panel="door_front" + sfx, role="mirror")

    body = _Body()
    body.sides(prof, c, cuts, extras, axles, wr)
    body.front_bands(W, Wr, g, bump, hh, H, H - 90)
    hatch = q["rear_style"] == "hatch"
    body.rear_bands(W, Wr, g, bump, deck, H, "tailgate" if hatch else "trunk_lid", glass=True)
    tp = _top(W, c, L, 160, 220)
    body.face("top", "Techo", tp, ground=False)
    body.panel("hood", "top", clip_rect(tp, -W, c - hl, W, c))
    body.panel("roof", "top", clip_rect(tp, -W, c - sR, W, c - hl - ws))
    body.panel("tailgate_top" if hatch else "trunk_top", "top", clip_rect(tp, -W, c - L, W, c - sD),
               name="Portón (visto desde arriba)" if hatch else "Maletero (visto desde arriba)")
    body.zone("windscreen_top", "glass", "top", _rect(-Wr / 2 + 60, c - hl - ws, Wr / 2 - 60, c - hl),
              "Parabrisas (visto desde arriba)")
    body.zone("rear_window_top", "glass", "top", _rect(-Wr / 2 + 60, c - sD, Wr / 2 - 60, c - sR),
              "Luna trasera (vista desde arriba)")
    return body.result({"length": L, "width": W, "height": H, "wheelbase": wb})


# ---------------------------------------------------------------------------------------------- camión con caja
TRUCK_PARAMS = {
    "length": ("Longitud", 5000, 12500), "width": ("Anchura de la caja", 1800, 2600),
    "height": ("Altura de la caja", 2400, 4000), "wheelbase": ("Distancia entre ejes", 2800, 7000),
    "front_overhang": ("Voladizo delantero", 900, 1800),
    "ground_clearance": ("Altura del bajo del bastidor", 200, 600), "wheel_radius": ("Radio de la rueda", 350, 600),
    "bumper_height": ("Altura del paragolpes", 250, 700), "cab_length": ("Largo de la cabina", 1300, 2600),
    "cab_height": ("Altura de la cabina", 2000, 3600), "cab_width": ("Anchura de la cabina", 1700, 2550),
    "windscreen_bottom": ("Altura del borde inferior del parabrisas", 900, 2400),
    "box_floor": ("Altura del suelo de la caja", 800, 1700), "box_gap": ("Separación cabina-caja", 0, 600),
    "roof_width": ("Anchura del techo de la cabina", 1500, 2550),
    "rear_doors": ("Cierre trasero", ("barn", "shutter")),
}


def build_box_truck(params: dict) -> dict:
    """Camión rígido con caja: cabina avanzada, bastidor y caja (la gran superficie rotulable)."""
    q = check_params(params, TRUCK_PARAMS)
    L, W, H = q["length"], q["width"], q["height"]
    wb, fo, g, wr = q["wheelbase"], q["front_overhang"], q["ground_clearance"], q["wheel_radius"]
    cl, ch, cw, wsb = q["cab_length"], q["cab_height"], q["cab_width"], q["windscreen_bottom"]
    bf, sb, bump = q["box_floor"], q["cab_length"] + q["box_gap"], g + q["bumper_height"]
    axles = (fo, fo + wb)
    errs = []
    _common_checks(q, errs)
    if q["roof_width"] > cw:
        errs.append("el techo de la cabina no puede ser más ancho que la cabina")
    if cw > W:
        errs.append("la cabina no puede ser más ancha que la caja")
    if not bump < wsb < ch - 300:
        errs.append("el parabrisas tiene que quedar entre el paragolpes y el techo de la cabina − 300 mm")
    if not g + 200 <= bf < ch:
        errs.append("el suelo de la caja tiene que quedar sobre el bastidor y por debajo del techo de la cabina")
    if ch >= H:
        errs.append("la cabina no puede ser más alta que la caja")
    if L - sb < 2000:
        errs.append("la caja tiene que medir al menos 2000 mm de largo")
    if axles[1] - (wr + 50) < sb:
        errs.append("la rueda trasera queda debajo de la cabina")
    _incoherent(errs)
    c = fo + wb / 2
    prof = ([[40, g]] + _arch(axles[0], wr, g) + _arch(axles[1], wr, g) +
            [[L, g], [L, H], [sb, H], [sb, bf], [cl, bf], [cl, ch - 60], [cl - 60, ch], [140, ch], [0, ch - 160],
             [0, g + 60]])

    def cuts(face):
        return [("cab_side", 0, cl, 0, ch), ("chassis", cl, L, 0, bf), ("box_side", sb, L, bf, H)]

    def extras(face, to_face, sfx):
        d0, d1 = 250.0, cl - 120                      # cabina avanzada: la puerta va encima de la rueda
        body.zone("glass_door" + sfx, "glass", face, to_face(_rect(d0 + 60, wsb, d1 - 60, ch - 180)),
                  f"Ventanilla {side_word('door_front', face)}", panel="cab_side" + sfx)
        body.zone("handle" + sfx, "no_print", face, to_face(_rect(d1 - 260, wsb - 220, d1 - 60, wsb - 160)),
                  "Manilla de la cabina", panel="cab_side" + sfx)
        st1 = min(d1, fo - wr - 50 - 40)                 # peldaños delante del paso de rueda
        if st1 - d0 > 150:
            body.zone("step" + sfx, "no_print", face, to_face(_rect(d0, g + 80, st1, min(bump, g + 300))),
                      "Peldaños de acceso", panel="cab_side" + sfx)
        body.zone("mirror" + sfx, "obstacle", face, to_face(_rect(-40, wsb + 100, 220, wsb + 700)),
                  f"Retrovisor {SIDE[face]}", role="mirror")

    body = _Body()
    body.sides(prof, c, cuts, extras, axles, wr)
    # frontal: la cabina y la caja que asoma por encima y por los lados
    fr = [[-cw / 2 + 60, g], [cw / 2 - 60, g], [cw / 2, g + 60], [cw / 2, bf], [W / 2, bf], [W / 2, H], [-W / 2, H],
          [-W / 2, bf], [-cw / 2, bf], [-cw / 2, g + 60]]
    body.face("front", "Frontal", fr)
    body.panel("bumper_front", "front", clip_rect(fr, -cw / 2, g, cw / 2, bump))
    body.panel("cab_front", "front", clip_rect(fr, -cw / 2, bump, cw / 2, ch))
    body.panel("box_front", "front", clip_rect(fr, -W / 2, ch, W / 2, H))
    if W - cw > 40:
        body.panel("box_front_edge_l", "front", clip_rect(fr, cw / 2, bf, W / 2, ch))
        body.panel("box_front_edge_r", "front", clip_rect(fr, -W / 2, bf, -cw / 2, ch))
    body.gap("front", "bumper_front", "cab_front", [[-cw / 2, bump], [cw / 2, bump]])
    body.gap("front", "cab_front", "box_front", [[-cw / 2, ch], [cw / 2, ch]])
    body.zone("windscreen", "glass", "front", _rect(-cw / 2 + 120, wsb, cw / 2 - 120, ch - 150), "Parabrisas",
              panel="cab_front")
    for side, sgn in (("l", 1), ("r", -1)):
        xs = sorted([sgn * (cw / 2 - 80), sgn * (cw / 2 - 400)])
        body.zone(f"headlight_{side}", "no_print", "front", _rect(xs[0], g + 60, xs[1], g + 220),
                  "Faro " + ("izquierdo" if side == "l" else "derecho"), panel="bumper_front")
    body.zone("grille", "no_print", "front", _rect(-cw * 0.3, bump + 60, cw * 0.3, max(bump + 160, wsb - 80)),
              "Rejilla", panel="cab_front")
    body.zone("plate_front", "no_print", "front", _rect(-260, g + 60, 260, g + 170), "Matrícula", panel="bumper_front")
    _tyres(body.zone, "front", cw, g)
    # trasera: la caja con dos hojas o persiana; debajo, la barra antiempotramiento
    rr = [[-W / 2 + 100, g], [W / 2 - 100, g], [W / 2 - 100, bf], [W / 2, bf], [W / 2, H], [-W / 2, H],
          [-W / 2, bf], [-W / 2 + 100, bf]]
    body.face("rear", "Trasera", rr)
    body.panel("bumper_rear", "rear", clip_rect(rr, -W, g, W, bf), printable=False,
               name="Barra antiempotramiento y pilotos")
    hdr = H - 120
    body.panel("rear_header", "rear", clip_rect(rr, -W, hdr, W, H))
    if q["rear_doors"] == "barn":
        body.panel("rear_door_l", "rear", clip_rect(rr, -W / 2, bf, 0, hdr))
        body.panel("rear_door_r", "rear", clip_rect(rr, 0, bf, W / 2, hdr))
        body.gap("rear", "rear_door_l", "rear_door_r", [[0, bf], [0, hdr]])
        body.gap("rear", "rear_door_l", "rear_header", [[-W / 2, hdr], [W / 2, hdr]])
        body.zone("handle_rear", "no_print", "rear", _rect(-60, bf + 500, 60, bf + 1300), "Cierres de las puertas",
                  panel="rear_door_r")
    else:
        body.panel("shutter", "rear", clip_rect(rr, -W / 2, bf, W / 2, hdr))
        body.gap("rear", "shutter", "rear_header", [[-W / 2, hdr], [W / 2, hdr]])
        body.zone("shutter_slats", "restricted", "rear", _rect(-W / 2 + 30, bf + 30, W / 2 - 30, hdr - 30),
                  "Lamas de la persiana (el vinilo se corta en cada junta)", panel="shutter")
    for side, x0 in (("l", -W / 2 + 120), ("r", W / 2 - 470)):
        body.zone(f"taillight_{side}", "no_print", "rear", _rect(x0, g + 40, x0 + 350, g + 200),
                  "Piloto " + ("izquierdo" if side == "l" else "derecho"), panel="bumper_rear")
    body.zone("plate_rear", "no_print", "rear", _rect(-260, g + 60, 260, g + 170), "Matrícula", panel="bumper_rear")
    _tyres(body.zone, "rear", W, g)
    # techo: cabina y caja, unidas por el bastidor
    cw2 = min(900.0, cw * 0.45) / 2
    tp = [[-W / 2, c - L], [W / 2, c - L], [W / 2, c - sb], [cw2, c - sb], [cw2, c - cl], [cw / 2, c - cl],
          [cw / 2, c - 120], [cw / 2 - 120, c], [-cw / 2 + 120, c], [-cw / 2, c - 120], [-cw / 2, c - cl],
          [-cw2, c - cl], [-cw2, c - sb], [-W / 2, c - sb]]
    body.face("top", "Techo", tp, ground=False)
    body.panel("cab_roof", "top", clip_rect(tp, -W, c - cl, W, c))
    body.panel("box_roof", "top", clip_rect(tp, -W, c - L, W, c - sb))
    return body.result({"length": L, "width": W, "height": H, "wheelbase": wb})


# ---------------------------------------------------------------------------------------------- autobús
BUS_PARAMS = {
    "length": ("Longitud", 5000, 15000), "width": ("Anchura (sin retrovisores)", 1800, 2600),
    "height": ("Altura", 2200, 4200), "wheelbase": ("Distancia entre ejes", 3000, 8000),
    "front_overhang": ("Voladizo delantero", 700, 3200),
    "ground_clearance": ("Altura del bajo de carrocería", 150, 500), "wheel_radius": ("Radio de la rueda", 300, 600),
    "bumper_height": ("Altura del paragolpes", 250, 700),
    "windscreen_bottom": ("Altura del borde inferior del parabrisas", 600, 1800),
    "front_rake": ("Inclinación del frontal (avance arriba)", 0, 800),
    "window_bottom": ("Altura del borde inferior de las ventanas", 900, 2200),
    "window_top": ("Altura del borde superior de las ventanas", 1600, 3600),
    "roof_width": ("Anchura del techo", 1600, 2600), "door_start": ("Comienzo de la puerta de entrada", 100, 4000),
    "door_width": ("Ancho de las puertas", 600, 1600), "doors": ("Puertas en el lado derecho", (1, 2)),
    "rear_window": ("Luna trasera", (True, False)),
}


def build_bus(params: dict) -> dict:
    """Autobús o minibús genérico: frontal casi vertical, banda continua de ventanas y puertas en el lado derecho."""
    q = check_params(params, BUS_PARAMS)
    L, W, H = q["length"], q["width"], q["height"]
    wb, fo, g, wr = q["wheelbase"], q["front_overhang"], q["ground_clearance"], q["wheel_radius"]
    wsb, rake, wb0, wt = q["windscreen_bottom"], q["front_rake"], q["window_bottom"], q["window_top"]
    bump, Wr, dw = g + q["bumper_height"], q["roof_width"], q["door_width"]
    axles = (fo, fo + wb)
    doors = [("entry_door", q["door_start"])]
    if q["doors"] == 2:
        doors.append(("mid_door", fo + wb / 2 - dw / 2))
    errs = []
    _common_checks(q, errs)
    if not bump < wsb < H - 500:
        errs.append("el parabrisas tiene que quedar entre el paragolpes y el techo − 500 mm")
    if not wsb <= wb0 < wt < H - 120:
        errs.append("las ventanas tienen que quedar entre el parabrisas y el techo")
    for _, s0 in doors:
        if _overlaps_arch(s0, s0 + dw, axles, wr):
            errs.append("una puerta cae sobre un paso de rueda")
        if s0 < rake + 100 or s0 + dw > L - 400:
            errs.append("una puerta no cabe en el lateral")
    if len(doors) == 2 and doors[0][1] + dw > doors[1][1] - 300:
        errs.append("las dos puertas se solapan")
    _incoherent(errs)
    c = fo + wb / 2
    prof = ([[40, g]] + _arch(axles[0], wr, g) + _arch(axles[1], wr, g) +
            [[L - 40, g], [L, g + 60], [L, H - 80], [L - 80, H], [rake + 80, H], [rake, H - 80], [0, wsb],
             [0, g + 60]])
    d1 = doors[0][1]

    def cuts(face):
        if face == "left":
            return [("side_front", 0, d1, 0, H), ("side_panel", d1, L, 0, H)]
        out, s = [("side_front", 0, d1, 0, H)], d1
        for pid, s0 in doors:
            if s0 > s:
                out.append(("side_mid", s, s0, 0, H))
            out.append((pid, s0, s0 + dw, 0, H))
            s = s0 + dw
        return out + [("side_rear", s, L, 0, H)]

    def owner(face, to_face, s, y):
        x, y = to_face([[s, y]])[0]
        return next((pid for pid, p in body.panels.items() if p["face"] == face and point_in(p["poly_mm"], x, y)),
                    None)

    def extras(face, to_face, sfx):
        x0, x1 = rake + 250, L - 250
        spans, s = [], x0
        if face == "right":
            for pid, s0 in doors:
                spans.append((s, s0 - 80))
                body.zone(f"glass_{pid}{sfx}", "glass", face, to_face(_rect(s0 + 60, bump + 150, s0 + dw - 60, wt)),
                          "Cristal de la " + NAMES[pid].lower(), panel=pid + sfx)
                body.zone(f"door_seal_{pid}{sfx}", "no_print", face,
                          to_face(_rect(s0 + dw / 2 - 25, g + 40, s0 + dw / 2 + 25, wt)),
                          "Junta central de la puerta (se abre)", panel=pid + sfx)
                s = s0 + dw + 80
        spans.append((s, x1))
        for k, (a, b) in enumerate(spans):
            if b - a > 200:
                body.zone(f"windows_{k}{sfx}", "glass", face, to_face(_rect(a, wb0, b, wt)), "Ventanas",
                          panel=owner(face, to_face, (a + b) / 2, (wb0 + wt) / 2))
        body.zone("mirror" + sfx, "obstacle", face, to_face(_rect(-60, wsb + 300, 160, wsb + 900)),
                  f"Retrovisor {SIDE[face]}", role="mirror")

    body = _Body()
    body.sides(prof, c, cuts, extras, axles, wr)
    body.front_bands(W, Wr, g, bump, wsb, H, H - 380, sign=230)
    body.rear_bands(W, Wr, g, bump, wb0, H, "rear_panel", glass=q["rear_window"])
    tp = _top(W, c, L, 100, 150)
    body.face("top", "Techo", tp, ground=False)
    body.panel("roof", "top", clip_rect(tp, -W, c - L, W, c - rake))
    if rake > 50:
        body.zone("windscreen_top", "glass", "top", _rect(-Wr / 2 + 60, c - rake, Wr / 2 - 60, c),
                  "Parabrisas (visto desde arriba)")
    return body.result({"length": L, "width": W, "height": H, "wheelbase": wb})


GENERATORS = {"van": (1, build_van, VAN_PARAMS), "car": (1, build_car, CAR_PARAMS),
              "box_truck": (1, build_box_truck, TRUCK_PARAMS), "bus": (1, build_bus, BUS_PARAMS)}
TEMPLATE_NAMES = {"van": "Furgoneta", "car": "Turismo", "box_truck": "Camión con caja", "bus": "Autobús"}


def generator_version(template: str) -> int | None:
    g = GENERATORS.get(template)
    return g[0] if g else None


def build(params: dict) -> dict:
    """Geometría de un vehículo paramétrico (`params["template"]` elige el generador)."""
    t = (params or {}).get("template")
    if t not in GENERATORS:
        raise ValueError(f"Plantilla paramétrica desconocida: {t!r}")
    return GENERATORS[t][1]({k: v for k, v in params.items() if k != "template"})
