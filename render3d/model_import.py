"""Importar modelos de malla en una escena (sin Qt): GLB y OBJ con su `.mtl`. §6.13 del documento 3D, D-205.

    info = probe(ruta)                       # qué trae, cuánto mide y si hay que preguntar las unidades
    mid, avisos = add_model(doc, blobs, ruta, units="mm", up="Y", linked=True)
    state(doc, mid)                          # ok | modified | missing | copied
    update(doc, blobs, mid)                  # vuelve a leer el original; nunca solo

- **Unidades:** GLB viene en metros por norma. OBJ no las dice: `probe` propone una (`suggest_units`) y quien llama
  pregunta; `add_model` sin `units` en un formato que no las trae es un error, no una suposición.
- **Ejes:** `up="Z"` gira lo que viene con Z arriba. Unidades y ejes van en la matriz del grupo del modelo.
- **Enlazado o copiado:** los dos guardan la geometría en el proyecto (se abre aunque falte el original); enlazado
  además avisa si el original cambia. Al actualizar, cada objeto que siga existiendo con su nombre conserva su id, si se
  ocultó, dónde se puso (`moved`) y el material que se le cambió aquí (`edited` en el material, `own` en la primitiva).
- **No confiable:** tope de tamaño y de triángulos; un OBJ solo lee el `.mtl` y las imágenes de su propia carpeta;
  ninguna ruta sale de ella, nada se descarga.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np

from render3d import glb as GLB
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import scene_glb as SG

ImportError3D = GLB.GlbError
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}
UNIT_NAMES = {"mm": "milímetros", "cm": "centímetros", "m": "metros", "in": "pulgadas", "ft": "pies"}
EXTS = (".glb", ".obj")
UP_Z = np.array([[1.0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]])      # Z arriba → Y arriba
MAX_TRIS = 20_000_000
MAX_TEX = 256 << 20
_IMG = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
_MAGIC = {"image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8", "image/webp": b"RIFF"}


# ------------------------------------------------------------------ OBJ
def _beside(folder: str, name: str) -> str | None:
    """Un archivo nombrado dentro de otro, solo si está en su carpeta o más adentro."""
    name = name.strip().strip('"').replace("\\", "/")
    if not name or name.startswith("/") or ":" in name or "\0" in name:
        return None
    base = os.path.realpath(folder)
    path = os.path.realpath(os.path.join(base, name))
    try:
        inside = os.path.commonpath([base, path]) == base
    except ValueError:
        return None
    return path if inside and os.path.isfile(path) else None


def _floats(p, n: int) -> list[float] | None:
    try:
        v = [float(x) for x in (p or [])[:n]]
    except ValueError:
        return None
    return v if len(v) == n and np.isfinite(v).all() else None


def _hexa(c) -> str | None:                                       # los exportadores escriben el color como se ve (sRGB)
    return "#%02X%02X%02X" % tuple(round(min(1.0, max(0.0, x)) * 255) for x in c) if c else None


def _map_file(v: list[str]) -> str:
    """El archivo de una línea `map_…`, sin sus opciones (`-s 2 2 1`, `-bm 0.5`, `-clamp on`)."""
    i = 0
    while i < len(v) and v[i].startswith("-"):
        i += 1
        while i < len(v) - 1 and (_floats([v[i]], 1) or v[i] in ("on", "off")):
            i += 1
    return " ".join(v[i:])


def _read_mtl(path: str, sc: dict, skipped: list) -> dict:
    """{nombre: id de material}. De Phong a PBR: aproximado, salvo que el .mtl traiga `Pr` y `Pm`."""
    out, cur, raw, texs = {}, None, {}, {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f.read(8 << 20).splitlines():
            p = line.split()
            if not p or p[0].startswith("#"):
                continue
            if p[0] == "newmtl":
                cur = raw.setdefault(" ".join(p[1:]) or "Material", {})
            elif cur is not None:
                cur[p[0].lower()] = p[1:]

    def tex(v: list[str], name: str) -> str | None:
        file = _map_file(v)
        short = file.replace("\\", "/").rsplit("/", 1)[-1]
        full = _beside(os.path.dirname(path), file)
        if full is None:
            skipped.append(f"{name}: falta la textura «{short}»")
            return None
        if full not in texs:
            mime, data = _IMG.get(os.path.splitext(full)[1].lower()), b""
            if mime and os.path.getsize(full) <= MAX_TEX:
                with open(full, "rb") as f:
                    data = f.read()
            if not mime or not data.startswith(_MAGIC[mime]):
                skipped.append(f"{name}: la textura «{short}» no se puede leer")
                return None
            texs[full] = SC.add_texture(sc, data, mime, short)
        return texs[full]

    for name, m in raw.items():
        def num(k, d):
            v = _floats(m.get(k), 1)
            return v[0] if v else d
        maps = {slot: tex(m[key], name) for key, slot in (("map_kd", "base"), ("norm", "normal"), ("map_ke", "emissive"))
                if m.get(key)}
        maps = {k: t for k, t in maps.items() if t}
        if m.get("map_bump") or m.get("bump"):
            skipped.append(f"{name}: relieve en escala de grises")
        kd = _floats(m.get("kd"), 3)
        if "base" in maps and not any(kd or [0]):                  # con textura, un Kd negro la apagaría
            kd = [1.0, 1.0, 1.0]
        shiny = max(num("ns", 10.0), 0.0)
        out[name] = SC.add_material(sc, SC.material(
            name=name[:120], color=_hexa(kd) or "#C8C8C8", opacity=num("d", 1.0 - num("tr", 0.0)), metallic=num("pm", 0.0),
            roughness=num("pr", (2.0 / (2.0 + shiny)) ** 0.5), ior=num("ni", 1.5), emissive=_hexa(_floats(m.get("ke"), 3)) or "#000000",
            maps=maps))
    return out


def load_obj(path: str) -> tuple[dict, list[str]]:
    """(escena, lo que no se ha podido leer), en las unidades del archivo."""
    if os.path.getsize(path) > GLB.MAX_BYTES:
        raise ImportError3D("archivo demasiado grande")
    sc, skipped, mats = SC.new_scene(), [], {}
    v, vt, vn = [], [], []
    parts: dict[tuple, list] = {}                                 # (objeto, material) → esquinas de sus triángulos
    obj, mat, bad, count, pend = "Objeto", None, 0, 0, ""

    def index(tok: str, n: int) -> int:                           # empiezan en 1; en negativo, desde el último
        k = int(tok)
        k = k - 1 if k > 0 else n + k
        if k < 0:
            raise ValueError
        return k

    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = pend + line.rstrip("\r\n")
            pend = ""
            if line.endswith("\\") and len(line) < 1 << 20:
                pend = line[:-1] + " "
                continue
            p = line.split()
            if not p:
                continue
            k = p[0]
            if k == "v":
                v.append(_floats(p[1:], 3) or [np.nan] * 3)
            elif k == "vt":
                vt.append(_floats(p[1:], 2) or [0.0, 0.0])
            elif k == "vn":
                vn.append(_floats(p[1:], 3) or [0.0, 0.0, 0.0])
            elif k == "f":
                try:
                    cs = []
                    for tok in p[1:]:
                        a, b, c = (tok.split("/") + ["", ""])[:3]
                        cs.append((index(a, len(v)), index(b, len(vt)) if b else -1, index(c, len(vn)) if c else -1))
                    if len(cs) < 3:
                        raise ValueError
                except ValueError:
                    bad += 1
                    continue
                out = parts.setdefault((obj, mat), [])
                for j in range(1, len(cs) - 1):
                    out += (cs[0], cs[j], cs[j + 1])
                count += len(cs) - 2
                if count > MAX_TRIS:
                    raise ImportError3D("tiene demasiados triángulos")
            elif k in ("o", "g"):
                obj = " ".join(p[1:]) or "Objeto"
            elif k == "usemtl":
                mat = " ".join(p[1:]) or None
            elif k == "mtllib" and len(p) > 1:
                name = line.split(None, 1)[1]
                lib = _beside(os.path.dirname(os.path.abspath(path)), name)
                if lib is None:
                    skipped.append("falta el archivo de materiales «" + name.replace("\\", "/").rsplit("/", 1)[-1] + "»")
                else:
                    mats.update(_read_mtl(lib, sc, skipped))
    V, T, N = (np.array(a, float).reshape(-1, n) for a, n in ((v, 3), (vt, 2), (vn, 3)))
    good = np.isfinite(V).all(axis=1)
    prims: dict[str, list] = {}
    for (name, m), corners in parts.items():
        c = np.array(corners, np.int64).reshape(-1, 3, 3)
        ok = ((c[..., 0] < len(V)) & (c[..., 1] < len(T)) & (c[..., 2] < len(N))).all(axis=1)
        ok[ok] = good[c[ok][..., 0]].all(axis=1)
        bad += int((~ok).sum())
        c = c[ok].reshape(-1, 3)
        if not len(c):
            continue
        u, inv = np.unique(c, axis=0, return_inverse=True)
        nrm = N[u[:, 2]] if (u[:, 2] >= 0).all() and np.linalg.norm(N[u[:, 2]], axis=1).min() > 1e-9 else None
        uv, has = np.zeros((len(u), 2)), u[:, 1] >= 0
        uv[has] = T[u[has, 1]] * [1, -1] + [0, 1]                 # en OBJ la imagen empieza abajo
        prims.setdefault(name, []).append(SC.prim(V[u[:, 0]], inv.reshape(-1, 3), nrm, uv, mats.get(m)))
    if bad:
        skipped.append(f"{bad} caras no válidas")
    if not prims:
        raise ImportError3D("el archivo no tiene ninguna malla que se pueda leer")
    for name, ps in prims.items():
        SC.add_object(sc, ps, name[:200])
    return sc, skipped


# ------------------------------------------------------------------ leer cualquiera
def read(path: str) -> tuple[dict, list[str], bool]:
    """(escena, lo que no se ha podido leer, ¿está ya en mm?)."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXTS:
        raise ImportError3D(f"los archivos {ext or 'sin extensión'} no se pueden importar")
    try:
        return (*SG.load(path), True) if ext == ".glb" else (*load_obj(path), False)
    except OSError as e:
        raise ImportError3D(f"no se puede abrir ({e.strerror or e})") from None
    except MemoryError:
        raise ImportError3D("no cabe en la memoria") from None


