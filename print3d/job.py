"""El trabajo de impresión: qué piezas, cómo van puestas, si van vaciadas y en qué bandeja (sin Qt). Archivo `.pfprint`.

    doc = new("Bandeja de hoy")
    x = add(cfg, doc, "Robot", pos, tri)                 # la malla se guarda aparte, por su huella; nunca cambia
    pos, tri = mesh(cfg, doc, x)                         # como se va a imprimir: arreglada, girada, vaciada y sobre la cama
    set_turn(doc, x, turn, "Menos soportes"); set_hollow(cfg, doc, x, recipe, got)
    place(cfg, doc, printer); put_new(cfg, doc, printer) # repartirlas todas, o solo lo que aún no tiene sitio

- **La pieza original no cambia**: `src` es la que llegó, `fix` la arreglada, y girar y vaciar son datos. Quitar el vaciado es olvidarlo.
- Los agujeros se hacen para una postura: al cambiarla, el vaciado se quita (`set_turn` lo dice).
- Un vaciado con resina atrapada no se puede usar: `set_hollow` lo rechaza.
- Cada copia puede llevar su giro y su altura (`plate.pose`). Son para la postura de su pieza: si esa cambia, la copia vuelve a la cama (`tidy`).
- Con piezas que se pisan el trabajo se guarda, pero no se manda a imprimir (`stops`).
- Lo calculado (avisos, plástico, dibujos) no va en el trabajo: `Facts`, en `calculos.json`, se vuelve a hacer si falta.
"""
from __future__ import annotations

import hashlib
import json
import os
import zipfile
import zlib
import time
import uuid

import numpy as np

from workspaces.project_store import ProjectStore

from . import piece as P
from . import plate as PL

EXT, FORMAT, VERSION = ".pfprint", "phootflow-print3d", 1
GAP = 5.0                                    # de partida entre piezas; se cambia en la bandeja
FILL = {"walls": 3, "infill": 0.15}          # de partida para calcular el plástico; se cambia en «Ahorrar»
MOST = 500


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def new(name: str = "") -> dict:
    return normalize({"id": new_id(), "name": name or "Bandeja " + time.strftime("%d-%m"), "created": time.time()})


