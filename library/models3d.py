"""LIBRARY · «Mis modelos 3D» (sin Qt al importar): los modelos que el usuario ya tiene, catalogados **por referencia**.

Fase B1 de `docs/PHOOTFLOW_3D_ASSET_LIBRARY.md` (D-244). El usuario elige una o varias carpetas (`add_folder`,
guardadas en `biblioteca\\modelos3d.json`) y `scan` las recorre: cada modelo entra en el catálogo con el mismo id de
siempre (`catalog.asset_id`) y su ficha en `meta["m3d"]`. Nunca se copia, mueve ni escribe un modelo; quitar la carpeta
o la ficha no borra nada.

Formatos (`read`):
    mallas  GLB, glTF (+ .bin y texturas de su carpeta), OBJ (+ .mtl), STL, PLY, 3MF       → vista «SCULPT 3D»
    sólidos STEP, IGES (con el motor de sólidos si está; sin él, lo que dice el archivo), los de FORMS → vista «FORMS 3D»
    FBX, USDZ, .blend, FCStd… → en la lista con el motivo («no se abre»); .py, .scad, macros → **jamás** se abren.

Ficha `meta["m3d"]`: kind mesh|solid|none, format, units (None = «sin unidades»: nunca se suponen; las de un OBJ, STL o
PLY las pone una persona con `set_units`), size (en las unidades del archivo), size_mm (solo con unidades), tris, verts,
parts, closed (None si no se sabe), materials, textures [{name, w, h}], solid {…}, declared (lo que dice el archivo
de su autor y licencia: es una pista, no se da por buena), notes, error, sig. Nada se inventa: lo que no se lee queda
en None y no se enseña como cero.

Procedencia y licencia (`rights`): {license, author, url, note, by, at} puesto **a mano** con `set_rights`. Sin licencia
conocida = solo uso privado: `perms.share = perms.portal = False` (lo que ya mira `collab.shares`) y
`Catalog.privacy` da el motivo (`share_block`), así que tampoco sale en un envío elegido a mano. Las no comerciales
tampoco se entregan (BL-05). Lo dice `share_state`.

Seguridad: todo archivo es ajeno. Topes de tamaño (`MAX_BYTES`) y de triángulos (`MAX_TRIS`); glTF, OBJ y MTL solo leen
de su propia carpeta (`render3d.model_import._beside`), nada se descarga; un 3MF se lee con topes de descompresión y sin
DOCTYPE; STEP e IGES solo en el proceso del motor (`forms.importer.look`); un archivo roto se apunta con su motivo y la
lectura sigue con el siguiente.

Miniaturas (`thumb_path`, `render_thumb`): la escena se pinta con `render3d.pbr.SceneOffscreen` (contexto propio; la
superficie se crea en el hilo principal) en el mismo recorrido de `scan`, en `biblioteca\\miniaturas3d\\<id>-<firma>.png`.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import struct
import time
import zipfile

import numpy as np

from forms import kinds as FK
from library import catalog as C
from textos import claro

VERSION = 2                              # 2: miniaturas con aristas vivas y de los sólidos
MAX_BYTES = 512 << 20                    # como `render3d.glb.MAX_BYTES`
MAX_TRIS = 20_000_000                    # como `render3d.model_import.MAX_TRIS`
THUMB_MAX_TRIS = 4_000_000               # por encima, sin miniatura (se dice)
THUMB_PX = 256
ZIP_MAX_FILES, ZIP_MAX_RATIO = 10_000, 200

MESH_EXT = {".glb": "GLB", ".gltf": "glTF", ".obj": "OBJ", ".stl": "STL", ".ply": "PLY", ".3mf": "3MF"}
SOLID_EXT = {".step": "STEP", ".stp": "STEP", ".iges": "IGES", ".igs": "IGES", ".sldprt": "SolidWorks", ".x_t": "Parasolid", ".x_b": "Parasolid", **{e: "PhootFlow FORMS" for e in FK.ALL}}
NOT_OPEN = {".fbx": "FBX: ábrelo en su programa y expórtalo a GLB u OBJ.",
            ".usdz": "USDZ: ábrelo en su programa y expórtalo a GLB.",
            ".usd": "USD: ábrelo en su programa y expórtalo a GLB.",
            ".dae": "Collada: exporta el modelo a GLB.",
            ".3ds": "3DS: exporta el modelo a GLB u OBJ.",
            ".blend": "Blender: expórtalo a GLB desde Blender.",
            ".max": "3ds Max: expórtalo a GLB u OBJ.",
            ".fcstd": "FreeCAD: expórtalo a STEP desde FreeCAD.",
            ".brep": "BREP: todavía no se lee; usa un STEP.",
            ".sldasm": "Un ensamblaje de SolidWorks: expórtalo a STEP desde SolidWorks.",
            ".f3d": "Fusion: expórtalo a STEP desde Fusion."}
NEVER = {".py": "Es un programa: PhootFlow no lo ejecuta nunca.",
         ".scad": "Es un programa de OpenSCAD: no se ejecuta; expórtalo a STL o 3MF.",
         ".fcmacro": "Es una macro de FreeCAD: no se ejecuta nunca.",
         ".mel": "Es un programa de Maya: no se ejecuta nunca."}
ALL_EXT = {**MESH_EXT, **SOLID_EXT, **{k: "" for k in NOT_OPEN}, **{k: "" for k in NEVER}}
UNITS_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8, "um": 0.001, "km": 1e6, "mil": 0.0254}
UNIT_NAMES = {"mm": "milímetros", "cm": "centímetros", "m": "metros", "in": "pulgadas", "ft": "pies", "um": "micras",
              "km": "kilómetros", "mil": "milésimas de pulgada"}

VIEWS = {"forms": "FORMS 3D", "sculpt": "SCULPT 3D"}
SOLID_TYPE, MESH_TYPE = "model3d.part", "model3d"
FORMS_TYPES = {"part": "model3d.part", "weld": "model3d.weld", "assembly": "model3d.assembly"}

# Licencias (BL-04, BL-05). share: se puede compartir/entregar; credit: hay que citar al autor.
LICENSES = {
    "unknown": {"name": "Desconocida", "share": False, "credit": False},
    "own": {"name": "Mío (lo he hecho yo)", "share": True, "credit": False},
    "client": {"name": "Del cliente, con su permiso", "share": True, "credit": False},
    "paid": {"name": "Comprado, con licencia comercial", "share": True, "credit": False},
    "cc0": {"name": "CC0 (dominio público)", "share": True, "credit": False},
    "cc-by": {"name": "CC BY (citar al autor)", "share": True, "credit": True},
    "cc-by-sa": {"name": "CC BY-SA (citar y compartir igual)", "share": True, "credit": True},
    "mit": {"name": "MIT / BSD / Apache", "share": True, "credit": True},
    "cc-by-nc": {"name": "No comercial (CC BY-NC…)", "share": False, "credit": True},
    "private": {"name": "Solo para uso privado", "share": False, "credit": False},
}
UNKNOWN_WHY = "Licencia desconocida: solo uso privado. Pon su licencia en la ficha para poder compartirlo o entregarlo."
NC_WHY = "Licencia no comercial: no se entrega a clientes ni se comparte."
PRIVATE_WHY = "Marcado como de uso privado."


class ModelError(ValueError):
    """El archivo no se puede leer: el texto es el motivo, para enseñarlo tal cual."""


# ================================================================== carpetas elegidas
def _cfg_file(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "biblioteca", "modelos3d.json")


def folders(cfg_dir: str) -> list[str]:
    try:
        with open(_cfg_file(cfg_dir), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [p for p in (d.get("folders") or []) if isinstance(p, str)] if isinstance(d, dict) else []


def _save_folders(cfg_dir: str, fs: list[str]) -> None:
    path = _cfg_file(cfg_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"folders": fs}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def add_folder(cfg_dir: str, folder: str) -> list[str]:
    folder = os.path.abspath(folder)
    fs = folders(cfg_dir)
    if not any(C.norm_path(folder) == C.norm_path(f) for f in fs):
        fs.append(folder)
        _save_folders(cfg_dir, fs)
    return fs


def remove_folder(cfg_dir: str, folder: str, cat=None) -> list[str]:
    """Deja de mirar la carpeta y quita sus fichas del catálogo. Los archivos no se tocan."""
    n = C.norm_path(os.path.abspath(folder))
    fs = [f for f in folders(cfg_dir) if C.norm_path(f) != n]
    _save_folders(cfg_dir, fs)
    if cat is not None:
        for a in models(cat):
            if (a["meta"].get("m3d") or {}).get("folder") and C.norm_path(a["meta"]["m3d"]["folder"]) == n:
                cat.remove_asset(a["id"])
    return fs


# ================================================================== utilidades de lectura
def _size_of(path: str) -> int:
    n = os.path.getsize(path)
    if n > MAX_BYTES:
        raise ModelError(f"Ocupa {n / 1e6:.0f} MB: como mucho {MAX_BYTES >> 20} MB.")
    return n


def _beside(folder: str, name: str) -> str | None:
    from render3d import model_import as MI
    return MI._beside(folder, name)


def _img_size(data: bytes) -> tuple[int, int] | None:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:
        return None


def _closed(pos: np.ndarray, tri: np.ndarray) -> bool:
    """Cerrada = cada arista (tras unir los puntos que coinciden) la comparten exactamente dos triángulos."""
    if not len(tri):
        return False
    span = float(np.ptp(pos, axis=0).max()) if len(pos) else 0.0
    q = np.round(pos / max(span * 1e-7, 1e-12)).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    t = inv.reshape(-1)[tri]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    if not len(t):
        return False
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    _, counts = np.unique(e, axis=0, return_counts=True)
    return bool((counts == 2).all())


def _scene_stats(sc: dict) -> dict:
    """Triángulos, puntos, partes, cerrada, materiales y texturas de una escena de `render3d`."""
    from render3d import scene as SC
    tris = verts = 0
    closed = True
    for me in sc["meshes"].values():
        pos = [p["pos"] for p in me["prims"] if len(p["tri"])]
        tri, base = [], 0
        for p in me["prims"]:
            if len(p["tri"]):
                tri.append(p["tri"] + base)
                base += len(p["pos"])
        tris += sum(len(t) for t in tri)
        verts += base
        if tri and closed:
            closed = _closed(np.concatenate(pos), np.concatenate(tri))
    textures = []
    for t in sc["textures"].values():
        wh = _img_size(t["data"])
        textures.append({"name": t["name"], "w": wh[0] if wh else None, "h": wh[1] if wh else None})
    box = SC.bbox(sc)
    size = (box[1] - box[0]).tolist() if box else None
    return {"tris": tris, "verts": verts, "parts": sum(1 for n in sc["nodes"] if n["mesh"]),
            "closed": closed if tris else None, "materials": len(sc["materials"]), "textures": textures, "size": size}


def _mesh_scene(pos: np.ndarray, tri: np.ndarray, name: str) -> dict:
    from render3d import scene as SC
    sc = SC.new_scene()
    SC.add_object(sc, SC.prim(pos, tri), name[:200] or "Modelo")
    return sc


# ================================================================== glTF (.gltf + archivos)
def _no_normals(gl: dict) -> bool:
    """¿Alguna primitiva del glTF llega sin normales? (la norma pide entonces caras planas)."""
    try:
        return any("NORMAL" not in (p.get("attributes") or {}) for me in gl.get("meshes") or []
                   for p in me.get("primitives") or [])
    except AttributeError:
        return False


def _obj_has_normals(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return re.search(rb"(?m)^\s*vn\s", f.read(8 << 20)) is not None
    except OSError:
        return True


def _gltf_scene(path: str) -> tuple[dict, list[str], dict]:
    """Un .gltf con sus .bin e imágenes de su carpeta, pasado a la forma de un GLB y leído con `render3d`."""
    from render3d import glb as GLB
    from render3d import scene_glb as SG
    folder = os.path.dirname(os.path.abspath(path))
    with open(path, "rb") as f:
        raw = f.read(64 << 20)
    try:
        gl = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as e:
        raise ModelError(f"El archivo glTF está dañado ({type(e).__name__}).") from None
    if not isinstance(gl, dict):
        raise ModelError("El archivo glTF está dañado.")
    skipped, used, total = [], [], 0

    def fetch(uri: str, what: str) -> bytes | None:
        nonlocal total
        if uri.startswith("data:"):
            try:
                data = base64.b64decode(uri.split(",", 1)[1], validate=False)
            except (ValueError, IndexError):
                skipped.append(f"{what}: datos incrustados dañados")
                return None
        else:
            from urllib.parse import unquote
            if re.match(r"^[a-z][a-z0-9+.-]*://", uri, re.I):
                skipped.append(f"{what}: está en internet y no se descarga")
                return None
            p = _beside(folder, unquote(uri))
            if p is None:
                skipped.append(f"{what}: falta «{uri.rsplit('/', 1)[-1]}» o está fuera de su carpeta")
                return None
            if os.path.getsize(p) > MAX_BYTES - total:
                raise ModelError("El glTF y sus archivos pasan del tamaño máximo.")
            with open(p, "rb") as f:
                data = f.read()
            used.append(p)
        total += len(data)
        if total > MAX_BYTES:
            raise ModelError("El glTF y sus archivos pasan del tamaño máximo.")
        return data

    blob, starts = bytearray(), []
    for i, b in enumerate(gl.get("buffers") or []):
        data = fetch(str(b.get("uri") or ""), f"búfer {i + 1}") if isinstance(b, dict) and b.get("uri") else None
        starts.append(len(blob) if data is not None else None)
        blob += (data or b"") + b"\0" * ((-len(data or b"")) % 4)
    views = gl.get("bufferViews") or []
    for v in views:
        if not isinstance(v, dict) or not isinstance(v.get("buffer"), int) or not 0 <= v["buffer"] < len(starts) \
                or starts[v["buffer"]] is None:
            if isinstance(v, dict):
                v["buffer"], v["byteLength"], v["byteOffset"] = 0, 0, 0
            continue
        v["byteOffset"] = int(v.get("byteOffset") or 0) + starts[v["buffer"]]
        v["buffer"] = 0
    mimes = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
    for i, im in enumerate(gl.get("images") or []):
        if not isinstance(im, dict) or "uri" not in im:
            continue
        uri = str(im.pop("uri"))
        mime = im.get("mimeType") or (uri[5:].split(";", 1)[0] if uri.startswith("data:")
                                      else mimes.get(os.path.splitext(uri)[1].lower()))
        data = fetch(uri, f"imagen {i + 1}")
        if data is None or not mime:
            continue
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        blob += data + b"\0" * ((-len(data)) % 4)
        im["bufferView"], im["mimeType"] = len(views) - 1, mime
    gl["bufferViews"] = views
    gl["buffers"] = [{"byteLength": len(blob)}]
    need = set(gl.get("extensionsRequired") or []) - SG.READS
    if need:
        raise ModelError("Usa algo que PhootFlow no lee: " + ", ".join(sorted(map(str, need))))
    try:
        sc, more = SG._parse(gl, bytes(blob))
    except GLB.GlbError as e:
        raise ModelError(str(e)) from None
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, RecursionError, np.linalg.LinAlgError) as e:
        raise ModelError(f"glTF mal formado ({type(e).__name__}).") from None
    return sc, skipped + more, gl


def _declared_gltf(gl: dict) -> dict:
    a = gl.get("asset") if isinstance(gl.get("asset"), dict) else {}
    ex = a.get("extras") if isinstance(a.get("extras"), dict) else {}
    out = {"copyright": str(a.get("copyright") or "")[:300], "tool": str(a.get("generator") or "")[:120],
           "author": str(ex.get("author") or "")[:200], "license": str(ex.get("license") or "")[:200],
           "url": str(ex.get("source") or ex.get("url") or "")[:300]}
    return {k: v for k, v in out.items() if v}


# ================================================================== STL
def _read_stl(path: str) -> tuple[np.ndarray, np.ndarray]:
    n = _size_of(path)
    with open(path, "rb") as f:
        head = f.read(84)
        if len(head) == 84:
            count = struct.unpack_from("<I", head, 80)[0]
            if 84 + 50 * count == n:                                  # binario
                if count > MAX_TRIS:
                    raise ModelError(f"Tiene {count:,} triángulos: como mucho {MAX_TRIS:,}.".replace(",", "."))
                dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
                rec = np.frombuffer(f.read(50 * count), dt, count)
                pos = rec["v"].reshape(-1, 3).astype(float)
                return pos, np.arange(len(pos), dtype=np.int64).reshape(-1, 3)
        f.seek(0)
        text = f.read().decode("latin-1")
    if not text.lstrip().lower().startswith("solid"):
        raise ModelError("No es un STL: ni binario ni de texto.")
    nums = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", text)
    if len(nums) // 3 > MAX_TRIS:
        raise ModelError("Tiene demasiados triángulos.")
    try:
        pos = np.array(nums, float).reshape(-1, 3)
    except ValueError:
        raise ModelError("El STL tiene números que no se leen.") from None
    pos = pos[: len(pos) // 3 * 3]
    if not len(pos):
        raise ModelError("El STL no tiene triángulos.")
    return pos, np.arange(len(pos), dtype=np.int64).reshape(-1, 3)


# ================================================================== PLY
_PLY_T = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2",
          "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4",
          "double": "f8", "float64": "f8"}


def _read_ply(path: str) -> tuple[np.ndarray, np.ndarray, dict]:
    _size_of(path)
    with open(path, "rb") as f:
        if f.readline().strip() != b"ply":
            raise ModelError("No es un PLY.")
        fmt, elems, comments = None, [], []
        for _ in range(10_000):
            line = f.readline()
            if not line:
                raise ModelError("La cabecera del PLY no termina.")
            p = line.decode("latin-1").split()
            if not p:
                continue
            if p[0] == "format":
                fmt = p[1] if len(p) > 1 else None
            elif p[0] in ("comment", "obj_info"):
                comments.append(" ".join(p[1:])[:200])
            elif p[0] == "element" and len(p) == 3:
                try:
                    elems.append({"name": p[1], "count": int(p[2]), "props": []})
                except ValueError:
                    raise ModelError("La cabecera del PLY no se lee.") from None
            elif p[0] == "property" and elems:
                if p[1] == "list" and len(p) == 5:
                    elems[-1]["props"].append((p[4], "list", _PLY_T.get(p[2]), _PLY_T.get(p[3])))
                elif len(p) == 3:
                    elems[-1]["props"].append((p[2], _PLY_T.get(p[1]), None, None))
            elif p[0] == "end_header":
                break
        else:
            raise ModelError("La cabecera del PLY es demasiado larga.")
        if fmt not in ("ascii", "binary_little_endian", "binary_big_endian"):
            raise ModelError("Formato de PLY desconocido.")
        if any(k is None or (k == "list" and (c is None or i is None)) for e in elems for (_, k, c, i) in e["props"]):
            raise ModelError("El PLY usa un tipo de dato que no se lee.")
        end = "<" if fmt == "binary_little_endian" else ">"
        pos = tri = None
        tokens = f.read().split() if fmt == "ascii" else None
        tk = 0
        for e in elems:
            if e["count"] < 0 or e["count"] > 4 * MAX_TRIS:
                raise ModelError("El PLY dice tener demasiados elementos.")
            props = e["props"]
            fixed = all(k != "list" for (_, k, _, _) in props)
            if fmt == "ascii":
                if fixed:
                    w = len(props)
                    vals = tokens[tk:tk + w * e["count"]]
                    tk += w * e["count"]
                    if len(vals) < w * e["count"]:
                        raise ModelError("El PLY está cortado.")
                    arr = np.array(vals, float).reshape(-1, w)
                    cols = {nm: arr[:, j] for j, (nm, *_r) in enumerate(props)}
                else:
                    faces = []
                    for _ in range(e["count"]):
                        row = []
                        for (nm, k, c, it) in props:
                            if k == "list":
                                m = int(tokens[tk]); tk += 1
                                row.append([int(x) for x in tokens[tk:tk + m]]); tk += m
                            else:
                                tk += 1
                        faces.append(row[0] if row else [])
                    cols = {"_faces": faces}
            else:
                if fixed:
                    dt = np.dtype([(nm, end + k) for (nm, k, _, _) in props])
                    arr = np.frombuffer(f.read(dt.itemsize * e["count"]), dt)
                    if len(arr) < e["count"]:
                        raise ModelError("El PLY está cortado.")
                    cols = {nm: arr[nm] for nm in arr.dtype.names}
                else:
                    cols = {"_faces": _ply_binary_faces(f, props, e["count"], end)}
            if e["name"] == "vertex":
                if not all(k in cols for k in "xyz"):
                    raise ModelError("Los puntos del PLY no tienen x, y, z.")
                pos = np.stack([cols["x"], cols["y"], cols["z"]], axis=1).astype(float)
            elif e["name"] == "face":
                tri = _fan(cols.get("_faces", []))
    if pos is None:
        raise ModelError("El PLY no tiene puntos.")
    if tri is None or not len(tri):
        raise ModelError("El PLY solo tiene puntos, sin caras: es una nube de puntos.")
    if len(tri) > MAX_TRIS:
        raise ModelError("Tiene demasiados triángulos.")
    if tri.min() < 0 or tri.max() >= len(pos):
        raise ModelError("El PLY tiene caras con puntos que no existen.")
    return pos, tri, {"comments": comments}


def _ply_binary_faces(f, props, count: int, end: str):
    """Caras de un PLY binario: rápido si son todas triángulos con la misma forma; si no, una a una."""
    start = f.tell()
    if len(props) == 1 or all(k != "list" for (_, k, _, _) in props[1:]):
        nm, _, c, it = props[0]
        dt = np.dtype([("n", end + c), ("i", end + it, 3)] + [(q[0], end + q[1]) for q in props[1:]])
        data = f.read(dt.itemsize * count)
        if len(data) == dt.itemsize * count:
            arr = np.frombuffer(data, dt)
            if (arr["n"] == 3).all():
                return arr["i"].astype(np.int64)
        f.seek(start)
    faces = []
    for _ in range(count):
        row = None
        for (nm, k, c, it) in props:
            if k == "list":
                cs = np.dtype(end + c).itemsize
                m = int(np.frombuffer(f.read(cs), end + c)[0])
                if m > 64:
                    raise ModelError("El PLY tiene caras imposibles.")
                isz = np.dtype(end + it).itemsize
                vals = np.frombuffer(f.read(isz * m), end + it)
                row = row if row is not None else vals.tolist()
            else:
                f.read(np.dtype(end + k).itemsize)
        faces.append(row or [])
    return faces


def _fan(faces) -> np.ndarray:
    if isinstance(faces, np.ndarray):
        return faces.reshape(-1, 3)
    out = []
    for fc in faces:
        for j in range(1, len(fc) - 1):
            out.append((fc[0], fc[j], fc[j + 1]))
        if len(out) > MAX_TRIS:
            raise ModelError("Tiene demasiados triángulos.")
    return np.array(out, np.int64).reshape(-1, 3)


# ================================================================== 3MF
NS3 = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
UNIT_3MF = {"micron": "um", "millimeter": "mm", "centimeter": "cm", "inch": "in", "foot": "ft", "meter": "m"}


def _xml(data: bytes):
    import xml.etree.ElementTree as ET
    head = data[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in data.upper():
        raise ModelError("El 3MF trae declaraciones que no se admiten.")
    try:
        parser = ET.XMLParser()
        for i in range(0, len(data), 1 << 18):          # a trozos: de una vez, un archivo grande para la ventana aunque se lea en otro hilo
            parser.feed(data[i:i + (1 << 18)])
        return parser.close()
    except ET.ParseError:
        raise ModelError("El XML del 3MF está dañado.") from None


def _read_3mf(path: str) -> tuple[dict, str | None, dict, dict]:
    """(escena, unidades, lo declarado, otros datos)."""
    from render3d import scene as SC
    _size_of(path)
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise ModelError("El 3MF no es un ZIP válido.") from None
    with z:
        infos = z.infolist()
        if len(infos) > ZIP_MAX_FILES:
            raise ModelError("El 3MF trae demasiados archivos.")
        for i in infos:
            name = i.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/") or ":" in name:
                raise ModelError("El 3MF trae rutas fuera de su sitio.")
            if i.file_size > MAX_BYTES or (i.compress_size and i.file_size / i.compress_size > ZIP_MAX_RATIO
                                           and i.file_size > 1 << 20):
                raise ModelError("El 3MF se descomprime en algo demasiado grande.")
        names = {i.filename.lstrip("/").lower(): i.filename for i in infos}
        target = "3D/3dmodel.model"
        if "_rels/.rels" in names:
            rels = _xml(z.read(names["_rels/.rels"]))
            for r in rels:
                if r.get("Type", "").endswith("/3dmodel"):
                    target = r.get("Target", target).lstrip("/")
        if target.lower() not in names:
            raise ModelError("El 3MF no trae el modelo.")
        root = _xml(z.read(names[target.lower()]))
        textures = [n for n in names if n.lower().endswith((".png", ".jpg", ".jpeg"))]
        tex_info = []
        for t in textures[:64]:
            wh = _img_size(z.read(names[t]))
            tex_info.append({"name": os.path.basename(t), "w": wh[0] if wh else None, "h": wh[1] if wh else None})
    unit = UNIT_3MF.get(root.get("unit", "millimeter"), None)
    declared = {}
    for m in root.findall(NS3 + "metadata"):
        k, v = (m.get("name") or "").lower(), (m.text or "").strip()[:300]
        if v and k in ("designer", "copyright", "licenseterms", "title", "application"):
            declared[{"designer": "author", "licenseterms": "license", "application": "tool"}.get(k, k)] = v
    res = root.find(NS3 + "resources")
    objs, mats = {}, 0
    for o in (res if res is not None else []):
        if o.tag == NS3 + "basematerials":
            mats += len(o)
        if o.tag != NS3 + "object":
            continue
        mesh = o.find(NS3 + "mesh")
        if mesh is not None:
            vs = mesh.find(NS3 + "vertices")
            ts = mesh.find(NS3 + "triangles")
            try:
                pos = np.array([(float(v.get("x")), float(v.get("y")), float(v.get("z"))) for v in vs], float)
                tri = np.array([(int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))) for t in ts], np.int64)
            except (TypeError, ValueError):
                raise ModelError("El 3MF tiene puntos o triángulos que no se leen.") from None
            if len(tri) > MAX_TRIS:
                raise ModelError("Tiene demasiados triángulos.")
            objs[o.get("id")] = ("mesh", pos.reshape(-1, 3), tri.reshape(-1, 3), o.get("name") or "")
        else:
            comps = o.find(NS3 + "components")
            objs[o.get("id")] = ("comp", [(c.get("objectid"), _m3(c.get("transform"))) for c in
                                          (comps if comps is not None else [])], None, o.get("name") or "")
    sc, count = SC.new_scene(), [0]

    def place(oid, m, depth):
        if depth > 16 or oid not in objs:
            return
        kind, a, b, name = objs[oid]
        if kind == "mesh":
            if len(b):
                if b.min() < 0 or b.max() >= len(a):
                    raise ModelError("El 3MF tiene triángulos con puntos que no existen.")
                count[0] += len(b)
                if count[0] > MAX_TRIS:
                    raise ModelError("Tiene demasiados triángulos.")
                SC.add_object(sc, SC.prim(a, b), (name or f"Objeto {oid}")[:200], m.T)
        else:
            for cid, cm in a:
                place(cid, cm @ m, depth + 1)

    build = root.find(NS3 + "build")
    items = list(build) if build is not None else []
    for it in items:
        place(it.get("objectid"), _m3(it.get("transform")), 0)
    if not sc["nodes"]:
        raise ModelError("El 3MF no tiene ninguna malla que se pueda leer.")
    return sc, unit, declared, {"materials": mats, "textures": tex_info}


def _m3(s: str | None) -> np.ndarray:
    """Matriz 4×4 (vector fila) de un `transform` de 3MF."""
    m = np.eye(4)
    if s:
        try:
            v = [float(x) for x in s.split()]
        except ValueError:
            return m
        if len(v) == 12:
            m[:3, :3] = np.array(v[:9]).reshape(3, 3)
            m[3, :3] = v[9:12]
    return m


# ================================================================== STEP e IGES sin motor
_STEP_UNIT = re.compile(rb"SI_UNIT\s*\(\s*(?:\*\s*,\s*)?(\.\w+\.|\$)\s*,\s*\.METRE\.\s*\)", re.I)
_STEP_CONV = re.compile(rb"CONVERSION_BASED_UNIT\s*\(\s*'(INCH|FOOT|MILLIMETRE|MILLIMETER)'", re.I)
_PREFIX = {b".MILLI.": "mm", b".CENTI.": "cm", b"$": "m", b".KILO.": "km", b".MICRO.": "um", b".DECI.": None}


def _step_str(b: bytes) -> str:
    """Una cadena de STEP: UTF-8 o Latin-1 tal cual, y los escapes de la norma (\\X\\hh, \\X2\\…\\X0\\)."""
    try:
        s = b.decode("utf-8")
    except UnicodeDecodeError:
        s = b.decode("latin-1")
    s = re.sub(r"\\X2\\((?:[0-9A-F]{4})+)\\X0\\",
               lambda m: "".join(chr(int(m.group(1)[i:i + 4], 16)) for i in range(0, len(m.group(1)), 4)), s)
    s = re.sub(r"\\X\\([0-9A-F]{2})", lambda m: chr(int(m.group(1), 16)), s)
    return s.replace("''", "'").strip()


def _step_info(path: str) -> dict:
    """Lo que un STEP dice de sí mismo sin el motor: unidades, autor, programa y cuántos sólidos y caras declara."""
    _size_of(path)
    units, header, counts = set(), b"", {"solids": 0, "faces": 0, "shells": 0}
    with open(path, "rb") as f:
        tail = b""
        while chunk := f.read(4 << 20):
            buf = tail + chunk
            if not header:
                header = buf[:65536]
            for m in _STEP_UNIT.finditer(buf):
                units.add(_PREFIX.get(m.group(1).upper(), None))
            for m in _STEP_CONV.finditer(buf):
                units.add({b"INCH": "in", b"FOOT": "ft"}.get(m.group(1).upper(), "mm"))
            counts["solids"] += len(re.findall(rb"MANIFOLD_SOLID_BREP\s*\(", chunk, re.I))
            counts["faces"] += len(re.findall(rb"ADVANCED_FACE\s*\(", chunk, re.I))
            counts["shells"] += len(re.findall(rb"SHELL_BASED_SURFACE_MODEL\s*\(", chunk, re.I))
            tail = buf[-256:]
    if b"ISO-10303-21" not in header[:200].upper():
        raise ModelError("No es un STEP (falta la cabecera ISO-10303-21).")
    units.discard(None)
    out = {"units": units.pop() if len(units) == 1 else None, "counts": counts}
    if len(units) > 0:
        out["notes"] = ["Declara varias unidades: no se da ninguna por buena."]
    m = re.search(rb"FILE_NAME\s*\((.*?)\)\s*;", header, re.S | re.I)
    if m:
        strs = [_step_str(s) for s in re.findall(rb"'((?:[^']|'')*)'", m.group(1))]
        # nombre, fecha, (autores), (organizaciones), preprocesador, sistema de origen, autorización
        if len(strs) >= 3 and strs[2]:
            out["author"] = strs[2][:200]
        if len(strs) >= 6 and strs[5]:
            out["tool"] = strs[5][:120]
    return out


_IGES_UNIT = {1: "in", 2: "mm", 4: "ft", 6: "m", 7: "km", 8: "mil", 9: "um", 10: "cm"}


def _iges_params(text: str) -> list[str]:
    """Los parámetros de la sección global (con cadenas Hollerith «nH…»)."""
    pd, rd = ",", ";"
    out, i, cur = [], 0, ""
    # los dos primeros pueden cambiar los delimitadores
    for k in range(2):
        m = re.match(r"\s*1H(.)", text[i:])
        if m:
            if k == 0:
                pd = m.group(1)
            else:
                rd = m.group(1)
            out.append(m.group(1))
            i += m.end()
            if i < len(text) and text[i] == pd:
                i += 1
        elif i < len(text) and text[i] == pd:
            out.append("")
            i += 1
    while i < len(text) and len(out) < 40:
        m = re.match(r"\s*(\d+)H", text[i:])
        if m:
            n = int(m.group(1))
            start = i + m.end()
            out.append(text[start:start + n])
            i = start + n
        else:
            j = i
            while j < len(text) and text[j] not in (pd, rd):
                j += 1
            cur = text[i:j].strip()
            out.append(cur)
            i = j
        if i < len(text) and text[i] == rd:
            break
        i += 1
    return out


def _iges_info(path: str) -> dict:
    _size_of(path)
    glob, kinds, total = [], {}, 0
    with open(path, "rb") as f:
        for raw in f:
            line = raw.decode("latin-1").rstrip("\r\n")
            if len(line) < 73:
                continue
            sec = line[72]
            if sec == "G":
                glob.append(line[:72])
            elif sec == "D":
                total += 1
                if total % 2:
                    try:
                        t = int(line[:8])
                    except ValueError:
                        continue
                    kinds[t] = kinds.get(t, 0) + 1
            elif sec not in "SPT":
                raise ModelError("No es un IGES (columna de sección desconocida).")
    if not glob:
        raise ModelError("No es un IGES (falta la sección global).")
    g = _iges_params("".join(glob))
    out = {"counts": {"solids": kinds.get(186, 0), "surfaces": sum(kinds.get(k, 0) for k in (128, 143, 144, 140, 120, 122)),
                      "entities": total // 2}}
    try:
        flag = int(float(g[13])) if len(g) > 13 and g[13] else None
    except ValueError:
        flag = None
    unit = _IGES_UNIT.get(flag)
    if flag == 3 and len(g) > 14:
        unit = {"MM": "mm", "IN": "in", "INCH": "in", "FT": "ft", "M": "m", "CM": "cm"}.get(g[14].strip().upper())
    out["units"] = unit
    if len(g) > 20 and g[20].strip():
        out["author"] = g[20].strip()[:200]
    if len(g) > 4 and g[4].strip():
        out["tool"] = g[4].strip()[:120]
    return out


# ================================================================== leer cualquiera
def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return "mesh" if ext in MESH_EXT or ext == FIGURE_EXT else "solid" if ext in SOLID_EXT else "none"


def read(path: str, engine=None, want_scene: bool = False) -> tuple[dict, dict | None]:
    """(ficha `m3d`, escena para la miniatura o None). Nunca lanza: un archivo que no se lee da `error`."""
    ext = os.path.splitext(path)[1].lower()
    m = {"v": VERSION, "kind": kind_of(path),
         "format": MESH_EXT.get(ext) or SOLID_EXT.get(ext) or (FIGURE_FORMAT if ext == FIGURE_EXT else ext[1:].upper()),
         "units": None, "size": None, "size_mm": None, "tris": None, "verts": None, "parts": None, "closed": None,
         "materials": None, "textures": [], "declared": {}, "notes": [], "error": ""}
    sc = None
    try:
        if ext in NEVER:
            m["error"] = NEVER[ext]
        elif ext in NOT_OPEN:
            m["error"] = "No se abre. " + NOT_OPEN[ext]
        elif ext in MESH_EXT:
            sc = _read_mesh(path, ext, m)
        elif ext in (".step", ".stp", ".iges", ".igs"):
            _read_solid(path, ext, m, engine)
        elif ext in OTHERS:
            m["solid"] = {"declared": {}, "engine": False}
            m["notes"].append(OTHERS_SAY)
        elif ext in FK.ALL:
            _read_forms(path, m)
        elif ext == FIGURE_EXT:
            sc = _read_figure(path, m)
    except ModelError as e:
        m["error"] = str(e)
    except MemoryError:
        m["error"] = "No cabe en la memoria."
    except OSError as e:
        m["error"] = f"No se puede abrir ({e.strerror or e})."
    except Exception as e:                       # un archivo raro no para la lectura de los demás
        m["error"] = f"No se ha podido leer ({type(e).__name__})."
    if m["error"]:
        sc = None
    if m["size"] and m["units"] in UNITS_MM:
        m["size_mm"] = [round(v * UNITS_MM[m["units"]], 6) for v in m["size"]]
    m["notes"] = m["notes"][:20]
    return m, (sc if want_scene else None)


def _read_mesh(path: str, ext: str, m: dict) -> dict:
    from render3d import glb as GLB
    from render3d import model_import as MI
    from render3d import scene_glb as SG
    _size_of(path)
    if ext == ".glb":
        try:
            with open(path, "rb") as f:
                data = f.read()
            gl, _b = GLB.read(data, strict=False)
            sc, skipped = SG.parse(data)
        except GLB.GlbError as e:
            raise ModelError(str(e)[:1].upper() + str(e)[1:] + ".") from None
        m["units"], m["declared"] = "mm", _declared_gltf(gl)          # glTF en metros por norma; la escena va en mm
    elif ext == ".gltf":
        sc, skipped, gl = _gltf_scene(path)
        m["units"], m["declared"] = "mm", _declared_gltf(gl)
    elif ext == ".obj":
        try:
            sc, skipped = MI.load_obj(path)
        except GLB.GlbError as e:
            raise ModelError(str(e)[:1].upper() + str(e)[1:] + ".") from None
    elif ext == ".stl":
        pos, tri = _read_stl(path)
        sc, skipped = _mesh_scene(pos, tri, os.path.splitext(os.path.basename(path))[0]), []
    elif ext == ".ply":
        pos, tri, extra = _read_ply(path)
        sc, skipped = _mesh_scene(pos, tri, os.path.splitext(os.path.basename(path))[0]), []
        lic = [c for c in extra["comments"] if re.search(r"licen|copyright|author|autor", c, re.I)]
        if lic:
            m["declared"]["note"] = " · ".join(lic)[:300]
    else:                                                            # .3mf
        sc, unit, declared, extra = _read_3mf(path)
        skipped, m["declared"] = [], declared
        m["units"] = unit
        if unit:
            from render3d import scene as SC
            k = UNITS_MM[unit]
            for n in sc["nodes"]:
                if n["parent"] is None:
                    n["matrix"] = (np.diag([k, k, k, 1.0]) @ np.asarray(n["matrix"])).tolist()
            m["units"] = "mm"                                        # la escena ya va en mm
            m["units_file"] = unit
    if ext in (".glb", ".gltf"):
        m["flat"] = _no_normals(gl)               # sin normales, glTF pide caras planas: la miniatura las pone
    elif ext == ".obj":
        m["flat"] = not _obj_has_normals(path)
    st = _scene_stats(sc)
    m.update({k: st[k] for k in ("tris", "verts", "parts", "closed", "materials", "size")})
    if ext == ".3mf":
        m["materials"] = extra["materials"]
        m["textures"] = extra["textures"]
    else:
        m["textures"] = st["textures"]
    if m["tris"] and m["tris"] > MAX_TRIS:
        raise ModelError("Tiene demasiados triángulos.")
    if ext in (".obj", ".stl", ".ply"):
        m["notes"].append("El archivo no dice sus unidades: ponlas a mano para ver las medidas.")
    m["notes"] += [str(s)[:200] for s in skipped]
    return sc


def _read_solid(path: str, ext: str, m: dict, engine) -> None:
    info = _step_info(path) if ext in (".step", ".stp") else _iges_info(path)
    m["units"] = info.get("units")
    m["declared"] = {k: info[k] for k in ("author", "tool") if info.get(k)}
    m["solid"] = {"declared": info["counts"], "engine": False}
    m["notes"] += info.get("notes", [])
    if engine is None:
        m["notes"].append(NO_ENGINE)
        return
    _measure(path, m, engine)


OTHERS = (".sldprt", ".x_t", ".x_b")
OTHERS_SAY = "Una pieza de otro programa: ábrela en FORMS para verla y medirla."
NO_ENGINE = ("Medidas, comprobación y miniatura del sólido: hacen falta con el motor de sólidos (FORMS), que no está "
             "en este equipo.")
WAITING = "Medidas y comprobación del sólido: se miden después de las mallas, uno a uno."
MEASURE_SECONDS = 180.0                  # tope por archivo; más, y se deja sin medir (se dice)


class _Either:
    """Un «Event» que está puesto si lo está cualquiera de los dos (pararlo todo o el tope de este archivo)."""

    def __init__(self, *evs):
        self.evs = [e for e in evs if e is not None]

    def is_set(self) -> bool:
        return any(e.is_set() for e in self.evs)


def _measure(path: str, m: dict, engine, stop=None, seconds: float | None = None) -> dict | None:
    """Mide un STEP o IGES con el motor (en su proceso) y completa la ficha. Un fallo, el tope o parar se apuntan.
    Devuelve lo que ha dicho el motor (para pintar la miniatura sin volver a leer el archivo) o None."""
    import threading
    from forms import importer as FI
    from forms.engine import EngineError
    m["notes"] = [n for n in m["notes"] if n not in (NO_ENGINE, WAITING)]
    late = threading.Event()
    timer = threading.Timer(seconds, late.set) if seconds else None
    if timer:
        timer.daemon = True
        timer.start()
    try:
        r = FI.look(engine, path, cancel=_Either(stop, late))
    except EngineError as e:
        if e.code == "cancelled" and late.is_set():
            m["solid"]["timeout"] = True
            m["notes"].append(f"Medirlo tardaba más de {seconds:.0f} s y se ha dejado sin medir. "
                              "«Volver a leer» lo intenta otra vez.")
        elif e.code != "cancelled":
            m["notes"].append(f"El motor de sólidos no lo ha podido leer: {claro(e)}"[:300])
        return
    except Exception as e:                       # sin motor, caído o el archivo no vale: se dice y se sigue
        m["notes"].append(f"El motor de sólidos no lo ha podido leer: {claro(e)}"[:300])
        return
    finally:
        if timer:
            timer.cancel()
    bodies = r.get("bodies") or []
    lo = np.min([b["bbox"][0] for b in bodies], axis=0) if bodies else None
    hi = np.max([b["bbox"][1] for b in bodies], axis=0) if bodies else None
    m["units"] = "mm"                                               # el motor devuelve mm
    m["size"] = (hi - lo).tolist() if bodies else None
    ok = sum(1 for b in bodies if b["valid"])
    m["closed"] = (ok == len(bodies)) if ok in (0, len(bodies)) else None   # varias y no todas: lo dice `solid`
    m["parts"] = len(bodies)
    m["solid"].update(engine=True, bodies=len(bodies), valid=sum(1 for b in bodies if b["valid"]),
                      volume=sum(b["volume"] or 0 for b in bodies) or None,
                      faces=sum(len(b.get("faces") or []) for b in bodies), unit_file=r.get("unit"))
    for n in FI.notes(r):                        # lo de FORMS («elige cuál entra») no vale aquí
        if n.startswith("El archivo trae"):
            continue
        m["notes"].append(n.replace(": solo puede entrar como referencia", ""))
    return r


def _read_forms(path: str, m: dict) -> None:
    """La copia de trabajo o el ZIP que se guarda en una carpeta (`forms.package`)."""
    from forms import package as FP
    _size_of(path)
    try:
        d = FP.load_json(path)
    except (ValueError, UnicodeDecodeError):
        raise ModelError("El documento de FORMS está dañado.") from None
    if not isinstance(d, dict) or d.get("format") != "phootflow-form":
        raise ModelError("No es un documento de FORMS.")
    parts = d.get("parts") if isinstance(d.get("parts"), list) else []
    params = len(d.get("params") or {}) + sum(len(p.get("params") or {}) for p in parts if isinstance(p, dict))
    m["units"] = "mm"
    m["parts"] = len(parts)
    m["solid"] = {"params": params, "engine": False}
    m["declared"] = {"tool": "PhootFlow FORMS"}
    m["forms"] = d.get("kind") if d.get("kind") in FORMS_TYPES else "part"
    said = FK.mismatch(path, m["forms"])
    if said:
        m["notes"].append(said)
    if m["forms"] == "assembly":                 # sin receta propia: se ve y se mide en FORMS
        m["assembly"] = True
        m["copies"] = len(d.get("copies") or [])
        m["notes"].append(ASSEMBLY_NOTE)
    else:
        m["notes"].append(PF_NOTE)


FIGURE_EXT, FIGURE_FORMAT = ".pfsculpt", "PhootFlow SCULPT"
# Los documentos de los módulos 3D que ya cataloga su adaptador (`library.modules`): aquí solo se les pone la ficha.
MODULE_DOCS = (("sculpt", "model3d.figure"), *(("forms", t) for t in FORMS_TYPES.values()))
ASSEMBLY_NOTE = "Ensamblaje: sus piezas, medidas y miniatura se ven al abrirlo en FORMS."


def _read_figure(path: str, m: dict) -> dict:
    """Una figura de SCULPT guardada en su sitio (`<cfg>/sculpt/proyectos/<id>/`), leída sin escribir nada: su escena."""
    from sculpt import scene as SSC
    from sculpt import store as SST
    _size_of(path)
    folder = os.path.dirname(os.path.abspath(path))
    pid, cfg = os.path.basename(folder), os.path.dirname(os.path.dirname(os.path.dirname(folder)))
    if os.path.normcase(SST.STORE.path_of(cfg, pid)) != os.path.normcase(os.path.abspath(path)):
        raise ModelError("Esta figura no está entre las de SCULPT: ábrela desde SCULPT.")
    try:
        d = SST.STORE.load(cfg, pid)
        d["id"] = pid
        model, notes = SST._model(cfg, d)            # lee mallas y dibujo; `open` guardaría si algo estaba mal
        sc = SSC.scene(model)
    except Exception as e:                           # noqa: BLE001 — una figura rara no para la lectura
        raise ModelError(f"No se ha podido leer la figura ({type(e).__name__}).") from None
    m["units"], m["declared"] = "mm", {"tool": "PhootFlow SCULPT"}
    m["notes"] += [str(n)[:200] for n in notes]
    st = _scene_stats(sc)
    m.update({k: st[k] for k in ("tris", "verts", "parts", "closed", "materials", "size", "textures")})
    return sc


PF_NOTE = "Medidas y miniatura: con el motor de sólidos, o al abrirlo en FORMS."
FORMS_FORMAT = SOLID_EXT[FK.OLD]
SOLID_FORMATS = ("STEP", "IGES", FORMS_FORMAT)


def _solid_scene(engine, path: str, r: dict | None, stop=None, seconds: float | None = None) -> tuple[dict, dict]:
    """La malla de un sólido para su miniatura, hecha por el motor (en su proceso): de lo que ya leyó `FI.look` (`r`)
    o, en una pieza de FORMS, rehaciendo su receta. Cada cuerpo de un STEP/IGES va como referencia: sin unirlos, nada que pueda
    fallar. Devuelve (escena, cuerpo de la pieza o {}). `ModelError` si no sale."""
    import shutil
    import temporales
    import threading
    from forms import doc as FD
    from forms import export as FX
    from forms import importer as FI
    from forms import package as FP
    from forms.engine import EngineError
    tmp = temporales.carpeta("pf3d-")
    try:
        if r is not None:
            part = FD.new_part()
            for i in range(len(r["bodies"])):
                FI.bring(part, r, i, tmp, ref=True)
            plan, boxes = FD.plan(part, files=tmp), [b["bbox"] for b in r["bodies"]]
        else:
            doc, files = FD.load(path), os.path.dirname(path)
            if FP.is_package(path):
                FP.put(FP.read(path, ("files",))["files"], tmp)
                files = tmp
            part = FD.first(doc)
            plan, boxes = FD.plan(part, common=doc.get("params"), files=files), []
        diag = 200.0                             # de FORMS: no se sabe antes; 200 mm da ≈ 0,5 mm de flecha
        if boxes:
            diag = float(np.linalg.norm(np.max([b[1] for b in boxes], axis=0) - np.min([b[0] for b in boxes], axis=0)))
        late = threading.Event()
        timer = threading.Timer(seconds, late.set) if seconds else None
        if timer:
            timer.daemon = True
            timer.start()
        try:
            rr = engine.call("rebuild", {**plan, "mesh": {"deflection": max(diag / 400, 0.01), "angle": 20.0},
                                         "simple": True}, None, None, _Either(stop, late))
        except EngineError as e:
            raise ModelError("tardaba demasiado" if late.is_set() else "parado" if e.code == "cancelled"
                             else f"el motor no ha podido ({claro(e)})") from None
        finally:
            if timer:
                timer.cancel()
        heads = ([rr["mesh"]] if rr.get("mesh") else []) + list((rr.get("refs") or {}).values())
        pos, tri, n = [], [], 0
        for h in heads:
            if sum(x["tris"] for x in h["faces"] if x) + n > THUMB_MAX_TRIS:
                raise ModelError("demasiados triángulos para pintarla rápido")
            try:
                p, t = FX.read_mesh(os.path.join(rr["dir"], h["file"]), h)
            except Exception:                    # una cara sin triángulos: ese cuerpo, sin dibujo
                continue
            pos.append(p)
            tri.append(t + sum(len(x) for x in pos[:-1]))
            n += len(t)
        if not n:
            raise ModelError("no ha salido ningún triángulo")
        sc = _mesh_scene(np.vstack(pos), np.vstack(tri), os.path.splitext(os.path.basename(path))[0])
        return sc, rr.get("body") or {}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ================================================================== firma, unidades y vistas
def signature(path: str) -> str:
    try:
        st = os.stat(path)
    except OSError:
        return ""
    return f"{st.st_size}-{int(st.st_mtime)}-{VERSION}"


def view_of(asset: dict) -> str | None:
    m = (asset.get("meta") or {}).get("m3d") or {}
    k = m.get("kind") or kind_of(asset.get("path") or "")
    return {"solid": "forms", "mesh": "sculpt"}.get(k)


def models(cat, view: str | None = None) -> list[dict]:
    """Las fichas de «Mis modelos 3D» (las que tienen `m3d`), de una vista o de las dos, por nombre."""
    rows = cat._q("select id from asset where json_extract(meta, '$.m3d') is not null")
    out = cat.assets([r["id"] for r in rows])
    if view:
        out = [a for a in out if view_of(a) == view]
    return sorted(out, key=lambda a: a["name"].lower())


def set_units(cat, aid: str, units: str | None, by: str = "") -> dict:
    """Unidades puestas a mano (un OBJ, STL o PLY no las dice). None = volver a «sin unidades»."""
    a = cat.asset(aid)
    m = dict((a["meta"].get("m3d") or {}))
    if units is not None and units not in UNITS_MM:
        raise ValueError(f"Unidad desconocida: {units}")
    m["units"], m["units_by"] = units, ("manual" if units else "")
    m["size_mm"] = [round(v * UNITS_MM[units], 6) for v in m["size"]] if units and m.get("size") else None
    return cat.update_asset(aid, by=by, meta={"m3d": m})


def units_text(m: dict) -> str:
    u = m.get("units")
    return UNIT_NAMES.get(u, u) if u else "sin unidades"


def size_text(m: dict) -> str:
    """«120 × 80 × 40 mm» o, sin unidades, las cifras del archivo y «sin unidades»."""
    def f(v):
        return f"{round(v, 2):g}".replace(".", ",")
    if m.get("size_mm"):
        return " × ".join(f(v) for v in m["size_mm"]) + " mm"
    if m.get("size"):
        return " × ".join(f(v) for v in m["size"]) + " (sin unidades)"
    return ""


# ================================================================== licencia
def rights_of(asset: dict) -> dict:
    r = ((asset.get("meta") or {}).get("m3d") or {}).get("rights") or {}
    return {"license": r.get("license") if r.get("license") in LICENSES else "unknown", "author": r.get("author", ""),
            "url": r.get("url", ""), "note": r.get("note", ""), "by": r.get("by", ""), "at": r.get("at")}


def share_block(meta: dict | None) -> str | None:
    """El motivo por el que un modelo no puede salir del equipo, o None. Lo usa `Catalog.privacy`."""
    m = (meta or {}).get("m3d")
    if not isinstance(m, dict):
        return None
    lic = (m.get("rights") or {}).get("license")
    lic = lic if lic in LICENSES else "unknown"
    if LICENSES[lic]["share"]:
        return None
    return {"unknown": UNKNOWN_WHY, "cc-by-nc": NC_WHY}.get(lic, PRIVATE_WHY)


def share_state(asset: dict) -> dict:
    """{ok, why, credit}: lo que se enseña en la ficha."""
    r = rights_of(asset)
    why = share_block(asset.get("meta"))
    credit = ""
    if LICENSES[r["license"]]["credit"]:
        credit = "Hay que citar: " + (r["author"] or "el autor (falta ponerlo)") + (f" · {r['url']}" if r["url"] else "")
    return {"ok": why is None, "why": why or "", "credit": credit, "license": r["license"],
            "license_name": LICENSES[r["license"]]["name"]}


def _perms(lic: str) -> dict:
    ok = LICENSES.get(lic, LICENSES["unknown"])["share"]
    return {"share": ok, "portal": ok}


def set_rights(cat, aid: str, license: str, author: str = "", url: str = "", note: str = "", by: str = "") -> dict:
    """Procedencia y licencia a mano. Cambia `perms.share`/`perms.portal`, que es lo que mira COLLABORATION."""
    if license not in LICENSES:
        raise ValueError(f"Licencia desconocida: {license}")
    url = url.strip()
    if url and not re.match(r"^https?://", url, re.I):
        raise ValueError("La web tiene que empezar por http:// o https://")
    a = cat.asset(aid)
    m = dict(a["meta"].get("m3d") or {})
    m["rights"] = {"license": license, "author": author.strip()[:200], "url": url[:500], "note": note.strip()[:500],
                   "by": by, "at": time.time()}
    return cat.update_asset(aid, by=by, meta={"m3d": m}, perms=_perms(license))


# ================================================================== recorrer las carpetas
def thumb_path(cfg_dir: str, asset: dict) -> str:
    sig = ((asset.get("meta") or {}).get("m3d") or {}).get("sig") or "x"
    return os.path.join(cfg_dir, "biblioteca", "miniaturas3d", f"{asset['id']}-{re.sub(r'[^0-9a-zA-Z-]', '', sig)}.png")


def walk(folder: str):
    """Los archivos 3D de una carpeta (sin `.phootflow` ni ocultas)."""
    for dp, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in C.SKIP_DIRS)
        for nm in sorted(names):
            if not nm.startswith(".") and os.path.splitext(nm)[1].lower() in ALL_EXT:
                yield os.path.join(dp, nm)


def pending(cat, paths) -> list[str]:
    """Los que faltan o cambiaron desde la última lectura (al volver a abrir, no se releen)."""
    ids = {C.asset_id(os.path.abspath(p)): p for p in paths}
    done = {}
    for aid in ids:
        a = cat.asset(aid)
        if a:
            done[aid] = ((a["meta"].get("m3d") or {}).get("sig"))
    return [p for aid, p in ids.items() if done.get(aid) != signature(p)]


def index_one(cat, path: str, folder: str, engine=None, thumb=None, cfg_dir: str = "", by: str = "",
              waiting: bool = False) -> dict:
    """Lee un modelo y pone su ficha. `thumb(escena) → QImage` la pinta (en el hilo del recorrido). `waiting` = el
    sólido se medirá después con el motor (la ficha lo dice mientras)."""
    path = os.path.abspath(path)
    m, sc = read(path, engine, want_scene=thumb is not None)
    if waiting and NO_ENGINE in m["notes"]:
        m["notes"][m["notes"].index(NO_ENGINE)] = WAITING
    m["sig"], m["folder"] = signature(path), os.path.abspath(folder)
    old = cat.asset(C.asset_id(path))
    keep = (old["meta"].get("m3d") or {}) if old else {}
    for k in ("rights", "units_by"):
        if keep.get(k):
            m[k] = keep[k]
    if keep.get("units_by") == "manual" and not m["units"]:
        m["units"] = keep.get("units")
        if m["units"] and m.get("size"):
            m["size_mm"] = [round(v * UNITS_MM[m["units"]], 6) for v in m["size"]]
    typ = FORMS_TYPES.get(m.get("forms"), SOLID_TYPE) if m["kind"] == "solid" else MESH_TYPE
    meta = {"m3d": m}
    if m["tris"]:
        meta["triangles"] = m["tris"]
    if m["units"]:
        meta["units"] = m["units"]
    first = old is None or not keep.get("rights")
    a = cat.add_asset(path, type=typ, module="file", meta=meta, source="import", by=by,
                      origin={"via": "models3d", "folder": m["folder"]})
    if first:
        a = cat.update_asset(a["id"], by=by, source="import", perms=_perms("unknown"))
    if thumb is not None and sc is not None and cfg_dir:
        _paint(thumb, sc, m, a, cfg_dir)
        a = cat.update_asset(a["id"], by=by, source="import", meta={"m3d": m})
    elif cfg_dir and m.get("forms") and _own_picture(path, m, a, cfg_dir):
        a = cat.update_asset(a["id"], by=by, source="import", meta={"m3d": m})
    return a


def _own_picture(path: str, m: dict, a: dict, cfg_dir: str) -> bool:
    """La miniatura que un archivo de FORMS ya trae dentro: se ve sin el motor."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    from forms import package as FP
    try:
        png = FP.read(path, ("png",))["png"] if FP.is_package(path) else None
    except (OSError, ValueError):
        return False
    img = QImage.fromData(png, "PNG") if png else QImage()
    if img.isNull() or max(img.width(), img.height()) > 4096:
        return False
    out = thumb_path(cfg_dir, {**a, "meta": {"m3d": m}})
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if not img.scaled(THUMB_PX, THUMB_PX, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(out, "PNG"):
        return False
    m["thumb"] = os.path.basename(out)
    return True


def _paint(thumb, sc: dict, m: dict, a: dict, cfg_dir: str, solid: bool = False) -> None:
    """Pinta y guarda la miniatura (`m["thumb"]`); lo que no sale, a las notas de la ficha."""
    if (m.get("tris") or 0) > THUMB_MAX_TRIS:
        m["notes"].append("Sin miniatura: demasiados triángulos para pintarla rápido.")
        return
    try:
        img = thumb(thumb_scene(sc, m, solid=solid))
        out = thumb_path(cfg_dir, {**a, "meta": {"m3d": m}})
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if img is not None and not img.isNull() and img.save(out, "PNG"):
            m["thumb"] = os.path.basename(out)
    except Exception as e:                       # sin OpenGL: ficha sin miniatura
        m["notes"].append(f"Sin miniatura ({type(e).__name__}).")


def module_docs(cat) -> list[dict]:
    """Figuras de SCULPT y piezas de FORMS que ya cataloga su módulo y aún no tienen su ficha 3D al día."""
    out = []
    for mod, typ in MODULE_DOCS:
        for r in cat._q("select id from asset where module = ? and type = ?", (mod, typ)):
            a = cat.asset(r["id"])
            if a and a["path"] and os.path.isfile(a["path"]) and \
                    ((a["meta"].get("m3d") or {}).get("sig")) != signature(a["path"]):
                out.append(a)
    return out


def index_doc(cat, a: dict, thumb=None, cfg_dir: str = "", by: str = "", waiting: bool = False) -> dict:
    """La ficha de un documento de SCULPT o FORMS que ya está en el catálogo: sin cambiar su tipo, su módulo ni dónde
    se abre. Es obra de quien lo hizo en PhootFlow: licencia «propia» la primera vez (se puede cambiar)."""
    m, sc = read(a["path"], want_scene=thumb is not None)
    old = a["meta"].get("m3d") or {}
    m["sig"], m["folder"], m["module"] = signature(a["path"]), "", a["module"]
    if waiting and NO_ENGINE in m["notes"]:
        m["notes"][m["notes"].index(NO_ENGINE)] = WAITING
    m["rights"] = old.get("rights") or {"license": "own", "author": "", "url": "", "note": "Hecho en PhootFlow",
                                        "by": by, "at": time.time()}
    if thumb is not None and sc is not None and cfg_dir:
        _paint(thumb, sc, m, a, cfg_dir)
    perms = _perms(m["rights"]["license"]) if not old else None
    return cat.update_asset(a["id"], by=by, source="import", meta={"m3d": m}, **({"perms": perms} if perms else {}))


def to_measure(cat) -> list[dict]:
    """Los STEP e IGES que aún no ha medido el motor (y no se pasaron del tope con esta misma versión del archivo)."""
    out = []
    for a in models(cat, "forms"):
        m = a["meta"].get("m3d") or {}
        sd = m.get("solid") or {}
        if (m.get("format") in SOLID_FORMATS and not m.get("error") and not sd.get("engine") and not m.get("assembly")
                and not sd.get("timeout") and a["path"] and m.get("sig") == signature(a["path"])):
            out.append(a)
    return out


def _solid_thumb(cat, a: dict, m: dict, engine, r, thumb, cfg_dir: str, stop, seconds) -> None:
    """Pinta la miniatura de un sólido con la malla del motor; si no se puede, la ficha dice por qué."""
    try:
        sc, body = _solid_scene(engine, a["path"], r, stop, seconds)
    except ModelError as e:
        if str(e) != "parado":
            m["notes"].append(f"Sin miniatura: {e}.")
        return
    except Exception as e:                       # noqa: BLE001 — un documento raro no para la lectura
        m["notes"].append(f"Sin miniatura ({type(e).__name__}).")
        return
    if r is None and body:                       # de FORMS: lo que da su receta
        lo, hi = body["bbox"]
        m["size"] = [float(z - y) for y, z in zip(lo, hi)]
        m["closed"] = bool(body.get("valid"))
        m["solid"].update(engine=True, bodies=1, valid=int(bool(body.get("valid"))), volume=body.get("volume"))
        m["notes"] = [n for n in m["notes"] if n != PF_NOTE]
    elif r is None:
        m["solid"]["engine"] = True              # receta vacía: medido, sin cuerpo
    if thumb is not None and cfg_dir:
        _paint(thumb, sc, m, a, cfg_dir, solid=True)


def measure_solids(cat, engine, stop=None, progress=None, seconds: float = MEASURE_SECONDS, by: str = "",
                   thumb=None, cfg_dir: str = "") -> int:
    """Segunda pasada, tras las mallas: mide uno a uno los sólidos pendientes y pinta su miniatura con la malla del
    motor (`thumb`, en el hilo del recorrido; caché por la firma del archivo). `stop` = un `threading.Event`."""
    n = 0
    todo = to_measure(cat)
    for i, a in enumerate(todo):
        if stop is not None and stop.is_set():
            break
        if progress:
            progress(i, len(todo), a["name"])
        m = dict(a["meta"]["m3d"])
        m["solid"] = dict(m.get("solid") or {})
        m["notes"] = list(m.get("notes") or [])
        t0 = time.monotonic()
        r = _measure(a["path"], m, engine, stop, seconds) if m.get("format") != FORMS_FORMAT else None
        if (r is not None or m.get("format") == FORMS_FORMAT) and not (stop is not None and stop.is_set()):
            left = None if not seconds else max(seconds - (time.monotonic() - t0), 5.0)
            _solid_thumb(cat, a, m, engine, r, thumb, cfg_dir, stop, left)
        if m["size"] and m["units"] in UNITS_MM:
            m["size_mm"] = [round(v * UNITS_MM[m["units"]], 6) for v in m["size"]]
        if stop is not None and stop.is_set() and not m["solid"].get("engine"):
            break                                 # parado a medias: queda pendiente
        meta = {"m3d": m, "units": m["units"]}
        cat.update_asset(a["id"], by=by, source="import", meta=meta)
        n += 1
    return n


def scan(cat, cfg_dir: str, engine=None, thumb=None, cancelled=lambda: False, progress=None, by: str = "",
         stop=None, measure_progress=None, seconds: float = MEASURE_SECONDS) -> dict:
    """Recorre las carpetas elegidas: lee lo nuevo o cambiado y deja apuntado lo que ya no está («missing», sin borrar
    la ficha). Con `engine`, después mide los sólidos (`measure_solids`), que pueden tardar. {read, skipped, failed,
    missing, measured, seconds}."""
    t0 = time.time()
    todo = []
    for folder in folders(cfg_dir):
        if os.path.isdir(folder):
            todo += [(p, folder) for p in walk(folder)]
    seen = {C.norm_path(p) for p, _ in todo}
    need = set(pending(cat, [p for p, _ in todo]))
    out = {"read": 0, "skipped": len(todo) - len(need), "failed": 0, "missing": 0}
    work = [(p, f) for p, f in todo if p in need]
    for i, (p, folder) in enumerate(work):
        if cancelled():
            break
        if progress:
            progress(i, len(work), os.path.basename(p))
        a = index_one(cat, p, folder, None, thumb, cfg_dir, by, waiting=engine is not None)
        out["read"] += 1
        out["failed"] += 1 if (a["meta"].get("m3d") or {}).get("error") else 0
    for a in models(cat):
        if a["path"] and C.norm_path(a["path"]) not in seen and not os.path.exists(a["path"]):
            out["missing"] += 1
    for a in module_docs(cat):                   # las figuras de SCULPT y las piezas de FORMS de sus módulos
        if cancelled():
            break
        index_doc(cat, a, thumb, cfg_dir, by, waiting=engine is not None)
        out["read"] += 1
    out["measured"] = 0
    if engine is not None and not cancelled():
        out["measured"] = measure_solids(cat, engine, stop, measure_progress, seconds, by, thumb, cfg_dir)
    out["seconds"] = round(time.time() - t0, 2)
    return out


# ================================================================== miniatura
THUMB_DIAG = 400.0                       # mm: tamaño al que se dibuja cualquier modelo en su miniatura
CREASE_DEG = 40.0                        # aristas más vivas que esto no se suavizan
Z_UP = {"STL", "3MF"}                    # de impresión 3D: Z hacia arriba (3MF por norma)


def crease_normals(pos: np.ndarray, tri: np.ndarray, deg: float = CREASE_DEG, chunk: int = 60_000, uv=None):
    """(puntos, normales, triángulos, uv) con un punto por esquina: cada esquina promedia solo las caras que la rodean y
    no forman con la suya una arista más viva que `deg`. Una caja sale con caras planas; una esfera, suave."""
    pos = np.asarray(pos, float).reshape(-1, 3)
    tri = np.asarray(tri, np.int64).reshape(-1, 3)
    span = float(np.ptp(pos, axis=0).max()) if len(pos) else 0.0
    _, inv = np.unique(np.round(pos / max(span * 1e-7, 1e-12)).astype(np.int64), axis=0, return_inverse=True)
    t = inv.reshape(-1)[tri]
    a, b, c = (pos[tri[:, k]] for k in range(3))
    fa = np.cross(b - a, c - a)                                  # normal × 2·área
    fn = fa / np.maximum(np.linalg.norm(fa, axis=1, keepdims=True), 1e-30)
    nv, nf = int(inv.max()) + 1 if len(inv) else 0, len(t)
    cv = t.reshape(-1)                                           # vértice de cada esquina
    cf = np.repeat(np.arange(nf), 3)                             # cara de cada esquina
    order = np.argsort(cv, kind="stable")
    counts = np.bincount(cv, minlength=nv)
    start = np.concatenate([[0], np.cumsum(counts)[:-1]])
    k = int(min(counts.max() if len(counts) else 1, 64))
    rank = np.arange(len(cv)) - start[cv[order]]
    G = np.full((nv, k), -1, np.int64)
    keep = rank < k
    G[cv[order][keep], rank[keep]] = cf[order][keep]
    cos = np.cos(np.radians(deg))
    out = np.empty((len(cv), 3))
    for i in range(0, len(cv), chunk):
        v, f = cv[i:i + chunk], cf[i:i + chunk]
        cand = G[v]
        ok = cand >= 0
        cc = np.where(ok, cand, 0)
        d = np.einsum("ij,ikj->ik", fn[f], fn[cc])
        w = (ok & (d > cos))[..., None]
        n = (fa[cc] * w).sum(axis=1)
        out[i:i + chunk] = n
    ln = np.linalg.norm(out, axis=1, keepdims=True)
    out = np.where(ln > 1e-30, out / np.maximum(ln, 1e-30), fn[cf])
    uv = None if uv is None or len(uv) != len(pos) else np.asarray(uv, float)[tri.reshape(-1)]
    return pos[tri.reshape(-1)], out, np.arange(len(cv), dtype=np.int64).reshape(-1, 3), uv


def thumb_scene(sc: dict, m: dict, solid: bool = False) -> dict:
    """La escena para la miniatura: aristas vivas en los formatos que no traen normales y Z arriba en los de impresión
    (la ficha mide sobre la escena tal como viene: esto solo cambia el dibujo)."""
    from render3d import scene as SC
    roots = [n for n in sc["nodes"] if n["parent"] is None]
    box = SC.bbox(sc)
    if box is not None:                          # a un tamaño fijo: la cámara no recorta cerca lo pequeño (≥ 5 mm)
        diag = float(np.linalg.norm(box[1] - box[0]))
        if diag > 0 and np.isfinite(diag):
            k = THUMB_DIAG / diag
            for n in roots:
                n["matrix"] = (np.diag([k, k, k, 1.0]) @ np.asarray(n["matrix"])).tolist()
    if m.get("format") not in ("STL", "PLY", "3MF") and not m.get("flat") and not solid:
        return sc
    for me in sc["meshes"].values():
        prims = []
        for p in me["prims"]:
            if len(p["tri"]) and len(p["tri"]) <= THUMB_MAX_TRIS:
                q, n, t, uv = crease_normals(p["pos"], p["tri"], uv=p.get("uv"))
                p = SC.prim(q, t, n, uv, p["mat"])
            prims.append(p)
        me["prims"] = prims
    if m["format"] in Z_UP or solid:             # FORMS, STEP e IGES: Z arriba
        rot = np.array([[1.0, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]])
        for n in roots:
            n["matrix"] = (rot @ np.asarray(n["matrix"])).tolist()
    return sc


def make_thumbnailer(surface, px: int = THUMB_PX):
    """Una función escena → QImage con su propio contexto OpenGL, para el hilo del recorrido (`surface` creada en el
    hilo principal con `render3d.gl.offscreen_surface`). None si el equipo no tiene OpenGL 3.3."""
    from PySide6.QtCore import QSize
    from render3d.pbr import SceneOffscreen
    off = SceneOffscreen(surface)
    if not off.ok:
        return None

    def thumb(sc):
        return off.render(sc, size=QSize(px, px), opts={"grid": False})
    thumb.close = off.close
    return thumb
