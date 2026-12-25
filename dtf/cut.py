"""Corte de DTF PRODUCTION (sin Qt): el contorno de cada diseño y el de la plancha entera.

El contorno sale del **alfa del diseño preparado** (`production_core.alpha_outline`), separado `offset_mm` hacia fuera
y simplificado; todo en mm del diseño, con y hacia abajo. Se calcula a una resolución de trabajo propia
(`WORK_PPMM` px por mm, menos si el diseño es enorme): la posición de la línea es buena a ± 1 px de esa resolución
(0,05 mm en un diseño de hasta 20 cm). El archivo del diseño no se toca.

`features` busca salientes y entradas más finos de lo que el taller corta bien; se dice dónde están y no se arregla
nada solo. `sheet_paths` lleva los contornos a cada copia con la misma cuenta que la exportación
(`dtf.sheet.place_points`) y `write` los guarda en SVG, DXF o PDF con los escritores comunes de `production` (tinta
plana con el nombre que diga el taller). Es geometría: la cuchilla, la fuerza y el orden los pone la máquina.
"""
from __future__ import annotations

import copy
import math
import os

import numpy as np

import production_core as PC
from dtf import sheet as DSH
from textos import coma

MODES = {"shape": "Siguiendo la forma", "box": "Rectángulo alrededor"}
DEFAULTS = {"on": False, "mode": "shape", "offset_mm": 2.0, "holes": False, "simplify_mm": 0.1}
LIMITS = {"offset_mm": (0.0, 50.0), "simplify_mm": (0.0, 2.0)}
WORK_PPMM = 20.0          # px por mm al calcular el contorno…
WORK_SIDE = 4000          # …sin pasar de este lado
PREP_SIDE = 2048          # lado del diseño preparado del que se saca
PDF_MAX_MM = 5080.0       # 14 400 pt: lo que admite una página PDF sin escalas raras
FORMATS = {"svg": "SVG en mm", "dxf": "DXF en mm", "pdf": "PDF con tinta plana de corte"}
MAX_MARKS = 40


# ------------------------------------------------------------------ ajustes
def clean(s, partial: bool = False) -> dict:
    s = s if isinstance(s, dict) else {}
    out = {} if partial else copy.deepcopy(DEFAULTS)
    for k, dv in DEFAULTS.items():
        if k not in s:
            continue
        v = s[k]
        if isinstance(dv, bool):
            out[k] = bool(v)
        elif k == "mode":
            if v in MODES:
                out[k] = v
        else:
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if math.isfinite(f):
                out[k] = round(min(max(f, LIMITS[k][0]), LIMITS[k][1]), 3)
    return out


def effective(job: dict | None, design: dict | None, base: dict | None = None) -> dict:
    s = clean(base)
    s.update(clean(job, partial=True))
    s.update(clean(design, partial=True))
    return s


def from_profile(profile: dict | None) -> dict:
    """Lo que el taller ha dicho del corte (solo eso)."""
    from dtf import profile as DPF
    out = {}
    v = DPF.section(profile)["cut_offset_mm"]
    if v is not None:
        out["offset_mm"] = v
    if ((profile or {}).get("cut") or {}).get("required"):
        out["on"] = True
    return out


# ------------------------------------------------------------------ contorno de un diseño
class Cut:
    """Contorno de un diseño: `paths` = polilíneas cerradas en mm de su caja sin girar."""

    def __init__(self, paths: list, size_mm: tuple, settings: dict, ppmm: float, marks: list, pieces: int, small: int):
        self.paths = paths
        self.size_mm = size_mm
        self.settings = settings
        self.ppmm = ppmm
        self.marks = marks            # [{"kind": line|gap, "x", "y" (mm), "width_mm"}]
        self.pieces = pieces          # contornos de fuera
        self.small = small            # piezas de menos de 1 cm²

    @property
    def length_mm(self) -> float:
        return sum(math.dist(p[i - 1], p[i]) for p in self.paths for i in range(len(p)))

    @property
    def points(self) -> int:
        return sum(len(p) for p in self.paths)


