"""SIGNAGE STUDIO · Medir el vehículo de verdad (sin Qt): de un genérico, o de una foto de lado con escala, a una cara **medida**.

    v = from_generic(ficha, "Furgoneta de Ana")              # o from_photo(…): una ficha tuya, con la forma de partida y nada comprobado
    todo(v, "left")                                           # qué falta, en frases, y qué medir a continuación
    add(v, "left", "dist", "p1", "p4", 1842, by="Luis", when="2026-12-23")            # para ajustar la forma
    add(v, "left", "dist", "p2", "p4", 1310, by="Luis", when="2026-12-23", check=True)  # para comprobarla: no se usa al ajustar
    v["survey"]["tol_mm"] = 5                                 # la que acepte el taller: no hay ninguna puesta
    fit(v, "left"); confirm(v, "left", ["door_front_l"], by="Luis", when="2026-12-23"); save(cfg, v)

**Un panel es apto** (`ready`) cuando se cumple todo esto, y se vuelve a calcular cada vez, nunca se guarda como «sí»:
- hay tolerancia, y cada medida que toca sus esquinas cuadra con el dibujo dentro de ella;
- las medidas fijan la forma: con ellas las esquinas no pueden moverse (cuatro lados no bastan: hace falta una diagonal);
- hay al menos una medida **de comprobación**, que no se ha usado para ajustar: si no, un error al apuntar no se vería;
- alguien lo ha confirmado con su nombre y su fecha, y desde entonces no ha cambiado ni la forma, ni sus zonas, ni sus medidas, ni la tolerancia.
Una cara es «medida» si lo son todos sus paneles rotulables; si no, `produce` solo da por buena la parte comprobada.

`kind`: dist = de punto a punto · along = solo en horizontal · height = del suelo al punto. Todo en mm y en plano: con la cinta recta, no siguiendo la chapa.

**Límites** (`LIMITS`): se comprueban las esquinas; lo curvo que hay entre ellas sigue siendo el dibujo de partida.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import json
import math
import os
import re

import numpy as np
from textos import coma

KINDS = {"dist": "de punto a punto", "along": "en horizontal", "height": "del suelo al punto"}
LIMITS = ("Se comprueban las esquinas de cada panel. Los bordes curvos entre ellas son los del dibujo de partida: deja material de más y recorta en el vehículo.",
          "Se mide en plano, con la cinta recta: lo que se alarga la chapa por ser curva lo dice el mapa de estiramiento.")
PHOTO_LIMIT = "Una foto deforma lo que no está en el plano de la medida de escala: hazla de lejos, de frente y a media altura. La forma no vale hasta comprobarla."
CORNER = 0.08                    # una esquina es lo que se aparta más de esta parte del tamaño del panel
SAME_MM = 3.0                    # esquinas más juntas son el mismo punto
RANK = 0.02                      # por debajo de esto, unas medidas casi alineadas no fijan nada
MAX_MM = 30000.0


# ---------------------------------------------------------------------------------------------- empezar
def _user_id(name: str, taken=()) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:50] or "vehiculo"
    base = base if len(base) > 1 else base + "-1"
    out, k = base, 2
    while out in taken:
        out, k = f"{base}-{k}", k + 1
    return out


def _corners(poly) -> list[list[float]]:
    import cv2
    q = np.asarray(poly, np.float32)
    got = cv2.approxPolyDP(q, CORNER * float(np.linalg.norm(np.ptp(q, 0))), True)[:, 0].tolist()
    return got if len(got) > 2 else [list(map(float, p)) for p in poly]


def _set_points(v: dict) -> None:
    """Los puntos que se pueden medir de cada cara: las esquinas de sus paneles, una sola vez cada una."""
    s = v["survey"]
    for face in v["faces"]:
        pts: dict[str, list[float]] = {}
        for pid, p in v["panels"].items():
            if p.get("face") != face or not p.get("printable", True):
                continue
            ids = []
            for c in _corners(p["poly_mm"]):
                k = next((k for k, q in pts.items() if math.dist(c, q) < SAME_MM), None)
                if k is None:
                    k = f"p{len(pts) + 1}"
                    pts[k] = [float(c[0]), float(c[1])]
                if k not in ids:
                    ids.append(k)
            s["corners"][pid] = ids
        s["points"][face] = pts


def _new(name: str, base: dict) -> dict:
    return {"tol_mm": None, "base": base, "points": {}, "corners": {}, "measures": [], "confirmed": {}, "name": name}


def from_generic(base: dict, name: str, taken=()) -> dict:
    """Una ficha tuya con la forma de `base`. Todavía no hay nada comprobado."""
    if not base.get("faces"):
        raise ValueError("Este vehículo no tiene caras dibujadas de las que partir.")
    v = copy.deepcopy(base)
    v.update(id=_user_id(name, taken), name=name.strip() or base["name"], origin="measured", maker=None, model_version=1, geometry=None,
             precision={"vehicle": "illustrative", "faces": {}}, dims_source=f"Las de «{base['name']}», de donde se partió: sin comprobar",
             license={"name": "", "author": "", "source": "Medido por el usuario"}, notes="")
    v["survey"] = _new(name, {"kind": "vehicle", "id": base["id"], "name": base["name"], "sha256": base.get("sha256", "")})
    _set_points(v)
    return _refresh(v)


def from_photo(path: str, name: str, face: str, outline_px, scale, ground=None, panels=None, category: str = "van", taken=()) -> dict:
    """Una ficha con una sola cara dibujada sobre una foto. `outline_px` = el contorno en píxeles de la foto; `scale` = (a, b, mm, quién, fecha): dos puntos
    de la foto y lo que hay entre ellos de verdad; `ground` = dos puntos del suelo (endereza la foto y pone el cero de altura; sin ellos, el
    punto más bajo del contorno); `panels` = [(nombre, puntos en píxeles)], o el contorno entero."""
    from signage import catalog as C
    if face not in C.FACES:
        raise ValueError("Esa cara no existe.")
    a, b, mm, by, when = scale
    mm = _mm(mm)
    a, b = np.asarray(a, float), np.asarray(b, float)
    if np.linalg.norm(b - a) < 20:
        raise ValueError("Los dos puntos de la escala están demasiado juntos en la foto: elige una medida más larga.")
    if len(outline_px) < 3:
        raise ValueError("Dibuja el contorno de la cara: hacen falta al menos tres puntos.")
    k = mm / float(np.linalg.norm(b - a))
    ang = 0.0
    if ground is not None:
        g = np.asarray(ground, float)
        g = g[np.argsort(g[:, 0])]
        if g[1, 0] - g[0, 0] < 20:
            raise ValueError("Marca el suelo con dos puntos separados, uno a cada lado.")
        ang = math.atan2(g[1, 1] - g[0, 1], g[1, 0] - g[0, 0])
    rot = np.array([[math.cos(ang), math.sin(ang)], [-math.sin(ang), math.cos(ang)]])
    turn = lambda q: (np.asarray(q, float).reshape(-1, 2) @ rot.T) * [k, -k]  # noqa: E731
    out = turn(outline_px)
    zero = np.array([(out[:, 0].min() + out[:, 0].max()) / 2, turn(ground)[:, 1].mean() if ground is not None else out[:, 1].min()])
    put = lambda q: [[float(x), float(y)] for x, y in turn(q) - zero]  # noqa: E731
    fn = C.FACES[face]
    with open(path, "rb") as h:
        sha = hashlib.sha256(h.read()).hexdigest()
    v = C.normalize({"id": _user_id(name, taken), "name": name.strip() or fn, "category": category, "origin": "measured", "faces": {face: {"name": fn, "outline_mm": put(outline_px)}},
                     "panels": {f"{face}_{i + 1}": {"face": face, "name": n, "poly_mm": put(q), "printable": True} for i, (n, q) in enumerate(panels or [(fn, outline_px)])},
                     "license": {"source": "Medido por el usuario"}})
    v["survey"] = _new(name, {"kind": "photo", "path": os.path.abspath(path), "sha256": sha, "mm_per_px": k})
    _set_points(v)
    ids = [add_point(v, face, *put(q)[0], label) for q, label in ((a, "Escala, un extremo"), (b, "Escala, el otro"))]
    add(v, face, "dist", *ids, mm, by, when, note="La escala de la foto")
    return _refresh(v)


def _refresh(v: dict) -> dict:
    """Lo que se deduce de los contornos, y la huella."""
    from signage import catalog as C
    from signage import parametric as P
    for f in v["faces"].values():
        if not f.get("outline_mm"):
            continue
        q = np.asarray(f["outline_mm"], float)
        box = [*q.min(0), *q.max(0)]
        if len(f.get("pad_mm") or ()) != 4:                             # lo que la lámina deja alrededor (hasta el suelo): igual que en la de partida
            r = f.get("rect_mm") or box
            f["pad_mm"], f["floor"] = [float(a - b) for a, b in zip(r, box)], bool(abs(r[1]) < 1e-6)
        f["rect_mm"] = [float(a + b) for a, b in zip(box, f["pad_mm"])]
        if f.get("floor"):
            f["rect_mm"][1] = min(0.0, float(box[1]))
    for p in v["panels"].values():
        q = np.asarray(p["poly_mm"], float)
        p["bbox_mm"] = [float(x) for x in (*q.min(0), *q.max(0))]
        p["area_m2"] = round(abs(P.area(p["poly_mm"])) / 1e6, 3)
    v["sha256"] = C.fingerprint(v)
    v["precision"] = {"vehicle": "illustrative", "faces": {f: "measured" for f in v["faces"] if complete(v, f)}}
    return v


# ---------------------------------------------------------------------------------------------- medidas
def _mm(x) -> float:
    try:
        x = float(x)
    except (TypeError, ValueError):
        x = float("nan")
    if not 0 < x <= MAX_MM:
        raise ValueError("La medida tiene que ser un número de milímetros mayor que cero (y de menos de 30 metros).")
    return x


def _signed(by: str, when: str) -> tuple[str, str]:
    by = (by or "").strip()
    if not by:
        raise ValueError("Falta quién ha tomado la medida.")
    try:
        d = datetime.date.fromisoformat(str(when)[:10])
    except ValueError:
        raise ValueError("Falta la fecha de la medida (año-mes-día).") from None
    if d > datetime.date.today() + datetime.timedelta(days=1):                      # un día de margen por el huso horario
        raise ValueError("La fecha de la medida es de un día que aún no ha llegado.")
    return by[:80], d.isoformat()


def add_point(v: dict, face: str, u: float, w: float, label: str = "") -> str:
    """Un punto más donde poner la cinta (el eje de una rueda, una moldura…)."""
    pts = v["survey"]["points"].setdefault(face, {})
    k = f"p{max((int(x[1:]) for x in pts), default=0) + 1}"
    pts[k] = [float(u), float(w)]
    if label:
        v["survey"].setdefault("labels", {})[f"{face}/{k}"] = label[:60]
    return k


def add(v: dict, face: str, kind: str, a: str, b: str | None, mm: float, by: str, when: str, check: bool = False, note: str = "") -> dict:
    s = v["survey"]
    pts = s["points"].get(face) or {}
    if kind not in KINDS:
        raise ValueError("No sé qué clase de medida es esa.")
    b = None if kind == "height" else b
    if a not in pts or (kind != "height" and (b not in pts or a == b)):
        raise ValueError("Elige dos puntos distintos de la cara." if kind != "height" else "Elige un punto de la cara.")
    by, when = _signed(by, when)
    m = {"id": f"m{max((int(x['id'][1:]) for x in s['measures']), default=0) + 1}", "face": face, "kind": kind, "a": a, "b": b, "mm": _mm(mm),
         "by": by, "when": when, "check": bool(check), "note": note[:200]}
    s["measures"].append(m)
    return m


def remove(v: dict, mid: str) -> None:
    v["survey"]["measures"] = [m for m in v["survey"]["measures"] if m["id"] != mid]


def value(v: dict, m: dict) -> float:
    """Lo que mide eso mismo en el dibujo de ahora."""
    return _value(m, v["survey"]["points"][m["face"]])


def _value(m: dict, pts: dict) -> float:
    a = pts[m["a"]]
    if m["kind"] == "height":
        return a[1]
    b = pts[m["b"]]
    return abs(b[0] - a[0]) if m["kind"] == "along" else math.dist(a, b)


def _of(v: dict, face: str) -> list[dict]:
    return [m for m in v["survey"]["measures"] if m["face"] == face]


def _row(m: dict, pts: dict, at: dict) -> np.ndarray:
    """Cuánto cambia la medida al mover cada punto (x, y de cada uno, en el orden de `at`)."""
    r = np.zeros(2 * len(at))
    i, a = 2 * at[m["a"]], pts[m["a"]]
    if m["kind"] == "height":
        r[i + 1] = 1
        return r
    j, b = 2 * at[m["b"]], pts[m["b"]]
    d = np.array([b[0] - a[0], b[1] - a[1]])
    d = np.array([math.copysign(1, d[0]), 0.0]) if m["kind"] == "along" else d / max(np.linalg.norm(d), 1e-9)
    r[i:i + 2], r[j:j + 2] = -d, d
    return r


def fit(v: dict, face: str) -> dict:
    """Mueve la forma lo menos posible para que cuadre con las medidas de ajuste (primero entera, luego punto a punto) y arrastra contornos,
    zonas y juntas. Devuelve {"moved": lo que más se ha movido un punto, "off": [las que no cuadran entre sí]}. Si la forma se da la vuelta, no
    toca nada y lo dice."""
    s = v["survey"]
    pts = s["points"][face]
    ms = [m for m in _of(v, face) if not m["check"]]
    if not ms:
        raise ValueError("Aún no hay ninguna medida para ajustar la forma.")
    ids = list(pts)
    at = {k: i for i, k in enumerate(ids)}
    x0 = np.array([pts[k] for k in ids], float)
    now = lambda x: {k: x[i] for k, i in at.items()}  # noqa: E731
    size = max(float(np.ptp(x0, 0).max()), 1.0)
    x = x0.copy()
    for whole in (True, False):
        for _ in range(60):
            q = now(x)
            res = np.array([m["mm"] - _value(m, q) for m in ms])
            if np.abs(res).max() < 1e-6:
                break
            jac = np.array([_row(m, q, at) for m in ms])
            if whole:                                                   # estirar o encoger todo, desde el suelo y el centro
                base = np.zeros((2 * len(ids), 2))
                base[0::2, 0], base[1::2, 1] = x[:, 0] / size, x[:, 1] / size
                step = base @ np.linalg.lstsq(jac @ base, res, rcond=1e-3)[0]
            else:
                step = np.linalg.lstsq(jac, res, rcond=1e-4)[0]
            big = np.abs(step).max()
            x += (step * min(1.0, size / 4 / max(big, 1e-9))).reshape(-1, 2)
            if big < 1e-7:
                break
    warp = _spline(x0, x - x0)
    new, bad = {}, False
    from signage import parametric as P
    for where, key, items in (("faces", "outline_mm", [(face, v["faces"][face])]), ("panels", "poly_mm", [(k, p) for k, p in v["panels"].items() if p.get("face") == face]),
                              ("zones", "poly_mm", [(i, z) for i, z in enumerate(v["zones"]) if z.get("face") == face]),
                              ("gaps", "line_mm", [(i, g) for i, g in enumerate(v["gaps"]) if g.get("face") == face])):
        for k, it in items:
            if it.get(key):
                q = np.asarray(it[key], float)
                r = (q + warp(q)).tolist()
                if where != "gaps":
                    was, is_ = P.area(it[key]), P.area(r)
                    bad |= was * is_ <= 0 or not 0.2 < is_ / was < 5
                new[(where, k)] = (it, key, r)
    if bad or not np.isfinite(x).all():
        raise ValueError("Con esas medidas la forma se dobla sobre sí misma: revisa si alguna está mal apuntada o entre otros puntos.")
    for it, key, r in new.values():
        it[key] = r
    for k, i in at.items():
        pts[k] = [float(x[i, 0]), float(x[i, 1])]
    _refresh(v)
    lim = s["tol_mm"] if s["tol_mm"] is not None else 1.0
    return {"moved": float(np.linalg.norm(x - x0, axis=1).max()), "off": [m["id"] for m in ms if abs(value(v, m) - m["mm"]) > lim]}


def _spline(p: np.ndarray, d: np.ndarray):
    """El movimiento de unos pocos puntos llevado a todo el dibujo sin quiebros (placa fina); pasa exacto por los puntos."""
    size = max(float(np.ptp(p, 0).max()), 1.0)
    c = p.mean(0)
    q = (p - c) / size

    def u(a):
        r2 = ((a[:, None] - q[None]) ** 2).sum(-1)
        return np.where(r2 > 0, r2 * np.log(np.maximum(r2, 1e-300)), 0)
    n = len(q)
    h = np.column_stack([np.ones(n), q])
    m = np.block([[u(q), h], [h.T, np.zeros((3, 3))]])
    w = np.linalg.lstsq(m, np.vstack([d, np.zeros((3, 2))]), rcond=1e-12)[0]

    def f(a):
        a = (np.asarray(a, float) - c) / size
        return np.column_stack([u(a), np.ones(len(a)), a]) @ w
    return f


# ---------------------------------------------------------------------------------------------- ¿está fijado?
def _null(rows: np.ndarray, n: int) -> np.ndarray:
    if not len(rows):
        return np.eye(n)
    _u, s, vt = np.linalg.svd(rows, full_matrices=True)
    return vt[int((s > RANK).sum()):]


def _loose(v: dict, face: str, corners: list[str], ms: list[dict]) -> tuple[np.ndarray, dict]:
    """Los movimientos que las medidas aún permiten a esas esquinas (sin contar moverlo o girarlo todo junto)."""
    pts = v["survey"]["points"][face]
    at = {k: i for i, k in enumerate(pts)}
    ids = sorted(at[k] for k in corners)
    p = np.array([pts[k] for k in pts], float)
    c = p[ids].mean(0)
    rigid = np.zeros((3, 2 * len(at)))
    for i in ids:
        rigid[0, 2 * i], rigid[1, 2 * i + 1] = 1, 1
        rigid[2, 2 * i:2 * i + 2] = -(p[i, 1] - c[1]), p[i, 0] - c[0]
    rigid /= np.maximum(np.linalg.norm(rigid, axis=1, keepdims=True), 1e-9)           # tres filas perpendiculares entre sí
    keep = np.zeros(2 * len(at), bool)
    for i in ids:
        keep[2 * i:2 * i + 2] = True
    null = _null(np.array([_row(m, pts, at) for m in ms]), 2 * len(at)) * keep
    null = null - (null @ rigid.T) @ rigid
    return null[np.linalg.norm(null, axis=1) > 1e-6], at


def suggest(v: dict, face: str, corners: list[str]) -> list[tuple[str, str]]:
    """Las distancias que faltan para fijar esas esquinas, de las más fáciles (lados) a las diagonales."""
    pts = v["survey"]["points"][face]
    ms = [m for m in _of(v, face) if not m["check"]]
    n = len(corners)
    size = max(math.dist(pts[a], pts[b]) for a in corners for b in corners)
    cand = [(a, b, 1.0 if (j - i) in (1, n - 1) else 0.6) for i, a in enumerate(corners) for j, b in enumerate(corners) if j > i and math.dist(pts[a], pts[b]) > size * .02]
    out: list[tuple[str, str]] = []
    while cand:
        loose, at = _loose(v, face, corners, ms)
        if not len(loose):
            break
        gain = [np.linalg.norm(loose @ _row({"kind": "dist", "a": a, "b": b}, pts, at)) * w for a, b, w in cand]
        k = int(np.argmax(gain))
        if gain[k] < RANK:
            break
        a, b, _w = cand.pop(k)
        out.append((a, b))
        ms = [*ms, {"kind": "dist", "a": a, "b": b}]
    return out


def point_name(v: dict, face: str, k: str) -> str:
    if t := v["survey"].get("labels", {}).get(f"{face}/{k}"):
        return f"{k} ({t.lower()})"
    return k


# ---------------------------------------------------------------------------------------------- qué falta
def _panel_sig(v: dict, face: str, pid: str) -> str:
    s = v["survey"]
    p, ids = v["panels"][pid], set(s["corners"].get(pid) or [])
    rnd = lambda q: [[round(x, 2), round(y, 2)] for x, y in q]  # noqa: E731
    what = {"poly": rnd(p["poly_mm"]), "printable": p.get("printable", True), "tol": float(s["tol_mm"] or 0),
            "zones": [[z["id"], z.get("kind"), rnd(z["poly_mm"])] for z in v["zones"] if z.get("panel") == pid and z.get("poly_mm")],
            "measures": sorted([m["kind"], m["a"], m["b"] or "", m["mm"], m["check"], m["by"], m["when"]] for m in _of(v, face) if {m["a"], m["b"]} & ids)}
    return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()


def missing(v: dict, face: str, pid: str) -> list[dict]:
    """Lo que le falta a un panel para poder confirmarlo: [{"code", "message", "measure"?, "pairs"?}]."""
    s = v["survey"]
    out: list[dict] = []
    ids = s["corners"].get(pid) or []
    if len(ids) < 3:
        return [{"code": "corners", "message": "Este panel no tiene esquinas que medir."}]
    if s["tol_mm"] is None:
        out.append({"code": "tolerance", "message": "Falta la tolerancia: cuántos milímetros de diferencia acepta tu taller."})
    near = [m for m in _of(v, face) if {m["a"], m["b"]} & set(ids)]
    if s["tol_mm"] is not None:
        for m in near:
            if abs(d := value(v, m) - m["mm"]) > s["tol_mm"] + 1e-6:
                where = point_name(v, face, m["a"]) + (f" a {point_name(v, face, m['b'])}" if m["b"] else "")
                out.append({"code": "off", "measure": m["id"], "message": f"De {where} mediste {coma(m['mm']):g} mm y el dibujo tiene {value(v, m):.0f}: {abs(d):.0f} mm de "
                            f"diferencia. " + ("Repite esa medida, o úsala para ajustar y toma otra de comprobación." if m["check"] else "Ajusta la forma o repite la medida.")})
    if pairs := suggest(v, face, ids):
        out.append({"code": "shape", "pairs": pairs, "message": f"Falta{'n' if len(pairs) > 1 else ''} {len(pairs)} medida{'s' if len(pairs) > 1 else ''} para fijar la forma: "
                    + ", ".join(f"{a}–{b}" for a, b in pairs) + "."})
    inside = [m for m in near if m["check"] and {m["a"], m["b"]} - {None} <= set(ids)]
    if not inside:
        out.append({"code": "check", "message": "Falta una medida de comprobación entre dos de sus esquinas, que no se use para ajustar."})
    return out


def state(v: dict, face: str, pid: str) -> str:
    """todo (falta algo) | confirm (solo falta confirmarlo) | changed (se confirmó y luego cambió) | ready."""
    if missing(v, face, pid):
        return "todo"
    c = v["survey"]["confirmed"].get(pid)
    return "confirm" if not c else "ready" if c["sig"] == _panel_sig(v, face, pid) else "changed"


def panels_of(v: dict, face: str) -> list[str]:
    return [k for k, p in v["panels"].items() if p.get("face") == face and p.get("printable", True)]


def ready(v: dict, face: str) -> set[str]:
    """Los paneles comprobados de una cara, y ninguno más."""
    return {p for p in panels_of(v, face) if state(v, face, p) == "ready"}


def joined(v: dict, face: str, pids) -> list[tuple[str, str]]:
    """Lo que falta para saber cómo están colocados esos paneles **entre sí**: dos paneles bien medidos pueden estar mal puestos uno respecto al otro."""
    ids = list(dict.fromkeys(k for p in pids for k in v["survey"]["corners"].get(p) or []))
    return suggest(v, face, ids) if len(set(pids)) > 1 else []


def complete(v: dict, face: str) -> bool:
    ps = panels_of(v, face)
    return bool(ps) and ready(v, face) == set(ps) and not joined(v, face, ps)


def confirm(v: dict, face: str, pids, by: str, when: str) -> None:
    """«Lo he comprobado en el vehículo». Solo si no falta nada."""
    by, when = _signed(by, when)
    for p in pids:
        if p not in panels_of(v, face):
            raise ValueError("Ese panel no es de esta cara.")
        if got := missing(v, face, p):
            raise ValueError(f"{v['panels'][p]['name']}: {got[0]['message']}")
    for p in pids:
        v["survey"]["confirmed"][p] = {"by": by, "when": when, "sig": _panel_sig(v, face, p)}
    _refresh(v)


def todo(v: dict, face: str) -> list[str]:
    """Todo lo que separa a la cara de ser apta, en frases."""
    out = []
    for p in panels_of(v, face):
        nm, st = v["panels"][p]["name"], state(v, face, p)
        if st == "todo":
            out += [f"{nm}: {m['message']}" for m in missing(v, face, p)]
        elif st == "confirm":
            out.append(f"{nm}: todo cuadra. Falta que alguien lo confirme.")
        elif st == "changed":
            c = v["survey"]["confirmed"][p]
            out.append(f"{nm}: ha cambiado desde que {c['by']} lo confirmó ({c['when']}). Revísalo y confírmalo otra vez.")
    if not out and (pairs := joined(v, face, panels_of(v, face))):
        out.append("Falta medir cómo están los paneles entre sí: " + ", ".join(f"{a}–{b}" for a, b in pairs) + ".")
    return out


# ---------------------------------------------------------------------------------------------- guardar
def normalize(s) -> dict | None:
    """Lo que se lee del disco. Lo que no se entiende se quita; nada se da por bueno."""
    if not isinstance(s, dict):
        return None
    out = {**_new(str(s.get("name") or ""), s.get("base") if isinstance(s.get("base"), dict) else {}), "labels": s.get("labels") if isinstance(s.get("labels"), dict) else {}}
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)  # noqa: E731
    out["tol_mm"] = float(s["tol_mm"]) if num(s.get("tol_mm")) and s["tol_mm"] > 0 else None
    for f, pts in (s.get("points") or {}).items():
        out["points"][f] = {k: [float(q[0]), float(q[1])] for k, q in pts.items() if re.fullmatch(r"p\d+", k) and len(q) == 2 and all(map(num, q))}
    every = {k for pts in out["points"].values() for k in pts}
    out["corners"] = {p: [k for k in ids if k in every] for p, ids in (s.get("corners") or {}).items() if isinstance(ids, list)}
    for m in s.get("measures") or []:
        try:
            pts = out["points"][m["face"]]
            _signed(m["by"], m["when"])
            if m["kind"] in KINDS and m["a"] in pts and (m["kind"] == "height" or m["b"] in pts) and re.fullmatch(r"m\d+", m["id"]):
                out["measures"].append({**m, "b": m.get("b"), "mm": _mm(m["mm"]), "check": bool(m.get("check")), "note": str(m.get("note") or "")})
        except (KeyError, TypeError, ValueError):
            continue
    out["confirmed"] = {p: c for p, c in (s.get("confirmed") or {}).items() if isinstance(c, dict) and {"by", "when", "sig"} <= set(c)}
    return out


def save(cfg: str, v: dict) -> str:
    """Guarda la ficha en tu catálogo. Si la forma ha cambiado, es otra versión: los proyectos que la usan lo sabrán."""
    from signage import catalog as C
    folder = os.path.join(C.user_dir(cfg), v["id"])
    path = os.path.join(folder, C.FICHA)
    _refresh(v)
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as h:
            old = json.load(h)
        if old.get("origin") != "measured":
            raise ValueError("Ya hay otro vehículo con ese identificador: cambia el nombre.")
        v["model_version"] = int(old.get("model_version") or 1) + (old.get("sha256") != v["sha256"])
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as h:
        json.dump(v, h, ensure_ascii=False, indent=1)
        h.flush()
        os.fsync(h.fileno())
    os.replace(tmp, path)
    return path
