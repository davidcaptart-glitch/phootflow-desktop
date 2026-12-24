"""El trabajo de impresión: qué piezas, cómo van puestas, si van vaciadas y en qué bandeja (sin Qt). Archivo `.pfprint`.

    doc = new("Bandeja de hoy")
    x = add(cfg, doc, "Robot", pos, tri)                 # la malla se guarda aparte, por su huella; nunca cambia
    pos, tri = mesh(cfg, doc, x)                         # como se va a imprimir: arreglada, girada, vaciada y sobre la cama
    set_turn(doc, x, turn, "Menos soportes"); set_hollow(cfg, doc, x, recipe, got)
    place(cfg, doc, printer); put_new(cfg, doc, printer) # repartirlas todas, o solo lo que aún no tiene sitio

- **La pieza original no cambia**: `src` es la que llegó, `fix` la arreglada, y girar y vaciar son datos. Quitar el vaciado es olvidarlo.
- Los agujeros se hacen para una postura: al cambiarla, el vaciado se quita (`set_turn` lo dice).
- Un vaciado con resina atrapada no se puede usar: `set_hollow` lo rechaza.
- Lo calculado (avisos, plástico, dibujos) no va en el trabajo: `Facts`, en `calculos.json`, se vuelve a hacer si falta.
"""
from __future__ import annotations

import hashlib
import json
import os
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
                items.append({"id": k[0], "copy": k[1], "x": _f(o.get("x"), -1e5, 1e5, 0.0), "y": _f(o.get("y"), -1e5, 1e5, 0.0),
                              "turned": bool(o.get("turned")), "locked": bool(o.get("locked"))})
        trays.append(items)
    d["trays"] = trays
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
    if not os.path.isfile(path):
        os.makedirs(d, exist_ok=True)
        with open(path + ".part", "wb") as f:
            np.savez(f, p=pos, t=tri)
        os.replace(path + ".part", path)
    return key


def stored(cfg: str, doc: dict, key: str) -> tuple[np.ndarray, np.ndarray]:
    path = os.path.join(folder(cfg, doc), "mallas", key + ".npz")
    if not os.path.isfile(path):
        raise FileNotFoundError("Falta la malla de esta pieza: vuelve a añadirla")
    with np.load(path) as z:
        return z["p"], z["t"].astype(np.int64)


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


def _all(doc: dict) -> list[dict]:
    return [dict(o, tray=i) for i, tr in enumerate(doc["trays"]) for o in tr]


def place(doc: dict, printer: dict) -> dict:
    """Repartirlas todas; las que llevan «No mover» se quedan donde están."""
    return _arrange(doc, printer, [o for o in _all(doc) if o["locked"]])


def put_new(doc: dict, printer: dict) -> dict:
    """Solo lo que no tiene sitio: lo ya puesto no se mueve."""
    return _arrange(doc, printer, _all(doc))


def unplaced(doc: dict) -> list[tuple[str, int]]:
    on = {(o["id"], o["copy"]) for o in _all(doc)}
    return [(x["id"], c) for x in doc["pieces"] for c in range(x["qty"]) if (x["id"], c) not in on]


def check(doc: dict, k: int, printer: dict) -> dict:
    """`plate.problems` de una bandeja."""
    return PL.problems(doc["trays"][k], _plate(doc), printer, doc["gap_mm"])


def totals(doc: dict, k: int, printer: dict, material: dict, plastic: dict | None = None) -> dict:
    """`estimate.cost` de una bandeja. `plastic`: {pieza: mm³ con sus paredes y relleno} en filamento; si falta el de alguna, "waiting"."""
    from . import estimate as E
    items = [(piece(doc, o["id"]), o) for o in doc["trays"][k]] if k < len(doc["trays"]) else []
    fil = printer.get("kind") == "filament"
    mm3 = [(plastic or {}).get(x["id"]) if fil else x["mm3"] for x, _o in items]
    if any(v is None for v in mm3):
        return {"waiting": True}
    top = max(items, key=lambda i: i[0]["size"][2], default=None)
    got = E.cost([{"mm3": sum(mm3), "height": top[0]["size"][2] if top else 0.0}], printer, material) if items else E.cost([], printer, material)
    return {**got, "waiting": False, "tallest": top[0]["id"] if top else ""}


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