def _area(p) -> float:
    a = np.asarray(p, float)
    x, y = a[:, 0], a[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


def outline(alpha: np.ndarray, size_mm, settings: dict | None = None, visible: int = 8) -> tuple[list, float]:
    """(polilíneas en mm, px por mm de trabajo). `visible` = hasta qué alfa no hay nada que imprimir."""
    import cv2
    s = clean(settings)
    w_mm, h_mm = float(size_mm[0]), float(size_mm[1])
    k = min(WORK_PPMM, WORK_SIDE / max(w_mm, h_mm, 1e-6))
    W, H = max(2, round(w_mm * k)), max(2, round(h_mm * k))
    # primero qué lleva tinta y luego la escala: así el borde no se corre con un umbral bajo
    a = (np.asarray(alpha) > visible).astype(np.uint8) * 255
    if s["mode"] == "box":
        bb, kx, ky = PC.alpha_stats(a)["bbox"], a.shape[1] / w_mm, a.shape[0] / h_mm
        if bb is None:
            return [], k
        o = s["offset_mm"]
        x0, y0, x1, y1 = bb[0] / kx - o, bb[1] / ky - o, bb[2] / kx + o, bb[3] / ky + o
        return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]], k
    shrink = a.shape[0] > H and a.shape[1] > W
    if a.shape != (H, W):
        a = cv2.resize(a, (W, H), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)
    kx, ky = W / w_mm, H / h_mm
    # al reducir, un trazo de medio píxel sigue contando (se corta alrededor de él, no por encima)
    cs = PC.alpha_outline(a, s["offset_mm"] * k, 64 if shrink else 127, min_area=2.0, simplify=max(0.7, s["simplify_mm"] * k),
                          holes=s["holes"])
    return [[(round((float(x) + 0.5) / kx, 4), round((float(y) + 0.5) / ky, 4)) for x, y in c] for c in cs], k


def features(paths: list, k: float, min_line_mm: float, min_gap_mm: float) -> list[dict]:
    """Salientes más finos que `min_line_mm` y entradas (o separaciones entre piezas) más estrechas que `min_gap_mm`,
    del más fino al más ancho. Una esquina viva no cuenta: solo lo que tiene cuerpo."""
    import cv2
    if not paths:
        return []
    pts = np.concatenate([np.asarray(p, float) for p in paths])
    pad = max(min_line_mm, min_gap_mm) + 1.0
    x0, y0 = pts.min(0) - pad
    x1, y1 = pts.max(0) + pad
    k = min(k, WORK_SIDE / max(x1 - x0, y1 - y0))
    m = np.zeros((int(math.ceil((y1 - y0) * k)), int(math.ceil((x1 - x0) * k))), np.uint8)
    cv2.fillPoly(m, [np.round((np.asarray(p, float) - (x0, y0)) * k).astype(np.int32) for p in paths], 1)
    out = []
    for kind, solid, least in (("line", m, min_line_mm), ("gap", 1 - m, min_gap_mm)):
        r = least * k / 2
        if r < 2:                                    # a esta resolución no se puede medir: ver `coarse`
            continue
        dist = cv2.distanceTransform(solid, cv2.DIST_L2, 5)
        core = (dist > r).astype(np.uint8)
        reach = cv2.distanceTransform(1 - core, cv2.DIST_L2, 5) if core.any() else np.full(m.shape, 1e9, np.float32)
        rest = ((solid > 0) & (reach > r + 1.5)).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(rest, 8)
        for i in range(1, n):
            if st[i, cv2.CC_STAT_AREA] < max(6.0, r * r):
                continue
            X, Y, w, h = st[i, :4]
            d = np.where(lab[Y:Y + h, X:X + w] == i, dist[Y:Y + h, X:X + w], 0)
            iy, ix = np.unravel_index(int(d.argmax()), d.shape)
            out.append({"kind": kind, "x": round(float((X + ix + 0.5) / k + x0), 2),
                        "y": round(float((Y + iy + 0.5) / k + y0), 2),
                        "width_mm": round(2 * float(d[iy, ix]) / k, 2)})
    return sorted(out, key=lambda f: f["width_mm"])


def coarse(k: float, *least) -> bool:
    """El diseño es tan grande que `least` mm no se pueden medir a la resolución de trabajo."""
    return any(v > 0 and v * k / 2 < 2 for v in least)


def design_cut(rec: dict, design: dict, settings: dict, profile: dict | None = None, cache=None, cancel=None):
    """(`Cut`, `dtf.prep.Result`) de un diseño del trabajo."""
    from dtf import prep as DP
    from dtf import profile as DPF
    dpi = DPF.dpi(profile)
    res = DP.prepare(rec, design, dpi, max_side=PREP_SIDE, cache=cache, cancel=cancel)
    size = design.get("size_mm") or [PC.mm_for_px(res.full_px[0], dpi), PC.mm_for_px(res.full_px[1], dpi)]
    return measure(res.img[..., 3], size, settings, profile), res