def _f(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if lo <= v <= hi else default


def _turn(v):
    try:
        a = np.asarray(v, float)
    except (TypeError, ValueError):
        return None
    ok = a.shape == (3, 3) and np.isfinite(a).all() and np.allclose(a @ a.T, np.eye(3), atol=1e-6) and np.linalg.det(a) > 0
    return a.tolist() if ok else None


def _piece(x) -> dict | None:
    if not isinstance(x, dict) or not isinstance(x.get("src"), str):
        return None
    x = dict(x)
    x["id"] = str(x.get("id") or new_id())
    x["name"] = str(x.get("name") or "Pieza")[:80]
    x["qty"] = int(_f(x.get("qty"), 1, MOST, 1))
    x["turn"], x["spin"] = _turn(x.get("turn")), _f(x.get("spin"), -360, 360, 0.0) % 360
    x["posture"], x["no_hollow"] = str(x.get("posture") or ""), str(x.get("no_hollow") or "")
    h = x.get("hollow")
    x["hollow"] = h if isinstance(h, dict) and isinstance(h.get("key"), str) else None
    f = x.get("fill") if isinstance(x.get("fill"), dict) else {}
    x["fill"] = {"walls": int(_f(f.get("walls"), 1, 50, FILL["walls"])), "infill": _f(f.get("infill"), 0, 1, FILL["infill"])}
    x["fine"] = [str(k) for k in x.get("fine") or ()]    # avisos que el usuario ha dejado pasar («Seguir así»)
    x["size"] = [_f(v, 0, 1e6, 0.0) for v in x.get("size") or ()][:3]
    x["mm3"] = _f(x.get("mm3"), 0, 1e15, 0.0)
    return x


def _item(o: dict) -> dict:
    out = {"id": o["id"], "copy": o["copy"], "x": _f(o.get("x"), -1e5, 1e5, 0.0), "y": _f(o.get("y"), -1e5, 1e5, 0.0),
           "turned": bool(o.get("turned")), "locked": bool(o.get("locked"))}
    z, rot = _f(o.get("z"), 0, 1e5, 0.0), _turn(o.get("rot"))
    nums = [[_f(v, -1e6, 1e6, None) for v in o.get(k) or ()] if isinstance(o.get(k), (list, tuple)) else [] for k in ("size", "low")]
    if rot and all(len(v) == 3 and None not in v for v in nums):
        out.update(rot=rot, size=nums[0], low=nums[1], turned=False)
    if z:
        out["z"] = z
    if z or "rot" in out:
        out["base"] = str(o.get("base") or "")
    if isinstance(o.get("tower"), str) and z >= 0:
        out["tower"] = o["tower"]
    return out


def normalize(d: dict) -> dict:
    d = dict(d) if isinstance(d, dict) else {}
    d.update(format=FORMAT, version=max(VERSION, int(_f(d.get("version"), 1, 1e6, VERSION))), id=str(d.get("id") or new_id()), name=str(d.get("name") or "Sin nombre")[:120])
    d["printer"], d["material"] = str(d.get("printer") or ""), str(d.get("material") or "")
    d["gap_mm"] = _f(d.get("gap_mm"), 0, 200, GAP)
    d["pieces"] = [x for x in map(_piece, d.get("pieces") or ()) if x]
    d["client"], d["notes"] = str(d.get("client") or ""), str(d.get("notes") or "")
    trays, seen = [], set()
    by = {x["id"]: x["qty"] for x in d["pieces"]}
    for tr in d.get("trays") or ():
        items = []
        for o in tr if isinstance(tr, list) else ():
            k = (o.get("id"), o.get("copy")) if isinstance(o, dict) else (None, None)
            if k[0] in by and isinstance(k[1], int) and 0 <= k[1] < by[k[0]] and k not in seen:
                seen.add(k)
                items.append(_item(o))
        trays.append(items)
    d["trays"] = trays
    d["results"] = [r for r in ({"key": str(r.get("key") or ""), "hours": _f(r.get("hours"), 0, 1e4, 0.0), "grams": _f(r.get("grams"), 0, 1e6, 0.0), "when": _f(r.get("when"), 0, 1e11, 0.0)}
                                for r in d.get("results") or () if isinstance(r, dict)) if r["key"]][-100:]      # lo que dijo su programa de cada bandeja
    d["meant"] = [str(m) for m in d.get("meant") or ()][-200:]      # enganches que el usuario quiere así (`stuck_key`)
    tidy(d)
    return d


STORE = ProjectStore("print3d", EXT, normalize, new_id, lambda d: {"pieces": sum(x["qty"] for x in d["pieces"])})


# ------------------------------------------------------------------ mallas
def folder(cfg: str, doc: dict) -> str:
    return STORE.project_dir(cfg, doc["id"])


def keep(cfg: str, doc: dict, pos, tri) -> str:
    """Guarda una malla por su huella (dos iguales son una) y la devuelve."""
    pos, tri = np.ascontiguousarray(pos, np.float64), np.ascontiguousarray(tri, np.int32)
    key = hashlib.sha256(pos.tobytes() + tri.tobytes()).hexdigest()[:20]
    d = os.path.join(folder(cfg, doc), "mallas")
    path = os.path.join(d, key + ".npz")
    try:
        load(path)                                             # si la que hay está dañada, se vuelve a escribir
    except FileNotFoundError:
        os.makedirs(d, exist_ok=True)
        try:
            with open(path + ".part", "wb") as f:
                np.savez(f, p=pos, t=tri)
            os.replace(path + ".part", path)
        finally:
            if os.path.exists(path + ".part"):
                os.remove(path + ".part")
    return key


def load(path: str) -> tuple[np.ndarray, np.ndarray]:
    """Una malla guardada. `FileNotFoundError`, también si está dañada: se arregla igual, volviendo a añadir la pieza."""
    if not os.path.isfile(path):
        raise FileNotFoundError("Falta la malla de esta pieza: quítala y vuelve a añadirla")
    try:
        with open(path, "rb") as f, np.load(f) as z:           # abierto aquí: con una dañada, `np.load` lo deja cogido y no se podría sustituir
            return z["p"], z["t"].astype(np.int64)
    except (ValueError, KeyError, EOFError, zipfile.BadZipFile, zlib.error) as e:
        raise FileNotFoundError("La malla de esta pieza está dañada: quítala y vuelve a añadirla") from e


def stored(cfg: str, doc: dict, key: str) -> tuple[np.ndarray, np.ndarray]:
    return load(os.path.join(folder(cfg, doc), "mallas", key + ".npz"))


def spun(p: np.ndarray, x: dict) -> np.ndarray:
    return P.turn_z(p, x["spin"]) if x["spin"] else p


def base(cfg: str, doc: dict, x: dict) -> tuple[np.ndarray, np.ndarray]:
    """Arreglada y en su postura, sin vaciar ni girar sobre la cama."""
    p, t = stored(cfg, doc, x.get("fix") or x["src"])
    return P.drop(p, None if x["turn"] is None else np.array(x["turn"])), t


def mesh(cfg: str, doc: dict, x: dict) -> tuple[np.ndarray, np.ndarray]:
    p, t = stored(cfg, doc, x["hollow"]["key"]) if x["hollow"] else base(cfg, doc, x)
    return spun(p, x), t


def signature(x: dict) -> str:
    """Cambia si cambia lo que se va a imprimir."""
    return hashlib.sha256(json.dumps([x.get("fix") or x["src"], x["turn"], x["spin"], (x["hollow"] or {}).get("key")]).encode()).hexdigest()[:20]


def stand(x: dict) -> str:
    """Cambia si cambia la postura de la pieza (vaciarla no la mueve): el giro y la altura de sus copias son para esta."""
    return hashlib.sha256(json.dumps([x.get("fix") or x["src"], x["turn"], x["spin"]]).encode()).hexdigest()[:12]


def measure(cfg: str, doc: dict, x: dict) -> None:
    from sculpt import mesh as M
    p, t = mesh(cfg, doc, x)
    x["size"], x["mm3"] = np.ptp(p, axis=0).tolist(), max(0.0, float(M.volume(p, t)) if M.closed(t) else 0.0)


# ------------------------------------------------------------------ piezas
def piece(doc: dict, pid: str) -> dict | None:
    return next((x for x in doc["pieces"] if x["id"] == pid), None)


def add(cfg: str, doc: dict, name: str, pos, tri, qty: int = 1, source: dict | None = None, no_hollow: str = "") -> dict:
    """Una pieza más. `no_hollow`: por qué no hay que vaciarla (lo dice quien la manda, p. ej. Joyería)."""
    return put(doc, make(cfg, doc, name, pos, tri, qty, source, no_hollow))


def make(cfg: str, doc: dict, name: str, pos, tri, qty: int = 1, source: dict | None = None, no_hollow: str = "") -> dict:
    """La pieza ya guardada y medida, sin meterla aún en el trabajo (lo lento de `add`: vale en otro hilo)."""
    x = _piece({"src": keep(cfg, doc, pos, tri), "name": (name or "Pieza")[:70], "qty": qty, "from": source or {}, "no_hollow": no_hollow})
    measure(cfg, doc, x)
    return x


def put(doc: dict, x: dict) -> dict:
    names, base_name, n = {y["name"] for y in doc["pieces"]}, x["name"], 1
    while x["name"] in names:
        n += 1
        x["name"] = f"{base_name} {n}"
    doc["pieces"].append(x)
    return x


def remove(doc: dict, pid: str) -> None:
    doc["pieces"] = [x for x in doc["pieces"] if x["id"] != pid]
    tidy(doc)


def set_qty(doc: dict, x: dict, qty: int) -> None:
    x["qty"] = max(1, min(MOST, int(qty)))
    tidy(doc)


def tidy(doc: dict) -> None:
    """Fuera de las bandejas lo que ya no existe, y las que se quedan vacías al final."""
    by = {x["id"]: x["qty"] for x in doc["pieces"]}
    doc["trays"] = [[o for o in tr if o["copy"] < by.get(o["id"], 0)] for tr in doc["trays"]]
    base = {x["id"]: stand(x) for x in doc["pieces"]}
    for o in _all(doc, own=True):
        if ("rot" in o or o.get("z")) and o.get("base") != base[o["id"]]:
            for k in ("rot", "size", "low", "z", "base", "tower"):
                o.pop(k, None)
    while doc["trays"] and not doc["trays"][-1]:
        doc["trays"].pop()


def set_fix(cfg: str, doc: dict, x: dict, pos, tri) -> None:
    """La malla arreglada, en el sitio de la original."""
    x["fix"], x["hollow"], x["fine"] = keep(cfg, doc, pos, tri), None, []
    measure(cfg, doc, x)


def set_turn(cfg: str, doc: dict, x: dict, turn, posture: str) -> bool:
    """Otra postura. Devuelve si había un vaciado, que se ha quitado: sus agujeros eran para la de antes."""
    had = x["hollow"] is not None
    x.update(turn=_turn(turn), posture=posture, hollow=None, fine=[], spin=0.0)
    measure(cfg, doc, x)
    return had


def set_spin(cfg: str, doc: dict, x: dict, degrees: float) -> None:
    x["spin"] = float(degrees) % 360
    measure(cfg, doc, x)


def set_hollow(cfg: str, doc: dict, x: dict, recipe: dict, got: dict) -> None:
    """Usar un vaciado de `hollow.make` hecho sobre `base`. Con resina atrapada, no."""
    if not got.get("ok") or got.get("trapped"):
        raise ValueError("Queda resina dentro: así no se puede usar")
    x["hollow"] = {"key": keep(cfg, doc, got["pos"], got["tri"]), "recipe": recipe, "wall": got["wall"], "holes": [{k: h[k] for k in ("at", "d")} for h in got["holes"]],
                   "saved": got["saved"]}
    x["fine"] = []
    measure(cfg, doc, x)


def clear_hollow(cfg: str, doc: dict, x: dict) -> None:
    x["hollow"] = None
    measure(cfg, doc, x)


# ------------------------------------------------------------------ bandejas
def _plate(doc: dict) -> list[dict]:
    return [{"id": x["id"], "size": x["size"], "qty": x["qty"]} for x in doc["pieces"]]


def _arrange(doc: dict, printer: dict, kept: list[dict]) -> dict:
    got = PL.arrange(_plate(doc), printer, doc["gap_mm"], kept)
    was = {(k["id"], k["copy"]): k["locked"] for k in kept}
    n = max([t["tray"] for t in got["trays"]], default=-1) + 1
    trays: list[list] = [[] for _ in range(n)]
    for t in got["trays"]:
        trays[t["tray"]] = [{**o, "locked": was.get((o["id"], o["copy"]), False)} for o in t["items"]]
    doc["trays"] = trays
    return got


def _all(doc: dict, own: bool = False) -> list[dict]:
    return [o if own else dict(o, tray=i) for i, tr in enumerate(doc["trays"]) for o in tr]


def pose_copy(x: dict, o: dict, points=None, rot=None, z: float | None = None) -> None:
    """Girar una copia (`rot`, sobre su centro) o subirla. `points`: los más salientes de su pieza (`clash.Solid.corners`)."""
    if rot is not None:
        a = PL.extent(o, x["size"])
        for k in ("rot", "size", "low", "turned"):
            o.pop(k, None)
        o["turned"] = False
        if not np.allclose(rot, np.eye(3), atol=1e-9):
            o.update(PL.turned_box(points, rot))
        b = PL.extent(o, x["size"])
        o["x"], o["y"] = round(o["x"] + (a[0] - b[0]) / 2, 3), round(o["y"] + (a[1] - b[1]) / 2, 3)
    if z is not None:
        o["z"] = round(max(0.0, float(z)), 3)
    if rot is not None or z is not None:
        o.pop("tower", None)
    if not o.get("z"):
        o.pop("z", None)
    o.pop("base", None)
    if "rot" in o or "z" in o:
        o["base"] = stand(x)


def rotation(o: dict) -> np.ndarray:
    return np.array(o["rot"], float) if o.get("rot") else PL.QUARTER if o.get("turned") else np.eye(3)


def place(doc: dict, printer: dict) -> dict:
    """Repartirlas todas; las que llevan «No mover» se quedan donde están."""
    return _arrange(doc, printer, [o for o in _all(doc) if o["locked"]])


def put_new(doc: dict, printer: dict) -> dict:
    """Solo lo que no tiene sitio: lo ya puesto no se mueve."""
    return _arrange(doc, printer, _all(doc))


def unplaced(doc: dict) -> list[tuple[str, int]]:
    on = {(o["id"], o["copy"]) for o in _all(doc)}
    return [(x["id"], c) for x in doc["pieces"] for c in range(x["qty"]) if (x["id"], c) not in on]


# ---------------------------------------------------------- aprovechar la altura (`tower`). `solid(pieza)` → `clash.Solid`; se llaman en otro hilo
SUPPORT_FILL = 0.15                          # de partida: cuánto del aire de debajo se llena de soporte. Lo de verdad lo dice el programa del usuario


def _put(doc: dict, trays: list[dict]) -> None:
    """Las bandejas de una propuesta, en el trabajo."""
    by = {x["id"]: stand(x) for x in doc["pieces"]}
    doc["trays"] = [[{**o, **({"base": by[o["id"]]} if "rot" in o or o.get("z") else {})} for o in t["items"]] for t in trays]


def _shapes(doc: dict, solid) -> list[dict]:
    """Lo que piden `tower.fill` y compañía. Una vaciada no se vuelca: sus agujeros son para su postura."""
    return [{"id": x["id"], "solid": solid(x), "qty": x["qty"], "tilt": x["hollow"] is None} for x in doc["pieces"]]


def _sum_up(doc: dict, got: dict, printer: dict, material: dict, solid, plastic: dict) -> dict:
    """Una propuesta con sus cuentas, para compararla con otra."""
    from . import estimate as E
    from . import tower as TW
    d = {**doc, "trays": []}
    _put(d, got["trays"])
    resin = printer.get("kind") == "resin"
    limit = printer.get("overhang_deg")
    air = TW.air(bodies(d, 0, solid), 45.0 if limit is None else limit) if d["trays"] else TW.air([])
    mm3 = [plastic.get(o["id"]) if not resin else piece(doc, o["id"])["mm3"] for o in (d["trays"][0] if d["trays"] else ())]
    times = [E.resin_time(t["height"], printer, material) for t in got["trays"]] if resin else []
    known = bool(times) and not any(t["missing"] for t in times)
    dens = material.get("density")
    return {"trays": len(got["trays"]), "most": max((len(t["items"]) for t in got["trays"]), default=0), "count": sum(len(t["items"]) for t in got["trays"]),
            "height": max((t["height"] for t in got["trays"]), default=0.0), "air": air, "seconds": sum(t["seconds"] for t in times) if known else None,
            "first": times[0]["seconds"] if known else None, "mm3": None if None in mm3 else sum(mm3),
            "support_g": air["mm3"] / 1000 * SUPPORT_FILL * dens if dens and not resin else None, "items": d["trays"], "left": got["left"]}


def compare(doc: dict, printer: dict, material: dict, solid, plastic: dict | None = None, tilt: bool = False, tall: float | None = None) -> dict:
    """«Colocar solas», de las dos formas: {"flat", "high", "say": lo de `tower.tell`}. No cambia el trabajo: `use` pone la que se elija."""
    from . import tower as TW
    kept, pieces = [o for o in _all(doc) if o["locked"]], _shapes(doc, solid)
    a = PL.arrange(_plate(doc), printer, doc["gap_mm"], kept)              # por la caja; por la forma a veces caben más
    b = TW.fill(pieces, printer, doc["gap_mm"], flat=True, keep=kept)
    flat = min((a, b), key=lambda g: (len(g["left"]), len(g["trays"]), -max((len(t["items"]) for t in g["trays"]), default=0)))
    high = TW.fill(pieces, printer, doc["gap_mm"], tilt=tilt, tall=tall, keep=kept)
    was = {(o["id"], o["copy"]) for o in kept}
    for g in (flat, high):
        for t in g["trays"]:
            t["items"] = [{**o, "locked": (o["id"], o["copy"]) in was} for o in t["items"]]
    flat, high = (_sum_up(doc, g, printer, material, solid, plastic or {}) for g in (flat, high))
    return {"flat": flat, "high": high, "say": TW.tell(flat, high, printer)}


def use(doc: dict, option: dict) -> None:
    doc["trays"] = json.loads(json.dumps(option["items"]))


def hollows(doc: dict, k: int, printer: dict, solid) -> list[dict]:
    """Qué piezas de esa bandeja caben en el hueco de otra: [{"host": (id, copia), "who": id, "items": ya puestas, "up": lo que se levantan del suelo}]."""
    from . import tower as TW
    here = bodies(doc, k, solid)
    free = {(o["id"], o["copy"]) for o in doc["trays"][k] if not o["locked"]}
    out, done = [], set()
    for host in here:
        x = piece(doc, host["key"][0])
        if x["id"] in done:                                    # otra copia de la misma daría lo mismo
            continue
        done.add(x["id"])
        for y in doc["pieces"]:
            who = [b for b in here if b["key"][0] == y["id"] and b["key"] in free and b["key"] != host["key"]]
            if y["id"] == x["id"] or not who or y["mm3"] >= x["size"][0] * x["size"][1] * x["size"][2]:
                continue
            rest = [b for b in here if b["key"] != host["key"] and b["key"][0] != y["id"]]
            got = TW.nest(host, [{"key": b["key"], "solid": b["solid"], "tilt": y["hollow"] is None} for b in who], rest, printer, doc["gap_mm"])
            if got:
                out.append({"host": host["key"], "who": y["id"], "items": [{**o, "base": stand(y)} for o in got], "up": min(o["z"] for o in got)})
    return sorted(out, key=lambda h: -len(h["items"]) * piece(doc, h["who"])["size"][0] * piece(doc, h["who"])["size"][1])


def put_in(doc: dict, k: int, items: list[dict]) -> None:
    """Poner esas copias como dicen `items`; las demás se quedan."""
    new = {(o["id"], o["copy"]): o for o in items}
    doc["trays"][k] = [dict(new.get((o["id"], o["copy"]), o)) for o in doc["trays"][k]]


def separate(doc: dict, k: int, printer: dict, solid, pairs: list) -> list[tuple]:
    """Apartar lo justo una de cada pareja (la más pequeña que se pueda mover), sin cambiarle la postura. Las que no caben, sin mover: [(id, copia)]."""
    from . import tower as TW
    spots, moved, left = {(o["id"], o["copy"]): o for o in doc["trays"][k]}, set(), []
    big = lambda key: float(np.prod(PL.extent(spots[key], piece(doc, key[0])["size"])))  # noqa: E731
    for pair in pairs:
        pair = [tuple(w) for w in pair]
        if moved & set(pair):
            continue
        free = sorted((w for w in pair if w in spots and not spots[w]["locked"]), key=big)
        for who in free:
            here = bodies(doc, k, solid)
            at = TW.nudge(next(b for b in here if b["key"] == who), [b for b in here if b["key"] != who], printer, doc["gap_mm"])
            if at:
                o = spots[who]
                o["x"], o["y"] = round(at[0], 3), round(at[1], 3)
                if at[2] or o.get("z"):
                    pose_copy(piece(doc, who[0]), o, z=at[2] + 1e-3 if at[2] else 0.0)
                o.pop("tower", None)
                moved.add(who)
                break
        else:
            left.append(pair[-1])
    return left


def tower_step(x: dict, sep: float, solid) -> float:
    from . import tower as TW
    return TW.step(solid(x), sep)


def stack(doc: dict, printer: dict, tall: dict) -> dict:
    """Torres: {pieza: (cuántas por torre, cuánto sube cada una: `tower_step`)}. Las demás piezas se quedan sueltas; lo que lleva candado, en su sitio."""
    from . import tower as TW
    kept = [o for o in _all(doc) if o["locked"]]
    got = TW.towers(_plate(doc), printer, doc["gap_mm"], tall, kept)
    was = {(o["id"], o["copy"]) for o in kept}
    for t in got["trays"]:
        t["items"] = [{**o, "locked": (o["id"], o["copy"]) in was} for o in t["items"]]
    _put(doc, got["trays"])
    return got


def outside(doc: dict, k: int, printer: dict) -> list[tuple]:
    return PL.outside(doc["trays"][k], _plate(doc), printer)


def height(doc: dict, k: int) -> float:
    return max((PL.extent(o, piece(doc, o["id"])["size"])[2] + (o.get("z") or 0.0) for o in doc["trays"][k]), default=0.0)


def tray_key(doc: dict, k: int) -> str:
    """Cambia si cambia algo de lo que mira `found`."""
    sig = {x["id"]: signature(x) for x in doc["pieces"]}
    rows = sorted([sig[o["id"]], o["id"], o["copy"], o["x"], o["y"], o.get("z") or 0.0, bool(o["turned"]), o.get("rot"), o.get("tower")] for o in doc["trays"][k])
    return hashlib.sha256(json.dumps([rows, doc["gap_mm"]]).encode()).hexdigest()[:20]


def bodies(doc: dict, k: int, solid) -> list[dict]:
    """Lo que pide `clash.look`. `solid(pieza)` → `clash.Solid`, de su malla de imprimir."""
    out = []
    for o in doc["trays"][k]:
        x = piece(doc, o["id"])
        r, d = PL.pose(o, x["size"])
        out.append({"key": (o["id"], o["copy"]), "solid": solid(x), "rot": r, "at": d})
    return out


def found(doc: dict, k: int, solid, known: dict | None = None) -> dict:
    """`clash.look` de una bandeja. En una torre, entre una y otra vale la separación de la torre."""
    from . import clash as CL
    got = CL.look(bodies(doc, k, solid), doc["gap_mm"], known)
    tower = {(o["id"], o["copy"]): o.get("tower") for o in doc["trays"][k]}
    got["close"] = [c for c in got["close"] if not (tower[c["a"]] and tower[c["a"]] == tower[c["b"]])]
    for s in got["stuck"]:
        s["key"] = stuck_key(doc, k, s["who"])
        s["meant"] = s["key"] in doc["meant"]
    return got


def stuck_key(doc: dict, k: int, who: list) -> str:
    """De un enganche: vale mientras esas piezas sigan igual una respecto a la otra."""
    rows, org = [], None
    for o in sorted((o for o in doc["trays"][k] if (o["id"], o["copy"]) in {tuple(w) for w in who}), key=lambda o: (o["id"], o["copy"])):
        org = org or (o["x"], o["y"])
        rows.append([signature(piece(doc, o["id"])), round(o["x"] - org[0], 2), round(o["y"] - org[1], 2), o.get("z") or 0.0, bool(o["turned"]), o.get("rot")])
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16]


