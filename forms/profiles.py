"""Biblioteca de perfiles de FORMS (D-286), sin Qt ni OCCT: tubos, ángulos, pletinas, redondos y vigas.

Datos en `assets/forms/perfiles.json`: por familia, la norma, las columnas y sus medidas; en cada fila, además, los kg/m que declara
una fuente publicada y cuál es (None = no los declara). Solo hay medidas y pesos, que se comprueban aquí: la sección se
dibuja exacta y su peso (área × 7850 kg/m³) se compara con el declarado (`Profile.diff`); por encima de `TOLERANCE` se avisa.
Los del usuario, `%APPDATA%/PhootFlow/forms/perfiles/<id>.json` (la misma forma; una familia con el mismo id manda sobre la incluida).

`section(p)` = croquis de `sketch2d` en mm, centrado en su caja, con x = ancho e y = alto. Tipos (`KINDS`):
tube {h, b, t} · pipe {d, t} · round {d} · flat {b, t} · angle {h, b, t, r} · beam {h, b, tw, tf, r} · channel {…, r2} · tee {h, b, t, r, r1, r2} ·
sketch (dibujado o de un DXF).
"""
from __future__ import annotations

import copy
import csv
import io
import json
import math
import os
import trash
import re
import unicodedata
import uuid

from sketch2d import dxf, model as SK, profile as PR

DENSITY = 7850.0                                               # acero, kg/m³ (EN 1991-1-1)
TOLERANCE = 0.03                                               # más diferencia que esto entre el peso declarado y el calculado se dice
BAR_MM = 6000.0                                                # largo de barra de partida: cada taller pone el suyo
KERF_MM = 3.0                                                  # lo que se come la sierra, de partida
KINDS = {"tube": ("h", "b", "t"), "pipe": ("d", "t"), "round": ("d",), "flat": ("b", "t"), "angle": ("h", "b", "t", "r"),
         "beam": ("h", "b", "tw", "tf", "r"), "channel": ("h", "b", "tw", "tf", "r", "r2"), "tee": ("h", "b", "t", "r", "r1", "r2")}
DIM_NAMES = {"h": "Alto", "b": "Ancho", "d": "Diámetro", "t": "Espesor", "tw": "Alma", "tf": "Ala", "r": "Radio", "r1": "Radio del ala",
             "r2": "Radio de la punta"}
ASSET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "forms", "perfiles.json")


# ------------------------------------------------------------------------------------------------- la sección
def _poly(pts) -> dict:
    """Contorno cerrado de `(x, y, radio)`: cada esquina con radio se redondea tangente a sus dos lados."""
    sk, ends, n = SK.new_sketch(), [], len(pts)
    for i, (x, y, r) in enumerate(pts):
        ax, ay, _ = pts[i - 1]
        bx, by, _ = pts[(i + 1) % n]
        if r <= 1e-9:
            ends.append(((x, y), (x, y), None))
            continue
        u, v = (ax - x, ay - y), (bx - x, by - y)
        lu, lv = math.hypot(*u), math.hypot(*v)
        u, v = (u[0] / lu, u[1] / lu), (v[0] / lv, v[1] / lv)
        half = math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1]))) / 2
        cut, w = r / math.tan(half), (u[0] + v[0], u[1] + v[1])
        k = r / math.sin(half) / math.hypot(*w)
        ends.append(((x + u[0] * cut, y + u[1] * cut), (x + v[0] * cut, y + v[1] * cut), (x + w[0] * k, y + w[1] * k)))
    for i in range(n):                                         # los redondeos de un lado no pueden pisarse
        (x0, y0), (x1, y1) = ends[i - 1][1], ends[i][0]
        dx, dy = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
        if (x1 - x0) * dx + (y1 - y0) * dy < -1e-9:
            raise ValueError("Los radios no caben en esas medidas")
    ids = []
    for a, b, _ in ends:
        pa = SK.add_point(sk, *a)
        ids.append((pa, pa if a == b else SK.add_point(sk, *b)))
    for i in range(n):
        p, q = ids[i - 1][1], ids[i][0]
        if math.dist(SK.xy(sk, p), SK.xy(sk, q)) > 1e-6:
            SK.add_line(sk, p, q)
        elif p != q:
            raise ValueError("Los radios se tocan: baja un poco el radio")
        a, b, c = ends[i]
        if c:
            (ux, uy), (vx, vy) = (a[0] - c[0], a[1] - c[1]), (b[0] - c[0], b[1] - c[1])
            SK.add_arc(sk, c, *ids[i], ccw=ux * vy - uy * vx > 0)
    return sk


