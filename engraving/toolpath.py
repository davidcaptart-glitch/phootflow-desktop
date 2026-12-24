"""Del diseño y sus operaciones al recorrido del láser (QtGui sin ventanas). Nada de aquí habla con una máquina.

`build(doc, vd, máquina, sitio)` → `Plan`: por cada operación, en orden, los movimientos en mm de la mesa (el cero abajo a la
izquierda, la y hacia arriba): `moves` = matriz de filas (x, y, s, g) = ir a (x, y) con la potencia s (0..1 de la máxima);
g = 0 desplazamiento con el láser apagado, g = 1 a la velocidad de la operación.

- **Relleno e imagen**: líneas de ida y vuelta. Antes y después de cada una, la máquina acelera y frena con el láser apagado
  (`machine.overscan`). Las formas del mismo color que se pisan se graban una vez. La imagen sale de su tramado
  (`imageprep`), punto a punto.
- **Línea y corte**: siguen el contorno, empezando por lo más cercano; en un corte, primero lo de dentro (los agujeros).
- **El corte va siempre al final**, diga lo que diga el orden: una pieza suelta se mueve.
- **Seguridad** (`issues`): sin potencia, velocidad o datos de la máquina, con un material prohibido o fuera de la mesa hay
  error y `gcode` no escribe nada. Los valores que faltan nunca se inventan.
- **Tiempo** (`Plan.seconds`): calculado, no medido. Sin la aceleración de la máquina sale corto, y se dice.

**No se ha probado en ninguna máquina.**"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath, QTransform

import vector_export as VX
import vector_geom as VG
import vector_render as VR
from engraving import imageprep as IP
from engraving import machine as MC
from engraving import materials as MT
from engraving import operations as OP
from engraving import products as PR
from textos import coma

FINE = 50.0                    # puntos por mm al pasar curvas a tramos (error < 0,01 mm)
MIN_MM = 0.005
GAP_MM = 25.0                  # un hueco mayor se salta deprisa en vez de recorrerlo despacio
NEAR_MM = 5.0                  # lo grabado a menos de esto del corte puede oscurecerse
SMOOTH = math.cos(math.radians(20))
EPS = 1e-6


@dataclass
class Leg:
    op: dict
    moves: np.ndarray
    lines: int = 0
    open_paths: int = 0
    over: float = 0.0
    step: float = 0.0          # mm entre línea y línea (relleno e imagen)
    times: np.ndarray = field(default_factory=lambda: np.zeros(0))

    @property
    def seconds(self) -> float:
        return float(self.times.sum())


@dataclass
class Plan:
    legs: list[Leg]
    issues: list[dict]
    size: tuple                # mm de la pieza
    place: tuple               # su esquina de abajo a la izquierda en la mesa
    machine: dict

    @property
    def ok(self) -> bool:
        return bool(self.legs) and not any(i["level"] == "error" for i in self.issues)

    @property
    def seconds(self) -> float:
        return sum(x.seconds for x in self.legs)

    @property
    def exact_time(self) -> bool:
        """¿Se conoce la aceleración? Aun así es una estimación."""
        return bool(self.machine.get("accel"))


def time_text(s: float) -> str:
    """«Unos 52 min». Siempre como estimación."""
    if s < 60:
        return "Menos de 1 min"
    m = int(round(s / 60))
    return f"Unos {m} min" if m < 60 else f"Unas {m // 60} h" + (f" {m % 60} min" if m % 60 else "")


# ------------------------------------------------------------------ leer el diseño
class _Photo:
    __slots__ = ("node", "m", "rect", "rgba")

    def __init__(self, node, m, rect, rgba=None):
        self.node, self.m, self.rect, self.rgba = node, m, rect, rgba


class _Walk(VX._Walker):
    """El recorrido de los exportadores (visibilidad, simetría, recortes, texto en contornos), con las fotos por su nodo y
    los trazos de ancho variable por su línea central: el láser sigue la línea, no su grosor."""

    def content(self, n, m, op) -> None:
        t = n.get("type")
        if t == "image":
            self.ops.append(_Photo(n, m, (n["x"], n["y"], n["w"], n["h"])))
            return
        if t == "raster":
            k = len(self.ops)
            super().content(n, m, op)
            for i in range(k, len(self.ops)):
                self.ops[i] = _photo_of(self.ops[i], n)
            return
        if (n.get("style") or {}).get("width"):
            n = dict(n, style={k: v for k, v in n["style"].items() if k != "width"})
        super().content(n, m, op)

    def raster(self, nodes, m, paint) -> None:
        k = len(self.ops)
        super().raster(nodes, m, paint)
        for i in range(k, len(self.ops)):
            self.ops[i] = _photo_of(self.ops[i], nodes[0])


def _photo_of(im, node) -> _Photo:
    from PySide6.QtGui import QImage
    q = im.img.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 4]
    return _Photo(node, im.m, im.rect, a.reshape(q.height(), q.width(), 4).copy())


def _polys(path: QPainterPath, k: float) -> list[np.ndarray]:
    """Tramos rectos de un trazado, en sus unidades. `k` = puntos de cálculo por unidad."""
    out = []
    for poly in path.toSubpathPolygons(QTransform.fromScale(k, k)):
        a = np.array([(p.x(), p.y()) for p in poly], float) / k
        if len(a) > 1:
            keep = np.r_[True, np.abs(np.diff(a, axis=0)).max(1) > 1e-9]
            a = a[keep]
        if len(a) > 1:
            out.append(a)
    return out


def _is_closed(a: np.ndarray) -> bool:
    return len(a) > 3 and np.hypot(*(a[0] - a[-1])) < 1e-3


# ------------------------------------------------------------------ líneas
@dataclass
class _Row:
    p: tuple                   # un punto de la línea
    u: tuple                   # hacia dónde
    spans: np.ndarray          # (desde, hasta, potencia) a lo largo


def _scan(shapes: list[tuple], step: float) -> list[_Row]:
    """Barrido horizontal de las formas [(polígonos, regla par-impar)], juntando lo que se pisa."""
    per: dict = {}
    for polys, odd in shapes:
        segs = []
        for a in polys:
            b = np.vstack([a, a[:1]])
            segs.append(np.hstack([b[:-1], b[1:]]))
        e = np.vstack(segs)
        e = e[e[:, 1] != e[:, 3]]
        if not len(e):
            continue
        up = np.where(e[:, 3] > e[:, 1], 1, -1)
        lo, hi = np.minimum(e[:, 1], e[:, 3]), np.maximum(e[:, 1], e[:, 3])
        r0 = np.ceil(lo / step - .5).astype(int)
        n = np.maximum(0, np.ceil(hi / step - .5).astype(int) - r0)
        i = np.repeat(np.arange(len(e)), n)
        row = np.repeat(r0, n) + (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n))
        y = (row + .5) * step
        x = e[i, 0] + (y - e[i, 1]) * (e[i, 2] - e[i, 0]) / (e[i, 3] - e[i, 1])
        o = np.lexsort((x, row))
        row, x, d = row[o], x[o], up[i][o]
        cut = np.flatnonzero(np.diff(row)) + 1
        for rr, xs, ds in zip(np.split(row, cut), np.split(x, cut), np.split(d, cut)):
            if not len(rr):
                continue
            inside = (np.arange(1, len(xs) + 1) % 2 == 1) if odd else np.cumsum(ds) != 0
            k = np.flatnonzero(inside[:-1])
            per.setdefault(int(rr[0]), []).append(np.c_[xs[k], xs[k + 1]])
    out = []
    for r in sorted(per):
        s = _union(np.vstack(per[r]))
        if len(s):
            out.append(_Row((0.0, (r + .5) * step), (1.0, 0.0), np.c_[s, np.ones(len(s))]))
    return out


def _union(s: np.ndarray) -> np.ndarray:
    s = s[np.argsort(s[:, 0], kind="stable")]
    end = np.maximum.accumulate(s[:, 1])
    new = np.r_[True, s[1:, 0] > end[:-1] + MIN_MM]
    i = np.flatnonzero(new)
    s = np.c_[s[i, 0], end[np.r_[i[1:] - 1, len(s) - 1]]]
    return s[s[:, 1] - s[:, 0] > MIN_MM]


def _photo_rows(res, m, rect) -> list[_Row]:
    """Las líneas de una foto ya tramada: cada fila de puntos, por la matriz con que está colocada."""
    img = res.image
    h, w = img.shape
    x, y, rw, rh = rect

    def at(px, py):
        return m[0] * px + m[2] * py + m[4], m[1] * px + m[3] * py + m[5]
    (ax, ay), (bx, by) = at(x, y), at(x + rw, y)
    L = math.hypot(bx - ax, by - ay)
    if L < MIN_MM:
        return []
    u, dx = ((bx - ax) / L, (by - ay) / L), L / w
    out = []
    dark = 255 - img.astype(np.int16)
    for r in np.flatnonzero(dark.any(1)):
        v = dark[r]
        c = np.r_[0, np.flatnonzero(np.diff(v)) + 1, w]
        val = v[c[:-1]]
        on = val > 0
        out.append(_Row(at(x, y + (r + .5) * rh / h), u, np.c_[c[:-1][on] * dx, c[1:][on] * dx, val[on] / 255.0]))
    return out


def _clip_rows(rows: list[_Row], clips: list) -> list[_Row]:
    """Lo que queda de cada línea dentro de los recortes (polígonos y su regla)."""
    out = []
    for r in rows:
        s = r.spans
        for polys, odd in clips:
            n = (-r.u[1], r.u[0])
            xs = []
            for a in polys:
                b = np.vstack([a, a[:1]]) - np.array(r.p)
                t, d = b @ np.array(r.u), b @ np.array(n)
                i = np.flatnonzero((d[:-1] > 0) != (d[1:] > 0))
                xs += [(t[j] + (t[j + 1] - t[j]) * d[j] / (d[j] - d[j + 1]), 1 if d[j + 1] > d[j] else -1) for j in i]
            xs.sort()
            keep, w = [], 0
            for j, (t, d) in enumerate(xs[:-1]):
                w += d
                if (j % 2 == 0) if odd else w:
                    keep.append((t, xs[j + 1][0]))
            got = [(max(a, c), min(b, d), p) for a, b, p in s for c, d in keep if min(b, d) - max(a, c) > MIN_MM]
            s = np.array(sorted(got)).reshape(-1, 3)
        if len(s):
            out.append(_Row(r.p, r.u, s))
    return out


def _weave(rows: list[_Row], over: float, power: float, passes: int) -> tuple[np.ndarray, int]:
    """Ida y vuelta, con carrerilla apagada a cada lado."""
    out, n = [], 0
    for _ in range(passes):
        for r in rows:
            s = r.spans
            cut = np.flatnonzero(s[1:, 0] - s[:-1, 1] > max(GAP_MM, 4 * over)) + 1
            parts = np.split(s, cut)
            back = n % 2 == 1
            for q in (reversed(parts) if back else parts):
                t = _row_moves(q[::-1][:, [1, 0, 2]] if back else q, -over if back else over, power)
                out.append(np.c_[r.p[0] + t[:, 0] * r.u[0], r.p[1] + t[:, 0] * r.u[1], t[:, 1:]])
            n += 1
    return (np.vstack(out) if out else np.zeros((0, 4))), n


def _row_moves(s: np.ndarray, over: float, power: float) -> np.ndarray:
    """(t, potencia, g): deprisa hasta la carrerilla, y despacio con el láser solo donde toca."""
    k = len(s)
    t, p = np.empty(2 * k), np.zeros(2 * k)
    t[0::2], t[1::2] = s[:, 0], s[:, 1]                             # apagado hasta donde empieza, encendido hasta donde acaba
    p[1::2] = s[:, 2] * power
    t = np.r_[s[0, 0] - over, t, s[-1, 1] + over]
    p = np.r_[0.0, p, 0.0]
    g = np.r_[0.0, np.ones(len(t) - 1)]
    keep = np.r_[True, np.abs(np.diff(t)) > EPS]
    return np.c_[t, p, g][keep]


# ------------------------------------------------------------------ contornos
def _clip_line(a: np.ndarray, clips: list[QPainterPath], polys: list) -> list[np.ndarray]:
    pieces = [a]
    for path, (pp, _odd) in zip(clips, polys):
        e = np.vstack([np.hstack([np.vstack([q, q[:1]])[:-1], np.vstack([q, q[:1]])[1:]]) for q in pp]) if pp else \
            np.zeros((0, 4))
        out = []
        for a in pieces:
            cur: list = []
            for p, q in zip(a[:-1], a[1:]):
                d, f = q - p, e[:, 2:] - e[:, :2]
                den = d[0] * f[:, 1] - d[1] * f[:, 0]
                g = np.abs(den) > 1e-12
                w = e[g, :2] - p
                t = (w[:, 0] * f[g, 1] - w[:, 1] * f[g, 0]) / den[g]
                v = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den[g]
                ts = np.unique(np.r_[0.0, t[(t > 0) & (t < 1) & (v >= 0) & (v <= 1)], 1.0])
                for t0, t1 in zip(ts[:-1], ts[1:]):
                    mid = p + d * (t0 + t1) / 2
                    if path.contains(QPointF(*mid)):
                        if not cur:
                            cur = [p + d * t0]
                        cur.append(p + d * t1)
                    elif cur:
                        out.append(np.array(cur))
                        cur = []
            if cur:
                out.append(np.array(cur))
        pieces = out
    return pieces


def _depths(polys: list[np.ndarray]) -> np.ndarray:
    """Cuántos contornos cerrados tiene cada uno alrededor."""
    import cv2
    dep = np.zeros(len(polys), int)
    box = np.array([(*a.min(0), *a.max(0)) for a in polys])
    for i, a in enumerate(polys):
        if not _is_closed(a):
            continue
        q = a.astype(np.float32).reshape(-1, 1, 2)
        for j in np.flatnonzero((box[:, 0] > box[i, 0]) & (box[:, 1] > box[i, 1]) & (box[:, 2] < box[i, 2]) &
                                (box[:, 3] < box[i, 3])):
            if cv2.pointPolygonTest(q, (float(polys[j][0, 0]), float(polys[j][0, 1])), False) > 0:
                dep[j] += 1
    return dep


def _order(polys: list[np.ndarray], inner_first: bool) -> list[np.ndarray]:
    """Del más cercano al siguiente; los abiertos, por la punta que pille antes; los cerrados, por su punto más próximo."""
    dep = _depths(polys) if inner_first and len(polys) > 1 else np.zeros(len(polys), int)
    out, at = [], np.zeros(2)
    for level in sorted(set(dep), reverse=True):
        left = [polys[i] for i in np.flatnonzero(dep == level)]
        a, b = np.array([p[0] for p in left]), np.array([p[-1] for p in left])
        live = np.ones(len(left), bool)
        for _ in left:
            da, db = np.hypot(*(a - at).T), np.hypot(*(b - at).T)
            d = np.where(live, np.minimum(da, db), np.inf)
            i = int(d.argmin())
            live[i] = False
            p = left[i]
            if _is_closed(p):
                k = int(np.hypot(*(p[:-1] - at).T).argmin())
                p = np.vstack([p[k:-1], p[:k + 1]])
            elif db[i] < da[i]:
                p = p[::-1]
            out.append(p)
            at = p[-1]
    return out


def _follow(polys: list[np.ndarray], power: float, passes: int) -> np.ndarray:
    out = []
    for a in polys:
        shut, runs = _is_closed(a), [a]
        for n in range(1, passes):
            runs.append(a[1:] if shut else (a[::-1] if n % 2 else a)[1:])   # abierta: vuelve por el mismo sitio
        p = np.vstack(runs)
        m = np.c_[p, np.full(len(p), power), np.ones(len(p))]
        m[0, 2:] = 0.0
        out.append(m)
    return np.vstack(out) if out else np.zeros((0, 4))


# ------------------------------------------------------------------ todo junto
def _issue(level, code, text, detail="", op=None) -> dict:
    return {"level": level, "code": code, "text": text, "detail": detail, "op": op}


def _mm(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " mm"


def _before(doc: dict, mc: dict) -> list[dict]:
    """Lo que se sabe sin calcular nada: material, máquina y valores de cada operación."""
    out = []
    mat = doc.get("material")
    if mat:
        ty = MT.type_of(mat.get("type"))
        if ty["laser"] == "no":
            out.append(_issue("error", "material", f"{mat['name']}: no se debe grabar ni cortar con láser",
                              ty.get("warn", "") + " No se prepara ningún archivo."))
        elif ty.get("warn"):                                        # también lo que es apto puede tener su aviso
            out.append(_issue("warn", "material", mat["name"], ty.get("warn", "")))
    else:
        out.append(_issue("warn", "material", "No has dicho de qué material es la pieza",
                          "Hay materiales que sueltan gases tóxicos con el láser, como el PVC. Dilo para poder avisarte."))
    lack = MC.missing(mc)
    if lack:
        out.append(_issue("error", "machine", "Faltan datos de tu láser", "Falta " + ", ".join(lack) + "."))
    if mc["laser_mode"] is not True:
        out.append(_issue("error", "laser_mode", "El modo láser de la máquina está apagado" if mc["laser_mode"] is False
                          else "No se sabe si tu máquina tiene encendido el modo láser",
                          "Es el ajuste $32 = 1. Sin él, el láser puede quedarse encendido con la máquina parada."))
    if PR.rotary(doc["product"]):
        out.append(_issue("error", "rotary", "Las piezas redondas con rotativo aún no se preparan",
                          "Puedes sacar el SVG y usar el programa de tu láser."))
    for o in doc["operations"]:
        if not o.get("enabled") or o.get("missing"):
            continue
        lack = [t for k, t in (("power", "la potencia"), ("speed", "la velocidad")) if not o.get(k)]
        if o["kind"] in MT.NEEDS_INTERVAL and not o.get("interval_mm"):
            lack.append("la separación entre líneas")
        if lack:
            out.append(_issue("error", "values", f"{o['name']}: falta {' y '.join(lack)}",
                              "Sin eso no se prepara. PhootFlow no lo inventa: haz una rejilla de prueba.", o["id"]))
        elif mc["max_speed"] and o["speed"] > mc["max_speed"]:
            out.append(_issue("warn", "speed", f"{o['name']}: tu máquina no llega a {coma(o['speed']):g} mm/min",
                              f"Irá a {coma(mc['max_speed']):g}, que es su máximo.", o["id"]))
    return out


def center(doc: dict, mc: dict) -> tuple[float, float]:
    """El sitio que deja la pieza en medio de la mesa."""
    w, h = PR.flat_size_mm(doc["product"])
    return max(0.0, ((mc.get("w_mm") or w) - w) / 2), max(0.0, ((mc.get("h_mm") or h) - h) / 2)


def build(doc: dict, vd: dict, machine: dict, place: tuple = (0.0, 0.0), cancel=lambda: False) -> Plan:
    """El recorrido entero. Con valores que faltan se calculan solo las operaciones que se puedan, para la vista previa;
    `Plan.ok` dice si se puede escribir el archivo."""
    mc = MC.clean(machine)
    vd = PR.strip_guides(vd)
    ab = vd["artboards"][0]
    k = 1 / PR.MM_PX
    size = (ab["w"] * k, ab["h"] * k)
    # del mundo de Vector a mm de la mesa: la y se da la vuelta
    W = [k, 0, 0, -k, place[0] - ab["x"] * k, place[1] + size[1] + ab["y"] * k]
    issues = _before(doc, mc)
    rep = VX.Report()
    items = _Walk((ab["x"], ab["y"], ab["w"], ab["h"]), 300.0, rep).doc(vd)
    active = [o for o in doc["operations"] if o.get("enabled") and not o.get("missing")]
    if [o["kind"] == "cut" for o in active] != sorted(o["kind"] == "cut" for o in active):
        issues.append(_issue("info", "order", "El corte se deja para el final",
                             "Así la pieza no se mueve mientras se graba."))
    active.sort(key=lambda o: o["kind"] == "cut")
    shapes: dict = {}
    clips: list = []
    for it in items:
        if isinstance(it, VX._Clip):
            if it.path is None:
                clips.pop()
            else:
                c = VR.qtransform(W).map(it.path)
                clips.append((c, (_polys(c, FINE), c.fillRule().value == 0)))
        elif isinstance(it, _Photo):
            it.m = VG.mul(W, it.m)
            shapes.setdefault("image", []).append((it, list(clips)))
        else:
            path = VR.qtransform(VG.mul(W, it.m)).map(it.path)
            for src, paint in (("fill", it.fill), ("line", it.stroke and it.stroke.get("stroke"))):
                c = OP._hex(paint)
                if c:
                    shapes.setdefault(f"{src}:{c}", []).append((path, list(clips)))
    for note in rep.ignored:
        if note.startswith(("opacidad", "color con transparencia", "transparencia")):
            issues.append(_issue("info", "alpha", "Hay partes con transparencia",
                                 "El láser las graba con la misma fuerza que las demás."))
            break
    legs = []
    for o in active:
        if cancel():
            break
        if not o.get("power") or not o.get("speed") or o["kind"] == "fill" and not o.get("interval_mm"):
            continue
        leg = _leg(doc, o, shapes.get(o["key"], []), size, mc, issues)
        if leg is not None and len(leg.moves):
            leg.times = _times(leg, mc)
            legs.append(leg)
    if not legs and not any(i["level"] == "error" for i in issues):
        issues.append(_issue("error", "empty", "No hay nada que grabar", "Dibuja algo o activa una operación."))
    at = np.zeros(2)
    for leg in legs:                                              # el viaje desde donde acabó la anterior
        leg.times[0] = _run_time(float(np.hypot(*(leg.moves[0, :2] - at))), mc["max_speed"] or leg.op["speed"], mc)
        at = leg.moves[-1, :2]
    _limits(legs, issues, size, place, mc)
    _near_cut(legs, issues, size, place)
    rank = {"error": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: rank[i["level"]])
    return Plan(legs, issues, size, tuple(place), mc)


def _leg(doc, o, found, size, mc, issues) -> Leg | None:
    power, passes = o["power"] / 100.0, int(o.get("passes") or 1)
    over = MC.overscan(mc, o["speed"])
    if o["kind"] in ("fill", "image"):
        if over is None:
            over = 0.0
            if not any(i["code"] == "accel" for i in issues):
                issues.append(_issue("warn", "accel", "No se sabe cuánto tarda tu máquina en coger velocidad",
                                     "Sin la aceleración ($120 y $121) no se deja espacio para frenar: los bordes pueden "
                                     "quedar más oscuros, y el tiempo calculado se queda corto."))
        rows, step = [], o.get("interval_mm") or 0.0
        if o["kind"] == "image":
            for ph, cl in found:
                try:
                    a, b, c, d = ph.m[:4]
                    mm = (ph.rect[2] * math.hypot(a, b), ph.rect[3] * math.hypot(c, d))
                    res = IP.render(doc, dict(ph.node, size_mm=mm), src=ph.rgba)
                except (OSError, ValueError) as e:
                    issues.append(_issue("error", "photo", f"No se puede leer una foto: {ph.node.get('name') or 'Imagen'}",
                                         str(e), o["id"]))
                    continue
                step = mm[1] / res.image.shape[0]
                got = _photo_rows(res, ph.m, ph.rect)
                rows += _clip_rows(got, [x[1] for x in cl]) if cl else got
        else:
            shp = []
            for path, cl in found:
                for c, _p in cl:
                    path = path.intersected(c)
                pp = _polys(path, FINE)
                if pp:
                    shp.append((pp, path.fillRule().value == 0))
            rows = _scan(shp, o["interval_mm"])
        mv, n = _weave(rows, over, power, passes)
        return Leg(o, mv, n, 0, over, step)
    polys = []
    for path, cl in found:
        for a in _polys(path, FINE):
            polys += _clip_line(a, [c for c, _p in cl], [p for _c, p in cl]) if cl else [a]
    loose = sum(not _is_closed(a) for a in polys)
    if o["kind"] == "cut" and loose:
        issues.append(_issue("warn", "open_cut", f"{o['name']}: {loose} {'línea no se cierra' if loose == 1 else 'líneas no se cierran'}",
                             "Ahí la pieza no se soltará.", o["id"]))
    polys = _order(polys, o["kind"] == "cut")
    return Leg(o, _follow(polys, power, passes), len(polys), loose)


# ------------------------------------------------------------------ mesa y tiempo
def _limits(legs, issues, size, place, mc) -> None:
    if not mc["w_mm"] or not mc["h_mm"]:
        return
    W, H = mc["w_mm"], mc["h_mm"]
    x, y = place
    out = [(t, v) for t, v in (("la izquierda", -x), ("abajo", -y), ("la derecha", x + size[0] - W),
                               ("arriba", y + size[1] - H)) if v > EPS]
    if out:
        issues.append(_issue("warn", "piece", "La pieza se sale de la mesa por " + " y por ".join(t for t, _v in out),
                             f"Sobran {_mm(max(v for _t, v in out))}. Solo se puede si lo que se graba cabe."))
    for leg in legs:
        a, b = leg.moves[:, :2].min(0), leg.moves[:, :2].max(0)
        out = [(t, v) for t, v in (("la izquierda", -a[0]), ("abajo", -a[1]), ("la derecha", b[0] - W),
                                   ("arriba", b[1] - H)) if v > 1e-3]
        if out:
            lit = leg.moves[leg.moves[:, 2] > 0, :2]
            run = leg.over and len(lit) and lit.min() >= 0 and (lit.max(0) <= (W, H)).all()
            issues.append(_issue("error", "table", f"{leg.op['name']}: no cabe en la mesa por " +
                                 " y por ".join(t for t, _v in out),
                                 (f"Lo grabado sí cabe, pero la máquina necesita {_mm(leg.over)} a cada lado para frenar. "
                                  if run else "") + f"Faltan {_mm(max(v for _t, v in out))}. Mueve la pieza.", leg.op["id"]))
    box = [(place[0], place[1]), (place[0] + size[0], place[1] + size[1])]
    far = [leg.op["name"] for leg in legs if len(p := leg.moves[leg.moves[:, 2] > 0, :2]) and
           ((p < np.array(box[0]) - .05).any() or (p > np.array(box[1]) + .05).any())]
    if far:
        issues.append(_issue("warn", "outside", "Hay dibujo fuera de la pieza", ", ".join(far) + ": el láser grabaría la mesa."))


def lit_segments(leg: Leg, plan_place: tuple, size: tuple) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Lo que quema, en mm de la pieza vista de frente (el cero arriba a la izquierda): (desde, hasta, potencia)."""
    on = leg.moves[:, 2] > 0
    p = np.vstack([leg.moves[:1, :2], leg.moves[:-1, :2]])
    org, flip = np.array([plan_place[0], plan_place[1] + size[1]]), np.array([1.0, -1.0])
    return (p[on] - org) * flip, (leg.moves[on, :2] - org) * flip, leg.moves[on, 2]


