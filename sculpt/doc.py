"""El documento `.pfsculpt` y sus partes: qué hay que rehacer cuando cambia algo, y nada más (sin Qt).

    doc = from_drawing(source.read(ruta))          # una parte por capa, de atrás adelante
    m = Model(doc)                                 # las mallas; se hacen al pedirlas
    m.change("p_brazo", thickness=24, depth=18)    # rehace el brazo y lo que se apoya en él
    m.mesh("p_brazo")                              # {"pos", "tri", "nrm", "uv", "side", "rest", "mask"}

Cada parte guarda su **receta** (grosor, inflado, espalda, profundidad, apoyo, simetría y color), su contorno en mm y, si se
ha esculpido, cuánto se ha movido cada punto respecto a la receta (`pos` − `rest`). Así un cambio de grosor no pierde lo
esculpido: se vuelve a poner encima y se dice.

Una parte con **malla propia** (`own`: subdividida, reducida, remallada, torneada, extruida o traída de un modelo) ya no sale de su
contorno: se queda como está y solo se mueve con el adelanto. Su contorno sirve para saber dónde está y volver al dibujo.

Lo que un dibujo plano no dice —cuánto sobresale cada cosa— lo pone el usuario. Los valores de partida son siempre los
mismos: redondo, tan grueso como ancho; y lo dibujado encima de otra capa, posado sobre ella.
"""
from __future__ import annotations

import copy
import hashlib
import math
import re
import time
import uuid

import cv2
import numpy as np

from . import mesh as M
from . import volume as V
from .outline import Outline, clean, fill
from .progress import tick

FORMAT, VERSION, EXT = "phootflow-sculpt", 1, ".pfsculpt"
SEATS = ("plane", "surface", "wrap")     # en su plano · posada entera en la de detrás · curvada sobre ella
PART = {"name": "Parte", "visible": True, "locked": False, "why": "", "depth": 0.0, "seat": "plane", "on": None, "mirror": None, "detail": None,
        "color": "#C8C8C8", "paint": "drawing", "back_paint": "color", "tex": None, "box": None, "link": None, "geo": None, "own": None}
OWN = ("mesh", "lathe", "ribbon", "model")      # de dónde sale una malla propia
SEATED = 0.4                             # grosor de partida de lo que va posado, respecto a su ancho
COVER = 0.6                              # parte de una capa que debe caer sobre otra para nacer posada en ella
DETAIL = 90                              # triángulos a lo largo del lado mayor del dibujo, de partida
_RECIPE = tuple(V.RECIPE)
_GEOMETRY = ("rings", "mirror", "detail", *_RECIPE)


class Newer(ValueError):
    pass


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def new_doc(name: str = "Figura sin título") -> dict:
    now = time.time()
    return {"format": FORMAT, "version": VERSION, "id": new_id(), "name": name, "created": now, "modified": now, "units": "mm",
            "detail": 2.0, "source": None, "parts": []}


def _num(v, default, lo=-V.MAX_MM, hi=V.MAX_MM):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if math.isfinite(v) else default


def clean_part(p: dict) -> dict:
    """Una parte completa y con todo dentro de sus límites. Las claves que no conoce se conservan."""
    q = {**copy.deepcopy(PART), **p}
    q["id"] = str(q.get("id") or new_id())
    q["name"], q["visible"], q["locked"] = str(q["name"])[:200], bool(q["visible"]), bool(q["locked"])
    q["recipe"] = {**(q.get("recipe") if isinstance(q.get("recipe"), dict) else {}), **V.clean_recipe(q.get("recipe"))}
    q["depth"] = _num(q["depth"], 0.0)
    q["seat"] = q["seat"] if q["seat"] in SEATS else "plane"
    q["mirror"] = None if q["mirror"] is None else _num(q["mirror"], None)
    q["detail"] = None if q["detail"] is None else _num(q["detail"], None, 0.01)
    q["color"] = q["color"].upper() if isinstance(q["color"], str) and re.fullmatch(r"#[0-9a-fA-F]{6}", q["color"]) else PART["color"]
    for k in ("paint", "back_paint"):
        q[k] = q[k] if q[k] in ("drawing", "color") else PART[k]
    q["own"] = q["own"] if isinstance(q["own"], dict) and q["own"].get("kind") in OWN else None
    q["rings"] = [[[round(float(x), 5), round(float(y), 5)] for x, y in r] for r in q.get("rings") or []]
    if not clean(q["rings"]):
        raise ValueError(f"La parte «{q['name']}» no tiene contorno")
    return q


def normalize(d: dict) -> dict:
    """Comprueba y completa lo leído de un archivo. Las claves que no conoce se conservan."""
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ValueError("No es una figura de SCULPT")
    if int(d.get("version", 1)) > VERSION:
        raise Newer("La figura es de una versión más nueva de PhootFlow")
    d = {**new_doc(), **d, "version": VERSION, "units": "mm"}
    d["name"], d["detail"] = str(d["name"])[:200], _num(d["detail"], 2.0, 0.01)
    parts, seen = [], set()
    for p in d["parts"]:
        p = clean_part(p)
        if p["id"] in seen:
            raise ValueError("Hay dos partes con el mismo identificador")
        seen.add(p["id"])
        parts.append(p)
    d["parts"] = parts
    return d