def _join(a: dict, b: dict) -> dict:
    """Los dos contornos en un croquis (el segundo, el hueco)."""
    move = {e["id"]: "" for e in b["entities"]}
    for e in b["entities"]:
        e = copy.deepcopy(e)
        old, e["id"] = e["id"], ""
        for k in ("a", "b", "c", "s", "e"):
            if isinstance(e.get(k), str):
                e[k] = move[e[k]]
        e["id"] = move[old] = SK.new_id(a)
        a["entities"].append(e)
    return a


def corner(t: float) -> tuple[float, float]:
    """Radio por fuera y por dentro con los que EN 10219-2 calcula los tubos conformados en frío."""
    return (2.0 * t, 1.0 * t) if t <= 6 else (2.5 * t, 1.5 * t) if t <= 10 else (3.0 * t, 2.0 * t)


def _rect(w: float, h: float, r: float) -> dict:
    return _poly([(-w / 2, -h / 2, r), (w / 2, -h / 2, r), (w / 2, h / 2, r), (-w / 2, h / 2, r)])


def draw(kind: str, d: dict) -> dict:
    """La sección exacta de ese tipo. `ValueError` si las medidas no pueden ser."""
    names = KINDS[kind]
    v = {}
    for k in names:
        try:
            v[k] = float(d.get(k) if d.get(k) is not None else (0 if k[0] == "r" else "x"))
        except (TypeError, ValueError):
            raise ValueError(f"Falta una medida: {DIM_NAMES[k].lower()}") from None
        if not math.isfinite(v[k]) or v[k] > 5000 or v[k] < 0 or (v[k] <= 0 and k[0] != "r"):
            raise ValueError(f"{DIM_NAMES[k]} no puede ser {f'{v[k]:g}'.replace('.', ',')} mm")
    if kind == "round":
        sk = SK.new_sketch()
        SK.add_circle(sk, (0, 0), v["d"] / 2)
        return sk
    if kind == "pipe":
        if 2 * v["t"] >= v["d"]:
            raise ValueError("El espesor no cabe en ese diámetro")
        sk = SK.new_sketch()
        c = SK.add_point(sk, 0, 0, construction=True)
        SK.add_circle(sk, c, v["d"] / 2)
        SK.add_circle(sk, c, v["d"] / 2 - v["t"])
        return sk
    if kind == "flat":
        return _rect(v["b"], v["t"], 0)
    b, h = v["b"], v["h"]
    if kind == "tube":
        ro, ri = corner(v["t"])
        if d.get("ro") is not None:                            # el del proveedor, si lo da
            ro = float(d["ro"])
            ri = max(0.0, ro - v["t"])
        if 2 * v["t"] >= min(b, h) or 2 * ro >= min(b, h):
            raise ValueError("El espesor no cabe en esas medidas")
        return _join(_rect(b, h, ro), _rect(b - 2 * v["t"], h - 2 * v["t"], ri))
    if kind == "angle":
        t, r = v["t"], v["r"]
        if t >= min(b, h):
            raise ValueError("El espesor no cabe en esas medidas")
        x, y = -b / 2, -h / 2
        return _poly([(x, y, 0), (x + b, y, 0), (x + b, y + t, r / 2), (x + t, y + t, r), (x + t, y + h, r / 2), (x, y + h, 0)])
    if kind == "tee":                                          # alas y alma con el 2 % de EN 10055, medidas a b/4 y a h/2
        t, s = v["t"], 0.02
        if t >= min(b, h):
            raise ValueError("El espesor no cabe en esas medidas")
        top, foot = h / 2, -h / 2
        web = lambda y: t / 2 + s * y                          # noqa: E731  media alma a esa altura (más gruesa arriba)
        fl = lambda x: top - t - s * (b / 4 - x)               # noqa: E731  cara de abajo del ala a esa distancia del centro
        y0 = (top - t - s * (b / 4 - t / 2)) / (1 - s * s)
        x0 = web(y0)
        y0 = fl(x0)
        return _poly([(-web(foot), foot, v["r2"]), (web(foot), foot, v["r2"]), (x0, y0, v["r"]), (b / 2, fl(b / 2), v["r1"]), (b / 2, top, 0),
                      (-b / 2, top, 0), (-b / 2, fl(b / 2), v["r1"]), (-x0, y0, v["r"])])
    tw, tf, r = v["tw"], v["tf"], v["r"]
    if tw >= b or 2 * tf >= h:
        raise ValueError("El alma o el ala no caben en esas medidas")
    if kind == "beam":
        x, y, w = b / 2, h / 2, tw / 2
        right = [(x, -y, 0), (x, -y + tf, 0), (w, -y + tf, r), (w, y - tf, r), (x, y - tf, 0), (x, y, 0)]
        return _poly(right + [(-px, -py, pr) for px, py, pr in right])
    # U: la cara de dentro del ala, inclinada (8 % hasta 300 mm de alto y 5 % después), con el espesor a b/2 o (b − tw)/2 de la punta
    s, u = (0.08, b / 2) if h <= 300 else (0.05, (b - tw) / 2)
    x, y = b / 2, h / 2
    th = lambda px: tf + s * ((x - u) - px)                    # noqa: E731
    w = -x + tw
    return _poly([(-x, -y, 0), (x, -y, 0), (x, -y + th(x), v["r2"]), (w, -y + th(w), r), (w, y - th(w), r), (x, y - th(x), v["r2"]), (x, y, 0),
                  (-x, y, 0)])