HOW = {"cross": "se atraviesan", "touch": "se tocan", "inside": "van una metida en la otra"}


def names(doc: dict, who) -> str:
    """«Robot y Torre», o «Anillo (copias 1 y 4)»."""
    ids = [w[0] for w in who]
    if len(set(ids)) == 1 and len(ids) > 1:
        c = [str(w[1] + 1) for w in who]
        return f"{piece(doc, ids[0])['name']} (copias {', '.join(c[:-1])} y {c[-1]})"
    n = list(dict.fromkeys(piece(doc, i)["name"] for i in ids))
    return " y ".join([", ".join(n[:-1]), n[-1]] if len(n) > 1 else n)


def stops(doc: dict, k: int, printer: dict, review, got: dict) -> list[str]:
    """Por qué no se puede mandar a imprimir esa bandeja, y qué hacer. `got`: lo de `found`. Guardar el trabajo se puede siempre."""
    out = [f"{piece(doc, pid)['name']}: {text}. Míralo en «Revisar»." for pid, text in blocked(doc, k, review)]
    out += [f"{names(doc, [c['a'], c['b']])} {HOW[c['how']]}: sepáralas." for c in got["clash"]]
    out += [f"{names(doc, s['who'])}: no hemos encontrado por dónde sacarla{'' if s['how'] == 'inside' else 's una de otra'}. Muévela, o di que es a propósito."
            for s in got["stuck"] if not s["meant"]]
    return out + [f"{piece(doc, w[0])['name']} se sale de la zona de la impresora." for w in outside(doc, k, printer)]