def suggest_units(size: float) -> str:
    """Una propuesta por el lado mayor, en unidades del archivo. Es para preguntar, no para aplicarla sola."""
    return "mm" if size >= 20 else "cm" if size >= 3 else "m" if size > 0 else "mm"


def probe(path: str) -> dict:
    """Qué trae el archivo sin meterlo en ningún sitio. `size` = la caja en las unidades del archivo, o en mm si las
    dice (`ask_units` False)."""
    sc, skipped, in_mm = read(path)
    lo, hi = SC.bbox(sc) or (np.zeros(3), np.zeros(3))
    size = (hi - lo).tolist()
    return {"name": os.path.splitext(os.path.basename(path))[0], "objects": sum(1 for n in sc["nodes"] if n["mesh"]),
            "tris": sum(len(p["tri"]) for me in sc["meshes"].values() for p in me["prims"]), "materials": len(sc["materials"]),
            "size": size, "ask_units": not in_mm, "suggest": None if in_mm else suggest_units(max(size)), "skipped": skipped}


def size_mm(info: dict, units: str | None) -> list[float]:
    """Lo que mediría con esas unidades: para enseñarlo al preguntar."""
    k = UNITS[units] if info["ask_units"] else 1.0
    return [v * k for v in info["size"]]


def file_sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ en el documento
def _paths(nodes: list[dict]) -> dict:
    """{id: «grupo/pieza#n»}: lo que identifica a un objeto entre dos lecturas del mismo archivo."""
    by, out, seen = {n["id"]: n for n in nodes}, {}, {}
    for n in nodes:
        names, cur = [], n
        while cur is not None and len(names) < 200:
            names.append(cur["name"])
            cur = by.get(cur.get("parent"))
        key = "/".join(reversed(names))
        seen[key] = seen.get(key, 0) + 1
        out[n["id"]] = f"{key}#{seen[key]}"
    return out