def read_section(sk: dict) -> tuple[dict, float]:
    """`(croquis centrado en su caja y solo con el contorno, área en mm²)`; `ValueError` si no es una sección de perfil: abierta, que se
    cruza o con varias piezas (y `.where`, el punto, si se sabe)."""
    bad = SK.problems(sk)
    if bad:
        raise ValueError("La sección tiene un problema: " + "; ".join(bad[:2]))
    pr = PR.profiles(sk)
    if pr.issues:
        e = ValueError(pr.issues[0].message + (f" (y {len(pr.issues) - 1} más)" if len(pr.issues) > 1 else ""))
        e.where = pr.issues[0].p
        raise e
    if len(pr.regions) != 1:
        raise ValueError("Ahí no hay ningún contorno cerrado" if not pr.regions else
                         f"Hay {len(pr.regions)} contornos separados: un perfil es uno solo, con sus huecos")
    box = pr.loops[pr.regions[0].outer].bbox
    dx, dy = -(box[0] + box[2]) / 2, -(box[1] + box[3]) / 2
    keep = {i for lp in pr.loops for i, _ in lp.edges}
    out = SK.new_sketch()
    ents = [e for e in sk["entities"] if e["id"] in keep]
    pts = {e[k] for e in ents for k in ("a", "b", "c", "s", "e") if isinstance(e.get(k), str)}
    for e in sk["entities"]:
        if e["id"] not in keep and e["id"] not in pts:
            continue
        e = copy.deepcopy(e)
        if e["type"] == "point":
            e["p"] = [e["p"][0] + dx, e["p"][1] + dy]
        elif e["type"] == "bspline":
            e["poles"] = [[p[0] + dx, p[1] + dy] for p in e["poles"]]
        elif e["type"] == "ellipse" and not isinstance(e["c"], str):
            e["c"] = [e["c"][0] + dx, e["c"][1] + dy]
        out["entities"].append(e)
    out["next"] = sk.get("next", 1)
    return out, PR.region_area(pr, pr.regions[0])