def totals(doc: dict, k: int, printer: dict, material: dict, plastic: dict | None = None) -> dict:
    """`estimate.cost` de una bandeja. `plastic`: {pieza: mm³ con sus paredes y relleno} en filamento; si falta el de alguna, "waiting"."""
    from . import estimate as E
    items = [(piece(doc, o["id"]), o) for o in doc["trays"][k]] if k < len(doc["trays"]) else []
    fil = printer.get("kind") == "filament"
    tall = [PL.extent(o, x["size"])[2] + (o.get("z") or 0.0) for x, o in items]
    mm3 = [(plastic or {}).get(x["id"]) if fil else x["mm3"] for x, _o in items]
    if any(v is None for v in mm3):
        return {"waiting": True}
    got = E.cost([{"mm3": sum(mm3), "height": max(tall)}] if items else [], printer, material)
    return {**got, "waiting": False, "height": max(tall, default=0.0), "tallest": items[int(np.argmax(tall))][0]["id"] if items else ""}


def _result_key(doc: dict, k: int) -> str:
    """Con otra máquina, otro material u otro relleno, su programa diría otra cosa."""
    ids = {o["id"] for o in doc["trays"][k]} if k < len(doc["trays"]) else set()
    return hashlib.sha256(json.dumps([tray_key(doc, k) if ids else "", doc["printer"], doc["material"], [x["fill"] for x in doc["pieces"] if x["id"] in ids]]).encode()).hexdigest()[:20]


