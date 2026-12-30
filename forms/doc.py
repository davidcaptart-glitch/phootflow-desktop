"""El documento de FORMS (JSON) y lo que se le pide al motor, sin Qt ni OCCT. `kind` = pieza, pieza soldada o ensamblaje, cada uno con su
extensión (`forms.kinds`); lo que se guarda en una carpeta es un ZIP con esto dentro (`forms.package`).

```json
{"format": "phootflow-form", "version": 2, "kind": "part", "units": "mm", "id": "…", "name": "Placa", "next": 3,
 "params": {},
 "parts": [{"id": "p1", "name": "Placa", "color": "#B9BDC6", "material": "", "next": 6,
   "params": {"alto": {"value": 4.0}, "radio": {"expr": "alto / 8"}},
   "sources": [{"id": "s1", "kind": "vector", "path": "…", "sig": "…", "nodes": ["…"]}],
   "features": [
     {"id": "f1", "type": "sketch", "plane": "XY", "source": "s1", "sketch": {phootflow-sketch}},
     {"id": "f2", "type": "extrude", "sketch": "f1", "op": "new", "distance": "alto"},
     {"id": "f3", "type": "hole", "sketch": "f4", "diameter": 6, "depth": null},
     {"id": "f5", "type": "fillet", "radius": "radio", "edges": [{referencia}]}]}],
 "copies": [{"id": "c2", "part": "p1", "fixed": true, "m": [1,0,0,0, 0,1,0,0, 0,0,1,0]}],
 "joints": [], "engine": {"name": "occt"}}
```

**Un documento y sus piezas** (D-240). El archivo admite varias desde ya; la primera versión de FORMS enseña una. Todo
lo de una pieza (operaciones, croquis, gestos, motor) trabaja con la **pieza** (`first(doc)`), no con el documento. Una
copia es un sitio donde está una pieza: su matriz de 3 × 4 solo gira y desplaza. `params` del documento valen en todas.
Los ids no se reutilizan. Un archivo de versión 1 (la receta en la raíz) se abre como una pieza y una copia.

Se guarda la **receta**; el sólido se rehace. Un número puede ser un número o una cuenta con parámetros.

`material` = el nombre de su material; `materials` = el de cada cuerpo que lleva otro, y `mats`, lo que se sabe de ellos (`forms.materials`).

- `sketch`: croquis de `sketch2d` en un plano `XY`/`XZ`/`YZ` (con `offset`) o apoyado en una cara ({"face": referencia}).
- `extrude`: `op` new/add/cut (new = empieza un cuerpo), `distance` (con signo: hacia donde mira el plano, o al revés), `through` (cortar todo).
  `pick` = entidades de los contornos elegidos (sin él, todos).
- `hole`: un taladro en cada círculo o punto suelto del croquis (`centers` = los elegidos), hacia dentro de la cara, con
  rosca (`thread`) y cabeza de tornillo (`head`) si se piden (`forms.holes`).
- `revolve`: contornos girados `angle` grados (360 sin decirlo) alrededor de `axis`: una línea del croquis, o «X»/«Y» de
  su plano; `op` y `pick` como en `extrude`. `slot`: ranura de `width` y `depth` a lo largo de las líneas o arcos del
  croquis (`lines` = los elegidos), con las puntas redondas.
- `fillet` y `chamfer`: redondeo (`radius`) o chaflán a 45° (`distance`) de las aristas de `edges`. `push`: empujar o
  tirar de una cara plana (`face`, `distance`). `shell`: vaciar dejando `thickness` de pared, abierta por `open`.
- `linear` (`dir`, `step`, `count`; `dir2`, `step2`, `count2` para una rejilla), `circular` (`axis`, `count`, `angle`) y
  `mirror` (`plane`, como el de un croquis): repiten lo que hicieron las operaciones de `of`, o toda la pieza
  («body»). `count` cuenta también la de partida. Un eje es «X», «Y», «Z» (por el origen) o una arista o cara con la
  dirección que tenía al elegirla: {"edge" | "face": referencia, "d": [x, y, z]}. Un redondeo no se repite.

- `sketch`: además de su plano, puede llevar `place` (movido y girado en él) y `twin` (enlazado con otros iguales): `forms.sketch_place`.

- `import`: un cuerpo de un STEP o un IGES (`forms.importer`): `file` = su copia en `cuerpos/`, junto al documento y con
  su huella por nombre; `ref` = solo se mira; `faces` = el número con que se conoce cada cara, que sigue siendo el suyo
  al actualizar desde el original.

- `fix`: un arreglo de una chapa (`forms.sheet_check`): `steps` = cortes y añadidos en mm del mundo ({op, frame, loop, h, dv}), cada uno con el
  volumen que tiene que cambiar: si la pieza ya no es como era al proponerlo, falla y se dice. `code`, `now` y `want` = qué arregló.

- `combine`: une (`union`), resta (`subtract`) o interseca (`intersect`) cuerpos enteros: `target` = la pieza, que sigue siéndolo; `tools`
  = las herramientas, que se gastan salvo con `keep`. `pieces` = se acepta que salga en trozos sueltos.

- `skim`: refrentar, dejar lisa toda la cara de ese lado quitando `distance` (`face` = una de fuera).

- `gems`: engasta gemas en una cara, con su asiento y sus granos, chatón o garras (`forms.gems`). La gema se ve, pero no es metal. `part["gems"]` = las que ya traía la pieza.

- `stick`: una forma (bola, gota, corazón…) o una copia de otro diseño, pegada a una cara y unida a la pieza (`forms.stick`).

- `helper`: un plano, un eje o un punto para apoyarse (`forms.helpers`). No es pieza. Vale de plano para un croquis o una simetría y de eje para una revolución o
  un patrón: {"helper": id}.

- `tube`: un tubo o una varilla por un recorrido (`forms.tube`): `diameter`, `wall` (sin él, macizo), `bend` = radio de los codos y `points`, `sketch` o `helix`
  (muelles, espirales y trenzas, `forms.helix`, sobre `plane` y `offset`).

- `sweep`: una forma por un recorrido (`forms.sweep`): `profile` = {"sketch", "pick"}, el recorrido (`points`, `sketch` o `edges`), `corner`, `end` y `twist`.
- `loft`: de un perfil a otro: `sections` = [{"sketch", "pick"}…] en el orden en que se recorren, cada uno un contorno (con un hueco, si lo llevan todos) o, el
  primero y el último, un punto suelto. `turn` en uno = los grados que se corre su punto de salida: retuerce la pieza (0 = recta). `ruled` = con caras rectas de uno a otro; si no, una sola curva suave que pasa por todos.

- `free`: una forma que se estira (`forms.subd`): `shape` = de cuál salió, `cage` = {"v", "f"} su malla de control en mm, `sym` = turn (alrededor de Z), x (dos lados) o
  «». `finish` = «» (abierta, una piel sin volumen), solid (maciza) o wall (`thickness`, hacia dentro o `out`). Abierta, solo se puede mover, girar o cambiar de tamaño.

- `split`: parte un cuerpo por un plano (`plane` y `offset`, como los de un croquis). El lado hacia el que mira es un cuerpo nuevo, que se llama como la operación;
  `keep` = both (los dos), front o back (solo uno). `pieces` = se acepta que de un lado salgan trozos sueltos. `pegs` = clavijas o cola de milano para volver a unirlos (`forms.pegs`).

- `gear`: un engranaje recto o una cremallera (`forms.gears`), suelto o emparejado (`mate`) con otro de antes: entonces se coloca solo, a su distancia.

- `fit`: la holgura entre dos piezas que encajan y se imprimen: a las paredes de `body` que tocan `to` les quita `gap` mm; `lead` = lo que mide la entrada de la boca
  y `angle` su inclinación (2°). `dir` = hacia dónde entra `body`, si no se ve solo. La holgura la pone quien imprime: cada impresora pide la suya.

- `draft`: inclina caras (`faces`, o "sides" = todas las paredes) `angle` grados, para que se afinen al alejarse de `plane` (y `offset`), que se queda como está.
  Negativo o `flip` = al revés.
- `scale`: cambia de tamaño un cuerpo entero: `factor` = veces, igual o [x, y, z]; o `size` = lo que tiene que medir en [x, y, z] (vacío = como está; `even` = lo demás,
  en proporción). Alrededor de `about`: center, base o [x, y, z].

- `move` (`by`: [x, y, z]) y `rotate` (`turns`: [{"axis": "X", "angle": 90}…] alrededor de `about`: [x, y, z]): cambian de sitio un cuerpo
  entero, con lo que tenga hecho (`forms.place`). Lo que se eligió en él antes lo sigue.

**Cuerpos.** Dentro de una pieza puede haber varios sólidos. Cada uno nace con una operación `op: "new"` y se llama como ella; no hay otra
lista. Lo elegido en un cuerpo que no es el primero lo dice en su referencia (`"body": "f7"`), y la operación trabaja en él. Si no se elige
nada, en el primero, o en el que diga `body` en la operación. Un ensamblaje no son cuerpos: son piezas en su sitio (`copies`).

**Referencias a caras y aristas.** Nunca un número de orden. Cada cara lleva nombres que dicen quién la hizo y su papel
(«f2/side/e7», «f2/end», «f5/round/k1»); una arista es el cruce de dos caras. `forms.occt_ops` los sigue con lo que
OCCT informa de cada operación. Si una referencia no está, o podría ser más de una, la operación **falla y se dice**;
nunca se elige otra en silencio.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import time
import uuid

from sketch2d import geom as GE
from sketch2d import model as SK
from sketch2d import profile as PR

from . import holes as HO
from . import kinds as K
from . import params as PA
from . import place as PL
from . import solve as SO

FORMAT, VERSION = "phootflow-form", 2
TYPES = ("sketch", "extrude", "hole", "fillet", "push", "chamfer", "revolve", "slot", "shell", "linear", "circular", "mirror",
         "import", "combine", "move", "rotate", "flange", "fix", "skim", "gems", "relief", "helper", "tube", "sweep", "loft", "split", "gear", "fit", "draft", "scale", "bend", "fold", "thread", "cap", "free", "stick")
MAKERS = ("extrude", "revolve", "import", "tube", "sweep", "loft", "gear", "fold", "cap", "free")             # lo que hace material y puede empezar un cuerpo
REPEATS = ("extrude", "hole", "push", "revolve", "slot", "linear", "circular", "mirror", "tube", "sweep", "loft", "gear", "fold")      # lo que se puede repetir
PLANES = ("XY", "XZ", "YZ")
OPS = ("new", "add", "cut")
COMBINE = {"union": "Unir", "subtract": "Restar", "intersect": "Intersecar"}
NAMES = {"sketch": "Croquis", "extrude": "Extrusión", "hole": "Agujero", "fillet": "Redondeo", "push": "Empujar cara",
         "chamfer": "Chaflán", "revolve": "Revolución", "slot": "Ranura", "shell": "Vaciar", "linear": "Patrón lineal",
         "circular": "Patrón circular", "mirror": "Simetría", "import": "Importado", "combine": "Combinar",
         "move": "Mover", "rotate": "Girar", "flange": "Pestaña", "fix": "Arreglo de chapa", "skim": "Refrentar", "gems": "Engastar gemas", "stick": "Añadido",
         "relief": "Grabar y relieve", "helper": "Auxiliar", "tube": "Tubo", "sweep": "Barrido", "loft": "Transición", "free": "Forma", "split": "Partir", "gear": "Engranaje", "fit": "Ajuste", "draft": "Inclinar caras", "scale": "Escalar", "bend": "Doblar", "fold": "Chapa doblada", "thread": "Rosca por fuera", "cap": "Tapa de rosca"}
MAX_COPIES = 500


COLOR = "#B9BDC6"
HERE = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]


class Newer(ValueError):
    """No está dañado: lo hizo una versión más nueva de PhootFlow."""


def new_id() -> str:
    return "form-" + uuid.uuid4().hex[:12]


def new_part(name: str = "Pieza", pid: str = "p1") -> dict:
    return {"id": pid, "name": name, "color": COLOR, "material": "", "next": 1, "params": {}, "sources": [],
            "features": []}


def new_form(name: str = "Pieza", part: dict | None = None) -> dict:
    """Un documento con una pieza (`part`, o una vacía) en su sitio."""
    part = part or new_part(name)
    now = time.time()
    return {"format": FORMAT, "version": VERSION, "kind": "part", "units": "mm", "id": new_id(), "name": name, "created": now,
            "modified": now, "next": 3, "params": {}, "parts": [part],
            "copies": [{"id": "c2", "part": part["id"], "fixed": True, "m": list(HERE)}], "joints": [],
            "engine": {"name": "occt"}}


def first(doc: dict) -> dict:
    """La pieza que se enseña y se edita."""
    return doc["parts"][0]


def add(part: dict, kind: str, at: int | None = None, **data) -> str:
    """Añade una operación (al final o en la posición `at`) y devuelve su id, que nunca se reutiliza."""
    if kind not in TYPES:
        raise ValueError(f"Operación desconocida: {kind}")
    fid = f"f{part['next']}"
    part["next"] += 1
    f = {"id": fid, "type": kind, **data}
    if kind in ("fillet", "chamfer", "flange"):
        for i, r in enumerate(f.get("edges") or [], 1):
            r.setdefault("id", f"k{i}")
    part["features"].insert(len(part["features"]) if at is None else at, f)
    return fid


def get(part: dict, fid: str) -> dict:
    for f in part["features"]:
        if f["id"] == fid:
            return f
    raise KeyError(fid)


def has_body(part: dict) -> bool:
    """¿Hay ya algo hecho, o lo siguiente empieza la pieza?"""
    return bool((part.get("weld") or {}).get("members")) or any(f["type"] in MAKERS and not f.get("ref") and not f.get("off")
               for f in part["features"])


def bodies(part: dict) -> list[str]:
    """Los cuerpos que empieza la receta, por la operación que los empieza (los haya gastado o no una combinación)."""
    out, mine = [], welded(part)
    for f in part["features"]:
        if f.get("off") or f.get("ref"):
            continue
        if f["type"] in MAKERS and (not out and not mine or f.get("op", "new") == "new" or f["type"] == "cap") or f["type"] == "split" and f.get("keep", "both") == "both":
            out.append(f["id"])
    return mine + out


def welded(part: dict) -> list[str]:
    """Los trozos y las placas de una pieza soldada (`forms.weld`), que van antes que las operaciones."""
    if not part.get("weld"):
        return []
    from . import weld
    return weld.bodies(part["weld"])


OPEN = "Esta forma está abierta, sin cerrar: hazla maciza o dale grosor"


def skins(part: dict) -> list[str]:
    """Las formas libres que siguen abiertas: una piel sin volumen, que ni pesa ni se fabrica."""
    return [f["id"] for f in part["features"] if f["type"] == "free" and not f.get("off") and not f.get("finish")]


def alive(part: dict, before: str = "") -> list[str]:
    """Los cuerpos que quedan justo antes de la operación `before` (o al final): los que no ha gastado ninguna combinación."""
    out = bodies(part)
    ids = [f["id"] for f in part["features"]]
    upto = ids.index(before) if before in ids else len(ids)
    gone = {t for f in part["features"][:upto] if f["type"] == "combine" and not f.get("off") and not f.get("keep") for t in f.get("tools") or []}
    return [k for k in out if (k not in ids or ids.index(k) < upto) and k not in gone]


SIDES = {"YZ": ("izquierda", "derecha"), "XZ": ("detrás", "delante"), "XY": ("abajo", "arriba")}


def sides(f: dict) -> tuple[str, str]:
    """Cómo se llama cada lado de un corte: el que sigue siendo el cuerpo de antes y el nuevo. En un plano que no es del mundo lo guarda la operación."""
    p = f.get("plane", "XY")
    return SIDES.get(p, SIDES["XY"]) if isinstance(p, str) else tuple(f.get("sides") or ("un lado", "el otro lado"))


def half_names(part: dict, piece: str) -> dict[str, str]:
    """Los trozos de lo que se ha partido, con su nombre: «Perchero · izquierda»."""
    out, own = {}, {f["id"]: f["name"] for f in part["features"] if f.get("name")}
    for f in part["features"]:
        if f["type"] != "split" or f.get("off") or f.get("keep", "both") != "both":
            continue
        home = f.get("body") or next(iter(alive(part, f["id"])), "")
        a, b = sides(f)
        base = out.get(home) or own.get(home) or piece
        out[home], out[f["id"]] = f"{base} · {a}", own.get(f["id"]) or f"{base} · {b}"
    return out


def sketches_of(f: dict) -> list[str]:
    """Los croquis de los que sale una operación."""
    return [k for k in (f.get("sketch"), (f.get("profile") or {}).get("sketch"), *((x.get("sketch") for x in f.get("sections") or []))) if isinstance(k, str)]


def uses(part: dict, fid: str) -> list[str]:
    """Las operaciones que se apoyan directamente en `fid`: su croquis, sus caras o lo que repiten. Lo que solo rodeaba a una cara que era única
    (`around`, `ends`) o ya existía (`had`) no cuenta: sin ello se la encuentra igual."""
    def looks(x) -> bool:
        if isinstance(x, dict):
            skip = ("near", "sketch", "had") + (("around", "ends") if x.get("of") == 1 else ())
            return any(looks(v) for k, v in x.items() if k not in skip or v == fid)
        if isinstance(x, list):
            return any(looks(v) for v in x)
        return isinstance(x, str) and (x == fid or re.search(rf"(?<![\w]){re.escape(fid)}/", x) is not None)
    return [f["id"] for f in part["features"] if f["id"] != fid
            and looks({k: v for k, v in f.items() if k not in ("id", "type", "name")})]


def set_param(part: dict, name: str, value) -> None:
    """Un número o una cuenta. `ParamError` si el nombre o la cuenta no valen (y no se toca nada)."""
    if not re.fullmatch(r"[^\W\d]\w*", name) or name in PA.FUNCS or name in PA.CONSTS:
        raise PA.ParamError(f"«{name}» no vale como nombre")
    p = dict(part["params"])
    p[name] = {**({"expr": value} if isinstance(value, str) else {"value": float(value)}), **{k: p[name][k] for k in ("min", "max") if name in p and k in p[name]}}
    _within(p)
    part["params"] = p


def _within(params: dict) -> None:
    """Todas las medidas dentro de sus límites, también las que son una cuenta con otras."""
    for k, v in PA.resolve(params).items():
        lo, hi = params[k].get("min"), params[k].get("max")
        if lo is not None and v < lo - 1e-9 or hi is not None and v > hi + 1e-9:
            say = f"va de {_num(lo)} a {_num(hi)}" if None not in (lo, hi) else f"no baja de {_num(lo)}" if hi is None else f"no pasa de {_num(hi)}"
            raise PA.ParamError(f"«{k}» {say}, y quedaría en {_num(v)}")


def _num(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".").replace(".", ",")


def set_limits(part: dict, name: str, lo: float | None = None, hi: float | None = None) -> None:
    """De cuánto a cuánto puede ir una medida con nombre; None = sin ese tope. `ParamError` si no valen o si ahora está fuera."""
    if None not in (lo, hi) and not lo < hi:
        raise PA.ParamError("El límite de abajo tiene que ser menor que el de arriba")
    p = dict(part["params"])
    p[name] = {**{k: v for k, v in p[name].items() if k not in ("min", "max")}, **{k: float(v) for k, v in (("min", lo), ("max", hi)) if v is not None}}
    _within(p)
    part["params"] = p


# ---------------------------------------------------------------------------------------------- guardar
def _migrate(d: dict) -> dict:
    """Versión 1: la receta estaba en la raíz. El id sale del contenido: abrirlo dos veces es el mismo documento."""
    old = copy.deepcopy(d)
    sig = hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    part = {**new_part(), **{k: old.pop(k) for k in ("name", "next", "params", "sources", "features") if k in old}}
    new = {**new_form(str(part["name"]), part), **old, "version": VERSION, "id": "form-" + sig[:12]}
    return new


def _top(ids: list, letters: str) -> int:
    return max([int(m[1]) for i in ids if (m := re.fullmatch(rf"[{letters}](\d+)", i))], default=0)


def _ids(items, what: str) -> list[str]:
    ids = [x.get("id") for x in items if isinstance(x, dict)]
    if len(ids) != len(items) or len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
        raise ValueError(f"El archivo está dañado: {what} sin id o repetidas.")
    return ids


def _next(d: dict, ids: list, letters: str) -> int:
    n = d.get("next")
    return max(n if type(n) is int else 1, _top(ids, letters) + 1)


def _shape(d: dict, keys, name: str) -> None:
    for k, t in keys:
        if not isinstance(d[k], t):
            raise ValueError(f"{name} está dañado: «{k}».")


def rigid(m) -> bool:
    """¿Es una matriz de 3 × 4 que solo gira y desplaza? Ni escala ni refleja: una pieza reflejada es otra pieza."""
    if not isinstance(m, (list, tuple)) or len(m) != 12 or not all(
            type(x) in (int, float) and math.isfinite(x) for x in m):
        return False
    a, b, c = m[0:3], m[4:7], m[8:11]
    dot = lambda p, q: sum(x * y for x, y in zip(p, q))  # noqa: E731
    det = (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return (all(abs(dot(p, p) - 1) < 1e-6 for p in (a, b, c)) and det > 0
            and all(abs(dot(p, q)) < 1e-6 for p, q in ((a, b), (b, c), (a, c))))


def clean_part(data: dict) -> dict:
    if "link" in data:                                         # una pieza de la biblioteca: no lleva receta
        if not isinstance(data["link"], dict):
            raise ValueError("Una pieza enlazada está dañada.")
        return _mats({"name": "Pieza", "color": COLOR, "material": "", **data})
    p = {**new_part(), **data}
    _shape(p, (("params", dict), ("sources", list), ("features", list)), "El archivo")
    ids = _ids(p["features"], "operaciones")
    p["next"] = _next(p, ids, "f")
    if "weld" in p:
        from . import weld
        p["weld"] = weld.clean(p["weld"])
    if "paint" in p or "groups" in p:
        from . import colors
        colors.tidy(p)
    if "sizes" in p:                                          # los tamaños de la pieza (`forms.sizes`)
        from . import sizes
        got = sizes.clean(p["sizes"])
        p.pop("sizes")
        if got:
            p["sizes"] = got
    if "laser" in p:                                          # {cuerpo: lo elegido para cortarla} (`forms.laser`)
        from . import laser
        rows = p["laser"] if isinstance(p["laser"], dict) else {}
        p["laser"] = {str(k): c for k, v in rows.items() if (c := laser.clean(v))}
    return _mats(p)


def _mats(p: dict) -> dict:
    if not isinstance(p.get("material"), str):
        p["material"] = ""
    if "materials" in p:
        p["materials"] = {str(k): v for k, v in p["materials"].items() if isinstance(v, str)} if isinstance(p["materials"], dict) else {}
    if "mats" in p:
        from . import materials
        p["mats"] = materials.clean(p["mats"])
    return p


def clean(data) -> dict:
    """Un documento leído de fuera → uno con la forma debida; conserva las claves que no conoce. `ValueError` si no es."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("No es un archivo de FORMS.")
    if type(data.get("version")) is not int or data["version"] < 1:
        raise ValueError("El archivo está dañado: no dice su versión.")
    if data["version"] > VERSION:
        raise Newer("Este archivo es de una versión más nueva de PhootFlow.")
    d = _migrate(data) if data["version"] == 1 else copy.deepcopy(data)
    for k, v in new_form().items():
        if k not in ("parts", "copies", "next"):
            d.setdefault(k, v)
    d.setdefault("copies", [])
    d.setdefault("parts", [])
    _shape(d, (("params", dict), ("parts", list), ("copies", list), ("joints", list), ("engine", dict), ("id", str)),
           "El archivo")
    if not re.fullmatch(r"[\w-]{1,64}", d["id"]):
        raise ValueError("El archivo está dañado: «id».")
    if d["kind"] not in K.KINDS:
        raise Newer("Este archivo es de una versión más nueva de PhootFlow: no conozco lo que trae.")
    if not d["parts"] and d["kind"] != "assembly":          # un ensamblaje puede empezar vacío (`forms.assembly`)
        raise ValueError("El archivo está dañado: no tiene ninguna pieza.")
    ids = _ids(d["parts"], "piezas") + _ids(d["copies"], "copias") + _ids(d["joints"], "uniones")
    d["parts"] = [clean_part(p) for p in d["parts"]]
    parts = {p["id"] for p in d["parts"]}
    for c in d["copies"]:
        if c.get("part") not in parts:
            raise ValueError(f"El archivo está dañado: la copia {c['id']} es de una pieza que no está.")
        c.setdefault("m", list(HERE))
        if not rigid(c["m"]):
            raise ValueError(f"La copia {c['id']} está escalada o reflejada: solo puede girarse y moverse.")
    for k in ("created", "modified"):
        if type(d[k]) not in (int, float):
            d[k] = time.time()
    if "section" in d or "see" in d:                        # cómo se mira (`forms.section`)
        from . import section
        section.tidy(d)
    d["name"] = str(d["name"])
    d["next"] = _next(d, ids, "pcj")
    return d