def get(doc: dict, pid: str) -> dict:
    p = next((p for p in doc["parts"] if p["id"] == pid), None)
    if p is None:
        raise KeyError(f"No existe la parte {pid}")
    return p


# ------------------------------------------------------------------ desde el dibujo
def _seat_on(parts: list[dict], rings) -> str | None:
    """La parte de más arriba que tiene debajo casi toda esta capa."""
    o = Outline(rings)
    m, q, org = o.mask(256)
    for p in reversed(parts):
        under = fill(clean(p["rings"]), org, q, m.shape[::-1])
        if (m & under).sum() >= COVER * m.sum():
            return p["id"]
    return None


def _from_layer(L: dict, parts: list[dict], textures: dict) -> dict:
    p = clean_part({"id": new_id(), "name": L["name"], "rings": [np.asarray(r).tolist() for r in L["rings"]], "color": L["color"],
                    "box": L["box"]})
    _painted(p, L, textures)
    p["on"] = _seat_on(parts, L["rings"])
    p["seat"] = "wrap" if p["on"] else "plane"
    return p


def _painted(p: dict, L: dict, textures: dict) -> None:
    p["box"], p["tex"] = L["box"], None
    if L["tex"]:
        p["tex"] = hashlib.sha256(L["tex"]).hexdigest()
        textures[p["tex"]] = L["tex"]
    p["link"] = {**_link(L), **({"src": p["link"]["src"]} if p["link"] and p["link"].get("src") else {})}


def from_drawing(d: dict, name: str = "", height: float | None = None) -> tuple[dict, dict]:
    """(documento, {huella: PNG}). Una parte por capa, de atrás adelante. El alto en mm se elige al leer (`source.read(scale=)`)."""
    if not d["layers"]:
        raise ValueError("El dibujo no tiene ninguna capa con algo relleno")
    doc, tex = new_doc(name or "Figura"), {}
    doc["source"] = {k: d[k] for k in _SOURCE}
    pts = np.vstack([r for L in d["layers"] for r in L["rings"]])
    doc["detail"] = round(float(np.ptp(pts, axis=0).max()) / DETAIL, 3)
    for L in d["layers"]:
        doc["parts"].append(_from_layer(L, doc["parts"], tex))
    return doc, tex


_SOURCE = ("kind", "path", "scale", "by", "board")


def source_of(doc: dict, p: dict) -> dict | None:
    """El dibujo del que salió la parte: el suyo, si se trajo aparte, o el de la figura."""
    return (p["link"].get("src") or doc["source"]) if p.get("link") else None


def _same_source(a: dict | None, b: dict) -> bool:
    return bool(a) and all(a.get(k) == b.get(k) for k in _SOURCE[1:])


def sources(doc: dict) -> list[dict]:
    """Los dibujos de los que salen las partes, el de la figura primero y sin repetir."""
    out: list[dict] = []
    for s in [doc["source"]] + [source_of(doc, p) for p in doc["parts"]]:
        if s and not any(_same_source(s, o) for o in out):
            out.append(s)
    return out


def _bare(d: dict, L: dict, **kw) -> dict:
    """Una parte de un dibujo que no es el de la figura."""
    p = {"id": new_id(), "name": L["name"], "color": L["color"], "box": L["box"], **kw}
    p["link"] = {**_link(L), "src": {k: d[k] for k in _SOURCE}}
    return p


def _link(L: dict) -> dict:
    return {"layer": L["id"], "shape": L["shape"], "sig": L["sig"], "color": L["color"]}


def _where(p: dict, L: dict, k: float = 1.0) -> dict:
    """La capa, en el sitio al que se ha movido la parte (`place`)."""
    x, y = (k * v for v in p.get("moved") or (0.0, 0.0))
    if not x and not y or "rings" not in L:
        return L
    b = L["box"]
    return {**L, "rings": [np.asarray(r, float) + [x, y] for r in L["rings"]], "box": b and [b[0] + x, b[1] + y, b[2] + x, b[3] + y]}


def _frame(p: np.ndarray) -> list:
    """El rectángulo que ocupa una malla propia, como contorno."""
    (x0, y0), (x1, y1) = p[:, :2].min(axis=0).tolist(), p[:, :2].max(axis=0).tolist()
    return [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]


def carried(own: dict, a: np.ndarray) -> dict:
    """De dónde sale una malla propia, después de llevarla con la matriz `a`: sus líneas van con ella."""
    if not own.get("curves"):
        return own
    from .tube import moved
    cs = [moved(c, a) for c in own["curves"]]
    return {**own, "worked": True} if None in cs else {**own, "curves": cs}