def measure(alpha: np.ndarray, size_mm, settings: dict, profile: dict | None = None) -> Cut:
    from dtf import profile as DPF
    s = clean(settings)
    paths, k = outline(alpha, size_mm, s, DPF.semi(profile)[0])
    marks = features(paths, k, DPF.get(profile, "cut_min_line_mm"), DPF.get(profile, "cut_min_gap_mm"))
    outer = paths
    if s["holes"] and s["mode"] == "shape":
        outer = outline(alpha, size_mm, dict(s, holes=False), DPF.semi(profile)[0])[0]
    return Cut(paths, (float(size_mm[0]), float(size_mm[1])), s, k, marks, len(outer),
               sum(1 for p in outer if _area(p) < 100.0))


def issues(design: dict, cut: Cut, profile: dict | None = None) -> list[dict]:
    """Incidencias del corte de un diseño (formato de production_core). `at` = dónde, en mm del diseño."""
    from dtf import profile as DPF
    name, did = design.get("name", ""), design.get("id")
    out = []

    def add(level, code, msg, why, fix, **kw):
        out.append(PC.issue(level, code, msg, where=name, why=why, fix=fix, design=did, **kw))
    if not cut.paths:
        add(PC.ERROR, "cut_empty", "No hay nada que contornear: el diseño está vacío.", "La plotter no tendría línea "
            "que seguir.", "Revisa «Quitar fondo» y «Transparencias» en Preparar.")
        return out
    least = {"line": DPF.get(profile, "cut_min_line_mm"), "gap": DPF.get(profile, "cut_min_gap_mm")}
    for kind, code, what, why, fix in (
            ("line", "cut_thin", "Trozo de corte muy fino", "Al cortar o pelar puede romperse o levantarse.",
             "Sube la distancia del corte, usa «Rectángulo alrededor» o engorda ese trazo en su editor."),
            ("gap", "cut_gap", "Entrada del corte muy estrecha", "La cuchilla puede pasar dos veces por el mismo sitio y "
             "romper el film.", "Sube la distancia del corte para que la entrada se cierre.")):
        ms = [m for m in cut.marks if m["kind"] == kind]
        for m in ms[:MAX_MARKS]:
            add(PC.WARNING, code, f"{what}: {coma(m['width_mm']):g} mm (límite {coma(least[kind]):g} mm), a {m['x']:.0f} mm de la "
                f"izquierda y {m['y']:.0f} mm de arriba.", why, fix, at=[m["x"], m["y"]], value=m["width_mm"])
        if len(ms) > MAX_MARKS:
            add(PC.WARNING, code + "_more", f"Y {len(ms) - MAX_MARKS} sitios más como los anteriores.", why, fix)
    if coarse(cut.ppmm, *least.values()):
        add(PC.INFO, "cut_coarse", "El diseño es muy grande: no se han podido medir los trazos y huecos más finos.",
            f"El contorno se calcula a {coma(cut.ppmm):.1f} puntos por mm.", "Míralos en la vista previa con zoom.")
    if cut.pieces > 1:
        add(PC.INFO, "cut_pieces", f"El corte sale en {cut.pieces} piezas sueltas" +
            (f" ({cut.small} de menos de 1 cm²)." if cut.small else "."), "Cada una se pela y se coloca aparte: pueden "
            "perder su sitio.", "Sube la distancia del corte para unirlas o usa «Rectángulo alrededor».")
    return PC.sort_issues(out)


# ------------------------------------------------------------------ plancha
def sheet_paths(doc: dict, sheet: dict, cuts: dict, mirror: bool = False) -> list[tuple[str, list]]:
    """[(id del elemento, polilíneas en mm de la plancha)]. `cuts` = {id de diseño: Cut}; los que no llevan corte no
    están en `cuts`. `mirror`: la plancha entera en espejo, como el archivo de imprimir."""
    D = {d["id"]: d for d in doc["designs"]}
    boxes = DSH.rects(sheet, D)
    out = []
    for it in sheet["items"]:
        c, d = cuts.get(it["design"]), D.get(it["design"])
        if c is None or it["id"] not in boxes:
            continue
        rot = (d.get("rotation", 0) + it["rot"]) % 360
        lines = [DSH.place_points(p, c.size_mm, rot, d.get("mirror", False), it["x"], it["y"]) for p in c.paths]
        if mirror:
            lines = [[(sheet["width_mm"] - x, y) for x, y in p] for p in lines]
        out.append((it["id"], lines))
    return out


