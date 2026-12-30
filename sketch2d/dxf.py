"""DXF del croquis, sin librerías (decisión del coordinador: `ezdxf` se decidirá con FORMS), sin Qt.

**Leer** (`read(ruta)` → `(croquis, informe)`): DXF ASCII de R12 en adelante. LINE, CIRCLE, ARC, ELLIPSE, SPLINE
(con nudos, pesos y polos; la de solo puntos de paso no), LWPOLYLINE y POLYLINE/VERTEX con `bulge` (los tramos
curvos son **arcos exactos**), POINT, INSERT de bloques (se expanden con su escala y giro, también anidados) y
DIMENSION como cota-dato (tipo, valor medido y sus puntos). Capas en `layer`. Extrusión (0, 0, −1), la de los arcos
en espejo, se resuelve; otra extrusión 3D se cuenta y se salta.

**Unidades.** Manda `$INSUNITS` (todos los códigos de la norma, con su valor exacto: `DXF_UNITS`). Si falta, es 0 o
es un código que no se conoce, **se pregunta, nunca se supone**: sin `units=` (lo que elija la persona, un nombre de
`UNIT_MM`) `read`/`parse` devuelven `(None, informe)` con `needs_units: True` y una pista (`hint`: ancho y alto
tal cual, lo que medirían en mm si fueran mm, cm, m, pulgadas o pies, y una propuesta). `probe` = el informe sin
importar nada.

**Archivos de fuera.** Se paran con un `DxfError` claro, sin colgarse: más de `MAX_BYTES`, un bloque que se inserta
a sí mismo o en círculo (por la cadena de nombres), más de `MAX_DEPTH` bloques anidados, más de `MAX_INSERTS`
inserciones o más de `MAX_ENTITIES` elementos (a partir de ahí, solo con `partial=True`: lee hasta el tope y lo
dice, `truncated`; un plano a medias es peligroso para fabricar y quien llame tiene que aceptarlo). `progress(hecho,
total)` informa de la lectura; si devuelve False, para con `DxfCancelled`. Un número no válido (`nan`, `inf`, texto, o lo que se sale de rango
al escalar) nunca entra en el croquis: su elemento se cuenta en `skipped` («Números no válidos»).
Lo que no entiende se cuenta en `informe["skipped"]` por tipo. Un DXF binario se rechaza con su motivo.

**Escribir** (`write(croquis, ruta, chord_mm=0.01)` → informe; la única función que escribe, para poder cambiarla;
`model.problems` del croquis va en `informe["problems"]` y en las notas: se escribe igual, pero se dice):
R12 en mm. Línea, círculo, arco y punto suelto, **exactos** (números con todos sus dígitos); capas en la tabla LAYER.
R12 no tiene ELLIPSE ni SPLINE: elipses y B-splines van como POLYLINE fina a menos de `chord_mm` de la curva, y el
informe lo dice (`approx`, `notes`). Lo de construcción no sale salvo `include_construction` (capa
`PF_CONSTRUCCION`). Los textos y las cotas, solo si quien llama los da ya preparados (`texts`, `drawings`: VECTOR): TEXT con su
letra en la tabla STYLE, y cada cota con su dibujo en un bloque. Las cotas del croquis que no traen dibujo no se escriben: se cuentan.
"""
from __future__ import annotations

import math
import os

from . import cadtext as CT
from . import geom as GE
from . import model as M
from . import tol
from . import vector_bridge as VB

_AU = 149_597_870_700_000.0      # mm (definición de la UAI, 2012)
# $INSUNITS → (nombre, mm por unidad); todas por definición exacta. 0 = «sin unidades»: se pregunta.
DXF_UNITS = {
    1: ("in", 25.4), 2: ("ft", 304.8), 3: ("mi", 1_609_344.0), 4: ("mm", 1.0), 5: ("cm", 10.0), 6: ("m", 1000.0),
    7: ("km", 1e6), 8: ("µin", 2.54e-5), 9: ("mil", 0.0254), 10: ("yd", 914.4), 11: ("Å", 1e-7), 12: ("nm", 1e-6),
    13: ("µm", 1e-3), 14: ("dm", 100.0), 15: ("dam", 1e4), 16: ("hm", 1e5), 17: ("Gm", 1e12), 18: ("au", _AU),
    19: ("ly", 9_460_730_472_580_800_000.0), 20: ("pc", _AU * 648_000 / math.pi),
    21: ("ft EE. UU.", 1_200_000 / 3937), 22: ("in EE. UU.", 100_000 / 3937), 23: ("yd EE. UU.", 3_600_000 / 3937),
    24: ("mi EE. UU.", 6_336_000_000 / 3937)}
INSUNITS = {k: n for k, (n, _) in DXF_UNITS.items()}
UNIT_MM = {n: mm for n, mm in DXF_UNITS.values()}
HINT_UNITS = ("mm", "cm", "m", "in", "ft")
CONSTRUCTION_LAYER = "PF_CONSTRUCCION"
DRAWING = {"dim": "PF_COTA_", "leader": "PF_FLECHA_"}      # los bloques con los que VECTOR guarda una cota retocada o una flecha con nota


MAX_BYTES = 64 * 1024 * 1024     # archivos de fuera: límites
MAX_DEPTH = 8                    # bloques dentro de bloques
MAX_INSERTS = 100_000            # inserciones de bloque en total
MAX_ENTITIES = 300_000          # elementos del croquis (puntos incluidos) tras expandir los bloques: medido,
                                # ≈ 100 000 líneas, 6–12 s en leer y otros tantos en los contornos


class DxfError(ValueError):
    pass


class _Bad(ValueError):
    """Un número que no vale (texto, nan, inf)."""