def section(p: dict) -> dict:
    return copy.deepcopy(p["sketch"]) if p["kind"] == "sketch" else draw(p["kind"], p["dims"])


def area(p: dict) -> float:
    pr = PR.profiles(section(p))
    if len(pr.regions) != 1:
        raise ValueError("Esas medidas no dan una sección cerrada")
    return PR.region_area(pr, pr.regions[0])


def box(p: dict) -> tuple[float, float]:
    """(ancho, alto) de la sección."""
    pr = PR.profiles(section(p))
    x0, y0, x1, y1 = pr.loops[pr.regions[0].outer].bbox
    return x1 - x0, y1 - y0


def weight(p: dict) -> tuple[float, float, str]:
    """`(kg/m que se usa, kg/m calculado, aviso o «»)`: manda el declarado; sin él, el calculado."""
    mine = area(p) * DENSITY * 1e-6
    said = p.get("kg_m")
    if not said:
        return mine, mine, ""
    d = mine / said - 1
    return said, mine, "" if abs(d) <= TOLERANCE else (f"La tabla dice {_n(said)} kg/m y por sus medidas salen {_n(round(mine, 2))}: "
                                                       "comprueba el peso o las medidas")


# ------------------------------------------------------------------------------------------------- la biblioteca
def _n(x) -> str:
    return f"{x:.3f}".rstrip("0").rstrip(".").replace(".", ",") if x is not None else ""


def _plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if unicodedata.category(c) != "Mn")


def size_name(fam: dict, i: int, d: dict) -> str:
    if fam.get("names") and i < len(fam["names"]):
        return fam["names"][i]
    k = fam["kind"]
    if k in ("beam", "channel"):
        return f"{fam['word']} {_n(d['h'])}"
    if k == "tee":
        return f"{fam['word']} {_n(d['h'])}" if d["h"] == d["b"] else f"{fam['word']} {_n(d['h'])}×{_n(d['b'])}×{_n(d['t'])}"
    if k == "pipe":
        return f"Ø{_n(d['d'])}×{_n(d['t'])}"
    if k == "round":
        return f"Ø{_n(d['d'])}"
    dims = [d["b"], d["t"]] if k == "flat" else [d["h"], d["b"], d["t"]]
    return ("L " if k == "angle" else "") + "×".join(map(_n, dims))


def _family(fam: dict, sources: dict, own: bool) -> list[dict]:
    """Las medidas de una familia como perfiles: {id, family, name, size, kind, dims, kg_m, norm, source, own}."""
    out = []
    if fam["kind"] == "sketch":
        return [{"id": fam["id"], "family": fam["id"], "group": fam["name"], "name": fam["name"], "size": fam["name"], "kind": "sketch",
                 "dims": {}, "sketch": fam["sketch"], "kg_m": fam.get("kg_m"), "norm": fam.get("norm", ""),
                 "source": fam.get("source") or {}, "own": own}]
    cols = fam["cols"]
    for i, row in enumerate(fam["sizes"]):
        d = dict(zip(cols, row))
        if "h" in KINDS[fam["kind"]] and "h" not in d:
            d["h"] = d["b"]
        if fam["kind"] == "tee" and "b" not in d:
            d["b"] = d["h"]
        kg, src = (list(row[len(cols):]) + [None, ""])[:2]
        size = size_name(fam, i, d)
        full = size if fam["kind"] in ("beam", "channel", "tee") or fam.get("names") else f"{fam['name']} {size.removeprefix('L ')}"
        out.append({"id": f"{fam['id']}/{size.replace(' ', '')}", "family": fam["id"], "group": fam["name"], "name": full, "size": size,
                    "kind": fam["kind"], "dims": d, "kg_m": kg, "norm": fam.get("norm", ""), "source": sources.get(src) or fam.get("source") or {},
                    "own": own})
    return out


