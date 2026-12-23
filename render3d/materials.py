"""Biblioteca de materiales de los módulos 3D (sin Qt) y ponerlos en una escena.

Los incluidos son datos (`assets/render3d/materiales.json`), con sus texturas calculadas por `render3d.textures`; los tuyos,
`%APPDATA%\\PhootFlow\\render\\materiales\\<id>.json` con sus texturas en `tex\\` por huella, y mandan por id. Borrar uno
tuyo lo aparta a `papelera\\`; si tapaba a uno incluido, vuelve el incluido.

**De qué está hecho** (D-293). La misma biblioteca vale para FORMS, SCULPT y RENDER: una ficha puede llevar `density` (kg/m³) y `yield` (límite elástico,
MPa), cada uno {"value", "source", "url"}: el dato entra con su fuente, y si no se sabe no está. `look` = se ve como otra ficha (su textura y su material,
con lo que cambie `material` encima); `note` = una aclaración. En los tuyos, `base` = de cuál salió y `kind` = su clase. Lo marcado (favoritos y
«Los de mi taller») va en `listas.json`.

En la escena, un material lleva `lib` (de dónde vino) y es de esa escena: cambiarlo no toca la biblioteca ni al revés.
"""
from __future__ import annotations

import copy
import functools
import json
import math
import os
import re
import time
import unicodedata

import flow_store as FS
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import textures as TX

BUILTIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "render3d", "materiales.json")
MINE = "Mis materiales"
FACTS = ("density", "yield")
MARKS = ("fav", "shop")
MAX_DENSITY = 30000.0                                          # kg/m³: el osmio no llega a 23 000
_ID = re.compile(r"^[\w.-]{1,80}$")