def changes(doc: dict, d: dict) -> dict:
    """Qué ha cambiado en el dibujo desde que se trajo: {"color", "shape", "gone": [id de parte], "new": [capa]}. No toca nada."""
    by = {L["id"]: L for L in d["layers"]}
    out: dict = {"color": [], "shape": [], "gone": [], "new": []}
    linked = set()
    for p in doc["parts"]:
        k = p.get("link")
        if not k or not _same_source(source_of(doc, p), d):
            continue
        linked.add(k["layer"])
        L = by.get(k["layer"])
        if L is None:
            out["gone"].append(p["id"])
        elif L["shape"] != k["shape"]:
            out["shape"].append(p["id"])
        elif L["sig"] != k["sig"]:
            out["color"].append(p["id"])
    out["new"] = [i for i in by if i not in linked] if _same_source(doc["source"], d) else []
    return out


# ------------------------------------------------------------------ mallas
def _key(*a) -> str:
    return hashlib.sha256(repr(a).encode()).hexdigest()


def heights(p: np.ndarray, t: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """La altura (z) más adelantada de una malla en cada punto del plano; NaN donde no hay malla."""
    t = t[M.face_normals(p, t)[:, 2] > 0]
    q, out = p[t], np.full(len(xy), np.nan)
    lo, hi = q[:, :, :2].min(axis=1), q[:, :, :2].max(axis=1)
    cell = max(float(np.median((hi - lo).max(axis=1))) * 1.5, 1e-9)
    org = lo.min(axis=0)
    a, b = np.floor((lo - org) / cell).astype(np.int64), np.floor((hi - org) / cell).astype(np.int64)
    w, n = int(b[:, 0].max()) + 1, b - a + 1
    cnt = n.prod(axis=1)
    f = np.repeat(np.arange(len(t)), cnt)
    k = np.arange(len(f)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    key = a[f, 0] + k % n[f, 0] + w * (a[f, 1] + k // n[f, 0])
    o = np.argsort(key, kind="stable")
    key, f = key[o], f[o]
    c = np.floor((xy - org) / cell).astype(np.int64)
    pk = np.where((c[:, 0] >= 0) & (c[:, 0] < w) & (c[:, 1] >= 0), c[:, 0] + w * c[:, 1], -1)
    s, e = np.searchsorted(key, pk, "left"), np.searchsorted(key, pk, "right")
    i = np.repeat(np.arange(len(xy)), e - s)
    j = f[np.arange(len(i)) - np.repeat(np.cumsum(e - s) - (e - s), e - s) + np.repeat(s, e - s)]
    A, B, C, P = q[j, 0], q[j, 1], q[j, 2], xy[i]
    d = (B[:, 0] - A[:, 0]) * (C[:, 1] - A[:, 1]) - (B[:, 1] - A[:, 1]) * (C[:, 0] - A[:, 0])
    u = ((P[:, 0] - A[:, 0]) * (C[:, 1] - A[:, 1]) - (P[:, 1] - A[:, 1]) * (C[:, 0] - A[:, 0])) / d
    v = ((B[:, 0] - A[:, 0]) * (P[:, 1] - A[:, 1]) - (B[:, 1] - A[:, 1]) * (P[:, 0] - A[:, 0])) / d
    ok = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)
    z = (A[:, 2] + u * (B[:, 2] - A[:, 2]) + v * (C[:, 2] - A[:, 2]))[ok]
    top = np.full(len(xy), -np.inf)
    np.maximum.at(top, i[ok], z)
    out[np.isfinite(top)] = top[np.isfinite(top)]
    return out


def spread(values: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Rellena los NaN siguiendo suavemente a sus vecinos, y quita el facetado de lo conocido."""
    known = ~np.isnan(values)
    e, n = M.edges(t), len(values)
    deg = np.maximum(np.bincount(e.reshape(-1), minlength=n), 1)

    def mean(x):
        return (np.bincount(e[:, 0], x[e[:, 1]], n) + np.bincount(e[:, 1], x[e[:, 0]], n)) / deg
    x = np.where(known, values, float(values[known].mean()))
    if not known.all():                                   # ecuación de Laplace en lo que falta (gradiente conjugado)
        free = (~known).astype(float)
        r = (mean(x) - x) * deg * free
        d, rr = r / deg, float(r @ (r / deg))
        stop = 1e-10 * max(rr, 1e-30)
        for _ in range(1000):
            if rr <= stop:
                break
            q = (d - mean(d)) * deg * free
            a = rr / max(float(d @ q), 1e-300)
            x, r = x + a * d, r - a * q
            rr, old = float(r @ (r / deg)), rr
            d = r / deg + d * (rr / old)
    for _ in range(4):
        x = 0.5 * x + 0.5 * mean(x)
    return x


def carry(old: dict, new_rest: np.ndarray, new_side: np.ndarray, new_xy: np.ndarray, new_tri: np.ndarray) -> tuple:
    """(lo movido por los pinceles, máscara, lo pintado o None) de la malla de antes, llevados a otra malla de la misma parte."""
    disp = old["pos"] - old["rest"]
    if len(old["rest"]) == len(new_rest) and np.array_equal(old["tri"], new_tri):
        return disp, old["mask"], old.get("skin")
    a, b = _place(old["rest"], old["xy"], size := float(np.ptp(old["xy"], axis=0).max())), _place(new_rest, new_xy, size)
    ix = cv2.flann.Index(a, {"algorithm": 1, "trees": 4})
    k = min(4, len(a))
    i, d = ix.knnSearch(b, k, params={"checks": 64})
    w = 1.0 / np.maximum(d.astype(float), 1e-9 * size * size)
    w /= w.sum(axis=1, keepdims=True)
    from .skin import carry as paint
    return np.sum(disp[i] * w[..., None], axis=1), np.sum(old["mask"][i] * w, axis=1), paint(old.get("skin"), a, old["tri"], b, new_tri)


def _place(rest, xy, size: float) -> np.ndarray:
    """Sitio en el dibujo + altura, para no mezclar frente y espalda, valga lo que valga el grosor."""
    z = rest[:, 2] - rest[:, 2].min()
    return np.column_stack([xy, z * size / max(float(z.max()), 1e-9) * 0.5]).astype(np.float32)


def _mirror_paint(png: bytes, box, rings, axis: float) -> tuple[bytes, list]:
    """La textura de una parte con simetría: la dibujada y, donde no llega, su reflejo."""
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    x0, y0, x1, y1 = box
    a, b = min(x0, 2 * axis - x1), max(x1, 2 * axis - x0)
    s = min(img.shape[1] / (x1 - x0), 2048 / (b - a))
    w, h = max(2, round((b - a) * s)), max(2, round((y1 - y0) * s))
    sx, sy = w / (b - a), h / (y1 - y0)
    mx = cv2.resize(img, None, fx=sx * (x1 - x0) / img.shape[1], fy=sy * (y1 - y0) / img.shape[0], interpolation=cv2.INTER_AREA)
    X = a + (np.arange(w) + 0.5) / sx
    Y = np.repeat(((np.arange(h) + 0.5) * mx.shape[0] / h - 0.5)[:, None], w, axis=1).astype(np.float32)

    def look(x):
        c = np.repeat((((x - x0) / (x1 - x0)) * mx.shape[1] - 0.5)[None], h, axis=0).astype(np.float32)
        return cv2.remap(mx, c, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    q = (b - a) / w
    own = fill(rings, np.array([a, y0]), q, (w, int(np.ceil((y1 - y0) / q))))
    own = cv2.resize(own, (w, h), interpolation=cv2.INTER_NEAREST)[::-1]
    own = cv2.distanceTransform(1 - own, cv2.DIST_L2, 5)
    out = np.where((own <= own[:, ::-1])[..., None], look(X), look(2 * axis - X))
    return cv2.imencode(".png", out)[1].tobytes(), [a, y0, b, y1]


class Model:
    """Las mallas de un documento. Guarda lo hecho: cada paso solo se repite si cambia algo de lo que depende."""

    def __init__(self, doc: dict, textures: dict | None = None, meshes: dict | None = None):
        self.doc = doc
        self.textures = dict(textures or {})              # huella → PNG
        self._plan: dict[str, tuple] = {}
        self._base: dict[str, tuple] = {}
        self._mesh: dict[str, dict] = {}                  # parte → malla ya puesta en su sitio
        self._paint: dict[tuple, tuple] = {}
        self.notes: list[str] = []
        self.written: dict | None = None                  # lo último guardado (`store.save`)
        self.made = {"plan": 0, "base": 0}                # cuántas veces se ha hecho cada cosa (pruebas y medidas)
        for pid, m in (meshes or {}).items():
            self._mesh[pid] = m

    # ------------------------------------------------------------------ hacer
    def _rings(self, p: dict) -> list:
        rings = clean(p["rings"])
        if p["mirror"] is None:
            return rings
        from .source import union
        return clean(union(rings, [np.column_stack([2 * p["mirror"] - r[:, 0], r[:, 1]])[::-1] for r in rings]))

    def plan(self, pid: str) -> dict:
        p = get(self.doc, pid)
        h = p["detail"] or self.doc["detail"]
        k = _key(p["rings"], p["mirror"], h)
        if self._plan.get(pid, (None,))[0] != k:
            self._plan[pid] = k, V.plan(Outline(self._rings(p)), h, p["mirror"])
            self.made["plan"] += 1
        return self._plan[pid][1]

    def thickness(self, pid: str) -> float:
        """El grosor que vale: el puesto por el usuario o, si es 0, el de partida."""
        p = get(self.doc, pid)
        if p["own"]:
            return float(np.ptp(self.mesh(pid)["rest"][:, 2]))
        return p["recipe"]["thickness"] or V.start_thickness(self.plan(pid)) * (SEATED if p["seat"] != "plane" else 1.0)

    def _built(self, pid: str) -> tuple[str, dict]:
        p, net = get(self.doc, pid), self.plan(pid)
        r = {**V.clean_recipe(p["recipe"]), "thickness": self.thickness(pid)}
        k = _key(self._plan[pid][0], sorted(r.items()))
        if self._base.get(pid, (None,))[0] != k:
            self._base[pid] = k, V.build(net, r)
            self.made["base"] += 1
        return self._base[pid]

    def support(self, pid: str) -> str | None:
        """La parte en la que se apoya, si vale: existe y va detrás."""
        p = get(self.doc, pid)
        if p["seat"] == "plane" or not p["on"]:
            return None
        ids = [q["id"] for q in self.doc["parts"]]
        return p["on"] if p["on"] in ids[:ids.index(pid)] else None

    def _stamp(self, pid: str) -> str:
        """De qué depende el sitio y la forma de una parte."""
        p, on = get(self.doc, pid), self.support(pid)
        if p["own"]:
            return f"own {p['depth']!r}"
        h = p["detail"] or self.doc["detail"]
        under = None
        if on:
            under = self._stamp(on), self.mesh(on).get("rev", 0)
        return _key(p["rings"], p["mirror"], h, sorted(V.clean_recipe(p["recipe"]).items()), p["depth"], p["seat"], under)

    def mesh(self, pid: str) -> dict:
        """La malla de una parte: hecha, puesta en su sitio y con lo esculpido."""
        k, old = self._stamp(pid), self._mesh.get(pid)
        if old is not None and old["stamp"] == k:
            return old
        p = get(self.doc, pid)
        if p["own"]:
            return self._moved(pid, old, k)
        tick(0.0, p["name"])
        _k, b = self._built(pid)
        rest = b["pos"].copy()
        rest[:, 2] += p["depth"]
        on = self.support(pid)
        if on:
            s = self.mesh(on)
            z = heights(s["pos"], s["tri"], b["xy"])
            if np.isnan(z).all():
                self.notes.append(f"«{p['name']}» no cae sobre «{get(self.doc, on)['name']}»: se queda en su plano.")
            elif p["seat"] == "surface":
                rest[:, 2] += float(np.nanmean(z))
            else:
                n = int(b["tri"][b["side"] == 0].max()) + 1          # la red del frente; la espalda va con la misma altura
                f = spread(z[:n], b["tri"][b["side"] == 0])
                rest[:n, 2] += f
                inner = np.ones(n, bool)
                inner[np.unique(b["tri"][b["side"] == 1][b["tri"][b["side"] == 1] < n])] = False
                rest[n:, 2] += f[inner]
        elif p["seat"] != "plane":
            self.notes.append(f"«{p['name']}» no tiene detrás la parte en la que se apoyaba: se queda en su plano.")
        m = {"pos": rest.copy(), "rest": rest, "tri": b["tri"], "side": b["side"], "xy": b["xy"], "mask": np.zeros(len(rest)),
             "stamp": k, "rev": 0}
        if old is not None:
            m["mask"] = old["mask"] if len(old["mask"]) == len(rest) else m["mask"]
            if self.sculpted(old) or old["mask"].any() or old.get("skin") is not None:
                d, m["mask"], skin = carry(old, rest, b["side"], b["xy"], b["tri"])
                if skin is not None:
                    m["skin"] = skin
                m["pos"] = rest + d
                if self.sculpted(old):
                    self.notes.append(f"Lo esculpido en «{p['name']}» se ha vuelto a poner sobre la forma nueva: repásalo.")
            m["rev"] = old["rev"] + 1
        self._mesh[pid] = m
        return m

    def _moved(self, pid: str, old: dict | None, k: str) -> dict:
        """Una malla propia, llevada a su adelanto de ahora."""
        if old is None and get(self.doc, pid)["own"]["kind"] == "lathe":
            self._turn(get(self.doc, pid))
            return self._mesh[pid]
        if old is None:
            raise ValueError(f"Falta la malla de «{get(self.doc, pid)['name']}»")
        by = np.array([0.0, 0.0, float(k.split()[1]) - float(old["stamp"].split()[1])])
        a = np.eye(4)
        a[:3, 3] = by
        get(self.doc, pid)["own"] = carried(get(self.doc, pid)["own"], a)
        m = {**{n: old[n] for n in ("tri", "side", "xy", "mask", "uvc", "skin", "patch") if old.get(n) is not None}, "pos": old["pos"] + by, "rest": old["rest"] + by,
             "stamp": k, "rev": old["rev"] + 1}
        self._mesh[pid] = m
        return m

    def set_mesh(self, pid: str, m: dict, own: dict | None = None) -> None:
        """Otra malla para la parte: desde ahora es suya y no sale del contorno."""
        if not M.closed(m["tri"]):
            raise ValueError("La malla no queda cerrada")
        p, old = get(self.doc, pid), self._mesh.get(pid)
        p["own"] = own or ({**p["own"], "worked": True} if p["own"] and p["own"]["kind"] != "mesh" else {"kind": "mesh"})
        n = {k: m[k] for k in ("pos", "rest", "tri", "side", "mask", "uvc", "skin", "patch") if m.get(k) is not None}
        self._mesh[pid] = {**n, "xy": n["rest"][:, :2].copy(), "stamp": self._stamp(pid), "rev": old["rev"] + 1 if old else 0}

    # ------------------------------------------------------------------ tornear y extruir
    def _turn(self, p: dict) -> None:
        from .lathe import lathe
        tick(0.0, p["name"])
        m = lathe(p["own"]["subs"], p["own"]["axis"], p["detail"] or self.doc["detail"])
        m["pos"] = m["pos"] + [0.0, 0.0, p["depth"]]
        p["rings"] = _frame(m["pos"])
        self.set_mesh(p["id"], {**m, "rest": m["pos"].copy()}, {k: v for k, v in p["own"].items() if k != "worked"})

    def _starting(self, d: dict) -> None:
        """Una figura vacía coge el detalle de lo primero que llega."""
        if not self.doc["parts"]:
            q = np.vstack([s for L in d["layers"] for s in L.get("rings") or [np.array(x["pts"]) for x in L["subs"]]])
            self.doc["detail"] = round(max(float(np.ptp(q, axis=0).max()) / DETAIL, 0.01), 3)

    def add_lathe(self, d: dict, axis: str = "auto") -> list[str]:
        """Una parte torneada por cada perfil de `source.read(by="profile")`. Devuelve sus ids."""
        from .lathe import guess
        self._starting(d)
        out = []
        for L in d["layers"]:
            own = {"kind": "lathe", "axis": guess(L["subs"]) if axis == "auto" else axis, "subs": L["subs"]}
            q = np.vstack([s["pts"] for s in L["subs"]])
            q = np.vstack([q, q.max(axis=0) + 1.0])       # de momento: al tornear se pone lo que ocupa
            p = clean_part(_bare(d, L, own=own, rings=_frame(q)))
            self.doc["parts"].append(p)
            self._turn(p)
            out.append(p["id"])
        return out

    def add_models(self, d: dict) -> list[str]:
        """Una parte por objeto de `bring.objects`: centrados en la mesa o, si ya hay figura, justo delante de ella."""
        by = np.zeros(3)
        if self.doc["parts"]:
            q = np.vstack([self.mesh(p["id"])["pos"] for p in self.doc["parts"]])
            lo, hi = q.min(axis=0), q.max(axis=0)
            back = min(float(L["mesh"]["pos"][:, 2].min()) for L in d["layers"])
            by = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, hi[2] - back])
        out = []
        for L in d["layers"]:
            pos = L["mesh"]["pos"] + by
            rings = _frame(np.vstack([pos, pos.min(axis=0) + 0.01]))
            p = clean_part({"id": new_id(), "name": L["name"], "color": L["color"], "rings": rings, "own": L.get("own") or {"kind": "model"}})
            if L["tex"]:
                p["tex"], p["box"] = hashlib.sha256(L["tex"]).hexdigest(), [*rings[0][0], *rings[0][2]]
                self.textures[p["tex"]] = L["tex"]
            self.doc["parts"].append(p)
            self.set_mesh(p["id"], {**L["mesh"], "pos": pos, "rest": pos.copy()}, p["own"])
            out.append(p["id"])
        return out

    def grow(self, pid: str, k: float) -> None:
        """Más grande o más pequeña una parte con su propia malla, sin levantarla de donde está."""
        p, m = get(self.doc, pid), self.mesh(pid)
        if not p["own"]:
            raise ValueError("Esa parte sale de su dibujo: cambia el alto de la figura")
        lo, hi = m["pos"].min(axis=0), m["pos"].max(axis=0)
        at = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
        n = {**m, "pos": (m["pos"] - at) * k + at, "rest": (m["rest"] - at) * k + at}
        p["rings"] = _frame(np.vstack([n["pos"], n["pos"].min(axis=0) + 0.01]))
        if p["box"]:
            p["box"] = [(v - at[i % 2]) * k + at[i % 2] for i, v in enumerate(p["box"])]
        if p["own"]["kind"] == "lathe":                   # el perfil ya no manda en su tamaño
            p["own"] = {**p["own"], "worked": True}
        a = np.diag([k, k, k, 1.0])
        a[:3, 3] = at * (1 - k)
        self.set_mesh(pid, n, carried(p["own"], a))

    # ------------------------------------------------------------------ por una línea (`tube`)
    def curves(self, pid: str) -> list[dict]:
        """Las líneas de una parte hecha con ellas, si aún mandan en su forma; vacío si no es de esas o ya se ha esculpido."""
        p = get(self.doc, pid)
        own = p["own"] or {}
        return own["curves"] if own.get("curves") and not own.get("worked") and not self.sculpted(self._mesh.get(pid)) else []

    def _wind(self, p: dict) -> None:
        """La malla de todas sus líneas, puesta otra vez. Lo pintado sigue en su sitio."""
        from .tube import MOST, build
        cs, old = p["own"]["curves"], self._mesh.get(p["id"])
        h = p["detail"] or self.doc["detail"]
        ms = [build(c, h, max(2000, MOST // len(cs))) for c in cs]
        at = np.cumsum([0] + [len(m["pos"]) for m in ms])
        pos = np.concatenate([m["pos"] for m in ms])
        tri = np.concatenate([m["tri"] + a for m, a in zip(ms, at)])
        p["rings"] = _frame(np.vstack([pos, pos.min(axis=0) + 0.01]))
        self.set_mesh(p["id"], {"pos": pos, "rest": pos.copy(), "tri": tri, "side": np.zeros(len(tri), np.uint8), "mask": np.zeros(len(pos))},
                      {k: v for k, v in p["own"].items() if k != "worked"})
        self._repaint(p["id"], old)

    def add_curves(self, curves: list[dict], name: str, color: str = "#C8C8C8", to: str = "") -> str:
        """Una parte nueva con esas líneas o, con `to`, unas líneas más en la que ya hay. Devuelve su id."""
        if to:
            p = get(self.doc, to)
            p["own"] = {**p["own"], "curves": [*p["own"]["curves"], *curves]}
        else:
            p = clean_part({"id": new_id(), "name": name, "color": color, "rings": [[[0, 0], [1, 0], [1, 1]]], "own": {"kind": "model", "curves": curves}})
            self.doc["parts"].append(p)
        self._wind(p)
        return p["id"]

    def recurve(self, pid: str, **kw) -> None:
        """Otro grosor, otra punta, otras vueltas… en todas las líneas de la parte. El grosor cambia a todas en la misma proporción."""
        from .tube import clean as tidy
        p, cs = get(self.doc, pid), self.curves(pid)
        if not cs:
            raise ValueError("Esa parte ya no sale de su línea: quítale antes lo esculpido")
        k = kw.pop("width", cs[0]["width"]) / cs[0]["width"]
        out = []
        for c in cs:
            q = {**c, **kw, "width": c["width"] * k}
            if "turns" in kw and c["turns"] * cs[0]["turns"] < 0:             # la del otro lado gira al revés
                q["turns"] = -kw["turns"]
            out.append(tidy(q))
        p["own"] = {**p["own"], "curves": out}
        self._wind(p)

    def turn(self, pid: str, axis: str) -> None:
        """El mismo perfil, girado por otro eje."""
        p = get(self.doc, pid)
        p["own"] = {**p["own"], "axis": axis}
        self._turn(p)

    def add_ribbon(self, d: dict, thickness: float = 0.0) -> list[str]:
        """Una parte llana por capa de `source.read(by="stroke")`: su forma, con grosor. Se cambia con los reguladores de siempre."""
        self._starting(d)
        q = np.vstack([r for L in d["layers"] for r in L["rings"]])
        t, out = thickness or round(0.15 * float(np.ptp(q, axis=0).max()), 1), []
        for L in d["layers"]:
            p = _bare(d, L, rings=[np.asarray(r).tolist() for r in L["rings"]], recipe={"thickness": t, "inflate": 0.0, "back": 1.0})
            p = clean_part(p)
            _painted(p, L, self.textures)
            self.doc["parts"].append(p)
            out.append(p["id"])
        return out

    def from_rings(self, pid: str) -> None:
        """Quita lo esculpido: la parte vuelve a salir de su dibujo; si no salía de uno, a su malla de partida. Lo pintado se queda."""
        p, old = get(self.doc, pid), self._mesh.get(pid)
        if p["own"] and p["own"]["kind"] == "lathe":
            self._turn(p)
            self._repaint(pid, old)
            return
        if p["own"] and p["own"].get("curves"):
            self._wind(p)
            return
        if p["own"] and p["own"]["kind"] != "mesh":
            self._mesh[pid] = {**{k: old[k] for k in ("rest", "tri", "side", "xy", "uvc", "skin", "patch", "stamp") if old.get(k) is not None},
                               "pos": old["rest"].copy(), "mask": np.zeros(len(old["rest"])), "rev": old["rev"] + 1}
            return
        p["own"] = None
        self._mesh.pop(pid, None)
        self._repaint(pid, old)

    def _repaint(self, pid: str, old: dict | None) -> None:
        """Lo pintado en la malla de antes, en la de ahora."""
        from .skin import carry as paint
        if old is not None and old.get("skin") is not None:
            m = self.mesh(pid)
            m["skin"] = paint(old["skin"], old["rest"], old["tri"], m["rest"], m["tri"])

    @staticmethod
    def sculpted(m: dict | None) -> bool:
        return m is not None and not np.array_equal(m["pos"], m["rest"])

    def touched(self, pid: str) -> None:
        """Se ha esculpido esta parte: lo que se apoye en ella se volverá a colocar."""
        self._mesh[pid]["rev"] += 1

    def lost(self, pid: str) -> float:
        """Parte del dibujo que no cabe con el detalle que tiene (0..1)."""
        return self.plan(pid)["lost"]

    # ------------------------------------------------------------------ pintura
    def paint(self, pid: str) -> tuple[str | None, list | None]:
        """(huella de la textura, lo que cubre en mm). (None, None) = un solo color."""
        p = get(self.doc, pid)
        if p["paint"] != "drawing" or not p["tex"] or p["tex"] not in self.textures:
            return None, None
        if p["mirror"] is None:
            return p["tex"], p["box"]
        k = (p["tex"], tuple(p["box"]), p["mirror"])
        if k not in self._paint:
            png, box = _mirror_paint(self.textures[p["tex"]], p["box"], clean(p["rings"]), p["mirror"])
            sha = hashlib.sha256(png).hexdigest()
            self.textures[sha] = png
            self._paint[k] = sha, box
        return self._paint[k]

    def uv(self, pid: str) -> np.ndarray:
        """El dibujo, mirado de frente: (0, 0) arriba a la izquierda."""
        m, (tex, box) = self.mesh(pid), self.paint(pid)
        if tex is None:
            lo, hi = m["xy"].min(axis=0), m["xy"].max(axis=0)
            box = [*lo, *hi]
        x0, y0, x1, y1 = box
        return np.column_stack([(m["xy"][:, 0] - x0) / (x1 - x0), (y1 - m["xy"][:, 1]) / (y1 - y0)])

    # ------------------------------------------------------------------ cambiar
    def change(self, pid: str, **kw) -> list[str]:
        """Cambia una parte y devuelve los avisos. Solo se rehace lo que toca, y al pedirlo."""
        p = get(self.doc, pid)
        q = copy.deepcopy({k: v for k, v in p.items() if k != "rings"})
        q["rings"] = p["rings"]
        for k, v in kw.items():
            if k in _RECIPE:
                q["recipe"][k] = v
            elif k in p:
                q[k] = v
            else:
                raise KeyError(k)
        if "on" in kw and kw["on"] is not None:
            ids = [x["id"] for x in self.doc["parts"]]
            if kw["on"] not in ids[:ids.index(pid)]:
                raise ValueError("Una parte solo puede apoyarse en otra que vaya detrás")
        p.update(clean_part(q))
        self.notes = []
        for x in self.doc["parts"]:
            self.mesh(x["id"])
        return self.notes

    def move(self, pid: str, index: int) -> None:
        """El orden: 0 = la de más atrás."""
        p = get(self.doc, pid)
        self.doc["parts"].remove(p)
        self.doc["parts"].insert(max(0, index), p)

    def remove(self, pid: str) -> None:
        self.doc["parts"].remove(get(self.doc, pid))
        for d in (self._plan, self._base, self._mesh):
            d.pop(pid, None)

    def refresh(self, d: dict, sculpted: str = "keep") -> list[str]:
        """Pone al día las partes con lo que ahora hay en el dibujo (`source.read`). Devuelve lo que se ha hecho.

        El color cambia si nadie lo había cambiado aquí. Un contorno distinto rehace la parte, **salvo** que esté esculpida:
        entonces se deja como está o, con `sculpted="copy"`, se añade una parte nueva sin esculpir a su lado."""
        ch, by, out = changes(self.doc, d), {L["id"]: L for L in d["layers"]}, []
        for pid in ch["color"] + ch["shape"]:
            p = get(self.doc, pid)
            L, own = _where(p, by[p["link"]["layer"]]), p["color"] != p["link"]["color"]
            lathed = bool(p["own"]) and p["own"]["kind"] == "lathe" and not p["own"].get("worked")
            if pid in ch["shape"] and (p["own"] and not lathed or self.sculpted(self._mesh.get(pid))):
                if sculpted == "copy" and "rings" in L:
                    q = _from_layer(L, self.doc["parts"][:self.doc["parts"].index(p)], self.textures)
                    q.update({k: copy.deepcopy(p[k]) for k in ("recipe", "depth", "seat", "on", "mirror", "detail")}, name=p["name"] + " (nueva)")
                    p["link"] = None
                    self.doc["parts"].insert(self.doc["parts"].index(p) + 1, q)
                    out.append(f"«{p['name']}» está esculpida: se conserva y al lado queda «{q['name']}».")
                else:
                    out.append(f"«{p['name']}» está esculpida: no se ha tocado, aunque su dibujo ha cambiado.")
                continue
            if pid in ch["shape"] and lathed:
                p["own"] = {**p["own"], "subs": L["subs"]}
                self._turn(p)
                out.append(f"«{p['name']}»: perfil al día.")
            elif pid in ch["shape"]:
                p["rings"] = clean_part({**p, "rings": L["rings"]})["rings"]
                out.append(f"«{p['name']}»: contorno al día.")
            color = p["color"]
            _painted(p, L, self.textures)
            if own:
                p["color"] = color
                out.append(f"«{p['name']}» conserva el color que se le puso aquí.")
            else:
                p["color"] = L["color"]
                if pid in ch["color"]:
                    out.append(f"«{p['name']}»: color al día.")
        for pid in ch["gone"]:
            out.append(f"«{get(self.doc, pid)['name']}» ya no está en el dibujo: se conserva aquí.")
        for i in ch["new"]:
            out.append(f"Hay una capa nueva, «{by[i]['name']}»: se puede añadir.")
        return out

    def add_layer(self, L: dict) -> str:
        """Una capa del dibujo como parte nueva, delante de todas."""
        p = _from_layer(L, self.doc["parts"], self.textures)
        self.doc["parts"].append(p)
        return p["id"]