def _check(fam: dict) -> dict:
    """La familia limpia; `ValueError` si no vale."""
    if not isinstance(fam, dict) or not re.fullmatch(r"[\w.-]{1,64}", str(fam.get("id", ""))) or not str(fam.get("name", "")).strip():
        raise ValueError("El perfil no tiene nombre")
    if fam.get("kind") == "sketch":
        fam["sketch"], _ = read_section(SK.clean(fam["sketch"]))
        return fam
    if fam.get("kind") not in KINDS or not isinstance(fam.get("cols"), list) or not isinstance(fam.get("sizes"), list):
        raise ValueError(f"«{fam['name']}» no dice qué tipo de perfil es")
    fam.setdefault("word", fam["name"])
    for row in fam["sizes"]:
        if not isinstance(row, list) or len(row) < len(fam["cols"]) or not all(isinstance(x, (int, float)) for x in row[:len(fam["cols"])]):
            raise ValueError(f"«{fam['name']}» tiene una medida mal escrita")
    return fam


class Library:
    def __init__(self, cfg_dir: str, asset: str = ASSET):
        self.dir = os.path.join(cfg_dir, "forms", "perfiles")
        self.asset, self.errors = asset, []
        self.reload()

    def reload(self) -> None:
        with open(self.asset, encoding="utf-8") as f:
            data = json.load(f)
        self.sources, fams, self.errors = data["sources"], {x["id"]: (x, False) for x in data["families"]}, []
        for n in sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else ():
            if n.endswith(".json"):
                try:
                    with open(os.path.join(self.dir, n), encoding="utf-8") as f:
                        x = _check(json.load(f))
                    fams[x["id"]] = (x, True)
                except (OSError, ValueError, KeyError, TypeError) as e:
                    self.errors.append(f"{n}: {e}")            # uno estropeado no quita los demás
        self.families = {k: x for k, (x, _) in fams.items()}
        self.items = [p for x, own in fams.values() for p in _family(x, self.sources, own)]
        self._by = {p["id"]: p for p in self.items}

    def get(self, pid: str) -> dict | None:
        return self._by.get(pid)

    def search(self, text: str, favorites=()) -> list[dict]:
        """«40x40x3», «IPE 120», «tubo redondo 33,7»: palabras por el principio y números en orden; los favoritos y lo exacto, delante."""
        t = re.sub(r"(?<=\d)[.,](?=\d)", ".", _plain(text))
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)]
        words = [w for w in re.findall(r"[a-zñ]+", t) if w not in ("x", "de", "mm", "por", "o", "diametro")]
        fav, out = set(favorites), []
        for i, p in enumerate(self.items):
            fam = self.families[p["family"]]
            hay = re.findall(r"[a-zñ]+", _plain(" ".join([fam["name"], fam.get("word", ""), fam.get("norm", ""), *fam.get("alias", ())])))
            if not all(w in hay if len(w) == 1 else any(h.startswith(w) for h in hay) for w in words):
                continue
            rank = _numbers(p, nums)
            if rank is not None:
                out.append((rank, p["id"] not in fav, i, p))
        return [x[-1] for x in sorted(out, key=lambda x: x[:3])]

    # ---------------------------------------------------------------------------------- los del usuario
    def save(self, fam: dict) -> dict:
        fam = _check(copy.deepcopy(fam))
        for p in _family(fam, self.sources, True):
            area(p)                                            # una medida imposible no se guarda
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, fam["id"] + ".json")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(fam, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)
        self.reload()
        return fam

    def delete(self, fid: str) -> bool:
        """Quita la del usuario; si tapaba una incluida, vuelve la incluida."""
        try:
            trash.remove(os.path.join(self.dir, os.path.basename(fid) + ".json"))
        except OSError:
            return False
        self.reload()
        return True

    def add_sketch(self, name: str, sk: dict, kg_m: float | None = None, source: str = "") -> dict:
        name = " ".join(str(name).split())[:60]
        if not name:
            raise ValueError("Escribe el nombre del perfil")
        out, _ = read_section(sk)
        return self.save({"id": "p" + uuid.uuid4().hex[:10], "name": name, "kind": "sketch", "sketch": out, "kg_m": kg_m or None,
                          "source": {"name": source} if source else {}})

    def add_dxf(self, path: str, name: str = "", units: str | None = None) -> dict:
        """La sección de un DXF. `NeedUnits` (con `.hint`) si no dice sus unidades: se pregunta, nunca se supone."""
        sk, rep = dxf.read(path, units)
        if sk is None:
            raise NeedUnits(rep["hint"])
        return self.add_sketch(name or os.path.splitext(os.path.basename(path))[0], sk, source=os.path.basename(path))

    def add_csv(self, path: str, name: str = "") -> tuple[list[dict], list[str]]:
        """La tabla del proveedor → una familia por tipo de perfil y lo que no se ha podido leer, con su línea."""
        name = name or os.path.splitext(os.path.basename(path))[0]
        fams, bad = read_csv(path, name)
        return [self.save(f) for f in fams], bad