def dumps(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1)


def save(doc: dict, path: str) -> None:
    """Escribe en un archivo aparte y lo cambia de golpe: o el de antes o el nuevo, nunca uno a medias."""
    part = path + ".part"
    with open(part, "w", encoding="utf-8") as f:
        f.write(dumps(doc))
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def load(path: str) -> dict:
    """La receta suelta o el ZIP (`forms.package`)."""
    from . import package
    return clean(package.load_json(path))


# ---------------------------------------------------------------------------------------------- lo que se le pide al motor
def _edge(sk: dict, eid: str, rev: bool) -> dict:
    """Una arista del contorno con su geometría exacta. `fwd` = se recorre en el sentido en que está escrita."""
    e = SK.get(sk, eid)
    cv = GE.curve(sk, e)
    d = {"id": eid, "fwd": not rev}
    if e["type"] == "line":
        d.update(kind="line", a=SK.xy(sk, e["a"]), b=SK.xy(sk, e["b"]))
    elif e["type"] in ("circle", "arc"):
        closed = e["type"] == "circle"
        a, b = (None, None) if closed else (SK.xy(sk, e["s"]), SK.xy(sk, e["e"]))
        if not closed and not e.get("ccw", True):              # siempre antihorario
            a, b, d["fwd"] = b, a, rev
        d.update(kind="circle", c=SK.xy(sk, e["c"]), r=cv.r, a=a, b=b)
    elif e["type"] == "ellipse":
        a, b = (None, None) if cv.closed else (cv.point(cv.t0), cv.point(cv.t1))
        d.update(kind="ellipse", c=cv.c, major=cv.M, ratio=e["ratio"], a=a, b=b)
    else:
        p, kn = e["degree"], [float(k) for k in e["knots"]]
        d.update(kind="bspline", degree=p, poles=e["poles"], knots=kn, weights=e.get("weights"),
                 closed=bool(cv.closed), a=cv.point(cv.t0), b=cv.point(cv.t1), t=[cv.t0, cv.t1])
    return d