def _insert(doc: dict, blobs: SD.Blobs, sc: dict, mid: str, root: str) -> None:
    for i, p in _paths(sc["nodes"]).items():
        SC.node(sc, i)["src"] = p
    SD.add_scene(doc, sc, blobs, parent=root, model=mid)


def _on_floor(sc: dict, m: np.ndarray) -> np.ndarray:
    box = SC.bbox(sc)
    if box is None:
        return m
    c = np.array([[x, y, z, 1.0] for x in (box[0][0], box[1][0]) for y in (box[0][1], box[1][1])
                  for z in (box[0][2], box[1][2])]) @ m.T
    lo, hi = c[:, :3].min(axis=0), c[:, :3].max(axis=0)
    t = np.eye(4)
    t[:3, 3] = -(lo[0] + hi[0]) / 2, -lo[1], -(lo[2] + hi[2]) / 2
    return t @ m


def add_scene_model(doc: dict, blobs: SD.Blobs, sc: dict, name: str, source: dict, base=None, floor: bool = True) -> str:
    """Mete una escena ya leída como modelo (un archivo, una prenda, un vehículo): un grupo con todo dentro. Con `floor`,
    apoyado en el suelo y centrado. Devuelve su id en `doc["models"]`."""
    mid, m = SC.new_id(), np.eye(4) if base is None else np.asarray(base, float)
    root = SC.add_node(doc, None, name[:200], _on_floor(sc, m) if floor else m)
    SC.node(doc, root)["model"] = mid
    doc["models"][mid] = {"id": mid, "name": name[:200], "root": root, "source": source}
    _insert(doc, blobs, sc, mid, root)
    return mid