class NeedUnits(ValueError):
    def __init__(self, hint: dict):
        super().__init__("El DXF no dice en qué unidades está: hay que elegirlas")
        self.hint = hint


def _numbers(p: dict, nums: list[float]) -> int | None:
    """Lo bien que encajan los números buscados (0 = justo ese); None si no."""
    if not nums:
        return 5
    k, d = p["kind"], p["dims"]
    if k in ("beam", "channel", "sketch"):
        have = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:,\d+)?", p["size"])]
        ways = [have]
    elif k == "tube" or k == "angle" or k == "tee":
        ways = [[d["h"], d["b"], d["t"]], [d["b"], d["h"], d["t"]]] + ([[d["b"], d["t"]]] if d["h"] == d["b"] else [])
    else:
        ways = [[d[x] for x in KINDS[k]]]
    best = None
    for w in ways:
        if len(nums) <= len(w):
            if all(abs(a - b) < 0.051 for a, b in zip(nums, w)):
                r = 0 if len(nums) == len(w) else 1
            elif all(abs(a - b) < 0.051 for a, b in zip(nums[:-1], w)) and _n(w[len(nums) - 1]).startswith(_n(nums[-1])):
                r = 3                                          # a medio escribir: «IPE 1» enseña 100, 120…
            else:
                continue
            best = r if best is None else min(best, r)
    return best


# ------------------------------------------------------------------------------------------------- la tabla del proveedor
HEADS = {"tipo": ("tipo", "perfil", "familia", "type"), "name": ("nombre", "referencia", "ref", "designacion", "descripcion"),
         "h": ("alto", "altura", "h", "a"), "b": ("ancho", "base", "b"), "d": ("diametro", "d", "ø", "o"),
         "t": ("espesor", "e", "t", "grueso"), "tw": ("alma", "tw", "s"), "tf": ("ala", "tf"), "r": ("radio", "r", "r1"),
         "kg_m": ("kg/m", "kgm", "peso", "kg/metro", "peso kg/m")}
TYPES = {"tube": ("cuadrado", "rectangular", "tubo cuadrado", "tubo rectangular", "tube"), "pipe": ("tubo redondo", "redondo hueco", "pipe"),
         "round": ("redondo", "redondo macizo", "varilla", "macizo", "round"), "flat": ("pletina", "llanta", "plano", "flat"),
         "angle": ("angulo", "angular", "l", "lpn", "angle"), "beam": ("ipe", "hea", "heb", "hem", "ipn", "viga", "i", "h", "beam"),
         "channel": ("upn", "u", "upe", "channel"), "tee": ("t", "tee")}