def ancestors(sk: dict) -> dict[str, list[str]]:
    """{id: de quién viene, hasta el primero} de las entidades nacidas al partir otra."""
    par = {e["id"]: e["from"] for e in sk["entities"] if e.get("from")}
    out = {}
    for i in par:
        seen, k = [], par[i]
        while k and k not in seen and k != i:
            seen.append(k)
            k = par.get(k)
        out[i] = seen
    return out


def sketch_step(f: dict, values: dict) -> dict:
    """El croquis resuelto y sus contornos. `ValueError` con lo que no cuadra (y `.where`, el punto, si se sabe)."""
    sk = f["sketch"]
    bad = SK.problems(sk)
    if bad:
        raise ValueError("El croquis tiene un problema: " + "; ".join(bad[:3]))
    sk, rep = SO.solve(sk, values)
    if not rep.ok:
        raise ValueError(rep.message)
    bad = SK.problems(sk)
    if bad:
        raise ValueError("El croquis tiene un problema: " + "; ".join(bad[:3]))
    k = SK.tol.UNITS[sk["units"]] if sk["units"] != "mm" else 1.0
    if k != 1.0:
        raise ValueError(f"El croquis está en «{sk['units']}»: pásalo antes a mm")
    pr = PR.profiles(sk)
    used = SK.used_points(sk)
    pts = [{"id": e["id"], "p": e["p"]} for e in sk["entities"]
           if e["type"] == "point" and e["id"] not in used and not e.get("construction")]
    circles = [{"id": e["id"], "p": SK.xy(sk, e["c"])} for e in sk["entities"]
               if e["type"] == "circle" and not e.get("construction")]
    return {"loops": [[_edge(sk, i, rev) for i, rev in lp.oriented(True)] for lp in pr.loops],
            "regions": [{"outer": r.outer, "holes": r.holes, "area": PR.region_area(pr, r)} for r in pr.regions],
            "issues": [{"kind": i.kind, "p": i.p, "message": i.message} for i in pr.issues],
            "centers": pts + circles, "from": ancestors(sk), "solved": sk}