def _stamp(path: str) -> dict:
    st = os.stat(path)
    return {"sha256": file_sha(path), "size": st.st_size, "mtime": st.st_mtime}


def add_model(doc: dict, blobs: SD.Blobs, path: str, units: str | None = None, up: str = "Y", linked: bool = True,
              floor: bool = True) -> tuple[str, list[str]]:
    """Importa un archivo. Devuelve (id del modelo, lo que no se ha podido leer)."""
    path = os.path.abspath(path)
    sc, skipped, in_mm = read(path)
    if not in_mm and units not in UNITS:
        raise ValueError("Este archivo no dice sus unidades: hay que elegirlas")
    k = 1.0 if in_mm else UNITS[units]
    base = np.diag([k, k, k, 1.0]) @ (UP_Z if up == "Z" else np.eye(4))
    src = {"kind": "file", "path": path, "linked": bool(linked), "units": None if in_mm else units,
           "up": "Z" if up == "Z" else "Y", **_stamp(path)}
    return add_scene_model(doc, blobs, sc, os.path.splitext(os.path.basename(path))[0], src, base, floor), skipped


def state(doc: dict, mid: str) -> str:
    """ok | modified | missing | copied. Primero tamaño y fecha; si no cuadran, el contenido."""
    s = doc["models"][mid].get("source") or {}
    if s.get("kind") != "file" or not s.get("linked"):
        return "copied"
    try:
        st = os.stat(s["path"])
        if st.st_size == s.get("size") and abs(st.st_mtime - (s.get("mtime") or 0)) < 1e-3:
            return "ok"
        return "ok" if file_sha(s["path"]) == s.get("sha256") else "modified"
    except (OSError, KeyError, TypeError):
        return "missing"


def replace(doc: dict, blobs: SD.Blobs, mid: str, sc: dict) -> list[str]:
    """Cambia lo que hay en un modelo por otra lectura suya. Devuelve los nombres de los objetos que ya no están."""
    root = doc["models"][mid]["root"]
    before = SD.used_materials(doc)
    old = {n.get("src"): n for n in doc["nodes"] if n.get("model") == mid and n["id"] != root}
    tmp = SD.new_doc()
    _insert(tmp, blobs, sc, mid, root)
    new = {n["src"]: n for n in tmp["nodes"]}
    ids = {n["id"]: old[s]["id"] for s, n in new.items() if s in old}
    for s, n in new.items():
        n["id"], n["parent"] = ids.get(n["id"], n["id"]), ids.get(n["parent"], n["parent"])
        o = old.get(s)
        if o is None:
            continue
        n["visible"] = o["visible"]
        if o.get("moved"):
            n["matrix"], n["moved"] = o["matrix"], True
        if n["mesh"] and o["mesh"]:
            for p, q in zip(tmp["meshes"][n["mesh"]]["prims"], doc["meshes"][o["mesh"]]["prims"]):
                if q.get("own") or (doc["materials"].get(q["mat"]) or {}).get("edited"):
                    p.update(mat=q["mat"], own=True)
    doc["nodes"] = [n for n in doc["nodes"] if n.get("model") != mid or n["id"] == root] + tmp["nodes"]
    live = {n["id"] for n in doc["nodes"]}
    for n in doc["nodes"]:                                        # lo que se metió dentro de algo que ya no está
        if n["parent"] and n["parent"] not in live:
            n["parent"] = root
    for k in ("materials", "textures", "meshes"):
        doc[k].update(tmp[k])
    SD.prune(doc, before | set(tmp["materials"]))
    return [o["name"] for s, o in old.items() if s not in new]


def update(doc: dict, blobs: SD.Blobs, mid: str) -> list[str]:
    """Vuelve a leer el original enlazado. Devuelve avisos; si no se puede leer, falla sin tocar el documento."""
    s = doc["models"][mid]["source"]
    sc, skipped, _mm = read(s["path"])
    stamp = _stamp(s["path"])
    gone = replace(doc, blobs, mid, sc)
    s.update(stamp)
    return skipped + [f"Ya no está «{g}»." for g in gone]