def _near_cut(legs, issues, size, place) -> None:
    """Lo que se graba pegado a un corte: el calor oscurece el canto. Cada aviso lleva `at`, dónde (mm de la pieza)."""
    import cv2
    cuts = [x for x in legs if x.op["kind"] == "cut"]
    if not cuts:
        return
    k = min(10.0, math.sqrt(6e6 / max(1.0, size[0] * size[1])))        # puntos por mm: con piezas enormes, menos fino
    h, w = max(1, math.ceil(size[1] * k)) + 1, max(1, math.ceil(size[0] * k)) + 1

    def paint(leg):
        m = np.zeros((h, w), np.uint8)
        a, b, _s = lit_segments(leg, place, size)
        s = np.clip(np.stack([a, b], 1) * k, -4 * max(w, h), 4 * max(w, h))
        cv2.polylines(m, list(np.round(s * 16).astype(np.int32)), False, 255, 1, cv2.LINE_8, 4)
        return m
    cut = np.zeros((h, w), np.uint8)
    for leg in cuts:
        cut |= paint(leg)
    if not cut.any():
        return
    dist = cv2.distanceTransform(255 - cut, cv2.DIST_L2, 5) / k
    for leg in legs:
        if leg.op["kind"] == "cut":
            continue
        d = np.where(paint(leg) > 0, dist, np.inf)
        i = int(d.argmin())
        mm = float(d.flat[i])
        if mm > NEAR_MM + 1.5 / k:
            continue
        it = _issue("warn", "near_cut", f"{leg.op['name']}: muy cerca del corte, " +
                    ("a menos de 1 mm" if mm < 1 else f"a {_mm(round(mm * 2) / 2)}"),
                    "El canto se puede oscurecer.", leg.op["id"])
        it["at"] = ((i % w) / k, (i // w) / k)
        issues.append(it)


def _run_time(length: float, speed: float, mc: dict) -> float:
    """Un tramo desde parado hasta parado: acelera, va a su velocidad y frena."""
    v = min(speed, mc["max_speed"] or speed) / 60.0
    if length <= 0 or v <= 0:
        return 0.0
    a = mc["accel"]
    if not a:
        return length / v
    return 2 * math.sqrt(length / a) if length < v * v / a else length / v + v / a


def _times(leg: Leg, mc: dict) -> np.ndarray:
    """Segundos de cada movimiento. Los seguidos casi en línea recta cuentan como un solo tramo."""
    mv = leg.moves
    d = np.diff(np.vstack([mv[:1, :2], mv[:, :2]]), axis=0)
    n = np.hypot(*d.T)
    u = d / np.maximum(n, 1e-12)[:, None]
    dot = np.r_[0.0, (u[1:] * u[:-1]).sum(1)]
    new = (dot < SMOOTH) | (np.r_[-1, mv[:-1, 3]] != mv[:, 3])
    new[0] = True
    i = np.flatnonzero(new)
    total = np.add.reduceat(n, i)
    fast = mc["max_speed"] or leg.op["speed"]
    v = np.where(mv[i, 3] > 0, min(leg.op["speed"], fast), fast) / 60.0
    if mc["accel"]:
        a = mc["accel"]
        t = np.where(total < v * v / a, 2 * np.sqrt(total / a), total / v + v / a)
    else:
        t = total / v
    k = np.repeat(np.arange(len(i)), np.diff(np.r_[i, len(mv)]))
    return n / np.maximum(total[k], 1e-12) * t[k]


def facts(plan: Plan) -> list[dict]:
    """Lo que se enseña de cada operación: tiempo, líneas, mm recorridos y mm con el láser encendido."""
    out, at = [], np.zeros(2)
    for leg in plan.legs:
        p = np.vstack([at, leg.moves[:, :2]])
        n = np.hypot(*np.diff(p, axis=0).T)
        at = p[-1]
        out.append({"op": leg.op["id"], "name": leg.op["name"], "kind": leg.op["kind"], "seconds": leg.seconds,
                    "lines": leg.lines, "travel_mm": float(n.sum()), "lit_mm": float(n[leg.moves[:, 2] > 0].sum()),
                    "overscan_mm": leg.over, "step_mm": leg.step})
    return out


# ------------------------------------------------------------------ vista previa
def at(plan: Plan, seconds: float) -> dict:
    """Por dónde va a los `seconds`: {leg, move, x, y, lit}."""
    left, prev = max(0.0, seconds), (0.0, 0.0)
    for k, leg in enumerate(plan.legs):
        c = np.cumsum(leg.times)
        if left > c[-1] and k < len(plan.legs) - 1:
            left -= c[-1]
            prev = tuple(leg.moves[-1, :2])
            continue
        i = min(int(np.searchsorted(c, left)), len(c) - 1)
        a = np.array(prev) if i == 0 else leg.moves[i - 1, :2]
        b = leg.moves[i, :2]
        f = min(1.0, max(0.0, 1 - (c[i] - left) / leg.times[i])) if leg.times[i] > 0 else 1.0
        p = a + (b - a) * f
        return {"leg": k, "move": i, "x": float(p[0]), "y": float(p[1]), "lit": bool(leg.moves[i, 2] > 0 and f < 1)}
    return {"leg": 0, "move": 0, "x": 0.0, "y": 0.0, "lit": False}


def draw(plan: Plan, px_mm: float = 4.0, seconds: float | None = None, travel: bool = False) -> np.ndarray:
    """El recorrido sobre la pieza, RGBA con fondo transparente: lo grabado (hasta `seconds`) en rojo, lo que falta en gris
    y, con `travel`, lo recorrido apagado en azul. Es por dónde pasa, no cómo quedará quemado."""
    import cv2
    w, h = max(1, round(plan.size[0] * px_mm)), max(1, round(plan.size[1] * px_mm))
    img = np.zeros((h, w, 4), np.uint8)
    now = at(plan, seconds) if seconds is not None else {"leg": len(plan.legs), "move": 0}
    prev = np.zeros(2)
    org = np.array([plan.place[0], plan.place[1] + plan.size[1]])

    def seg(p, q, color):
        s = np.stack([p, q], 1)
        s = np.round((s - org) * (px_mm, -px_mm) * 8).astype(np.int32)
        cv2.polylines(img, list(s), False, color, 1, cv2.LINE_AA, 3)
    for k, leg in enumerate(plan.legs):
        p = np.vstack([prev, leg.moves[:-1, :2]])
        q, lit = leg.moves[:, :2], leg.moves[:, 2] > 0
        prev = leg.moves[-1, :2]
        done = np.arange(len(q)) < (len(q) if k < now["leg"] else now["move"] if k == now["leg"] else 0)
        if travel:
            seg(p[~lit & done], q[~lit & done], (64, 120, 255, 200))
        seg(p[lit & ~done], q[lit & ~done], (130, 130, 140, 160))
        seg(p[lit & done], q[lit & done], (229, 72, 77, 255))
    return img