def result(doc: dict, k: int) -> dict | None:
    """Lo que el usuario copió de su programa para esa bandeja tal como está ahora; si la bandeja cambia, deja de valer."""
    key = _result_key(doc, k)
    return next((r for r in reversed(doc["results"]) if r["key"] == key), None)


def set_result(doc: dict, k: int, hours: float, grams: float) -> None:
    key = _result_key(doc, k)
    doc["results"] = [r for r in doc["results"] if r["key"] != key] + [{"key": key, "hours": hours, "grams": grams, "when": time.time()}]


def bill(doc: dict, k: int, printer: dict, material: dict, plastic: dict | None = None) -> dict:
    """El coste de una bandeja, con lo que dijo su programa si se ha copiado. `totals` más "told": eso, y "lack": lo que falta, en palabras."""
    from . import estimate as E
    got, told = totals(doc, k, printer, material, plastic), result(doc, k)
    job = {"kwh_price": printer.get("kwh_price")}
    if told and printer.get("kind") == "filament":
        dens = material.get("density")
        cm3 = told["grams"] / dens if dens and told["grams"] else None
        if cm3 is not None or not got["waiting"]:
            c = E.cost([{"mm3": cm3 * 1000 if cm3 is not None else got["cm3"] * 1000, "height": 0}], printer, material, {**job, "hours": told["hours"] or None})
            got = {**got, **c, "waiting": False, "before": got.get("grams")}
            got["grams"] = told["grams"] or got["grams"]
    elif not got["waiting"] and doc["trays"][k:k + 1]:
        c = E.cost([{"mm3": got["cm3"] * 1000, "height": got["height"]}], printer, material, job)
        got = {**got, **c}
    lack = list(got.get("missing", ()))
    lack += [n for f, n in (("hour_price", "tu precio por hora"), ("kwh_price", "el precio de la luz")) if printer.get(f) is None]
    return {**got, "told": told, "lack": list(dict.fromkeys(lack))}