def slot_loop(sk: dict, eid: str, width: float) -> list[dict]:
    """El contorno de una ranura a lo largo de una línea o un arco. Sus lados: `l` y `r` a cada mano, `a` y `b` las puntas."""
    e, h = SK.get(sk, eid), width / 2
    if e["type"] == "line":
        a, b = SK.xy(sk, e["a"]), SK.xy(sk, e["b"])
        m = math.dist(a, b)
        n = (-(b[1] - a[1]) / m * h, (b[0] - a[0]) / m * h)
        ar, al, br, bl = [(p[0] + k * n[0], p[1] + k * n[1]) for p in (a, b) for k in (-1, 1)]
        return [{"id": f"{eid}.r", "fwd": True, "kind": "line", "a": ar, "b": br},
                {"id": f"{eid}.b", "fwd": True, "kind": "circle", "c": b, "r": h, "a": br, "b": bl},
                {"id": f"{eid}.l", "fwd": True, "kind": "line", "a": bl, "b": al},
                {"id": f"{eid}.a", "fwd": True, "kind": "circle", "c": a, "r": h, "a": al, "b": ar}]
    if e["type"] != "arc":
        raise ValueError("Una ranura sigue una línea o un arco")
    c, p, q, out, inn, first, last = SK.xy(sk, e["c"]), SK.xy(sk, e["s"]), SK.xy(sk, e["e"]), "r", "l", "a", "b"
    if not e.get("ccw", True):
        p, q, out, inn, first, last = q, p, inn, out, last, first
    R = GE.curve(sk, e).r
    if h >= R - 1e-9:
        raise ValueError(f"La ranura es demasiado ancha para un arco de radio {f'{R:g}'.replace('.', ',')} mm")
    sweep = (math.atan2(q[1] - c[1], q[0] - c[0]) - math.atan2(p[1] - c[1], p[0] - c[0])) % (2 * math.pi)
    if sweep > math.pi and 2 * R * math.sin(sweep / 2) <= width + 1e-9:
        raise ValueError("La ranura se junta consigo misma")
    po, pi, qo, qi = [(c[0] + (z[0] - c[0]) * k / R, c[1] + (z[1] - c[1]) * k / R) for z in (p, q) for k in (R + h, R - h)]
    return [{"id": f"{eid}.{out}", "fwd": True, "kind": "circle", "c": c, "r": R + h, "a": po, "b": qo},
            {"id": f"{eid}.{last}", "fwd": True, "kind": "circle", "c": q, "r": h, "a": qo, "b": qi},
            {"id": f"{eid}.{inn}", "fwd": False, "kind": "circle", "c": c, "r": R - h, "a": pi, "b": qi},
            {"id": f"{eid}.{first}", "fwd": True, "kind": "circle", "c": p, "r": h, "a": pi, "b": po}]


