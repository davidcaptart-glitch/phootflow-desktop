"""Cargadores de mallas sin dependencias nuevas (`json` + `struct` + numpy). Sin Qt.

- `load_glb(ruta)`: glTF 2.0 binario. Nodos con su transformación (matriz o TRS) aplicada en cascada, mallas de
  triángulos (modo 4) con posiciones, normales e índices de 8/16/32 bits; los buffers externos y las primitivas que
  no son triángulos se cuentan en `skipped` y no se cargan. Sin texturas ni materiales (el aspecto lo pone quien
  carga).
- `load_obj(ruta)`: OBJ con grupos (`g`/`o`), caras de 3 o más vértices (en abanico) e índices negativos.

Ambos devuelven `{"nodes": {nombre: {"pos": (n, 3), "nrm": (n, 3) o None, "tri": (m, 3)}}, "skipped": [...]}` en
las unidades del archivo (glTF: metros). Nunca ejecutan nada del archivo ni siguen rutas fuera de él.
"""
from __future__ import annotations

import json
import struct

import numpy as np

MAX_BYTES = 512 * 1024 * 1024          # un .glb de vehículo razonable no pasa de decenas de MB
_CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class LoadError(ValueError):
    pass


def _accessor(gl: dict, binchunk: bytes, i: int) -> np.ndarray:
    a = gl["accessors"][i]
    if "bufferView" not in a:
        return np.zeros((a["count"], _NC[a["type"]]), _CT[a["componentType"]])
    bv = gl["bufferViews"][a["bufferView"]]
    if bv.get("buffer", 0) != 0:
        raise LoadError("buffer externo")
    dt = np.dtype(_CT[a["componentType"]])
    nc = _NC[a["type"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride") or dt.itemsize * nc
    cnt = a["count"]
    end = off + stride * (cnt - 1) + dt.itemsize * nc
    if end > len(binchunk) or cnt < 0:
        raise LoadError("accesor fuera del buffer")
    if stride == dt.itemsize * nc:
        arr = np.frombuffer(binchunk, dt, cnt * nc, off).reshape(cnt, nc)
    else:
        arr = np.lib.stride_tricks.as_strided(np.frombuffer(binchunk, np.uint8, end - off, off),
                                              shape=(cnt, nc * dt.itemsize), strides=(stride, 1))
        arr = np.ascontiguousarray(arr).view(dt).reshape(cnt, nc)
    return arr.astype(np.float64 if dt.kind == "f" else np.int64)


def _node_matrix(n: dict) -> np.ndarray:
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T          # glTF guarda por columnas
    m = np.eye(4)
    t = n.get("translation", [0, 0, 0])
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    s = n.get("scale", [1, 1, 1])
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m[:3, :3] = r * np.asarray(s, float)
    m[:3, 3] = t
    return m


def load_glb(path: str) -> dict:
    with open(path, "rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise LoadError("archivo demasiado grande")
    if len(data) < 20 or data[:4] != b"glTF":
        raise LoadError("no es un glTF binario")
    ver, total = struct.unpack_from("<II", data, 4)
    if ver != 2:
        raise LoadError(f"glTF {ver} no admitido")
    off, gl, binchunk = 12, None, b""
    while off + 8 <= min(total, len(data)):
        ln, kind = struct.unpack_from("<II", data, off)
        chunk = data[off + 8:off + 8 + ln]
        if kind == 0x4E4F534A:
            gl = json.loads(chunk.decode("utf-8"))
        elif kind == 0x004E4942:
            binchunk = chunk
        off += 8 + ln + (-ln % 4)
    if gl is None:
        raise LoadError("sin JSON")
    nodes, skipped = {}, []
    scene = gl.get("scenes", [{}])[gl.get("scene", 0)] if gl.get("scenes") else {"nodes": list(range(len(gl.get("nodes", []))))}
    seen = set()

    def walk(i, parent):
        if i in seen:                       # un ciclo en el árbol: el archivo está mal
            raise LoadError("árbol de nodos con ciclos")
        seen.add(i)
        n = gl["nodes"][i]
        m = parent @ _node_matrix(n)
        if "mesh" in n:
            name = n.get("name") or gl["meshes"][n["mesh"]].get("name") or f"node{i}"
            pos_all, nrm_all, tri_all, base = [], [], [], 0
            for pr in gl["meshes"][n["mesh"]].get("primitives", []):
                if pr.get("mode", 4) != 4 or "POSITION" not in pr.get("attributes", {}):
                    skipped.append(f"{name}: primitiva no triangular")
                    continue
                try:
                    p = _accessor(gl, binchunk, pr["attributes"]["POSITION"])[:, :3]
                    nr = (_accessor(gl, binchunk, pr["attributes"]["NORMAL"])[:, :3]
                          if "NORMAL" in pr["attributes"] else None)
                    idx = (_accessor(gl, binchunk, pr["indices"]).reshape(-1) if "indices" in pr
                           else np.arange(len(p)))
                except (LoadError, KeyError, IndexError) as ex:
                    skipped.append(f"{name}: {ex}")
                    continue
                if len(idx) % 3 or (len(idx) and (idx.min() < 0 or idx.max() >= len(p))):
                    skipped.append(f"{name}: índices no válidos")
                    continue
                pw = (np.c_[p, np.ones(len(p))] @ m.T)[:, :3]
                pos_all.append(pw)
                if nr is not None:
                    nm = np.linalg.inv(m[:3, :3]).T
                    nw = nr @ nm.T
                    nw /= np.maximum(np.linalg.norm(nw, axis=1, keepdims=True), 1e-12)
                    nrm_all.append(nw)
                else:
                    nrm_all.append(None)
                tri_all.append(idx.reshape(-1, 3) + base)
                base += len(p)
            if pos_all:
                key, k = name, 2
                while key in nodes:
                    key, k = f"{name}.{k}", k + 1
                nodes[key] = {"pos": np.vstack(pos_all),
                              "nrm": None if any(x is None for x in nrm_all) else np.vstack(nrm_all),
                              "tri": np.vstack(tri_all).astype(np.int64)}
        for c in n.get("children", []):
            walk(c, m)

    for i in scene.get("nodes", []):
        walk(i, np.eye(4))
    return {"nodes": nodes, "skipped": skipped}


def load_obj(path: str) -> dict:
    vs, groups, order, cur = [], {}, [], "default"
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            if p[0] == "v" and len(p) >= 4:
                vs.append([float(p[1]), float(p[2]), float(p[3])])
            elif p[0] in ("g", "o"):
                cur = " ".join(p[1:]) or "default"
            elif p[0] == "f" and len(p) >= 4:
                ids = []
                for tok in p[1:]:
                    k = int(tok.split("/")[0])
                    ids.append(k - 1 if k > 0 else len(vs) + k)
                if cur not in groups:
                    groups[cur] = []
                    order.append(cur)
                for j in range(1, len(ids) - 1):
                    groups[cur].append((ids[0], ids[j], ids[j + 1]))
    V = np.array(vs, float).reshape(-1, 3)
    nodes = {}
    for g in order:
        t = np.array(groups[g], np.int64).reshape(-1, 3)
        if len(t) == 0 or t.min() < 0 or t.max() >= len(V):
            continue
        used, inv = np.unique(t.reshape(-1), return_inverse=True)
        nodes[g] = {"pos": V[used], "nrm": None, "tri": inv.reshape(-1, 3)}
    return {"nodes": nodes, "skipped": []}


def load(path: str) -> dict:
    ext = path.lower().rsplit(".", 1)[-1]
    if ext == "glb":
        return load_glb(path)
    if ext == "obj":
        return load_obj(path)
    raise LoadError(f"formato .{ext} no admitido (glb u obj)")


def vertex_normals(pos: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Normales por vértice (suma de las de sus triángulos, ponderadas por área)."""
    n = np.zeros_like(pos, dtype=float)
    if len(tri):
        fn = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
        for k in range(3):
            np.add.at(n, tri[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return np.where(ln > 1e-12, n / np.maximum(ln, 1e-12), np.array([0.0, 1.0, 0.0]))


def write_glb(path: str, nodes: dict) -> None:
    """glTF binario mínimo (posiciones e índices de 32 bits, un nodo por malla): para pruebas e intercambio."""
    gl = {"asset": {"version": "2.0", "generator": "PhootFlow"}, "scene": 0, "scenes": [{"nodes": []}],
          "nodes": [], "meshes": [], "accessors": [], "bufferViews": [], "buffers": []}
    blob = bytearray()
    for name, nd in nodes.items():
        pos = np.asarray(nd["pos"], np.float32)
        tri = np.asarray(nd["tri"], np.uint32).reshape(-1)
        for arr, typ, ct, tgt in ((pos, "VEC3", 5126, 34962), (tri, "SCALAR", 5125, 34963)):
            while len(blob) % 4:
                blob.append(0)
            gl["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": arr.nbytes, "target": tgt})
            acc = {"bufferView": len(gl["bufferViews"]) - 1, "componentType": ct, "count": int(len(arr)), "type": typ}
            if typ == "VEC3":
                acc["min"] = [float(v) for v in pos.min(axis=0)]
                acc["max"] = [float(v) for v in pos.max(axis=0)]
            gl["accessors"].append(acc)
            blob += arr.tobytes()
        k = len(gl["accessors"])
        gl["meshes"].append({"name": name, "primitives": [{"attributes": {"POSITION": k - 2}, "indices": k - 1}]})
        gl["nodes"].append({"name": name, "mesh": len(gl["meshes"]) - 1})
        gl["scenes"][0]["nodes"].append(len(gl["nodes"]) - 1)
    while len(blob) % 4:
        blob.append(0)
    gl["buffers"].append({"byteLength": len(blob)})
    js = json.dumps(gl, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))