KIND_NAMES = {"tube": "tubo", "pipe": "tubo redondo", "round": "redondo macizo", "flat": "pletina", "angle": "ángulo", "beam": "viga",
              "channel": "U", "tee": "T"}


def _float(s: str) -> float | None:
    s = str(s).strip().replace(" ", "").replace("mm", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    v = float(s)
    if not math.isfinite(v):
        raise ValueError(s)
    return v


def read_csv(path: str, name: str) -> tuple[list[dict], list[str]]:
    if os.path.getsize(path) > 4 << 20:
        raise ValueError("La tabla pasa de 4 MB: no parece una lista de perfiles")
    with open(path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    head = next((x for x in text.splitlines() if x.strip()), "")
    delim = max(";\t,", key=head.count)
    rows = [(i, r) for i, r in enumerate(csv.reader(io.StringIO(text), delimiter=delim), 1) if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("La tabla está vacía")
    cols = {}
    for j, c in enumerate(rows[0][1]):
        c = _plain(c).strip()
        c = re.sub(r"\s*[(\[]\s*(mm|kg/m)\s*[)\]]", "", c).strip() if c not in ("kg/m",) else c
        k = next((k for k, al in HEADS.items() if c in al), None)
        if k and k not in cols:
            cols[k] = j
    if "tipo" not in cols:
        raise ValueError("La tabla necesita una columna «Tipo» (tubo cuadrado, ángulo, pletina, IPE…) y sus medidas: alto, ancho, diámetro, "
                         "espesor, alma, ala, radio y kg/m")
    got, bad = {}, []
    for line, r in rows[1:]:
        cell = lambda k: r[cols[k]].strip() if k in cols and cols[k] < len(r) else ""  # noqa: E731,B023
        kind = next((k for k, al in TYPES.items() if _plain(cell("tipo")).strip() in al), None)
        if kind is None:
            bad.append(f"Línea {line}: no conozco el tipo «{cell('tipo')}»")
            continue
        try:
            d = {k: _float(cell(k)) for k in KINDS[kind] if k in cols}
            kg = _float(cell("kg_m")) if "kg_m" in cols else None
        except ValueError:
            bad.append(f"Línea {line}: hay un número mal escrito")
            continue
        if kind in ("tube", "angle", "tee"):                   # cuadrado o de lados iguales: vale con una de las dos
            d["h"] = d.get("h") or d.get("b")
            d["b"] = d.get("b") or d.get("h")
        d = {k: d.get(k) or 0.0 if k[0] == "r" else d.get(k) for k in KINDS[kind]}
        p = {"kind": kind, "dims": d, "kg_m": kg}
        try:
            warn = weight(p)[2]
        except ValueError as e:
            bad.append(f"Línea {line}: {e}")
            continue
        if warn:
            bad.append(f"Línea {line}: {warn[0].lower()}{warn[1:]} (se ha traído)")
        f = got.setdefault(kind, {"id": _slug(name) + "-" + kind, "name": f"{name}: {KIND_NAMES[kind]}", "word": KIND_NAMES[kind], "kind": kind,
                                  "cols": list(KINDS[kind]), "sizes": [], "names": [], "source": {"name": os.path.basename(path)}})
        f["sizes"].append([*d.values(), kg])
        i = len(f["names"])
        f["names"].append(cell("name") or size_name({**f, "names": None, "word": cell("tipo")}, i, d))
    if not got:
        raise ValueError("No se ha podido traer ningún perfil: " + "; ".join(bad[:3]))
    return list(got.values()), bad


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _plain(s)).strip("-")[:40] or "tabla"


def portable(p: dict) -> dict:
    """Lo que se guarda en el documento: el perfil entero, para que se abra igual en otro PC sin tu biblioteca."""
    return copy.deepcopy({k: p[k] for k in ("id", "family", "name", "size", "kind", "dims", "sketch", "kg_m", "norm", "source") if k in p})