class _Lost(ValueError):
    code = "lost"


def _count(v, vals: dict, what: str = "El número de copias") -> int:
    n = PA.number(v, vals)
    if abs(n - round(n)) > 1e-9 or n < 1:
        raise ValueError(f"{what} tiene que ser un número entero")
    if n > MAX_COPIES:
        raise ValueError(f"Como mucho {MAX_COPIES} copias")
    return round(n)


def _positive(v, vals: dict, what: str) -> float:
    n = PA.number(v, vals)
    if n <= 0:
        raise ValueError(f"{what} tiene que ser mayor que cero")
    return n


def _axis(d):
    if d not in ("X", "Y", "Z") and not (isinstance(d, dict) and ("edge" in d or "face" in d or "helper" in d)):
        raise ValueError("Falta el eje o la dirección")
    return d


def _more(s: dict, f: dict, vals: dict, solved: dict, kinds: dict, failed: set) -> None:
    """Lo que necesita el motor de una revolución, ranura, chaflán, vaciado, patrón o simetría."""
    t = s["type"]
    if t == "combine":
        s.update(op=f.get("op"), target=f.get("target"), tools=list(f.get("tools") or []), keep=bool(f.get("keep")), pieces=bool(f.get("pieces")))
        if s["op"] not in COMBINE:
            raise ValueError(f"No conozco «{s['op']}»")
        if not s["target"]:
            raise ValueError("Falta elegir la pieza")
        if not s["tools"]:
            raise ValueError("Falta elegir la herramienta")
        if s["target"] in s["tools"] or len(set(s["tools"])) < len(s["tools"]):
            raise ValueError("La pieza y la herramienta son el mismo cuerpo")
        for k, who in ((s["target"], "La pieza"), *((k, "La herramienta") for k in s["tools"])):
            if k not in kinds:
                raise _Lost(f"{who} ya no existe")
            if k in failed:
                raise ValueError(f"{who} tiene un fallo")
        return
    if t in ("move", "rotate"):
        if s.get("body") and s["body"] not in kinds:
            raise _Lost("El cuerpo que se mueve ya no existe")
        if s.get("body") in failed:
            raise ValueError("El cuerpo que se mueve tiene un fallo")
        s["m"] = PL.matrix(f, vals)
        return
    if t == "revolve":
        sk, ax = solved[f["sketch"]]["solved"], f.get("axis")
        s["op"], s["pick"] = f.get("op", "new"), f.get("pick")
        if s["op"] not in OPS:
            raise ValueError(f"No conozco «{s['op']}»")
        if isinstance(ax, dict) and "helper" in ax:
            s["axis"] = ax
        elif ax in ("X", "Y"):
            s["axis"] = [(0.0, 0.0), (1.0, 0.0) if ax == "X" else (0.0, 1.0)]
        else:
            e = next((e for e in sk["entities"] if e["id"] == ax), None)
            if e is None:
                raise _Lost("La línea del eje ya no existe")
            if e["type"] != "line":
                raise ValueError("El eje tiene que ser una línea del croquis")
            s["axis"] = [SK.xy(sk, e["a"]), SK.xy(sk, e["b"])]
        s["angle"] = PA.number(360 if f.get("angle") is None else f["angle"], vals)
        if not 1e-6 <= abs(s["angle"]) <= 360 + 1e-9:
            raise ValueError("El ángulo de giro va de más de 0 a 360 grados")
        if f.get("wide") is not None:                          # de una vuelta redonda, una oval: tantas veces más ancha hacia los lados del croquis
            s["wide"] = PA.number(f["wide"], vals)
            if not 0.1 <= s["wide"] <= 10 or abs(s["angle"]) < 360 - 1e-9:
                raise ValueError("Una vuelta oval es entera y va de 0,1 a 10 veces el ancho")
    elif t == "slot":
        sk = solved[f["sketch"]]["solved"]
        have = {e["id"] for e in sk["entities"]}
        ids = f.get("lines") or [e["id"] for e in sk["entities"] if e["type"] in ("line", "arc") and not e.get("construction")]
        if any(i not in have for i in ids):
            raise _Lost("La línea de la ranura ya no existe")
        if not ids:
            raise ValueError("El croquis no tiene líneas para la ranura")
        w = _positive(f["width"], vals, "El ancho de la ranura")
        s["depth"] = None if f.get("depth") is None else _positive(f["depth"], vals, "La profundidad")
        s["loops"] = [slot_loop(sk, i, w) for i in ids]
    elif t == "chamfer":
        s["distance"], s["edges"] = _positive(f["distance"], vals, "El chaflán"), f.get("edges") or []
        if not s["edges"]:
            raise ValueError("No hay aristas elegidas")
    elif t == "flange":
        s["length"], s["radius"] = _positive(f["length"], vals, "El largo de la pestaña"), _positive(f["radius"], vals, "El radio interior")
        s["angle"] = PA.number(90 if f.get("angle") is None else f["angle"], vals)
        if not 0 < s["angle"] < 180:
            raise ValueError("El ángulo de la pestaña tiene que ser de más de 0° y menos de 180°")
        s["gaps"] = [PA.number(f.get(k) or 0, vals) for k in ("from", "to")]
        if min(s["gaps"]) < 0:
            raise ValueError("La separación de la esquina no puede ser negativa")
        s["edges"] = f.get("edges") or []
        if not s["edges"]:
            raise ValueError("No hay aristas elegidas")
    elif t == "thread":
        from . import bolt
        s.update(bolt.resolve(f, vals))
        solved[f["id"]] = {"thread": f}
    elif t == "cap":
        from . import bolt
        if kinds.get(f.get("to")) != "thread":
            raise _Lost("La rosca de esta tapa ya no está")
        if f["to"] in failed:
            raise ValueError("Su rosca tiene un fallo")
        s.update(bolt.resolve_cap(f, vals, solved[f["to"]]["thread"]))
    elif t in ("bend", "fold"):
        from . import sheet as SH
        src = f.get("sketch")
        if kinds.get(src) != "sketch":
            raise ValueError("No encuentro su croquis")
        if src in failed:
            raise ValueError("Su croquis tiene un fallo")
        s["sketch"], s["radius"], sk = src, _positive(f["radius"], vals, "El radio interior"), solved[src]["solved"]
        if t == "fold":
            s["op"], s["length"], th = f.get("op", "new"), PA.number(f["length"], vals), _positive(f["thickness"], vals, "El espesor de la chapa")
            if s["op"] not in OPS:
                raise ValueError(f"No conozco «{s['op']}»")
            if s["length"] <= 0:
                raise ValueError("El ancho de la chapa tiene que ser mayor que cero")
            s["both"], s["back"], way = bool(f.get("both")), bool(f.get("back")), SH.chain(sk, f.get("lines"))
            s["loop"] = SH.fold_loop([(k, b, a) for k, a, b in reversed(way)] if f.get("other") else way, th, s["radius"])
            return
        s["angle"], s["start"] = PA.number(90 if f.get("angle") is None else f["angle"], vals) * (-1 if f.get("down") else 1), bool(f.get("start"))
        s["k"] = PA.number(SH.K if f.get("k") is None else f["k"], vals)
        if not 0 < abs(s["angle"]) < 180:
            raise ValueError("Una chapa se dobla más de 0° y menos de 180°")
        if not 0 < s["k"] <= SH.K_MAX:
            raise ValueError("El factor K tiene que ser más de 0 y como mucho 0,5")
        have = {e["id"]: e for e in sk["entities"]}
        ids = f.get("lines") or [k for k, e in have.items() if e["type"] == "line" and not e.get("construction")]
        if any(k not in have for k in ids):
            raise _Lost("La línea por donde se dobla ya no existe")
        if not ids or any(have[k]["type"] != "line" for k in ids):
            raise ValueError("Una chapa se dobla por una línea recta")
        s["lines"] = [{"id": k, "a": SK.xy(sk, have[k]["a"]), "b": SK.xy(sk, have[k]["b"])} for k in ids]
        s["flip"] = [k for k in f.get("flip") or [] if k in ids]
    elif t == "fix":
        s["steps"] = f.get("steps") or []
        if not s["steps"]:
            raise ValueError("El arreglo no dice qué cambia")
    elif t == "gems":
        from . import gems
        s.update(gems.resolve(f, vals))
    elif t == "stick":
        from . import stick
        s.update(stick.resolve(f, vals))
    elif t == "relief":
        from . import relief
        s.update(relief.resolve(f, vals))
    elif t in ("tube", "sweep"):
        from . import sweep, tube
        src = f.get("sketch")
        s["op"] = f.get("op", "new")
        if s["op"] not in OPS:
            raise ValueError(f"No conozco «{s['op']}»")
        if src:
            if kinds.get(src) != "sketch":
                raise ValueError("No encuentro su croquis")
            if src in failed:
                raise ValueError("Su croquis tiene un fallo")
            s["sketch"] = src
        if f.get("helix"):
            s["plane"], s["offset"], src = f.get("plane", "XY"), PA.number(f.get("offset") or 0, vals), None
            s.pop("sketch", None)
            if not isinstance(s["plane"], dict) and s["plane"] not in PLANES:
                raise ValueError(f"No conozco el plano «{s['plane']}»")
        if t == "sweep":
            pf = f.get("profile") or {}
            if kinds.get(pf.get("sketch")) != "sketch":
                raise ValueError("No encuentro la forma del barrido")
            if pf["sketch"] in failed:
                raise ValueError("La forma del barrido tiene un fallo")
            if pf["sketch"] == src:
                raise ValueError("La forma y el recorrido van en croquis distintos")
            s["profile"] = {"sketch": pf["sketch"], "pick": pf.get("pick")}
        s.update((tube if t == "tube" else sweep).resolve(f, vals, solved[src]["solved"] if src else None))
    elif t == "free":
        from . import subd
        s.update(subd.resolve(f, vals))
    elif t == "loft":
        s["op"], s["ruled"] = f.get("op", "new"), bool(f.get("ruled"))
        if s["op"] not in OPS:
            raise ValueError(f"No conozco «{s['op']}»")
        s["sections"] = [{"sketch": x.get("sketch"), "pick": x.get("pick"), **({"turn": PA.number(x["turn"], vals)} if x.get("turn") else {})} for x in f.get("sections") or []]
        if any(not abs(x.get("turn", 0)) <= 360 for x in s["sections"]):
            raise ValueError("Un perfil se corre, como mucho, una vuelta")
        if len(s["sections"]) < 2:
            raise ValueError("Hacen falta al menos dos perfiles")
        for n, x in enumerate(s["sections"], 1):
            if kinds.get(x["sketch"]) != "sketch":
                raise ValueError(f"No encuentro el perfil {n}")
            if x["sketch"] in failed:
                raise ValueError(f"El perfil {n} tiene un fallo")
        if len({json.dumps({**x, "turn": 0}, sort_keys=True) for x in s["sections"]}) < len(s["sections"]):
            raise ValueError("Un perfil está puesto dos veces")
    elif t == "split":
        s["plane"], s["offset"], s["keep"], s["pieces"] = f.get("plane", "XY"), PA.number(f.get("offset") or 0, vals), f.get("keep", "both"), bool(f.get("pieces"))
        if not isinstance(s["plane"], dict) and s["plane"] not in PLANES:
            raise ValueError(f"No conozco el plano «{s['plane']}»")
        if s["keep"] not in ("both", "front", "back"):
            raise ValueError("No se entiende qué lado se queda")
        from . import pegs
        s["pegs"] = pegs.resolve(f.get("pegs"), vals)
    elif t == "gear":
        from . import gears
        s["op"], mate = f.get("op", "new"), None
        if s["op"] not in OPS:
            raise ValueError(f"No conozco «{s['op']}»")
        if f.get("mate"):
            mate = solved.get(f["mate"])
            if kinds.get(f["mate"]) != "gear" or mate is None:
                raise ValueError("No encuentro el engranaje con el que hace pareja, o tiene un fallo")
        s.update(gears.resolve(f, vals, mate))
        solved[f["id"]] = s
    elif t == "fit":
        s["body"], s["to"], s["dir"] = f["body"], f["to"], f.get("dir")
        if s["body"] == s["to"]:
            raise ValueError("Un ajuste es entre dos piezas distintas")
        s["gap"], s["lead"], s["angle"] = (PA.number(f.get(k) or v, vals) for k, v in (("gap", 0), ("lead", 0), ("angle", 2)))
        if s["gap"] < 0 or s["lead"] < 0:
            raise ValueError("La holgura y la entrada no pueden ser negativas")
        if not s["gap"] and not s["lead"]:
            raise ValueError("Pon una holgura, una entrada o las dos")
        if not 0 < s["angle"] < 60:
            raise ValueError("La entrada va de 0 a 60 grados")
    elif t == "helper":
        from . import helpers
        s.update(helpers.resolve(f, vals))
    elif t == "draft":
        s["plane"], s["offset"], s["flip"] = f.get("plane", "XY"), PA.number(f.get("offset") or 0, vals), bool(f.get("flip"))
        s["angle"], s["faces"] = PA.number(f["angle"], vals), f.get("faces") or []
        if not isinstance(s["plane"], dict) and s["plane"] not in PLANES:
            raise ValueError(f"No conozco el plano «{s['plane']}»")
        if not 1e-3 <= abs(s["angle"]) <= 60:
            raise ValueError("Una cara se inclina más de 0° y hasta 60°")
        if not s["faces"]:
            raise ValueError("Falta elegir qué caras se inclinan")
    elif t == "scale":
        k, z = f.get("factor"), f.get("size")
        if (k in (None, "")) == (not z):
            raise ValueError("Di cuántas veces más grande o cuánto tiene que medir")
        s["factor"] = None if z else [PA.number(x, vals) for x in (k if isinstance(k, (list, tuple)) else [k] * 3)]
        s["size"] = [None if x in (None, "") else _positive(x, vals, "Lo que tiene que medir") for x in z] if z else None
        s["even"], s["about"] = bool(f.get("even")), f.get("about") or "center"
        if len(s["factor"] or s["size"]) != 3 or s["size"] and all(x is None for x in s["size"]):
            raise ValueError("Faltan las medidas en X, Y y Z")
        if s["even"] and s["size"] and sum(x is not None for x in s["size"]) > 1:
            raise ValueError("En proporción, basta con una medida")
        if any(not x > 0 for x in s["factor"] or ()):
            raise ValueError("La escala tiene que ser mayor que cero")
        if s["about"] not in ("center", "base"):
            s["about"] = [PA.number(x, vals) for x in s["about"]]
    elif t == "shell":
        s["thickness"], s["open"] = _positive(f["thickness"], vals, "El grosor de la pared"), f.get("open") or []
    else:
        s["of"] = f.get("of") or []
        for k in s["of"] if s["of"] != "body" else ():
            if k not in kinds:
                raise _Lost("La operación que repite ya no existe")
            if kinds[k] not in REPEATS:
                raise ValueError(f"{NAMES.get(kinds[k], kinds[k])} no se puede repetir: repite antes y hazlo después")
            if k in failed:
                raise ValueError("La operación que repite tiene un fallo")
        if not s["of"]:
            raise ValueError("Falta elegir qué se repite")
        if t == "mirror":
            s["plane"], s["offset"] = f.get("plane", "YZ"), PA.number(f.get("offset") or 0, vals)
            if not isinstance(s["plane"], dict) and s["plane"] not in PLANES:
                raise ValueError(f"No conozco el plano «{s['plane']}»")
            return
        s["count"] = _count(f["count"], vals)
        if t == "circular":
            s["axis"], s["angle"] = _axis(f.get("axis")), PA.number(360 if f.get("angle") is None else f["angle"], vals)
            if not 1e-6 <= abs(s["angle"]) <= 360 + 1e-9:
                raise ValueError("El ángulo va de más de 0 a 360 grados")
            total = s["count"]
        else:
            s["dir"], s["step"] = _axis(f.get("dir")), PA.number(f["step"], vals)
            two = f.get("dir2") is not None
            s["dir2"], s["step2"] = (_axis(f["dir2"]), PA.number(f["step2"], vals)) if two else (None, 0.0)
            s["count2"] = _count(f["count2"], vals) if two else 1
            total = s["count"] * s["count2"]
            if (s["count"] > 1 and abs(s["step"]) < 1e-6) or (s["count2"] > 1 and abs(s["step2"]) < 1e-6):
                raise ValueError("La separación entre copias es cero")
        if total < 2:
            raise ValueError("Hacen falta al menos dos, contando la de partida")
        if total > MAX_COPIES:
            raise ValueError(f"Como mucho {MAX_COPIES} copias")