def output(cfg: str, doc: dict, k: int) -> list[dict]:
    """Lo que pide `save.save`: cada pieza de la bandeja una vez, con los sitios de sus copias."""
    from . import save as SV
    ids = {o["id"] for o in doc["trays"][k]}
    pieces = [dict(zip(("pos", "tri"), mesh(cfg, doc, x)), id=x["id"], name=x["name"]) for x in doc["pieces"] if x["id"] in ids]
    return SV.placed(pieces, {"items": doc["trays"][k]})


class Facts:
    """Lo calculado de cada pieza, por la huella de lo que se va a imprimir y de los datos usados. Se puede borrar sin perder nada."""

    MOST = 400

    def __init__(self, cfg: str, doc: dict):
        self.path = os.path.join(folder(cfg, doc), "calculos.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.d = dict(json.load(f))
        except (OSError, ValueError, TypeError):
            self.d = {}

    @staticmethod
    def key(x: dict, what: str, *data) -> str:
        return what + ":" + signature(x) + ":" + hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]

    def get(self, key: str):
        return self.d.get(key)

    def put(self, key: str, value) -> None:
        self.d.pop(key, None)
        self.d[key] = value
        while len(self.d) > self.MOST:
            self.d.pop(next(iter(self.d)))
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".part", "w", encoding="utf-8") as f:
                json.dump(self.d, f, ensure_ascii=False)
            os.replace(self.path + ".part", self.path)
        except OSError:
            pass


CARD_KEYS = ("kind", "x_mm", "y_mm", "z_mm", "margin_mm", "min_wall_mm", "overhang_deg")


def review_key(x: dict, printer: dict, material: dict) -> str:
    return Facts.key(x, "look", {k: printer.get(k) for k in CARD_KEYS}, material.get("min_wall_mm"))


def plastic_key(x: dict, printer: dict) -> str:
    return Facts.key(x, "plastic", x["fill"], printer.get("nozzle_mm"))


def blocked(doc: dict, k: int, review) -> list[tuple[str, str]]:
    """Por qué no se puede guardar esa bandeja: [(pieza, aviso)]. `review(x)` → lo de `check.look`, o None si aún no se ha mirado."""
    out = []
    for pid in dict.fromkeys(o["id"] for o in doc["trays"][k]):
        r = review(piece(doc, pid))
        out += [(pid, i["text"]) for i in (r or {}).get("issues", ()) if i["level"] == "stop"]
    return out