def _val(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise _Bad(v) from None
    if not math.isfinite(x):
        raise _Bad(v)
    return x


def _finite(obj) -> bool:
    if isinstance(obj, float):
        return math.isfinite(obj)
    if isinstance(obj, dict):
        return all(_finite(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return all(_finite(v) for v in obj)
    return True


# ------------------------------------------------------------------ leer

def _pairs(text: str):
    lines = text.splitlines()
    if len(lines) % 2:
        lines.append("")
    for i in range(0, len(lines) - 1, 2):
        code = lines[i].strip()
        if not code:
            continue
        try:
            code = int(code)
            yield code, lines[i + 1] if code in (1, 3) else lines[i + 1].strip()     # un texto largo va a trozos: sus espacios cuentan
        except ValueError as e:
            raise DxfError(f"Código de grupo no válido en la línea {i + 1}: «{code}»") from e


def _records(pairs):
    """Agrupa en (tipo, [(código, valor)…]) por cada «0»."""
    kind, tags, inner = None, [], None
    for code, val in pairs:
        if code == 0:
            if kind is not None:
                yield _outer(kind, tags, inner)
            kind, tags, inner = val, [], None
        elif kind is None:
            continue
        elif code == 101:                      # «Embedded Object» (DXF de 2018): los mismos códigos, con otro sentido
            inner = []
        elif inner is not None and code < 1000:
            inner.append((code, val))
        else:
            tags.append((code, val))
    if kind is not None:
        yield _outer(kind, tags, inner)


def _outer(kind: str, tags: list, inner: list | None) -> tuple[str, list]:
    """La entidad sin su objeto de dentro; salvo un dato de cajetín de varias líneas a la vista, cuyo párrafo solo está ahí."""
    if inner and kind == "ATTRIB" and any(c == 1 for c, _ in inner) and not any(c == 70 and v.strip() in ("1", "3", "5", "7", "9") for c, v in tags):
        return "MTEXT", [(c, v) for c, v in tags if c in (6, 7, 8, 62, 67)] + inner
    return kind, tags


def _f(tags, code, default=0.0):
    for c, v in tags:
        if c == code:
            return _val(v)
    return default


def _s(tags, code, default=""):
    for c, v in tags:
        if c == code:
            return v
    return default


def _all(tags, code):
    return [_val(v) for c, v in tags if c == code]


def _pts(tags, cx=10, cy=20):
    xs, ys = _all(tags, cx), _all(tags, cy)
    return list(zip(xs, ys))


def _bulge_arc(p0, p1, b):
    """Tramo con bulge (tan de ¼ del ángulo, + = antihorario) → arco en línea exacto."""
    theta = 4 * math.atan(b)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    c = math.hypot(dx, dy)
    off = c * (1 - b * b) / (4 * b)                 # del punto medio al centro, hacia la izquierda de p0 → p1
    cx = (p0[0] + p1[0]) / 2 - dy / c * off
    cy = (p0[1] + p1[1]) / 2 + dx / c * off
    return {"type": "arc", "c": [cx, cy], "r": math.hypot(p0[0] - cx, p0[1] - cy),
            "a0": math.atan2(p0[1] - cy, p0[0] - cx), "sweep": theta}


def _poly(verts, bulges, closed):
    out = []
    n = len(verts)
    segs = n if closed else n - 1
    for i in range(segs):
        p0, p1 = verts[i], verts[(i + 1) % n]
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) <= 1e-12:
            continue
        b = bulges[i] if i < len(bulges) else 0.0
        if abs(b) > 1e-12:
            out.append(_bulge_arc(p0, p1, b))
        else:
            out.append({"type": "line", "a": list(p0), "b": list(p1)})
    return out


def _ocs_flip(e: dict) -> dict:
    """Extrusión (0, 0, −1): el plano visto desde abajo → x cambia de signo y los arcos van al revés."""
    return VB.transform(e, [-1.0, 0.0, 0.0, 1.0, 0.0, 0.0])


def _entity(kind, tags, rep):
    """Una entidad del DXF → lista de entidades en línea (en las unidades del archivo)."""
    layer = _s(tags, 8, "0")
    ez = _f(tags, 230, 1.0)
    if kind in ("CIRCLE", "ARC", "LWPOLYLINE") and abs(abs(ez) - 1) > 1e-9:
        rep["skipped"]["3D"] = rep["skipped"].get("3D", 0) + 1
        return []
    out = []
    if kind == "LINE":
        out = [{"type": "line", "a": [_f(tags, 10), _f(tags, 20)], "b": [_f(tags, 11), _f(tags, 21)]}]
    elif kind == "CIRCLE":
        out = [{"type": "circle", "c": [_f(tags, 10), _f(tags, 20)], "r": _f(tags, 40)}]
    elif kind == "ARC":
        a0, a1 = math.radians(_f(tags, 50)), math.radians(_f(tags, 51))
        sweep = (a1 - a0) % tol.TAU
        if sweep <= tol.ANGULAR:                                # mismo ángulo de inicio y fin = círculo entero
            out = [{"type": "circle", "c": [_f(tags, 10), _f(tags, 20)], "r": _f(tags, 40)}]
        else:
            out = [{"type": "arc", "c": [_f(tags, 10), _f(tags, 20)], "r": _f(tags, 40), "a0": a0, "sweep": sweep}]
    elif kind == "ELLIPSE":
        # centro y eje mayor en coordenadas del mundo; con la normal hacia −z el parámetro va al revés
        mx, my = _f(tags, 11), _f(tags, 21)
        ratio = _f(tags, 40, 1.0)
        t0, t1 = _f(tags, 41, 0.0), _f(tags, 42, tol.TAU)
        if max(abs(t0), abs(t1)) >= 1e6:             # archivo dañado: sumar vueltas no acabaría nunca
            raise _Bad("ángulo")
        while t1 <= t0:
            t1 += tol.TAU
        sg = -1.0 if ez < 0 else 1.0
        out = [{"type": "ellipse", "c": [_f(tags, 10), _f(tags, 20)],
                "A": [mx, my, -my * ratio * sg, mx * ratio * sg], "t0": t0, "t1": t1}]
        ez = 1.0
    elif kind == "SPLINE":
        flags = int(_f(tags, 70, 0))
        deg = int(_f(tags, 71, 3))
        knots = _all(tags, 40)
        poles = _pts(tags)
        w = _all(tags, 41)
        if not poles or len(knots) != len(poles) + deg + 1:
            rep["skipped"]["SPLINE (solo puntos de paso)"] = rep["skipped"].get("SPLINE (solo puntos de paso)", 0) + 1
            return []
        rational = bool(flags & 4) and len(w) == len(poles) and any(abs(x - 1) > 1e-15 for x in w)
        out = [{"type": "bspline", "degree": deg, "poles": [list(p) for p in poles], "knots": knots,
                "weights": w if rational else None}]
    elif kind == "LWPOLYLINE":
        verts, bulges = [], []
        cur_b = None
        for c, v in tags:
            if c == 10:
                if cur_b is not None or verts:
                    bulges.append(cur_b or 0.0)
                verts.append([_val(v), None])
                cur_b = None
            elif c == 20 and verts:
                verts[-1][1] = _val(v)
            elif c == 42:
                cur_b = _val(v)
        bulges.append(cur_b or 0.0)
        if any(v[1] is None for v in verts):
            raise _Bad("vértice sin y")
        out = _poly([tuple(v) for v in verts], bulges, bool(int(_f(tags, 70, 0)) & 1))
    elif kind == "POINT":
        out = [{"type": "point", "p": [_f(tags, 10), _f(tags, 20)]}]
    else:
        return None
    if ez < 0 and kind in ("CIRCLE", "ARC", "LWPOLYLINE"):         # estas van en el plano de su normal (OCS)
        out = [_ocs_flip(e) for e in out]
    for e in out:
        e["layer"] = layer
    return out


def _dimension(tags, scale) -> dict:
    kind = int(_f(tags, 70, 0)) & 7
    name = {0: "linear", 1: "aligned", 2: "angle", 3: "diameter", 4: "radius", 5: "angle", 6: "linear"}.get(kind,
                                                                                                            "linear")
    pts = [[_f(tags, cx) * scale, _f(tags, cx + 10) * scale] for cx in (13, 14, 15, 10) if any(c == cx for c, _ in tags)]
    val = _f(tags, 42, float("nan"))
    if name != "angle" and not math.isnan(val):
        val *= scale
    elif name == "angle" and not math.isnan(val):
        pass                                                    # radianes en el DXF
    d = {"type": name, "of": [], "driving": False, "pts": pts, "source": "dxf",
         "at": [_f(tags, 11) * scale, _f(tags, 21) * scale], "value": None if math.isnan(val) else val}
    txt = _s(tags, 1, "").strip()
    if txt:
        d["text"] = txt
    layer = _s(tags, 8, "")
    if layer:
        d["layer"] = layer
    have = {c for c, _ in tags}
    d["cad"] = {"kind": kind, "flags": int(_f(tags, 70, 0)) & 192, "rot": _f(tags, 50, 0.0), "defs": {str(c): [_f(tags, c) * scale, _f(tags, c + 10) * scale]
                                                                for c in (10, 11, 13, 14, 15, 16) if c in have}}      # para volver a escribirla
    if d["value"] is None:
        d["value"] = _measured(d["cad"])
    return d


def _measured(cad: dict) -> float | None:
    """Lo que mide la cota, de sus puntos (el DXF R12 no trae la cifra). Los ángulos, no."""
    p = {int(k): v for k, v in cad["defs"].items()}
    kind = cad["kind"]
    if kind in (0, 1) and 13 in p and 14 in p:
        dx, dy = p[14][0] - p[13][0], p[14][1] - p[13][1]
        a = math.radians(cad["rot"])
        return math.hypot(dx, dy) if kind else abs(dx * math.cos(a) + dy * math.sin(a))
    if kind in (3, 4) and 10 in p and 15 in p:
        return math.dist(p[10], p[15])
    return None


def _strokes(kind: str, tags: list) -> tuple[list, list, float]:
    """Las líneas de una flecha con nota: (tramos de puntos, sus puntas, tamaño de la punta) en unidades del archivo."""
    if kind == "LEADER":
        pts, x = [], None
        for c, v in tags:
            if c == 10:
                x = _val(v)
            elif c == 20 and x is not None:
                pts.append((x, _val(v)))
                x = None
        own = [_val(b[1]) for a, b in zip(tags, tags[1:]) if a == (1070, "41") and b[0] == 1040]      # su punta, si no es la del estilo
        return [pts], [int(_f(tags, 71, 1)) != 0], own[0] if own else 0.0
    runs, cur, x, inside, land, leg = [], None, None, False, None, None      # MULTILEADER: cada LEADER{ con sus LEADER_LINE{
    size, group = 0.0, []
    for c, v in tags:
        if c == 302 and v.startswith("LEADER"):
            inside, land, leg, group = True, None, None, []
        elif c == 304 and v.startswith("LEADER_LINE"):
            cur = []
        elif c == 305:
            if cur:
                group.append(cur)
            cur = None
        elif c == 303:
            for g in group:
                end = [land] if land else []
                if land and leg:
                    end.append((land[0] + leg[0], land[1] + leg[1]))
                runs.append(g + end)
            inside = False
        elif c == 140 and not size:
            size = _val(v)
        elif inside and c == 10:
            x = _val(v)
        elif inside and c == 20 and x is not None:
            if cur is not None:
                cur.append((x, _val(v)))
            else:
                land = (x, _val(v))
            x = None
        elif inside and cur is None and c == 11:
            leg = (_val(v), 0.0)
        elif inside and cur is None and c == 21 and leg:
            leg = (leg[0], _val(v))
        elif inside and cur is None and c == 40 and leg:
            leg = (leg[0] * _val(v), leg[1] * _val(v))
    return runs, [True] * len(runs), size


def _note(tags: list) -> list | None:
    """El texto de un MULTILEADER como fichas de MTEXT."""
    got = {}
    for c, v in tags:
        if c == 302:
            break
        if c in (304, 12, 22, 13, 23, 41, 43, 45, 171):
            got.setdefault(c, v)
    if not got.get(304) or 12 not in got or 41 not in got:
        return None
    out = [(8, _s(tags, 8, "0")), (1, got[304])]
    return out + [(b, got[a]) for a, b in ((12, 10), (22, 20), (13, 11), (23, 21), (41, 40), (43, 41), (45, 44), (171, 71)) if a in got]


class DxfCancelled(DxfError):
    """Lo canceló quien llama (su `progress` devolvió False)."""

    def __init__(self):
        super().__init__("Se ha cancelado la lectura del DXF")


def read(path: str, units: str | None = None, progress=None, partial: bool = False) -> tuple[dict | None, dict]:
    """Lee un DXF. Si no dice sus unidades y no se dan, devuelve `(None, informe)` con `needs_units` y `hint`."""
    size = os.path.getsize(path)
    if size > MAX_BYTES:
        raise DxfError(f"El DXF ocupa {size / 1048576:.0f} MB: el límite es {MAX_BYTES // 1048576} MB")
    with open(path, "rb") as f:
        raw = f.read()
    return parse(_text(raw), units, progress=progress, partial=partial)


def probe(path: str) -> dict:
    """El informe del DXF sin importar nada: `units` (None si no las dice), `needs_units` y `hint`."""
    sk, rep = read(path)
    return rep


def _text(raw: bytes) -> str:
    if raw.startswith(b"AutoCAD Binary DXF"):
        raise DxfError("Es un DXF binario: guárdalo como DXF de texto (ASCII)")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def header_units(text: str) -> int | None:
    """El valor de `$INSUNITS` (el HEADER usa «9» para el nombre de cada variable), o None."""
    last_var = None
    for code, val in _pairs(text):
        if code == 9:
            last_var = val
        elif last_var == "$INSUNITS" and code == 70:
            try:
                return int(_val(val))
            except (_Bad, OverflowError):
                return None
        elif code == 0 and val == "ENDSEC":
            return None
    return None


def suggest_units(size: float) -> str:
    """Propuesta por el lado mayor, en unidades del archivo (la misma regla que `render3d.model_import`). Es para
    preguntar, nunca para aplicarla sola."""
    return "mm" if size >= 20 else "cm" if size >= 3 else "m" if size > 0 else "mm"


def hint(size) -> dict:
    """Para preguntar las unidades: ancho y alto tal como vienen y lo que medirían en mm si fueran mm, cm, m,
    pulgadas o pies, con una propuesta."""
    w, h = size
    opts = []
    for u in HINT_UNITS:
        k = UNIT_MM[u]
        opts.append({"units": u, "w_mm": w * k, "h_mm": h * k,
                     "label": f"{f'{w:g}'.replace('.', ',')} × {f'{h:g}'.replace('.', ',')} {u} = {f'{w * k:g}'.replace('.', ',')} × {f'{h * k:g}'.replace('.', ',')} mm"})
    return {"size": [w, h], "options": opts, "suggest": suggest_units(max(w, h))}


def parse(text: str, units: str | None = None, progress=None, partial: bool = False) -> tuple[dict | None, dict]:
    """Manda `$INSUNITS`. Si falta, es 0 o no se conoce y no se ha dado `units`, no importa nada: devuelve
    `(None, informe)` con `needs_units: True` y `hint`, para preguntar antes."""
    if len(text) > MAX_BYTES:
        raise DxfError(f"El DXF tiene {len(text) / 1048576:.0f} MB de texto: el límite es {MAX_BYTES // 1048576} MB")
    if units is not None and units not in UNIT_MM:
        raise DxfError(f"Unidad desconocida: {units}")
    return with_units(header_units(text), units, lambda k: _parse(text, k, progress, partial))


def with_units(code: int | None, units: str | None, run, what: str = "DXF") -> tuple[dict | None, dict]:
    """La regla de las unidades, común con el DWG: manda el código del archivo; sin él, se pregunta. `run(mm por
    unidad)` lee el dibujo → (croquis, informe)."""
    file_units = INSUNITS.get(code)
    if file_units is None:
        why = ("no dice en qué unidades está" if code is None else
               "dice «sin unidades» (0)" if code == 0 else f"usa un código de unidades que no se conoce ({code})")
        if units is None:
            _, rep = run(1.0)
            rep.update(units=None, needs_units=True, unit_code=code, hint=hint(rep["size"]))
            rep["notes"].insert(0, f"El {what} {why}: hay que elegirlas antes de importarlo")
            return None, rep
        sk, rep = run(UNIT_MM[units])
        rep["notes"].insert(0, f"El {what} {why}: se ha leído en {units}, como se eligió")
        rep.update(units=units, needs_units=False, unit_code=code)
        return sk, rep
    sk, rep = run(UNIT_MM[file_units])
    if units and units != file_units:
        rep["notes"].insert(0, f"El {what} dice que está en {file_units}: manda eso, no {units}")
    rep.update(units=file_units, needs_units=False, unit_code=code)
    return sk, rep


class _Full(Exception):
    pass


def _parse(text: str, scale: float, progress=None, partial: bool = False) -> tuple[dict, dict]:
    """Lee las entidades multiplicando por `scale` (mm por unidad del archivo)."""
    recs = list(_records(_pairs(text)))
    blocks, entities, bad = _split(recs)
    paper = [e for e in entities if any(c == 67 and v == "1" for c, v in e[1])]        # la hoja de presentación, encima del modelo y a otra escala
    if paper and len(paper) < len(entities):
        entities = [e for e in entities if not any(c == 67 and v == "1" for c, v in e[1])]
    else:
        paper = []                                              # solo hay hoja: es el dibujo
    sk, rep = build(blocks, entities, scale, progress, partial, skipped={"Números no válidos": bad} if bad else {},
                    arrows=_arrows(recs, text))
    rep["styles"] = CT.styles(recs)
    if any(e[0] != "VIEWPORT" for e in paper):
        rep["notes"].append(f"El DXF tiene {len(paper)} elementos en las presentaciones (papel): solo se trae el modelo")
    return sk, rep


def _arrows(recs, text: str) -> dict:
    """Lo que mide la punta de una flecha: {"": el de la cabecera ($DIMASZ × $DIMSCALE; 2,5 si no lo dice), ESTILO: el suyo}."""
    def size(a, k):
        v = a * (k or 1.0)
        return v if 0 < v < 1e9 else 2.5
    out = {}
    for kind, tags in recs:
        if kind == "DIMSTYLE":
            try:
                out[_s(tags, 2, "").upper()] = size(_f(tags, 41, 2.5), _f(tags, 40, 1.0))
            except _Bad:
                pass
        elif kind in ("BLOCK", "ENDBLK"):
            break
    got, var = {}, None
    for code, val in _pairs(text[:200_000]):
        if code == 9:
            var = val
        elif code == 40 and var in ("$DIMASZ", "$DIMSCALE"):
            try:
                got[var] = _val(val)
            except _Bad:
                pass
        elif code == 0 and val == "ENDSEC":
            break
    out[""] = size(got.get("$DIMASZ", 2.5), got.get("$DIMSCALE", 1.0))
    return out


def _split(recs) -> tuple[dict, list, int]:
    """Las fichas del texto repartidas: `(bloques, entidades, puntos base no válidos)`. Cada bloque es
    `{"base", "ents"}` y cada entidad `(tipo, [(código, valor)…], vértices | None)`: lo mismo que entrega `dwg`."""
    bad = 0
    section, i = None, 0
    blocks: dict[str, dict] = {}
    entities: list[tuple[str, list]] = []
    cur_block = None
    while i < len(recs):
        kind, tags = recs[i]
        if kind == "SECTION":
            section = _s(tags, 2)
        elif kind == "ENDSEC":
            section = None
        elif section == "HEADER":
            pass
        elif section == "BLOCKS":
            if kind == "BLOCK":
                try:
                    base = (_f(tags, 10), _f(tags, 20))
                except _Bad:
                    bad += 1
                    base = (0.0, 0.0)
                cur_block = {"base": base, "ents": []}
                blocks[_s(tags, 2)] = cur_block
            elif kind == "ENDBLK":
                cur_block = None
            elif cur_block is not None:
                if kind == "POLYLINE":
                    j, verts = i + 1, []
                    while j < len(recs) and recs[j][0] == "VERTEX":
                        verts.append(recs[j][1])
                        j += 1
                    cur_block["ents"].append(("POLYLINE", tags, verts))
                    i = j
                    continue
                if kind != "SEQEND":
                    cur_block["ents"].append((kind, tags, None))
        elif section == "ENTITIES":
            if kind == "POLYLINE":
                j, verts = i + 1, []
                while j < len(recs) and recs[j][0] == "VERTEX":
                    verts.append(recs[j][1])
                    j += 1
                entities.append(("POLYLINE", tags, verts))
                i = j
                continue
            if kind not in ("SEQEND",):
                entities.append((kind, tags, None))
        i += 1
    return blocks, entities, bad


def build(blocks: dict, entities: list, scale: float, progress=None, partial: bool = False, skipped: dict | None = None,
          what: str = "DXF", arrows: dict | None = None) -> tuple[dict, dict]:
    """De las fichas al croquis, con los bloques expandidos y sus límites. La usan el DXF y el DWG. Lo que no es geometría exacta va en el
    informe, en mm: `texts` (`cadtext`) y `dim_draw` = el dibujo de cada cota que trae su bloque y el de cada
    flecha con nota ({kind, layer, ents, fills, texts, dim}). `arrows`: lo que mide la punta de una flecha
    en cada estilo de cota ({NOMBRE: tamaño}, «» = los demás)."""
    rep = {"skipped": dict(skipped or {}), "notes": [], "units": None, "blocks": 0, "inserts": 0, "dims": 0,
           "size": None, "needs_units": False, "texts": [], "dim_draw": [], "leaders": 0}

    def skip(key):
        rep["skipped"][key] = rep["skipped"].get(key, 0) + 1
    sk = M.new_sketch("mm")
    S = [scale, 0.0, 0.0, scale, 0.0, 0.0]
    idx = VB.PointIndex(sk)
    sink = [None]                                               # la cota que se está dibujando: lo suyo no entra en el croquis
    extra = [0]

    def room():
        if len(sk["entities"]) + extra[0] + 4 > MAX_ENTITIES:       # 4 = una entidad con sus puntos
            if partial:
                raise _Full
            raise DxfError(f"El dibujo tiene más de {MAX_ENTITIES:,} elementos (con los bloques expandidos) y "
                           "no se importa entero. Se puede traer solo una parte, pero faltaría el resto: no "
                           "sirve para fabricar".replace(",", "."))

    def emit(kind, tags, verts, Mx, chain):
        try:
            ents = make(kind, tags, verts, Mx, chain)
        except _Bad:
            skip("Números no válidos")
            return
        for e in ents or ():
            room()
            made[0] += 1
            if progress and made[0] % 2000 == 0 and progress(done[0], len(entities)) is False:
                raise DxfCancelled()
            try:
                e = VB.transform(e, Mx)
            except ValueError as ex:                                # una elipse sin ancho, un bloque aplastado
                skip(f"{kind} ({ex})")
                continue
            if not _finite(e):
                skip("Números no válidos")
                continue
            if sink[0] is not None:
                if e["type"] != "point":                            # los puntos de una cota solo dicen de dónde a dónde mide
                    sink[0]["ents"].append(e)
                    extra[0] += 1
                continue
            try:
                VB.add_inline(sk, e, keep_id=False, index=idx)
            except ValueError as ex:
                skip(f"{kind} ({ex})")

    def leader(kind, tags, Mx):
        """La flecha con su nota, dibujada: no es la pieza. El texto de un LEADER es un MTEXT aparte y entra como tal."""
        runs, tips, size = _strokes(kind, tags)
        runs = [(r, t) for r, t in zip(runs, tips) if len(r) >= 2]
        words = _note(tags) if kind != "LEADER" else None
        text = CT.record("MTEXT", words) if words else None
        if not runs and text is None:
            skip(kind)
            return
        size = size if size > 0 else (arrows or {}).get(_s(tags, 3, "").upper()) or (arrows or {}).get("") or 2.5
        out = {"kind": "leader", "layer": _s(tags, 8, "0"), "ents": [], "fills": [], "texts": []}
        for pts, tip in runs:
            for a, b in zip(pts, pts[1:]):
                if a != b:
                    out["ents"].append(VB.transform({"type": "line", "a": list(a), "b": list(b)}, Mx))
            d = math.dist(pts[0], pts[1])
            if tip and d >= 2 * size > 0:                           # como AutoCAD: si no cabe, sin punta
                ux, uy = (pts[1][0] - pts[0][0]) / d * size, (pts[1][1] - pts[0][1]) / d * size
                x, y = pts[0]
                out["fills"].append([list(VB.ap(Mx, p)) for p in ((x, y), (x + ux - uy / 6, y + uy + ux / 6), (x + ux + uy / 6, y + uy - ux / 6))])
        if text is not None:
            out["texts"].append(CT.place(text, Mx))
        if not _finite(out):
            raise _Bad("flecha")
        room()
        extra[0] += len(out["ents"]) + 1
        if sink[0] is not None:
            for k in ("ents", "fills", "texts"):
                sink[0][k] += out[k]
        else:
            rep["dim_draw"].append(out)
            rep["leaders"] += 1

    def make(kind, tags, verts, Mx, chain):
        if kind in CT.KINDS:
            if not any(c == 40 for c, _ in tags):                   # sin su alto no se puede poner: se dice
                skip(kind)
                return []
            t = CT.record(kind, tags)
            if t is not None:
                room()
                t = CT.place(t, Mx)
                if not _finite(t):
                    raise _Bad("texto")
                (rep["texts"] if sink[0] is None else sink[0]["texts"]).append(t)
                extra[0] += 1
            return []
        if kind in ("SOLID", "TRACE") and sink[0] is not None:      # la punta de la flecha
            ps = [VB.ap(Mx, (_f(tags, c), _f(tags, c + 10))) for c in (10, 11, 13, 12) if any(x == c for x, _ in tags)]
            if len(ps) >= 3 and _finite(ps):
                sink[0]["fills"].append([list(p) for p in ps])
            return []
        if kind in ("LEADER", "MULTILEADER", "MLEADER"):
            leader(kind, tags, Mx)
            return []
        if kind == "POLYLINE":
            flags = int(_f(tags, 70, 0))
            if flags & (16 | 64):
                skip("POLYLINE 3D o malla")
                return None
            vs = [(_f(v, 10), _f(v, 20)) for v in verts]
            bs = [_f(v, 42) for v in verts]
            ents = _poly(vs, bs, bool(flags & 1))
            if _f(tags, 230, 1.0) < 0:
                ents = [_ocs_flip(e) for e in ents]
            for e in ents:
                e["layer"] = _s(tags, 8, "0")
            return ents
        if kind == "INSERT":
            name = _s(tags, 2)
            blk = blocks.get(name)
            ours = next((k for k, v in DRAWING.items() if name.upper().startswith(v)), None)
            if ours and blk is not None and sink[0] is None and not chain:      # una cota o una flecha que guardó VECTOR
                sink[0] = {"kind": ours, "layer": _s(tags, 8, "0"), "ents": [], "fills": [], "texts": []}
                try:
                    make(kind, tags, verts, Mx, chain)
                finally:
                    got, sink[0] = sink[0], None
                if got["ents"] or got["texts"] or got["fills"]:
                    rep["dim_draw"].append(got)
                    rep["dims" if ours == "dim" else "leaders"] += 1
                return None
            if blk is None:
                skip("INSERT sin bloque")
                return None
            if name in chain:
                raise DxfError(f"El bloque «{name}» se inserta a sí mismo: {' → '.join(chain + (name,))}. "
                               "No se importa")
            if len(chain) >= MAX_DEPTH:
                raise DxfError(f"Hay bloques anidados más de {MAX_DEPTH} niveles ({' → '.join(chain + (name,))}): "
                               "no se importa")
            cols, rows = max(1, int(_f(tags, 70, 1))), max(1, int(_f(tags, 71, 1)))      # bloque en rejilla
            rep["inserts"] += cols * rows
            if rep["inserts"] > MAX_INSERTS:
                raise DxfError(f"El {what} inserta bloques más de {MAX_INSERTS} veces: no se importa")
            sx, sy = _f(tags, 41, 1.0), _f(tags, 42, 1.0)
            ang = math.radians(_f(tags, 50, 0.0))
            c, s = math.cos(ang), math.sin(ang)
            bx, by = blk["base"]
            px, py = _f(tags, 10), _f(tags, 20)
            dx, dy = _f(tags, 44), _f(tags, 45)
            for n in range(cols * rows):
                gx, gy = n % cols * dx, n // cols * dy                  # la rejilla gira con el bloque
                T = [c * sx, s * sx, -s * sy, c * sy, px + c * gx - s * gy, py + s * gx + c * gy]
                T = VB.mul(T, [1.0, 0.0, 0.0, 1.0, -bx, -by])
                if _f(tags, 230, 1.0) < 0:
                    T = VB.mul([-1.0, 0.0, 0.0, 1.0, 0.0, 0.0], T)
                M2 = VB.mul(Mx, T)
                if not _finite(M2):
                    raise _Bad("matriz")
                for k2, t2, v2 in blk["ents"]:
                    emit(k2, t2, v2, M2, chain + (name,))
            return None
        if kind == "DIMENSION":
            d = _dimension(tags, scale)
            if not _finite(d):
                raise _Bad("cota")
            sk["dims"].append(dict(d, id=M.new_id(sk, "d")))
            rep["dims"] += 1
            name = _s(tags, 2)
            blk = blocks.get(name)
            if blk is not None and blk["ents"] and sink[0] is None and name not in chain:      # va dibujada en su bloque, ya en su sitio
                sink[0] = {"kind": "dim", "dim": d, "layer": _s(tags, 8, "0"), "ents": [], "fills": [], "texts": []}
                try:
                    for k2, t2, v2 in blk["ents"]:
                        emit(k2, t2, v2, Mx, chain + (name,))
                finally:
                    got, sink[0] = sink[0], None
                if got["ents"] or got["texts"]:
                    rep["dim_draw"].append(got)
                    sk["dims"][-1]["drawn"] = True
            return None
        ents = _entity(kind, tags, rep)
        if ents is None and kind not in ("ATTDEF", "VIEWPORT"):
            skip(kind)
        return ents

    rep["blocks"] = len(blocks)
    made, done = [0], [0]
    step = max(1, len(entities) // 200)
    rep["truncated"] = False
    try:
        for kind, tags, verts in entities:
            if progress and done[0] % step == 0 and progress(done[0], len(entities)) is False:
                raise DxfCancelled()
            emit(kind, tags, verts, S, ())
            done[0] += 1
    except _Full:
        rep["truncated"] = True
        rep["notes"].append(f"Solo se ha traído una parte: el dibujo pasa de {MAX_ENTITIES:,} elementos. Falta el "
                            "resto: no sirve para fabricar".replace(",", "."))
    if progress:
        progress(len(entities), len(entities))
    box = GE.bbox(sk, True)
    if box is None:                                             # solo textos o cotas: su tamaño, para preguntar las unidades
        ps = [q for t in rep["texts"] + [t for g in rep["dim_draw"] for t in g["texts"]] for q in CT.box(t)]
        ps += [e[k] for g in rep["dim_draw"] for e in g["ents"] if e["type"] == "line" for k in "ab"]
        if ps:
            box = (min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps))
    rep["size"] = [box[2] - box[0], box[3] - box[1]] if box else [0.0, 0.0]
    return M.clean(sk), rep


# ------------------------------------------------------------------ escribir

def _num(x: float) -> str:
    r = repr(float(x))
    return "0.0" if r == "-0.0" else r


def _polyline(cv: GE.Curve, chord: float) -> list[tuple[float, float]]:
    """Puntos de la curva con la cuerda a menos de `chord` de ella (subdivisión adaptativa)."""
    out = [cv.point(cv.t0)]

    def rec(a, b, pa, pb, depth):
        m = (a + b) / 2
        pm = cv.point(m)
        # distancia del punto medio de la curva a la cuerda, y la de dos cuartos (curvas en S)
        worst = 0.0
        for q in (pm, cv.point((a + m) / 2), cv.point((m + b) / 2)):
            dx, dy = pb[0] - pa[0], pb[1] - pa[1]
            L = math.hypot(dx, dy)
            d = abs((q[0] - pa[0]) * dy - (q[1] - pa[1]) * dx) / L if L > 0 else math.hypot(q[0] - pa[0],
                                                                                           q[1] - pa[1])
            worst = max(worst, d)
        if worst > chord and depth < 30:
            rec(a, m, pa, pm, depth + 1)
            rec(m, b, pm, pb, depth + 1)
        else:
            out.append(pb)
    ks = [cv.t0] + cv.breaks() + [cv.t1]
    pieces = []
    for a, b in zip(ks, ks[1:]):
        n = 4
        pieces += [a + (b - a) * j / n for j in range(n)]
    pieces.append(cv.t1)
    for a, b in zip(pieces, pieces[1:]):
        rec(a, b, cv.point(a), cv.point(b), 0)
    return out


def _layer_name(name: str) -> str:
    bad = '<>/\\":;?*|=\''
    s = "".join("_" if ch in bad else ch for ch in (name or "0"))
    return s[:255] or "0"


def _table(name: str, rows: list) -> list[str]:
    return ["0", "TABLE", "2", name, "70", str(len(rows))] + [x for r in rows for x in r] + ["0", "ENDTAB"]


class _Styles:
    """Los estilos de letra que usan los textos: su archivo y, para una TrueType, su familia en los datos añadidos."""

    def __init__(self):
        self.names, self.rows = {}, [["0", "STYLE", "2", "STANDARD", "70", "0", "40", "0.0", "41", "1.0", "50", "0.0", "71", "0", "42", "2.5",
                                      "3", "txt", "4", ""]]

    def name(self, file: str, family: str, bold: bool, italic: bool) -> str:
        key = (file, family, bold, italic)
        if key not in self.names:
            base = "".join(c if c.isascii() and c.isalnum() else "_" for c in (family or os.path.splitext(file)[0])).upper()[:24] or "LETRA"
            base += "_N" * bold + "_C" * italic
            n, k = base, 2
            while n in self.names.values() or n == "STANDARD":
                n, k = f"{base}_{k}", k + 1
            self.names[key] = n
            row = ["0", "STYLE", "2", n, "70", "0", "40", "0.0", "41", "1.0", "50", "0.0", "71", "0", "42", "2.5", "3", CT.escape(file), "4", ""]
            if family:
                row += ["1001", "ACAD", "1000", CT.escape(family), "1071", str(34 + bold * CT.BOLD + italic * CT.ITALIC)]
            self.rows.append(row)
        return self.names[key]


def _text_tags(t: dict, layer: str, styles: _Styles) -> list[str]:
    """Una línea de texto (TEXT). `t`: {text, p, q | None, h, ang, wide, slant, flip, ax, file, family, bold, italic}."""
    out = ["0", "TEXT", "8", layer, "10", _num(t["p"][0]), "20", _num(t["p"][1]), "30", "0.0", "40", _num(t["h"]), "1", CT.escape(t["text"]),
           "50", _num(t["ang"]), "41", _num(t["wide"]), "51", _num(t["slant"]),
           "7", styles.name(t["file"], t["family"], bool(t["bold"]), bool(t["italic"]))]
    if t.get("flip"):
        out += ["71", "4"]
    if t["ax"]:
        out += ["72", "1" if t["ax"] == 0.5 else "2", "11", _num(t["q"][0]), "21", _num(t["q"][1]), "31", "0.0"]
    return out


def _drawing(g: dict, n: int, layer: str, styles: _Styles, chord: float) -> tuple[str, list[str], list[str]]:
    """Una cota o una flecha con nota → (nombre de su bloque, el bloque, lo que lo coloca). Con `dim`, una cota de verdad."""
    name = f"*D{n}" if g.get("dim") else f"{DRAWING[g['kind']]}{n}"
    b = ["0", "BLOCK", "8", "0", "2", name, "70", "1" if g.get("dim") else "0", "10", "0.0", "20", "0.0", "30", "0.0", "3", name]
    sk = M.new_sketch("mm")
    idx = VB.PointIndex(sk)
    for e in g["ents"]:
        VB.add_inline(sk, e, keep_id=False, index=idx)
    used = M.used_points(sk)
    for e in sk["entities"]:
        if not (e["type"] == "point" and e["id"] in used):
            b += _entity_tags(sk, e, ["8", "0"], 1.0, chord)[0]
    for ps in g["fills"]:
        q = [ps[0], ps[1], ps[-1], ps[2]]                          # el SOLID va en zigzag
        b += ["0", "SOLID", "8", "0"] + [x for c, p in zip((10, 11, 12, 13), q) for x in (str(c), _num(p[0]), str(c + 10), _num(p[1]), str(c + 20), "0.0")]
    for t in g["texts"]:
        b += _text_tags(t, "0", styles)
    b += ["0", "ENDBLK", "8", "0"]
    d = g.get("dim")
    if not d:
        return name, b, ["0", "INSERT", "8", layer, "2", name, "10", "0.0", "20", "0.0", "30", "0.0"]
    cad = d["cad"]
    put = ["0", "DIMENSION", "8", layer, "2", name]
    for c, p in sorted(cad["defs"].items(), key=lambda kv: int(kv[0])):
        put += [str(c), _num(p[0]), str(int(c) + 10), _num(p[1]), str(int(c) + 20), "0.0"]
    put += ["70", str(int(cad["kind"]) + int(cad.get("flags", 0)))]
    if d.get("text"):
        put += ["1", CT.escape(d["text"], raw=True)]
    if cad.get("rot"):
        put += ["50", _num(cad["rot"])]
    return name, b, put


def _entity_tags(sk: dict, e: dict, head: list[str], unit: float, chord: float) -> tuple[list[str], str]:
    """Las fichas de una entidad y cómo va: «exact», «approx» o «point»."""
    t = e["type"]
    if t == "point":
        x, y = e["p"]
        return ["0", "POINT", *head, "10", _num(x * unit), "20", _num(y * unit), "30", "0.0"], "point"
    cv = GE.curve(sk, e)
    if t == "line":
        (x0, y0), (x1, y1) = cv.ends()
        return ["0", "LINE", *head, "10", _num(x0 * unit), "20", _num(y0 * unit), "30", "0.0",
                "11", _num(x1 * unit), "21", _num(y1 * unit), "31", "0.0"], "exact"
    if t == "circle":
        return ["0", "CIRCLE", *head, "10", _num(cv.c[0] * unit), "20", _num(cv.c[1] * unit), "30", "0.0", "40", _num(cv.r * unit)], "exact"
    if t == "arc":
        a0, a1 = cv.a0, cv.a0 + cv.sweep
        if cv.sweep < 0:
            a0, a1 = a1, a0                                          # el DXF siempre va antihorario
        return ["0", "ARC", *head, "10", _num(cv.c[0] * unit), "20", _num(cv.c[1] * unit), "30", "0.0",
                "40", _num(cv.r * unit), "50", _num(math.degrees(a0) % 360.0), "51", _num(math.degrees(a1) % 360.0)], "exact"
    pts = _polyline(cv, chord / unit)
    if cv.closed:
        pts = pts[:-1]
    out = ["0", "POLYLINE", *head, "66", "1", "70", "1" if cv.closed else "0", "10", "0.0", "20", "0.0", "30", "0.0"]
    for x, y in pts:
        out += ["0", "VERTEX", *head, "10", _num(x * unit), "20", _num(y * unit), "30", "0.0"]
    return out + ["0", "SEQEND", *head], "approx"


def write(sk: dict, path: str, chord_mm: float = 0.01, include_construction: bool = False, texts=(), drawings=(), progress=None) -> dict:
    """Escribe el croquis en DXF R12 (mm). Devuelve el informe: lo exacto, lo aproximado y la tolerancia. `texts` y `drawings` (cotas y
    flechas con nota: {kind «dim» | «leader», layer, ents, fills, texts, dim | None}), en mm, los prepara VECTOR (`vector_technical_text.outgoing`).
    `progress(hechos, total)` → False para (`DxfCancelled`) sin tocar el archivo."""
    unit = tol.UNITS[sk.get("units", "mm")]
    drawings = list(drawings)
    rep = {"exact": 0, "approx": 0, "points": 0, "tolerance_mm": chord_mm, "texts": 0, "leaders": sum(g["kind"] == "leader" for g in drawings),
           "dims": sum(g["kind"] == "dim" for g in drawings), "notes": [], "problems": M.problems(sk)}
    rep["dims_skipped"] = sum(not d.get("drawn") for d in sk.get("dims", []))
    for msg in rep["problems"]:
        rep["notes"].append(f"Antes de exportar: {msg}")
    body: list[str] = []
    layers: dict[str, int] = {"0": 7}
    used = M.used_points(sk)
    total = len(sk["entities"])
    count = {"exact": "exact", "approx": "approx", "point": "points"}
    for k, e in enumerate(sk["entities"]):
        if progress and k % 2000 == 0 and progress(k, total) is False:
            raise DxfCancelled()
        if e.get("construction") and not include_construction:
            continue
        if e["type"] == "point" and e["id"] in used:
            continue
        layer = CONSTRUCTION_LAYER if e.get("construction") else _layer_name(e.get("layer") or "0")
        layers.setdefault(layer, 8 if e.get("construction") else 7)
        tags, how = _entity_tags(sk, e, ["8", layer], unit, chord_mm)
        body += tags
        rep[count[how]] += 1
    styles, blocks = _Styles(), []
    for x in texts:
        layer = _layer_name(x["layer"] or "0")
        layers.setdefault(layer, 7)
        body += _text_tags(x, layer, styles)
        rep["texts"] += 1
    for n, g in enumerate(drawings, 1):
        layer = _layer_name(g["layer"] or "0")
        layers.setdefault(layer, 7)
        _, b, put = _drawing(g, n, layer, styles, chord_mm)
        blocks += b
        body += put
    if rep["approx"]:
        rep["notes"].append(f"{rep['approx']} elipses o curvas van como polilínea a menos de {chord_mm} mm "
                            "(DXF R12 no tiene elipses ni splines)")
    if rep["dims_skipped"]:
        rep["notes"].append(f"{rep['dims_skipped']} cotas sin dibujo no se escriben (DXF R12)")
    box = GE.bbox(sk, include_construction) or (0.0, 0.0, 0.0, 0.0)
    head = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", *(["9", "$DWGCODEPAGE", "3", "ANSI_1252"] if texts or drawings else []), "9", "$INSUNITS", "70", "4",
            "9", "$MEASUREMENT", "70", "1",
            "9", "$EXTMIN", "10", _num(box[0] * unit), "20", _num(box[1] * unit), "30", "0.0",
            "9", "$EXTMAX", "10", _num(box[2] * unit), "20", _num(box[3] * unit), "30", "0.0", "0", "ENDSEC", "0", "SECTION", "2", "TABLES"]
    head += _table("LAYER", [["0", "LAYER", "2", name, "70", "0", "62", str(color), "6", "CONTINUOUS"] for name, color in layers.items()])
    if styles.names:
        head += _table("STYLE", styles.rows) + _table("APPID", [["0", "APPID", "2", "ACAD", "70", "0"]])
    head += ["0", "ENDSEC"]
    if blocks:
        head += ["0", "SECTION", "2", "BLOCKS", *blocks, "0", "ENDSEC"]
    head += ["0", "SECTION", "2", "ENTITIES"]
    text = "\n".join(head + body + ["0", "ENDSEC", "0", "EOF"]) + "\n"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(text.encode("cp1252", errors="replace"))
    os.replace(tmp, path)
    return rep