def values(part: dict, common: dict | None = None) -> dict:
    """Los parámetros en números: los de la pieza y los del documento (`common`); si coinciden, manda el de la pieza."""
    return PA.resolve({**(common or {}), **part["params"]})


def plan(part: dict, upto: str | None = None, common: dict | None = None, files: str | None = None) -> dict:
    """La receta de una pieza con todo en números, lista para `Engine.call("rebuild", …)`. Lo que ya se sabe que falla va en
    `error` de su paso (`files` = carpeta del documento, donde están los cuerpos importados); el motor sigue con las demás operaciones que no dependan de él."""
    steps, err = [], None
    try:
        vals = values(part, common)
    except PA.ParamError as e:
        vals, err = {}, f"Un parámetro no se puede calcular: {e}"
    kinds: dict[str, str] = {}
    solved: dict[str, dict] = {}
    failed: set[str] = set()
    if part.get("weld"):
        from . import weld
        try:
            steps = weld.steps(part["weld"], vals)
        except (ValueError, KeyError) as e:
            steps = [{"id": k, "type": "bar", "error": err or str(e)} for k in weld.bodies(part["weld"])]
        kinds.update((s["id"], s["type"]) for s in steps)
        failed.update(s["id"] for s in steps if "error" in s)
    cuts: set[str] = set()                                     # después de soldar, lo que quita se lo quita a todo el conjunto
    for f in part["features"]:
        s = {"id": f["id"], "type": f.get("type")}
        if f.get("body"):
            s["body"] = f["body"]
        steps.append(s)
        try:
            if err:
                raise ValueError(err)
            if f.get("off"):
                s["off"] = True
            elif s["type"] == "sketch":
                pl = f.get("plane", "XY")
                if not isinstance(pl, dict) and pl not in PLANES:
                    raise ValueError(f"No conozco el plano «{pl}»")
                solved[f["id"]] = sketch_step(f, vals)
                s.update(solved[f["id"]], plane=pl, offset=PA.number(f.get("offset") or 0, vals))
                if f.get("place") is not None:
                    from . import sketch_place
                    at = sketch_place.resolve(f["place"], vals)
                    if at:
                        s["place"] = at
            elif s["type"] in ("extrude", "hole", "revolve", "slot"):
                src = f.get("sketch")
                if kinds.get(src) != "sketch":
                    raise ValueError("No encuentro su croquis")
                if src in failed:
                    raise ValueError("Su croquis tiene un fallo")
                s["sketch"] = src
                if s["type"] == "extrude":
                    s["op"] = f.get("op", "new")
                    if s["op"] not in OPS:
                        raise ValueError(f"No conozco «{s['op']}»")
                    s["through"] = bool(f.get("through")) and s["op"] == "cut"
                    s["distance"] = (-1.0 if f.get("back") else 1.0) if s["through"] else PA.number(f["distance"], vals)
                    s["pick"] = f.get("pick")
                elif s["type"] != "hole":
                    _more(s, f, vals, solved, kinds, failed)
                else:
                    s.update(HO.resolve(f, vals), centers=f.get("centers"))
            elif s["type"] == "fillet":
                s["radius"], s["edges"] = PA.number(f["radius"], vals), f.get("edges") or []
                if s["radius"] <= 0:
                    raise ValueError("El radio del redondeo tiene que ser mayor que cero")
                if not s["edges"]:
                    raise ValueError("No hay aristas elegidas")
            elif s["type"] == "push":
                s["face"], s["distance"] = f["face"], PA.number(f["distance"], vals)
            elif s["type"] == "skim":
                s["face"], s["distance"] = f["face"], _positive(f["distance"], vals, "Lo que se quita")
            elif s["type"] == "import":
                if not re.fullmatch(r"cuerpos/[0-9a-f]{64}\.brep", str(f.get("file"))):       # nunca fuera de su carpeta
                    raise ValueError("El cuerpo importado está mal apuntado")
                if not files:
                    raise _Lost("Falta la carpeta del documento, donde está el cuerpo importado")
                s.update(path=os.path.join(files, *f["file"].split("/")), sha256=f["file"][8:-5], faces=f.get("faces"),
                         ref=bool(f.get("ref")), op=f.get("op", "new"))
                if s["op"] not in OPS:
                    raise ValueError(f"No conozco «{s['op']}»")
            elif s["type"] in TYPES:
                _more(s, f, vals, solved, kinds, failed)
                if s["type"] == "gems" and part.get("gems"):
                    from . import gems
                    s["others"] = gems.standing(part, vals)
                if s["type"] == "stick" and s.get("file"):
                    if not files:
                        raise _Lost("Falta la carpeta del documento, donde está la copia de ese diseño")
                    s["path"] = os.path.join(files, *s.pop("file").split("/"))
            else:
                raise ValueError(f"Esta versión no conoce la operación «{s['type']}»")
        except (ValueError, KeyError, TypeError) as e:
            s["error"] = str(e) if not isinstance(e, KeyError) else f"Falta «{e.args[0]}»"
            if getattr(e, "code", ""):
                s["code"] = e.code
            if getattr(e, "where", None):              # en un croquis, en su plano: el motor lo lleva a su sitio
                s["where"] = e.where
            if getattr(e, "info", None):
                s["info"] = e.info
            failed.add(f["id"])
        if part.get("weld") and not s.get("body") and (s["type"] in ("hole", "slot") or s.get("op") == "cut" or (
                s["type"] in ("linear", "circular", "mirror") and s.get("of") not in (None, "body") and set(s["of"]) <= cuts)):
            s["all"] = True
            cuts.add(f["id"])
        kinds[f["id"]] = s["type"]
        if f["id"] == upto:
            break
    out = {"steps": steps, "values": vals}
    if part.get("paint"):                                      # de qué cara es ahora cada color puesto a mano (no cambia el sólido)
        from . import colors
        out["paint"] = colors.ask(part)
    return out