def crossings(placed: list) -> list[tuple[str, str]]:
    """Copias cuyos cortes se pisan: la cuchilla entraría en la de al lado."""
    import cv2
    rows = []
    for iid, lines in placed:
        if lines:
            a = np.concatenate([np.asarray(p, float) for p in lines])
            rows.append((iid, lines, a.min(0), a.max(0)))
    rows.sort(key=lambda r: r[2][1])
    out = []
    for i, (a, la, a0, a1) in enumerate(rows):
        for b, lb, b0, b1 in rows[i + 1:]:
            if b0[1] >= a1[1]:
                break                                  # ordenadas por arriba: ya no hay más que toquen
            lo, hi = np.maximum(a0, b0), np.minimum(a1, b1)
            if (hi - lo <= 0.02).any():
                continue
            k = min(10.0, 1500 / float((hi - lo).max()))
            size = np.maximum(np.ceil((hi - lo) * k).astype(int), 1)
            ms = []
            for lines in (la, lb):
                m = np.zeros((size[1], size[0]), np.uint8)
                cv2.fillPoly(m, [np.round((np.asarray(p, float) - lo) * k).astype(np.int32) for p in lines], 1)
                ms.append(m)
            if int((ms[0] & ms[1]).sum()) > 4:
                out.append((a, b))
    return out


def sheet_issues(doc: dict, sheet: dict, placed: list) -> list[dict]:
    """Incidencias del corte de la plancha: cortes que se pisan o se salen del film."""
    names = {it["id"]: _item_name(doc, it) for it in sheet["items"]}
    out = []
    cr = crossings(placed)
    if cr:
        a, b = cr[0]
        out.append(PC.issue(PC.ERROR, "cut_cross", f"El corte de {PC.n_of(len(cr), 'pareja', 'parejas')} de copias se pisa: por ejemplo "
                            f"{names[a]} y {names[b]}.", where=sheet["name"],
                            why="La cuchilla cortaría dentro de la copia de al lado.",
                            fix="Pulsa «Colocar automáticamente» en Planchas (cuenta con el corte), sepáralas a mano o baja la distancia del corte.",
                            sheet=sheet["id"], items=sorted({x for p in cr for x in p})))
    L = DSH.used_length(sheet, {d["id"]: d for d in doc["designs"]})
    bad = [i for i, lines in placed if any(x < -0.01 or y < -0.01 or x > sheet["width_mm"] + 0.01 or y > L + 0.01
                                           for p in lines for x, y in p)]
    if bad:
        out.append(PC.issue(PC.ERROR, "cut_outside", f"El corte de {PC.n_of(len(bad), 'copia', 'copias')} se sale del film.",
                            where=sheet["name"], why="La máquina no puede cortar fuera del material.",
                            fix="Sube el margen de la plancha o baja la distancia del corte.", sheet=sheet["id"],
                            items=bad))
    return out


def _item_name(doc: dict, item: dict) -> str:
    return next((f"«{d['name']}»" for d in doc["designs"] if d["id"] == item["design"]), "?")


def write(placed: list, width_mm: float, length_mm: float, path: str, profile: dict | None = None, name: str = ""
          ) -> str:
    """Guarda el corte de una plancha en SVG, DXF o PDF (por la extensión), a su medida y sin nada más."""
    import production as PR
    prof = PR.normalize_profile(profile or {})
    paths = [("cut", lines, True) for _, lines in placed if lines]
    if not paths:
        raise ValueError("No hay ningún corte que guardar en esta plancha.")
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext == "svg":
        return PR.write_tech_svg(paths, width_mm, length_mm, path, prof)
    if ext == "dxf":
        return PR.write_tech_dxf(paths, width_mm, length_mm, path, prof)
    if ext == "pdf":
        if max(width_mm, length_mm) > PDF_MAX_MM:
            raise ValueError(f"Un PDF no admite páginas de más de {coma(PDF_MAX_MM / 1000):g} m. Guarda el corte en DXF o SVG.")
        PR.write_tech_pdf(paths, width_mm, length_mm, path, prof, 0.0, name, "DTF")
        return path
    raise ValueError("El corte se guarda en SVG, DXF o PDF.")