def number(text) -> float | None:
    """Una densidad escrita, en kg/m³: «7.850», «7850» o «0,7 g/cm3». None si no se entiende."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        v = float(text)
    else:
        t = re.sub(r"\s+", "", str(text)).lower().replace("³", "3")
        m = re.fullmatch(r"([\d.,]+)(kg/m3|g/cm3|kg/dm3)?", t)
        if not m:
            return None
        n, unit = m.groups()
        if "," in n:
            n = n.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+", n):          # el punto de los miles
            n = n.replace(".", "")
        try:
            v = float(n) * (1000 if unit in ("g/cm3", "kg/dm3") else 1)
        except ValueError:
            return None
    return v if math.isfinite(v) and 0 < v <= MAX_DENSITY else None


def fact(d: dict, key: str) -> dict | None:
    """El dato con su fuente, o None si no vale o no está."""
    x = d.get(key)
    v = number(x.get("value")) if isinstance(x, dict) and isinstance(x.get("value"), (int, float)) else None
    return None if v is None else {"value": v, "source": str(x.get("source") or "")[:300], "url": str(x.get("url") or "")[:400]}


def _norm(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(t).casefold()) if not unicodedata.combining(c))


def _look(d: dict, items: dict) -> dict:
    """La ficha con el aspecto de la que dice `look`."""
    o = items.get(d.get("look"))
    if o is None or o is d:
        return d if isinstance(d.get("material"), dict) else {**d, "material": {}}
    out = {**d, "material": {**o["material"], **(d.get("material") or {})}, "looks": o["name"]}
    for k in ("texture", "maps"):
        if o.get(k) and k not in d:
            out[k] = o[k]
    return out


@functools.lru_cache(1)
def _shipped() -> str:
    with open(BUILTIN, encoding="utf-8") as f:
        items = {m["id"]: m for m in json.load(f)}
    return json.dumps({i: {**_look(m, items), "mine": False} for i, m in items.items()})


@functools.lru_cache(1)
def builtin_densities() -> dict:
    """{nombre: kg/m³} de los incluidos: lo que se sabe sin mirar la biblioteca del usuario."""
    return {m["name"]: d["value"] for m in json.loads(_shipped()).values() if (d := fact(m, "density"))}


class Library:
    def __init__(self, cfg: str):
        self.dir = os.path.join(cfg, "render", "materiales")
        self.blobs = SD.Blobs(self.dir)

    def _builtin(self) -> dict:
        return json.loads(_shipped())

    def _mine(self) -> dict:
        out = {}
        for f in sorted(os.listdir(self.dir)) if os.path.isdir(self.dir) else ():
            if not f.endswith(".json"):
                continue
            try:
                with open(os.path.join(self.dir, f), encoding="utf-8") as h:
                    d = json.load(h)
                if isinstance(d, dict) and isinstance(d.get("material"), dict):
                    i = f[:-5]
                    out[i] = {**d, "id": i, "name": str(d.get("name") or i)[:120], "category": str(d.get("category") or MINE), "mine": True}
            except (OSError, ValueError):
                continue                                           # uno dañado no quita los demás
        return out

    def all(self) -> list[dict]:
        """Las fichas, por categoría: los tuyos primero."""
        items = {**self._builtin(), **self._mine()}
        order = [MINE] + list(dict.fromkeys(m["category"] for m in items.values()))
        for m in items.values():
            m["kind"] = str(m.get("kind") or m["category"])
        return sorted(items.values(), key=lambda m: order.index(m["category"]))

    def get(self, lib_id: str) -> dict:
        mine = self._mine()
        d = mine[lib_id] if lib_id in mine else self._builtin()[lib_id]
        return {**d, "kind": str(d.get("kind") or d["category"])}

    def load(self, lib_id: str) -> tuple[dict, dict]:
        """(material sin mapas, {mapa: textura}) de una ficha."""
        d = self.get(lib_id)
        m = SC.material(**{**d["material"], "name": d["name"], "maps": {}})
        if d.get("texture"):
            side = TX.SIZE[d["texture"]]
            m["tex"] = SC.placement({"map": "real", "size": [side, side]})
            return m, {k: {"name": d["texture"], "mime": "image/png", "data": v, "wrap": "repeat"} for k, v in TX.make(d["texture"]).items()}
        texs = {k: self.blobs.tex(t.get("file"), t.get("mime"), t.get("name", ""), t.get("wrap", "repeat"))
                for k, t in (d.get("maps") or {}).items() if k in SC.MAPS and isinstance(t, dict)}
        return m, {k: t for k, t in texs.items() if t}

    # --- de qué está hecho
    def named(self, name: str) -> dict | None:
        """La ficha con ese nombre: la tuya antes que la incluida."""
        return next((m for m in self.all() if m["name"] == name), None) if name else None

    def densities(self) -> dict[str, float]:
        out = {}
        for m in self.all():
            if m["name"] not in out:
                out[m["name"]] = (fact(m, "density") or {}).get("value")
        return {k: v for k, v in out.items() if v}

    def search(self, text: str = "", group: str = "") -> list[dict]:
        """Por palabras (nombre, clase, fuente) y grupo: «», «fav», «shop», «mine» o una clase."""
        words, marks = _norm(text).split(), self.marks()
        out = []
        for m in self.all():
            if group in MARKS and m["id"] not in marks[group] or group == "mine" and not m["mine"] or group not in ("", "mine", *MARKS) and m["kind"] != group:
                continue
            hay = _norm(" ".join([m["name"], m["kind"], m.get("looks") or "", m.get("note") or "", *((fact(m, k) or {}).get("source", "") for k in FACTS)]))
            if all(w in hay for w in words):
                out.append(m)
        return out

    def marks(self) -> dict[str, list[str]]:
        try:
            with open(os.path.join(self.dir, "listas.json"), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        return {k: [x for x in d.get(k) or [] if isinstance(x, str)] if isinstance(d.get(k), list) else [] for k in MARKS}

    def mark(self, lib_id: str, what: str, on: bool) -> None:
        d = self.marks()
        d[what] = [x for x in d[what] if x != lib_id] + ([lib_id] if on else [])
        os.makedirs(self.dir, exist_ok=True)
        FS._write_json(os.path.join(self.dir, "listas.json"), d, compact=False)

    def _free(self, name: str, but: str = "") -> str:
        name = " ".join(str(name).split())[:120]
        if not name:
            raise ValueError("Escribe el nombre del material")
        if any(m["name"].casefold() == name.casefold() and m["id"] != but for m in self.all()):
            raise ValueError(f"Ya hay un material que se llama «{name}»")
        return name

    def make(self, base: str, name: str, density=None, source: str = "") -> str:
        """Uno tuyo a partir de otro: se ve igual y cambias lo que quieras. Sin `density`, la del otro con su fuente. Devuelve su id."""
        b = self.get(base)
        d = {"name": self._free(name), "category": MINE, "kind": str(b.get("kind") or b["category"]), "base": base, "base_name": b["name"],
             "material": {k: v for k, v in b["material"].items() if k != "maps"}, "maps": b.get("maps") or {}}
        d.update({k: b[k] for k in ("texture", "looks", "note") if b.get(k)})
        if d["kind"] == MINE:
            d.pop("kind")
        for k in FACTS:
            if fact(b, k):
                d[k] = fact(b, k)
        i = SC.new_id()
        self._put(i, d)
        if density is not None:
            self.set_density(i, density, source)
        return i

    def set_density(self, lib_id: str, value, source: str = "", name: str | None = None) -> None:
        """La densidad de uno tuyo; «» la quita. Sin fuente queda como puesta a mano."""
        if lib_id not in self._mine():
            raise ValueError("Los materiales incluidos no se cambian: haz uno tuyo a partir de él")
        d = {k: v for k, v in self._mine()[lib_id].items() if k not in ("id", "mine")}
        if name is not None:
            d["name"] = self._free(name, lib_id)
        if value in ("", None):
            d.pop("density", None)
        else:
            v = number(value)
            if v is None:
                raise ValueError("La densidad es un número mayor que cero, en kg/m³")
            old = fact(d, "density")
            if not (old and old["value"] == v and source.strip() in ("", old["source"])):
                d["density"] = {"value": v, "source": source.strip()[:300] or "Puesta a mano", "url": ""}
        self._put(lib_id, d)

    def _put(self, lib_id: str, d: dict) -> None:
        os.makedirs(self.dir, exist_ok=True)
        FS._write_json(os.path.join(self.dir, lib_id + ".json"), d, compact=False)

    def scene_of(self, lib_id: str) -> tuple[dict, str]:
        """(escena vacía con ese material, su id): para pintar su muestra."""
        sc = SC.new_scene()
        m, texs = self.load(lib_id)
        m["maps"] = {k: SC.add_texture(sc, t["data"], t["mime"], t["name"], t["wrap"]) for k, t in texs.items()}
        return sc, SC.add_material(sc, m)

    # --- los tuyos
    def save(self, doc: dict, blobs: SD.Blobs, mid: str, name: str = "", lib_id: str | None = None) -> str:
        """Guarda en la biblioteca un material de la escena. Con `lib_id`, sustituye a ese."""
        m = copy.deepcopy(doc["materials"][mid])
        maps = {}
        for k, t in m.pop("maps").items():
            t = doc["textures"].get(t)
            got = blobs.tex(t["file"], t["mime"], t["name"], t["wrap"]) if t else None
            if got:
                maps[k] = {"file": self.blobs.put_tex(got["data"], got["mime"]), "mime": got["mime"], "name": got["name"], "wrap": got["wrap"]}
        for k in ("lib", "edited"):
            m.pop(k, None)
        lib_id = lib_id or SC.new_id()
        if not _ID.match(lib_id):
            raise ValueError("Identificador no válido")
        was = next((x for x in self.all() if x["id"] == lib_id), {})                       # cambia el aspecto, no de qué está hecho
        self._put(lib_id, {**{k: was[k] for k in (*FACTS, "note", "kind", "base", "base_name") if was.get(k)},
                           "name": (name or m["name"])[:120], "category": MINE, "material": m, "maps": maps})
        return lib_id

    def delete(self, lib_id: str) -> None:
        trash = os.path.join(self.dir, "papelera")
        os.makedirs(trash, exist_ok=True)
        os.replace(os.path.join(self.dir, lib_id + ".json"), os.path.join(trash, f"{lib_id}-{time.strftime('%Y%m%d-%H%M%S')}.json"))


# ------------------------------------------------------------------ en la escena
def put(doc: dict, blobs: SD.Blobs, lib: Library, lib_id: str) -> str:
    """El material de la biblioteca en la escena; si ya está y nadie lo ha cambiado, el mismo."""
    for mid, m in doc["materials"].items():
        if m.get("lib") == lib_id and not m.get("edited"):
            return mid
    m, texs = lib.load(lib_id)
    for k, t in texs.items():
        sha = blobs.put_tex(t["data"], t["mime"])
        tid = next((i for i, o in doc["textures"].items() if (o["file"], o["wrap"]) == (sha, t["wrap"])), None)
        if tid is None:
            tid = SC.new_id()
            doc["textures"][tid] = {"name": t["name"], "mime": t["mime"], "wrap": t["wrap"], "file": sha}
        m["maps"][k] = tid
    m["lib"] = lib_id
    mid = SC.new_id()
    doc["materials"][mid] = m
    return mid


def assign(doc: dict, nodes, mid: str, prim: int | None = None) -> None:
    """Pone un material a unos objetos con lo que llevan dentro, o solo a una de sus partes (`prim`). Si otro objeto usa la
    misma malla, no cambia."""
    ids = SD.children(doc, nodes)
    for n in doc["nodes"]:
        if n["id"] not in ids or not n["mesh"]:
            continue
        if any(o["mesh"] == n["mesh"] and o["id"] not in ids for o in doc["nodes"]):
            new = SC.new_id()
            doc["meshes"][new] = copy.deepcopy(doc["meshes"][n["mesh"]])
            n["mesh"] = new
        for i, p in enumerate(doc["meshes"][n["mesh"]]["prims"]):
            if prim is None or i == prim:
                p.update(mat=mid, own=True)


def edit(doc: dict, mid: str, **kw) -> None:
    """Cambia un material de la escena, siempre dentro de sus límites. `tex` admite solo lo que cambia."""
    m = doc["materials"][mid]
    if "tex" in kw:
        kw["tex"] = {**m["tex"], **kw["tex"]}
    doc["materials"][mid] = SC.material(**{**m, **kw, "edited": True})


def set_map(doc: dict, blobs: SD.Blobs, mid: str, slot: str, data: bytes | None, mime: str = "image/png", name: str = "") -> None:
    """Pone o quita (`data=None`) la imagen de un mapa."""
    maps = {k: t for k, t in doc["materials"][mid]["maps"].items() if k != slot}
    if data is not None:
        if slot not in SC.MAPS or mime not in SD.MIMES:
            raise ValueError("Esa imagen no se puede usar como textura")
        maps[slot] = SC.new_id()
        doc["textures"][maps[slot]] = {"name": name[:200], "mime": mime, "wrap": "repeat", "file": blobs.put_tex(data, mime)}
    edit(doc, mid, maps=maps)


def of(doc: dict, nid: str, prim: int = 0) -> str | None:
    """El material de una parte de un objeto: el cuentagotas."""
    n = SC.node(doc, nid)
    ps = doc["meshes"][n["mesh"]]["prims"] if n and n["mesh"] else []
    return ps[prim]["mat"] if prim < len(ps) else None
